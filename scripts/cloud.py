# Keep the online site up to date. GitHub Actions runs this (.github/workflows/update-site.yml).
# The full working data (database, saved provider pages, match files) lives in a private Cloudflare R2 bucket;
# the website's own database on Neon only gets the tables and rows the site reads.
#   save             upload this machine's working data to R2
#   load             download it into an empty local database (--replace overwrites a filled one)
#   publish          copy the website tables to Neon; visitors see the old data until the new set is complete
#   refresh          run the full refresh on the loaded data, then save and publish
#   prices           same, but fetch outdated Transfermarkt prices (spends Firecrawl credits)
# Settings: R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET and SITE_DATABASE_URL.
# HEATMAPS_OFF=true takes the match heatmaps off the website with the next update (their source has no licence).
# GitHub logs are public, so provider output goes to a private log in R2 and only step names are printed.

import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qsl, unquote, urlsplit

import psycopg
from psycopg import errors, sql

from scripts.snapshot import TABLES
from src.pipeline.postgres import SOURCE, local_only, pg, restored_database, tool_path

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = ["Data/Raw", "Data/Premier-League/Matches"]
MARKER = ROOT / "Data/Raw/.cloud-state"   # which saved version this machine last loaded or saved
LATEST = "state/latest.json"
KEEP = {"state/": 6, "logs/": 30}
LEAGUE_TABLES = ["sportmonks_fixtures", "sportmonks_team_matches", "sportmonks_events"]
# player pages also use our players' own matches and injuries in other leagues
PLAYER_TABLES = ["sportmonks_player_matches", "sportmonks_sidelined"]
RUN_TABLES = ["player_value_predictions", "player_value_model_runs"]
HEATMAPS = "match_heatmaps"
ARCHETYPES = "player_archetypes"
READER = "viewer"
# lines of the private log that are safe and useful in the public one
PUBLIC = re.compile(r"^=====|the Sportmonks plan right now|played matches (still )?have no Sportmonks|"
                    r"^Basic requests attempted: \d+|^All done|^WARNING: (football-data\.co\.uk|player values) not updated|"
                    r"^\d+ played matches have no heatmap|^WARNING: \S+ failed\. Saved (heatmaps|playing styles)|"
                    r"^Still no heatmap|^Too few heatmaps in")


def setting(name):
    value = os.getenv(name)
    if not value:
        sys.exit(f"{name} isn't set")
    return value


class Store:
    def __init__(self):
        import boto3
        from botocore.config import Config
        self.bucket = setting("R2_BUCKET")
        endpoint = os.getenv("R2_ENDPOINT") or f"https://{setting('R2_ACCOUNT_ID')}.r2.cloudflarestorage.com"
        self.s3 = boto3.client("s3", endpoint_url=endpoint, region_name="auto",
                               aws_access_key_id=setting("R2_ACCESS_KEY_ID"),
                               aws_secret_access_key=setting("R2_SECRET_ACCESS_KEY"),
                               config=Config(request_checksum_calculation="when_required",
                                             response_checksum_validation="when_required"))

    def latest(self):
        from botocore.exceptions import ClientError
        try:
            return json.load(self.s3.get_object(Bucket=self.bucket, Key=LATEST)["Body"])
        except ClientError as e:
            if e.response["Error"]["Code"] == "NoSuchKey":
                return None
            raise

    def upload(self, path, key):
        self.s3.upload_file(str(path), self.bucket, key)

    # names start with the time, so the oldest sort first
    def prune(self, prefix):
        pages = self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix)
        keys = sorted(o["Key"] for p in pages for o in p.get("Contents", []) if o["Key"] != LATEST)
        for key in keys[:-KEEP[prefix]]:
            self.s3.delete_object(Bucket=self.bucket, Key=key)


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha(path):
    with open(path, "rb") as f:
        return file_digest(f, "sha256").hexdigest()


def save(store, replace=False):
    local_only()
    latest = store.latest()
    known = MARKER.read_text().strip() if MARKER.exists() else None
    if latest and latest["key"] != known and not replace:
        sys.exit("The saved data online is newer than this machine's. Run load first, or save --replace to overwrite it.")
    with TemporaryDirectory() as folder:
        dump, archive = Path(folder) / "database.dump", Path(folder) / "state.tar"
        pg("pg_dump", SOURCE.database, "-Fc", "--table=public.*", "--file", dump)
        with tarfile.open(archive, "w") as tar:
            tar.add(dump, "database.dump")
            for name in FOLDERS:
                tar.add(ROOT / name, name, filter=lambda t: None if t.name.endswith((".cloud-state", ".rebuild-pending", ".tmp")) else t)
        key = f"state/{stamp()}.tar"
        store.upload(archive, key)
        size = archive.stat().st_size
        body = json.dumps({"key": key, "sha256": sha(archive), "bytes": size})
    # the pointer moves last, so a broken upload is never used
    store.s3.put_object(Bucket=store.bucket, Key=LATEST, Body=body.encode(), ContentType="application/json")
    MARKER.write_text(key)
    store.prune("state/")
    print(f"Saved working data ({size / 1e6:.0f} MB)")


def load(store, replace=False):
    local_only()
    latest = store.latest()
    if not latest:
        sys.exit("No saved data online yet. Run save on the computer that has it.")
    with psycopg.connect(**SOURCE.translate_connect_args(username="user", database="dbname")) as conn:
        tables = conn.execute("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'").fetchone()[0]
    if tables and not replace:
        sys.exit(f"Database {SOURCE.database} already has {tables} tables. Use load --replace to overwrite them.")
    with TemporaryDirectory() as folder:
        archive = Path(folder) / "state.tar"
        store.s3.download_file(store.bucket, latest["key"], str(archive))
        if sha(archive) != latest["sha256"]:
            sys.exit("The download is damaged, nothing changed.")
        with tarfile.open(archive) as tar:
            tar.extract("database.dump", folder, filter="data")
            pg("pg_restore", SOURCE.database, "--dbname", SOURCE.database, "--clean", "--if-exists", "--no-owner",
               "--no-acl", "--exit-on-error", "--single-transaction", Path(folder) / "database.dump")
            files = [m for m in tar.getmembers() if any(m.name == f or m.name.startswith(f + "/") for f in FOLDERS)]
            tar.extractall(ROOT, files, filter="data")
    MARKER.write_text(latest["key"])
    print(f"Loaded working data saved as {latest['key']}")


# Neon's address as libpq settings, so the password never appears in a command line
def target_settings(url):
    u = urlsplit(url)
    if u.scheme not in ("postgres", "postgresql") or not (u.hostname and u.username and u.path.strip("/")):
        sys.exit("SITE_DATABASE_URL must look like postgresql://user:password@host/database?sslmode=require")
    options = dict(parse_qsl(u.query))
    # publishing needs a direct connection; Neon's pooled address has -pooler in the host
    host = u.hostname.replace("-pooler.", ".", 1)
    local = host in ("localhost", "127.0.0.1", "::1")
    return {"PGHOST": host, "PGPORT": str(u.port or 5432), "PGUSER": unquote(u.username),
            "PGPASSWORD": unquote(u.password or ""), "PGDATABASE": unquote(u.path.strip("/")),
            "PGSSLMODE": options.get("sslmode", "prefer" if local else "require")}


# only what the site reads: the Premier League, our own players and the newest value forecast, in a side schema
def shrink(db, tables):
    with db.begin() as conn:
        for table in LEAGUE_TABLES:
            conn.exec_driver_sql(f"DELETE FROM public.{table} WHERE league <> 'Premier League'")
        for table in PLAYER_TABLES:
            conn.exec_driver_sql(f"DELETE FROM public.{table} WHERE league <> 'Premier League' AND player_id IS NULL")
        for table in RUN_TABLES:
            conn.exec_driver_sql(f"DELETE FROM public.{table} WHERE run_at < (SELECT MAX(run_at) FROM public.{table})")
        conn.exec_driver_sql("CREATE SCHEMA incoming")
        for table in tables:
            conn.exec_driver_sql(f"ALTER TABLE public.{table} SET SCHEMA incoming")


def count(conn, schema, table):
    if conn.execute("SELECT to_regclass(%s)", (f"{schema}.{table}",)).fetchone()[0] is None:
        return 0
    return conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(schema, table))).fetchone()[0]


def heatmaps_off():
    return os.getenv("HEATMAPS_OFF", "").strip().lower() in ("1", "true", "yes")


# playing styles are judged partly on heatmaps, so with those switched off only styles made without them may go online
def archetypes_ready(conn):
    if not count(conn, "public", ARCHETYPES):
        return False
    return not heatmaps_off() or not conn.execute(
        sql.SQL("SELECT EXISTS (SELECT 1 FROM {} WHERE uses_positions)").format(sql.Identifier("public", ARCHETYPES))).fetchone()[0]


# both are extras: without them here, the website keeps the ones it has and everything else is still published
def tables_to_publish():
    with psycopg.connect(**SOURCE.translate_connect_args(username="user", database="dbname")) as conn:
        ready = {HEATMAPS: not heatmaps_off() and count(conn, "public", HEATMAPS) > 0, ARCHETYPES: archetypes_ready(conn)}
    return [t for t in TABLES if ready.get(t, True)]


def publish(force=False):
    local_only()
    target = target_settings(setting("SITE_DATABASE_URL"))
    if (target["PGHOST"], target["PGDATABASE"]) == (SOURCE.host, SOURCE.database):
        sys.exit("SITE_DATABASE_URL points at the working database. Use the website's own database.")
    connect = dict(host=target["PGHOST"], port=target["PGPORT"], user=target["PGUSER"], password=target["PGPASSWORD"],
                   dbname=target["PGDATABASE"], sslmode=target["PGSSLMODE"])
    with psycopg.connect(**connect, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READER,)).fetchone():
            sys.exit(f"The website's read-only user '{READER}' doesn't exist yet. See docs/DEPLOYMENT.md.")
        # left over from a run that was cut off
        conn.execute("DROP SCHEMA IF EXISTS incoming CASCADE")
    tables = tables_to_publish()
    with TemporaryDirectory() as folder:
        full, small = Path(folder) / "full.dump", Path(folder) / "site.dump"
        pg("pg_dump", SOURCE.database, "-Fc", "--no-acl", "--file", full, "--strict-names",
           *[f"--table=public.{t}" for t in tables])
        with restored_database(full, "site_copy_") as db:
            shrink(db, tables)
            pg("pg_dump", db.url.database, "-Fc", "--no-acl", "--no-owner", "--schema=incoming", "--file", small)
        size = small.stat().st_size
        subprocess.run([tool_path("pg_restore"), "--no-password", "--dbname", target["PGDATABASE"], "--no-owner",
                        "--no-acl", "--exit-on-error", "--single-transaction", str(small)],
                       env={**os.environ, **target}, check=True)
    with psycopg.connect(**connect, autocommit=True) as conn:
        for table in tables:
            new, old = count(conn, "incoming", table), count(conn, "public", table)
            if new < 0.9 * old and not force:
                conn.execute("DROP SCHEMA incoming CASCADE")
                sys.exit(f"{table} would shrink from {old} to {new} rows. Nothing published; use --force if that's right.")
            conn.execute(sql.SQL("ANALYZE {}").format(sql.Identifier("incoming", table)))
        swap(conn, tables)
        if heatmaps_off():
            conn.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(sql.Identifier("public", HEATMAPS)))
            print("HEATMAPS_OFF is set: the website has no heatmaps")
            # the styles online may be judged on heatmaps too; the next refresh makes new ones without them
            if ARCHETYPES not in tables:
                conn.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(sql.Identifier("public", ARCHETYPES)))
        matches = count(conn, "public", "matches")
    print(f"Published {len(tables)} tables, {matches} matches ({size / 1e6:.0f} MB sent)")


# all tables change in one short transaction, so nobody sees half of an update
def swap(conn, tables, tries=5):
    for attempt in range(tries):
        try:
            with conn.transaction():
                conn.execute("SET LOCAL lock_timeout = '5s'")
                conn.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(
                    sql.SQL(", ").join(sql.Identifier("public", t) for t in tables)))
                for t in tables:
                    conn.execute(sql.SQL("ALTER TABLE {} SET SCHEMA public").format(sql.Identifier("incoming", t)))
                conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(READER)))
                conn.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(
                    sql.SQL(", ").join(sql.Identifier("public", t) for t in tables), sql.Identifier(READER)))
                conn.execute("DROP SCHEMA incoming")
            return
        except errors.LockNotAvailable:
            if attempt == tries - 1:
                raise


# run a command with its full output in a private log; print only the safe lines
def run_private(store, name, args):
    with TemporaryDirectory() as folder:
        log = Path(folder) / "run.log"
        with open(log, "w", encoding="utf-8") as out:
            process = subprocess.Popen([sys.executable, "-u", *args], cwd=ROOT, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            for line in process.stdout:
                out.write(line)
                # an error's type is safe to show, its message may not be
                error, safe = re.match(r"[\w.]*(?:Error|Exception)\b", line), PUBLIC.search(line)
                if error:
                    print(error.group(), flush=True)
                elif safe:
                    print(safe.group() if line.startswith("Basic") else line.strip(), flush=True)
            code = process.wait()
        key = f"logs/{stamp()}-{name}.log"
        store.upload(log, key)
    store.prune("logs/")
    print(f"{name} finished with code {code}. Full log in the private bucket: {key}")
    return code


def update(store, task, credits):
    setting("SITE_DATABASE_URL")   # fail before the long part
    if task == "refresh":
        args = ["-m", "scripts.refresh", "--players"] + (["--no-heatmaps"] if heatmaps_off() else [])
        if run_private(store, task, args):
            sys.exit("Refresh failed. The site and the saved data are unchanged.")
        code = 0
    else:
        # a stopped scrape has still paid for the prices it found, so those are kept
        code = run_private(store, task, ["src/players/Load_tm_values.py", "--outdated-only", "--stop-on-block",
                                         "--max-credits", str(credits)])
    save(store)
    publish()
    if code:
        sys.exit("The price update stopped early. What it found is saved and published.")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("save", "load"):
        commands.add_parser(name).add_argument("--replace", action="store_true")
    commands.add_parser("publish").add_argument("--force", action="store_true")
    commands.add_parser("refresh")
    commands.add_parser("prices").add_argument("--max-credits", type=int, default=100)
    args = parser.parse_args()
    if args.command == "publish":
        publish(args.force)
    elif args.command in ("save", "load"):
        {"save": save, "load": load}[args.command](Store(), args.replace)
    else:
        credits = getattr(args, "max_credits", 0)
        if not 0 <= credits <= 600:
            parser.error("--max-credits must be between 0 and 600")
        update(Store(), args.command, credits)


if __name__ == "__main__":
    main()
