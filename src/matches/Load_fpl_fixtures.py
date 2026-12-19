# Load this season's fixtures and results from the Fantasy Premier League API into the season_schedule table.
# One row per match, kick-off stored in UTC. Team names use the site's names (teams.matches_name).
# The website reads this table; the prediction model reads the matches table (football-data.co.uk) instead.
# Re-running replaces the whole table, so finished, moved and postponed matches are always current.
# --dry-run downloads and checks without touching the database.

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent

CURRENT_SEASON = "2026-27"
FPL_TEAMS = "https://fantasy.premierleague.com/api/bootstrap-static/"
FPL_FIXTURES = "https://fantasy.premierleague.com/api/fixtures/"


def engine():
    load_dotenv(PROJECT_DIR / ".env")
    return create_engine(URL.create(
        "postgresql+psycopg",
        username=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        database=os.getenv("PGDATABASE", "football"),
    ))


def get(url):
    r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return r.json()


# FPL name -> site name, from the hand-made teams table (fpl_names can hold several names split by ';')
def site_names(eng):
    teams = pd.read_sql("SELECT matches_name, fpl_names FROM teams", eng)
    return {fpl.strip(): row.matches_name for row in teams.itertuples() for fpl in row.fpl_names.split(";")}


# FPL only sets finished once bonus points are added, hours after full time. finished_provisional is set at the final
# whistle, so use it as soon as there's a score. A later correction comes in with the next refresh.
def is_finished(raw):
    scored = raw["team_h_score"].notna() & raw["team_a_score"].notna()
    return raw["finished"].astype(bool) | (raw["finished_provisional"].astype(bool) & scored)


def load_fixtures(names):
    fpl_teams = {t["id"]: t["name"] for t in get(FPL_TEAMS)["teams"]}
    raw = pd.DataFrame(get(FPL_FIXTURES))

    home_fpl = raw["team_h"].map(fpl_teams)
    away_fpl = raw["team_a"].map(fpl_teams)
    unmapped = sorted(set(home_fpl[~home_fpl.isin(names)]) | set(away_fpl[~away_fpl.isin(names)]))
    if unmapped:
        sys.exit(f"These FPL clubs are not in Data/Mappings/PL/teams.csv (fpl_names): {unmapped}")

    return pd.DataFrame({
        "fpl_fixture_id": raw["id"],
        "season": CURRENT_SEASON,
        # a postponed match with no new date has no gameweek or kick-off yet
        "gameweek": raw["event"].astype("Int64"),
        "kickoff_utc": pd.to_datetime(raw["kickoff_time"], utc=True),
        "home_team": home_fpl.map(names),
        "away_team": away_fpl.map(names),
        "home_goals": raw["team_h_score"].astype("Int64"),
        "away_goals": raw["team_a_score"].astype("Int64"),
        "started": raw["started"].fillna(False).astype(bool),
        "finished": is_finished(raw),
        "loaded_at": datetime.now(timezone.utc),
    }).sort_values(["gameweek", "kickoff_utc", "home_team"], na_position="last").reset_index(drop=True)


def checks(fx):
    print(f"Matches: {len(fx)}  (a full season is 380)")
    if fx["fpl_fixture_id"].duplicated().any():
        sys.exit("Duplicate FPL fixture ids, stopping.")

    postponed = fx[fx["gameweek"].isna()]
    print(f"Postponed with no new date: {len(postponed)}")
    for r in postponed.itertuples():
        print(f"  {r.home_team} v {r.away_team}")

    per_gw = fx.dropna(subset=["gameweek"]).groupby("gameweek").size()
    odd = per_gw[per_gw != 10]
    print(f"Gameweeks: {len(per_gw)}; gameweeks without exactly 10 matches: {dict(odd) if len(odd) else 'none'}")

    finished = fx["finished"].sum()
    live = (fx["started"] & ~fx["finished"]).sum()
    print(f"Finished: {finished}, in progress: {live}, still to play: {len(fx) - finished - live}")

    unfinished = fx[~fx["finished"] & fx["gameweek"].notna()]
    nxt = int(unfinished["gameweek"].min()) if len(unfinished) else None
    print(f"Next gameweek (first with an unfinished match): {nxt}")
    if nxt:
        print(fx[fx["gameweek"] == nxt][["kickoff_utc", "home_team", "away_team", "home_goals", "away_goals", "finished"]].to_string(index=False))
    if nxt and nxt > 1:
        print(f"\nLast results (gameweek {nxt - 1}):")
        print(fx[fx["gameweek"] == nxt - 1][["kickoff_utc", "home_team", "home_goals", "away_goals", "away_team"]].to_string(index=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="download and check without writing to the database")
    args = parser.parse_args()

    eng = engine()
    print(f"Downloading {CURRENT_SEASON} fixtures from FPL ...")
    fx = load_fixtures(site_names(eng))
    checks(fx)

    if not args.dry_run:
        with eng.begin() as conn:
            fx.to_sql("season_schedule", conn, if_exists="replace", index=False)
        print(f"\nSaved {len(fx)} rows to season_schedule")


if __name__ == "__main__":
    main()
