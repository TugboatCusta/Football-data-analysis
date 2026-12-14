# Load the hand-made team name mapping (Data/Mappings/PL/teams.csv) into a teams table.
# team_name = the club's full name (e.g. Manchester United).
# matches_name and fpl_names are what the matches table and FPL call the club, so we can join to them.
# Stops with an error if any club in the three sources is missing from the file, instead of guessing.
# Re-running replaces the table. --dry-run checks without writing.

import argparse
import os
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
TEAMS_FILE = PROJECT_DIR / "Data" / "Mappings" / "PL" / "teams.csv"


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


# compare the file with the names each source actually uses
def checks(teams, eng):
    problems = []

    match_names = set(pd.read_sql("SELECT home_team FROM matches UNION SELECT away_team FROM matches", eng)["home_team"])
    fpl_names = set(pd.read_sql("SELECT DISTINCT team_name FROM raw_fpl_players", eng)["team_name"])
    tm_ids = set(pd.read_sql("SELECT DISTINCT player_club_id FROM raw_tm_appearances", eng)["player_club_id"])

    mapped_fpl = {n.strip() for names in teams["fpl_names"] for n in names.split(";")}

    for name in sorted(match_names - set(teams["matches_name"])):
        problems.append(f"matches team not in teams.csv: {name}")
    for name in sorted(fpl_names - mapped_fpl):
        problems.append(f"FPL team not in teams.csv: {name}")
    for club_id in sorted(tm_ids - set(teams["tm_club_id"])):
        problems.append(f"Transfermarkt club id not in teams.csv: {club_id}")

    # each name or id must point to exactly one team
    for col in ["team_name", "matches_name", "tm_club_id"]:
        for value in teams.loc[teams[col].duplicated(), col]:
            problems.append(f"{col} appears twice: {value}")
    dup_fpl = pd.Series(sorted(mapped_fpl)).value_counts()
    for name in dup_fpl[dup_fpl > 1].index:
        problems.append(f"FPL name appears twice: {name}")

    # the full name in the file should match Transfermarkt's own name for that id
    tm_clubs = pd.read_sql("SELECT club_id, name FROM raw_tm_clubs", eng)
    check = teams.merge(tm_clubs, left_on="tm_club_id", right_on="club_id", how="left")
    # clubs only promoted after the Transfermarkt data stopped (e.g. Coventry) are not in raw_tm_clubs
    for name in check.loc[check["name"].isna(), "team_name"]:
        print(f"Note: {name} is not in raw_tm_clubs (no Premier League games in the Transfermarkt data), id not checked")
    check = check[check["name"].notna()]
    for _, row in check[check["name"] != check["team_name"]].iterrows():
        problems.append(f"tm_club_id {row['tm_club_id']} is called '{row['name']}' in Transfermarkt, not '{row['team_name']}'")

    print(f"Teams in file: {len(teams)}")
    print(f"matches teams covered: {len(match_names & set(teams['matches_name']))}/{len(match_names)}")
    print(f"FPL team names covered: {len(fpl_names & mapped_fpl)}/{len(fpl_names)}")
    print(f"Transfermarkt clubs covered: {len(tm_ids & set(teams['tm_club_id']))}/{len(tm_ids)}")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="check without writing to the database")
    args = parser.parse_args()

    teams = pd.read_csv(TEAMS_FILE)
    eng = engine()

    problems = checks(teams, eng)
    if problems:
        print("\nFix these in teams.csv before continuing:")
        for p in problems:
            print("  " + p)
        sys.exit(1)
    print("All club names line up.")

    print("\n" + teams.to_string(index=False))

    if not args.dry_run:
        with eng.begin() as conn:
            teams.to_sql("teams", conn, if_exists="replace", index=False)
        print(f"\nSaved {len(teams)} rows to teams")


if __name__ == "__main__":
    main()
