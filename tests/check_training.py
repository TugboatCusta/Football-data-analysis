"""Exercise publication and rollback against an isolated restore of the website dump."""
import argparse
from pathlib import Path

from scripts import snapshot
from src.pipeline import training_snapshot as snap
from src.pipeline.evaluate import differences, load_run
from scripts.publish import check_target, selected, write


def check(run, folder):
    meta, outputs = load_run(run)
    if meta["snapshot"] != snap.digest(folder / "manifest.json"):
        raise ValueError("Run does not match training snapshot")
    reference = snap.read_json(folder / "reference.json.gz")
    tables = selected(outputs)
    with snapshot.restored_website() as db:
        with db.connect() as conn:
            check_target(conn, tables, outputs, reference)
            write(conn, tables, outputs)
            conn.rollback()
            print("Rehearsal rolled back")
        with db.begin() as conn:
            check_target(conn, tables, outputs, reference)
            write(conn, tables, outputs)
        with db.connect() as conn:
            conn.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
            for table in tables:
                diff = differences(table, outputs[table], snap.rows(conn, table))
                if diff["added"] or diff["missing"] or diff["fields"]:
                    raise ValueError(f"{table} did not round-trip: {diff}")
            try:
                check_target(conn, tables, outputs, reference)
            except ValueError as exc:
                if "changed since export" not in str(exc):
                    raise
            else:
                raise AssertionError("Duplicate publication was accepted")
        print("All published rows round-tripped and repeat publication was rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--snapshot", type=Path, default=snap.DATA / "baseline")
    args = parser.parse_args()
    check(args.run, args.snapshot)
