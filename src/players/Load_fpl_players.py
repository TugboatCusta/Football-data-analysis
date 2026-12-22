# Load Fantasy Premier League player data for every season into raw tables.
# raw_fpl_players: one row per player per season. raw_fpl_gameweeks: one row per player per gameweek.
# Names are stored exactly as FPL writes them (accents kept). Re-running replaces both tables.
# --dry-run downloads and checks without touching the database.

import argparse
import io
import os
import sys
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent

FIRST_SEASON = 2020

# past seasons come from the vaastav/Fantasy-Premier-League GitHub archive
ARCHIVE = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data"
# the current season comes straight from the official FPL API, so it is up to date
FPL_API = "https://fantasy.premierleague.com/api/bootstrap-static/"

POSITIONS = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}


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
    return r


# some older archive files are not utf-8, so fall back to latin-1
def read_csv(url):
    raw = get(url).content
    try:
        return pd.read_csv(io.StringIO(raw.decode("utf-8-sig")), low_memory=False)
    except UnicodeDecodeError:
        return pd.read_csv(io.StringIO(raw.decode("latin-1")), low_memory=False)


# every season up to the one FPL is running, oldest first; gameweek 1's deadline gives the year
def seasons_to(feed):
    last = pd.to_datetime(feed["events"][0]["deadline_time"], utc=True).year
    return [f"{y}-{(y + 1) % 100:02d}" for y in range(FIRST_SEASON, last + 1)]


# live is the FPL reply for the season being played, None for a past season
def team_names(season, live):
    if live:
        teams = pd.DataFrame(live["teams"])
    else:
        teams = read_csv(f"{ARCHIVE}/{season}/teams.csv")
    return dict(zip(teams["id"], teams["name"]))


def load_players(season, live=None):
    if live:
        df = pd.DataFrame(live["elements"])
    else:
        df = read_csv(f"{ARCHIVE}/{season}/players_raw.csv")
    df.insert(0, "season", season)
    # the team id is only meaningful inside one season, so keep the name too
    df.insert(1, "team_name", df["team"].map(team_names(season, live)))
    df.insert(2, "position", df["element_type"].map(POSITIONS))
    return df


def load_gameweeks(season, live=None):
    try:
        df = read_csv(f"{ARCHIVE}/{season}/gws/merged_gw.csv")
    except requests.HTTPError as e:
        # the archive adds a new season some weeks in; this season's totals come from FPL itself
        if live and e.response is not None and e.response.status_code == 404:
            print(f"  the archive has no {season} gameweeks yet")
            return pd.DataFrame()
        raise
    df.insert(0, "season", season)
    df = df.rename(columns={"GW": "gameweek", "round": "fpl_round"})
    df.columns = [c.lower() for c in df.columns]
    # past totals are added up from these rows, so a half-filled archive would shrink every player's season
    if not live and df["gameweek"].max() != 38:
        sys.exit(f"The archive stops at gameweek {df['gameweek'].max()} of {season}. Stopping, saved players are unchanged.")
    return df


# nested lists/dicts from the API can't go into a table, so store them as text
def flatten(df):
    for col in df.columns:
        if df[col].map(lambda v: isinstance(v, (list, dict))).any():
            df[col] = df[col].astype(str)
    return df


def checks(players, gws):
    print("\nPlayers per season:")
    print(players.groupby("season").agg(
        players=("code", "size"),
        unique_codes=("code", "nunique"),
        missing_birth_date=("birth_date", lambda s: s.isna().sum()),
        missing_team=("team_name", lambda s: s.isna().sum()),
    ).to_string())

    dup = players.duplicated(["season", "code"]).sum()
    print(f"\nDuplicate (season, code) rows: {dup}")

    # how many players appear in more than one season under the same code
    seasons_per_code = players.groupby("code")["season"].nunique()
    print(f"Different people (codes) across all seasons: {len(seasons_per_code)}")
    print(f"Codes seen in 2+ seasons: {(seasons_per_code > 1).sum()}")

    print("\nGameweek rows per season:")
    print(gws.groupby("season").agg(rows=("element", "size"), gameweeks=("gameweek", "nunique")).to_string())

    # names with accents, to show they are kept as written
    accented = players[players["second_name"].str.contains(r"[^\x00-\x7F]", na=False)]
    print(f"\nPlayers with accented names (kept as written): {accented['code'].nunique()}")
    print(accented[["season", "first_name", "second_name", "web_name"]].tail(5).to_string(index=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="download and check without writing to the database")
    args = parser.parse_args()

    feed = get(FPL_API).json()
    seasons = seasons_to(feed)
    players, gws = [], []
    for season in seasons:
        print(f"Downloading {season} ...")
        live = feed if season == seasons[-1] else None
        players.append(load_players(season, live))
        gws.append(load_gameweeks(season, live))

    # seasons have slightly different columns; missing ones become empty
    players = flatten(pd.concat(players, ignore_index=True))
    gws = flatten(pd.concat(gws, ignore_index=True))
    players["birth_date"] = pd.to_datetime(players.get("birth_date"), errors="coerce").dt.date

    checks(players, gws)

    if not args.dry_run:
        with engine().begin() as conn:
            players.to_sql("raw_fpl_players", conn, if_exists="replace", index=False)
            gws.to_sql("raw_fpl_gameweeks", conn, if_exists="replace", index=False, chunksize=5000)
        print(f"\nSaved {len(players)} rows to raw_fpl_players and {len(gws)} rows to raw_fpl_gameweeks")


if __name__ == "__main__":
    main()
