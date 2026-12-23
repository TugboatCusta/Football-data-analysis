"""Export the web database and check it in a temporary database on local PostgreSQL."""
import argparse
import json
from pathlib import Path

from sqlalchemy import create_engine

from src.pipeline import training_snapshot
from src.pipeline.postgres import SOURCE, pg, restored_database

TABLES = """
teams matches season_schedule match_predictions match_prediction_scores preseason_tables
raw_tm_transfers players raw_tm_valuations player_season_stats player_seasons player_season_percentiles
player_value_predictions player_value_model_runs sportmonks_fixtures sportmonks_team_matches
sportmonks_player_matches sportmonks_events sportmonks_sidelined sportmonks_players
sportmonks_contracts sportmonks_transfers sportmonks_transfer_sync match_heatmaps
player_archetypes
""".split()
ARCHIVE = Path("snapshot/website.dump")


def export():
    ARCHIVE.parent.mkdir(exist_ok=True)
    temp = ARCHIVE.with_suffix(".partial")
    pg("pg_dump", SOURCE.database, "--format=custom", "--compress=gzip:6", "--no-acl",
       "--no-comments", "--file", temp, *["--table=public." + t for t in TABLES], "--strict-names")
    temp.replace(ARCHIVE)
    print(ARCHIVE, ARCHIVE.stat().st_size, "bytes")


# servers sort text differently (Windows and Linux treat "_" and spaces differently), so list order can't be compared
def unordered(data):
    if isinstance(data, dict):
        return {k: unordered(v) for k, v in data.items()}
    if isinstance(data, list):
        return sorted((unordered(v) for v in data), key=lambda v: json.dumps(v, sort_keys=True))
    return data


# trimmed: an online copy with only the rows the site reads (scripts/cloud.py), so just the answers are compared
def compare(target, trimmed=False):
    from api import main
    from fastapi.testclient import TestClient
    from unittest.mock import patch

    # one time zone, or ages differ for a few hours on birthdays
    options = {"options": "-c default_transaction_read_only=on -c timezone=UTC"}
    source = create_engine(SOURCE, connect_args=options)
    restored = create_engine(target, connect_args=options)
    try:
        with source.connect() as a, restored.connect() as b:
            names = set(b.exec_driver_sql("SELECT tablename FROM pg_tables WHERE schemaname='public'").scalars())
            if names != set(TABLES):
                raise ValueError(names.symmetric_difference(TABLES))
            for table in TABLES if not trimmed else ():
                query = f"SELECT count(*) FROM public.{table}"
                if a.exec_driver_sql(query).scalar() != b.exec_driver_sql(query).scalar():
                    raise ValueError(f"Row count mismatch for {table}")
            print(f"{len(names)} tables found" if trimmed else f"{len(names)} table counts match")
        with TestClient(main.app) as client:
            seen = set()
            failures = []

            def check(path, **params):
                def get(engine):
                    with patch.object(main, "engine", engine):
                        result = client.get(path, params=params)
                        result.raise_for_status()
                        body = result.json()
                        if path == "/health":
                            body.pop("database")
                        return body

                original, copy = get(source), get(restored)
                a, b = (unordered(original), unordered(copy)) if trimmed else (original, copy)
                if a != b:
                    import difflib
                    def lines(data):
                        return json.dumps(data, sort_keys=True, indent=2).splitlines()
                    print("\n".join(list(difflib.unified_diff(lines(a), lines(b)))[:40]))
                    failures.append((path, params))
                    print("DIFFERENCE", path, params)
                seen.add("/leaders/{kind}" if path.startswith("/leaders/") else path)
                return original

            check("/health")
            fixtures = check("/fixtures")
            games = [g for week in fixtures["gameweeks"].values() for g in week]
            for state in {g["finished"] for g in games}:
                game = next(g for g in games if g["finished"] == state)
                match = check("/match", home=game["home_team"], away=game["away_team"])
                if match["heatmap"]:
                    check("/match/heatmap", home=game["home_team"], away=game["away_team"], date=game["kickoff"][:10])
            season = check("/league/seasons")["current"]
            for team in check("/table"):
                check("/team", name=team["team"])
                check("/team/style", name=team["team"])
                check("/squad", team=team["team"])
            check("/styles")
            for view in ("home", "away", "last5"):
                check("/table", view=view)
            check("/leaders/players")
            check("/leaders/teams")
            check("/predictions")
            check("/players")
            check("/players/directory")
            for player in check("/players/top-values")["players"]:
                check("/player", id=player["id"])
                check("/player/season", id=player["id"], season=season)
            check("/track-record")
            check("/values")
            missing = set(main.app.openapi()["paths"]) - seen
            if failures or missing:
                raise ValueError(f"Different responses {failures}, uncovered routes {missing}")
            print(f"{len(seen)} routes match")
    finally:
        source.dispose()
        restored.dispose()


def restored_website():
    return restored_database(ARCHIVE, "web_check_")


def verify():
    with restored_website() as db:
        compare(db.url)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("export", help="export website tables")
    actions.add_parser("verify", help="compare the restored website against local data")
    training = actions.add_parser("training", help="freeze model inputs and reference results")
    training.add_argument("--output", type=Path, default=training_snapshot.DATA / "baseline")
    training.add_argument("--download-warmup", action="store_true", help="fetch openfootball history")
    args = parser.parse_args()
    if args.action == "training":
        training_snapshot.export(args.output, args.download_warmup)
    elif args.action == "export":
        export()
    else:
        verify()


if __name__ == "__main__":
    main()
