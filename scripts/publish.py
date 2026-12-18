"""Publish a reviewed bundle to an existing local installation. Validation is read-only by default."""
import argparse
from datetime import datetime
import json
from pathlib import Path

from sqlalchemy import create_engine

from src.pipeline import training_snapshot as snap
from src.pipeline.evaluate import load_run
from src.pipeline.postgres import SOURCE, local_only


def selected(outputs):
    tables = []
    for group in (snap.MATCH, snap.VALUE):
        if any(name in outputs for name in group):
            if not all(outputs.get(name) for name in group):
                raise ValueError("Incomplete model output group")
            tables.extend(group)
    if not tables:
        raise ValueError("No production predictions in this run")
    return tables


def fingerprint(conn):
    # Same server, types and time zone on both sides. Hash rows without transferring raw feeds.
    conn.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
    return {name: conn.exec_driver_sql(
        f"SELECT count(*), sum(hashtextextended(to_jsonb(t)::text, 0)) FROM public.{name} t"
    ).one() for name in snap.INPUTS}


def check_target(conn, tables, outputs, reference):
    conn.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
    for table in tables:
        if snap.rows(conn, table) != reference[table]:
            raise ValueError(f"{table} has changed since export. Freeze and train again.")
        data = outputs[table]
        if not reference[table] or any(r.keys() != reference[table][0].keys() for r in data):
            raise ValueError(f"Incompatible schema for {table}")
        keys = snap.KEYS[table]
        if len({tuple(r[k] for k in keys) for r in data}) != len(data):
            raise ValueError(f"Duplicate key in {table}")
        if table not in snap.MATCH[1:]:
            times = {r["run_at"] for r in data}
            if len(times) != 1 or datetime.fromisoformat(min(times)) <= datetime.fromisoformat(reference[table][0]["run_at"]):
                raise ValueError(f"Stale or mixed run timestamps for {table}")
    if snap.MATCH[0] in tables:
        stale = conn.exec_driver_sql("""
            SELECT count(*) FROM jsonb_populate_recordset(NULL::match_predictions, %s::jsonb)
            WHERE kickoff_utc <= now()
        """, (json.dumps(outputs[snap.MATCH[0]]),)).scalar_one()
        if stale:
            raise ValueError("Forecast bundle contains matches that have already started")


def write(conn, tables, outputs):
    # Only the two derived scoreboards are replaced. Published forecasts are append-only.
    for table in tables:
        if table in snap.MATCH[1:]:
            conn.exec_driver_sql(f"DELETE FROM public.{table}")
        conn.exec_driver_sql(f"INSERT INTO public.{table} SELECT * FROM "
                             f"jsonb_populate_recordset(NULL::public.{table}, %s::jsonb)",
                             (json.dumps(outputs[table], allow_nan=False),))


def publish(run, folder, apply=False):
    local_only()
    meta, outputs = load_run(run)
    tables = selected(outputs)
    if meta["snapshot"] != snap.digest(folder / "manifest.json") or not (run / "evaluation.json").exists():
        raise ValueError("Missing evaluation or mismatched snapshot")
    with snap.isolated(folder) as db, db.connect() as source:
        expected = fingerprint(source)
    reference = snap.read_json(folder / "reference.json.gz")
    target = create_engine(SOURCE)
    with target.begin() as conn:
        if apply:
            conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            conn.exec_driver_sql("LOCK TABLE " + ", ".join(snap.INPUTS) + " IN SHARE MODE")
            conn.exec_driver_sql("LOCK TABLE " + ", ".join(tables) + " IN SHARE ROW EXCLUSIVE MODE")
        else:
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        if fingerprint(conn) != expected:
            raise ValueError("Training inputs changed. Freeze and train again.")
        check_target(conn, tables, outputs, reference)
        if apply:
            write(conn, tables, outputs)
    print("Published" if apply else "Validated without publishing", tables)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--snapshot", type=Path, default=snap.DATA / "baseline")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    publish(args.run, args.snapshot, args.apply)
