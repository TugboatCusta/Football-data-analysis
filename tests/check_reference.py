"""Test whether specific late price imports explain drift from a prior valuation run.

Only the disposable copy is filtered. The script fails on any remaining difference
and does not produce a publishable training bundle.
"""
import argparse
from datetime import date
from pathlib import Path

from scripts import train
from src.pipeline.evaluate import differences
from src.pipeline import training_snapshot as snap


def replay(folder, exclusions):
    with snap.isolated(folder) as db:
        train.prepare(db, folder)
        with db.begin() as c:
            if not c.exec_driver_sql("SELECT current_database()").scalar_one().startswith("ml_replay_"):
                raise RuntimeError("Expected the temporary training database")
            c.exec_driver_sql("ALTER TABLE raw_tm_valuations RENAME TO complete_prices")
            c.exec_driver_sql("CREATE TABLE late_imports (player_id bigint, date date, PRIMARY KEY (player_id, date))")
            for player, day in exclusions:
                c.exec_driver_sql("INSERT INTO late_imports VALUES (%s, %s)", (int(player), date.fromisoformat(day)))
            c.exec_driver_sql("""CREATE VIEW raw_tm_valuations AS
                SELECT p.* FROM complete_prices p
                WHERE NOT EXISTS (SELECT FROM late_imports x WHERE x.player_id=p.player_id AND x.date=p.date)""")
            hidden = c.exec_driver_sql("SELECT count(*) FROM complete_prices JOIN late_imports USING (player_id, date)").scalar_one()
            if hidden != len(exclusions):
                raise ValueError("Expected exactly one observation for each specified player and date")
        train.vp.run(db)
        reference = snap.read_json(folder / "reference.json.gz")
        with db.connect() as c:
            c.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
            for table in snap.VALUE:
                diff = differences(table, reference[table], snap.rows(c, table))
                if diff["added"] or diff["missing"] or diff["fields"]:
                    raise ValueError(f"Remaining differences in {table}: {diff}")
                print(table, diff["rows"], "matched")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=snap.DATA / "baseline")
    parser.add_argument("--exclude-price", action="append", nargs=2, required=True, metavar=("TM_ID", "YYYY-MM-DD"))
    args = parser.parse_args()
    replay(args.snapshot, args.exclude_price)
