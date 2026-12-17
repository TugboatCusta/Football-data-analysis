# Load Transfermarkt data (Kaggle dataset davidcariboo/player-scores) into raw tables.
# Keeps only players linked to the Premier League since 2020-21. Names are stored exactly as written.
# Re-running replaces the tables. --dry-run downloads and checks without touching the database.

import argparse
import io
import os
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from Load_tm_values import merge_scraped

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent

# public copy of the Kaggle dataset, same files, no Kaggle login needed
SOURCE = "https://pub-e682421888d945d684bcae8890b0ec20.r2.dev/data"
LEAGUE = "GB1"              # Transfermarkt's code for the Premier League
START_DATE = "2020-08-01"   # first season in our matches table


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


def read(name):
    print(f"Downloading {name} ...")
    # the server refuses Python's default user agent, so download with requests
    r = requests.get(f"{SOURCE}/{name}.csv.gz", timeout=300, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return pd.read_csv(io.BytesIO(r.content), compression="gzip", low_memory=False)


# Transfermarkt calls a season by its start year (2020); we write it as "2020-21"
def season_label(year):
    return f"{int(year)}-{str(int(year) + 1)[-2:]}"


def load():
    games = read("games")[["game_id", "season", "date", "competition_id", "home_club_id", "away_club_id"]]
    pl_games = games[(games["competition_id"] == LEAGUE) & (games["date"] >= START_DATE)].copy()
    pl_games["season"] = pl_games["season"].map(season_label)

    # Premier League appearances since 2020-21, with the season added from games
    apps = read("appearances")
    apps = apps[apps["game_id"].isin(pl_games["game_id"])]
    apps = apps.merge(pl_games[["game_id", "season"]], on="game_id", how="left")

    # players who were valued while at a Premier League club, so squad players who never played are kept too
    vals = read("player_valuations")
    pl_vals = vals[(vals["player_club_domestic_competition_id"] == LEAGUE) & (vals["date"] >= START_DATE)]

    keep = set(apps["player_id"]) | set(pl_vals["player_id"])

    players = read("players")
    players = players[players["player_id"].isin(keep)].copy()
    players["date_of_birth"] = pd.to_datetime(players["date_of_birth"], errors="coerce").dt.date

    # full value history for these players, including before they came to England
    vals = vals[vals["player_id"].isin(keep)].copy()
    transfers = read("transfers")
    transfers = transfers[transfers["player_id"].isin(keep)].copy()

    clubs = read("clubs")
    club_ids = set(apps["player_club_id"]) | set(pl_vals["current_club_id"]) | set(clubs.loc[clubs["domestic_competition_id"] == LEAGUE, "club_id"])
    clubs = clubs[clubs["club_id"].isin(club_ids)].copy()

    for df, col in [(apps, "date"), (vals, "date"), (transfers, "transfer_date")]:
        df[col] = pd.to_datetime(df[col], errors="coerce").dt.date

    # values fetched later through ScrapingBee (Load_tm_values.py) fill in after the Kaggle copy stops
    vals = merge_scraped(vals)

    return {
        "raw_tm_players": players,
        "raw_tm_appearances": apps,
        "raw_tm_valuations": vals,
        "raw_tm_transfers": transfers,
        "raw_tm_clubs": clubs,
    }


def checks(t):
    players, apps, vals = t["raw_tm_players"], t["raw_tm_appearances"], t["raw_tm_valuations"]
    print("\nRows per table:")
    for name, df in t.items():
        print(f"  {name:22} {len(df):>8}")

    print(f"\nPlayers kept: {len(players)}, missing date of birth: {players['date_of_birth'].isna().sum()}")
    print(f"Duplicate player_id rows: {players['player_id'].duplicated().sum()}")
    # same name and birth date twice would mean Transfermarkt has a duplicate person
    print(f"Same name + birth date twice: {players.duplicated(['name', 'date_of_birth']).sum()}")

    print("\nPremier League appearances per season:")
    print(apps.groupby("season").agg(appearances=("player_id", "size"), players=("player_id", "nunique"),
                                     clubs=("player_club_id", "nunique"), last_game=("date", "max")).to_string())

    # players who played for 2+ Premier League clubs in one season (mid-season moves)
    movers = apps.groupby(["season", "player_id"])["player_club_id"].nunique()
    print(f"\nPlayer-seasons with 2+ Premier League clubs: {(movers > 1).sum()}")

    print(f"Latest market value date: {vals['date'].max()}")

    accented = players[players["name"].str.contains(r"[^\x00-\x7F]", na=False)]
    print(f"\nPlayers with accented names (kept as written): {len(accented)}")
    print(accented[["name", "date_of_birth", "position", "current_club_name"]].head(5).to_string(index=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="download and check without writing to the database")
    args = parser.parse_args()

    tables = load()
    checks(tables)

    if not args.dry_run:
        with engine().begin() as conn:
            for name, df in tables.items():
                df.to_sql(name, conn, if_exists="replace", index=False, chunksize=5000)
        print("\nSaved: " + ", ".join(f"{n} ({len(d)})" for n, d in tables.items()))


if __name__ == "__main__":
    main()
