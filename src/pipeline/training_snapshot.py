"""Freeze local PostgreSQL inputs and saved reference results. Never contacts providers during replay."""
import gzip
import hashlib
import json
import shutil
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine

from .postgres import SOURCE, local_only, pg, restored_database

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "training"
MAPPING = ROOT / "Data/Mappings/PL/teams.csv"
INPUTS = {
    "matches": "match_date", "season_schedule": "kickoff_utc", "players": None,
    "sportmonks_player_matches": "kickoff_utc", "sportmonks_fixtures": "kickoff_utc",
    "sportmonks_sidelined": "start_date", "raw_fpl_gameweeks": "kickoff_time",
    "raw_fpl_players": "season", "raw_tm_valuations": "date",
    "raw_tm_transfers": "transfer_date", "raw_tm_players": None,
}
MATCH = ["match_predictions", "match_prediction_scores", "preseason_tables"]
VALUE = ["player_value_predictions", "player_value_model_runs"]
KEYS = {
    "match_predictions": ["season", "home_team", "away_team"],
    "match_prediction_scores": ["kind", "match_id"], "preseason_tables": ["season", "team"],
    "player_value_predictions": ["kind", "player_id", "as_of"],
    "player_value_model_runs": ["season", "method"],
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write_json(path, data):
    with (gzip.open if path.suffix == ".gz" else open)(path, "wt", encoding="utf-8") as f:
        json.dump(data, f, allow_nan=False, sort_keys=True, indent=None if path.suffix == ".gz" else 2)


def read_json(path):
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def rows(conn, table):
    where = "" if table in MATCH[1:] else f"WHERE run_at = (SELECT max(run_at) FROM {table})"
    return list(conn.exec_driver_sql(
        f"SELECT to_jsonb(t) FROM {table} t {where} ORDER BY {', '.join(KEYS[table])}"
    ).scalars())


def export(folder, download=False):
    local_only()
    folder.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(MAPPING, folder / "teams.csv")
    with create_engine(SOURCE).connect() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
        if download:
            from src.matches import Elo
            names = dict(conn.exec_driver_sql("SELECT team_name, matches_name FROM teams").all())
            Elo.load_seed_matches(names).to_csv(folder / "warmup.csv", index=False)
        else:
            shutil.copyfile(DATA / "warmup.csv", folder / "warmup.csv")
        snapshot = conn.exec_driver_sql("SELECT pg_export_snapshot()").scalar_one()
        pg("pg_dump", SOURCE.database, "-Fc", "--no-acl", "--no-comments", "--strict-names",
           "--snapshot", snapshot, "--file", folder / "inputs.dump",
           *["--table=public." + t for t in INPUTS])
        tables = {}
        for table, col in INPUTS.items():
            coverage = f", min({col})::text AS first, max({col})::text AS last" if col else ""
            tables[table] = dict(conn.exec_driver_sql(
                f"SELECT count(*) AS rows{coverage} FROM public.{table}").mappings().one())
        reference = {name: rows(conn, name) for name in KEYS}
        # Stored pre-kickoff probabilities are used for live grading only.
        reference["history"] = list(conn.exec_driver_sql(
            "SELECT to_jsonb(p) FROM match_predictions p WHERE run_at < kickoff_utc ORDER BY run_at,fpl_fixture_id"
        ).scalars())
        write_json(folder / "reference.json.gz", reference)
        elo = list(conn.exec_driver_sql(
            "SELECT match_id, home_elo, away_elo FROM elo_ratings ORDER BY match_id").all())
        write_json(folder / "elo-check.json.gz", [list(row) for row in elo])
    manifest = dict(version=1, created=datetime.now(timezone.utc).isoformat(), tables=tables,
                    reference_rows={name: len(values) for name, values in reference.items()},
                    files={p.name: digest(p) for p in folder.iterdir()})
    write_json(folder / "manifest.json", manifest)
    print(folder, manifest["reference_rows"])


def validate(folder):
    manifest = read_json(folder / "manifest.json")
    required = {"inputs.dump", "teams.csv", "warmup.csv", "reference.json.gz", "elo-check.json.gz"}
    if manifest["version"] != 1 or set(manifest["files"]) != required:
        raise ValueError("Unsupported training snapshot")
    for name, expected in manifest["files"].items():
        if digest(folder / name) != expected:
            raise ValueError(f"Checksum mismatch: {name}")
    if MAPPING.read_bytes().replace(b"\r\n", b"\n") != (folder / "teams.csv").read_bytes().replace(b"\r\n", b"\n"):
        raise ValueError("Use the teams.csv matching the training snapshot")
    return manifest


@contextmanager
def isolated(folder):
    local_only()
    manifest = validate(folder)
    with restored_database(folder / "inputs.dump", "ml_replay_") as db:
        with db.connect() as conn:
            for table in INPUTS:
                count = conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one()
                if count != manifest["tables"][table]["rows"]:
                    raise ValueError(f"Incomplete restore: {table}")
        yield db
