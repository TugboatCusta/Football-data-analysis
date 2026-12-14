# Load the football-data.co.uk Premier League CSVs into a PostgreSQL matches table.
# Re-running replaces the table. --dry-run cleans the CSVs without touching the database.

import argparse
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_DIR / "Data" / "Premier-Leauge" / "Matches"

#import columns
COLUMNS = {
    "Date": "match_date",
    "Time": "kickoff_time",
    "HomeTeam": "home_team",
    "AwayTeam": "away_team",
    "FTHG": "home_goals",
    "FTAG": "away_goals",
    "FTR": "result",  # H / D / A
    "HTHG": "ht_home_goals",
    "HTAG": "ht_away_goals",
    "HTR": "ht_result",
    "Referee": "referee",
    "HS": "home_shots",
    "AS": "away_shots",
    "HST": "home_shots_on_target",
    "AST": "away_shots_on_target",
    "HF": "home_fouls",
    "AF": "away_fouls",
    "HC": "home_corners",
    "AC": "away_corners",
    "HY": "home_yellows",
    "AY": "away_yellows",
    "HR": "home_reds",
    "AR": "away_reds",
    # Bet365 odds , used as a benchmark only for comparing with ML
    "B365H": "odds_home",
    "B365D": "odds_draw",
    "B365A": "odds_away",
    "HxG": "home_xg",  # 2026-27 onwards
    "AxG": "away_xg",
}

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS matches (
    match_id              SERIAL PRIMARY KEY,
    season                TEXT    NOT NULL,
    match_date            DATE    NOT NULL,
    kickoff_time          TIME,
    home_team             TEXT    NOT NULL,
    away_team             TEXT    NOT NULL,
    home_goals            SMALLINT NOT NULL,
    away_goals            SMALLINT NOT NULL,
    result                CHAR(1) NOT NULL CHECK (result IN ('H', 'D', 'A')),
    ht_home_goals         SMALLINT,
    ht_away_goals         SMALLINT,
    ht_result             CHAR(1),
    referee               TEXT,
    home_shots            SMALLINT,
    away_shots            SMALLINT,
    home_shots_on_target  SMALLINT,
    away_shots_on_target  SMALLINT,
    home_fouls            SMALLINT,
    away_fouls            SMALLINT,
    home_corners          SMALLINT,
    away_corners          SMALLINT,
    home_yellows          SMALLINT,
    away_yellows          SMALLINT,
    home_reds             SMALLINT,
    away_reds             SMALLINT,
    odds_home             NUMERIC(6, 2),
    odds_draw             NUMERIC(6, 2),
    odds_away             NUMERIC(6, 2),
    home_xg               NUMERIC(4, 2),
    away_xg               NUMERIC(4, 2),
    UNIQUE (match_date, home_team, away_team)
);
"""


def season_from_filename(path: Path) -> str:
    # PL20-21.csv -> 2020-21
    start, end = path.stem.replace("PL", "").split("-")
    return f"20{start}-{end}"


def read_season(path: Path) -> pd.DataFrame:
    # some files start with a BOM
    df = pd.read_csv(path, encoding="utf-8-sig")
    df = df.dropna(how="all")
    df = df.reindex(columns=list(COLUMNS))  # older seasons have no xG
    df = df.rename(columns=COLUMNS)
    df.insert(0, "season", season_from_filename(path))
    df["match_date"] = pd.to_datetime(df["match_date"], format="%d/%m/%Y").dt.date
    df["kickoff_time"] = pd.to_datetime(df["kickoff_time"], format="%H:%M").dt.time
    return df


def load_all_seasons() -> pd.DataFrame:
    files = sorted(DATA_DIR.glob("PL*.csv"))
    if not files:
        raise SystemExit(f"No CSVs found in {DATA_DIR}")
    matches = pd.concat([read_season(f) for f in files], ignore_index=True)

    dupes = matches.duplicated(["match_date", "home_team", "away_team"]).sum()
    assert dupes == 0, f"{dupes} duplicate matches found"
    assert matches["result"].isin(["H", "D", "A"]).all(), "unexpected value in result"
    assert matches[["home_goals", "away_goals"]].notna().all().all(), "missing scores"
    return matches


def db_url(database: str) -> URL:
    load_dotenv(PROJECT_DIR / ".env")
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        database=database,
    )


def ensure_database(name: str) -> None:
    engine = create_engine(db_url("postgres"), isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
            print(f"Created database '{name}'")
    engine.dispose()


def load_into_postgres(matches: pd.DataFrame) -> None:
    db_name = os.getenv("PGDATABASE", "football")
    ensure_database(db_name)
    engine = create_engine(db_url(db_name))
    with engine.begin() as conn:
        conn.execute(text(CREATE_TABLE_SQL))
        conn.execute(text("TRUNCATE matches RESTART IDENTITY"))
        matches.to_sql("matches", conn, if_exists="append", index=False)
        count = conn.execute(text("SELECT COUNT(*) FROM matches")).scalar()
    print(f"Loaded {count} matches into {db_name}.matches")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="clean the CSVs but don't touch the database")
    args = parser.parse_args()

    matches = load_all_seasons()
    print(matches.groupby("season").size().rename("matches").to_string())
    print(f"Total: {len(matches)} matches, {matches['match_date'].min()} to {matches['match_date'].max()}")

    if not args.dry_run:
        load_dotenv(PROJECT_DIR / ".env")
        load_into_postgres(matches)


if __name__ == "__main__":
    main()
