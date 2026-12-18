# Save a dated snapshot of every current Premier League squad's contracts from Sportmonks (Team Squad endpoint).
# Sportmonks only returns today's contracts, and an extension doesn't change the start date, so past seasons can't be
# rebuilt from it. Saving a snapshot on each run builds the history needed to test "years left on contract" later.
# Each run appends rows with its fetched_on date (re-running on the same day replaces that day's rows).
# Club ids come from the cached current-season fixtures (run Load_sportmonks.py first). Raw responses are cached under
# Data/Raw/sportmonks/squads/<date>/. --dry-run fetches and checks without writing to the database.
# If the plan doesn't include the Premier League right now and squads are missing, the last snapshot stays.

import argparse
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent))
import Load_sportmonks as ls  # noqa: E402
from Build_player_seasons import engine  # noqa: E402

TABLE = "sportmonks_contracts"


def current_clubs():
    # Sportmonks team ids from the latest cached Premier League season
    seasons = sorted(p for p in (ls.RAW_DIR / ls.LINKED_LEAGUE).iterdir() if p.is_dir())
    clubs = {}
    for page in sorted(seasons[-1].glob("page_*.json.gz")):
        for fx in ls.read_gz(page):
            clubs.update({p["id"]: p["name"] for p in fx.get("participants", [])})
    return seasons[-1].name, clubs


def fetch(api, clubs, folder):
    rows = []
    for team_id, name in sorted(clubs.items(), key=lambda kv: kv[1]):
        path = folder / f"team_{team_id}.json.gz"
        if not path.exists():
            try:
                squad = api.get(f"/football/squads/teams/{team_id}", include="player").get("data")
            except PermissionError:
                squad = None
            if not squad:
                continue   # an empty reply isn't saved, so a later run today asks again
            ls.write_gz(path, squad)
        for e in ls.read_gz(path):
            p = e.get("player") or {}
            rows.append({"sportmonks_player_id": e["player_id"], "team": name, "player_name": p.get("display_name"),
                         "contract_start": e.get("start"), "contract_end": e.get("end"),
                         "jersey_number": e.get("jersey_number"), "captain": e.get("captain")})
    return pd.DataFrame(rows)


def checks(df, clubs):
    problems = []
    if df.team.nunique() != len(clubs):
        problems.append(f"squads for {df.team.nunique()} of {len(clubs)} clubs")
    bad = df.dropna(subset=["contract_start", "contract_end"])
    if (pd.to_datetime(bad.contract_end) < pd.to_datetime(bad.contract_start)).any():
        problems.append("a contract ends before it starts")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="fetch and check without writing to the database")
    args = parser.parse_args()

    today = date.today()
    season, clubs = current_clubs()
    print(f"{season}: {len(clubs)} clubs")
    api = ls.Api()
    df = fetch(api, clubs, ls.RAW_DIR / "squads" / today.isoformat())
    found = df.team.nunique() if len(df) else 0
    if found < len(clubs) and ls.league_seasons(api, ls.LINKED_LEAGUE) is None:
        print(f"{ls.LINKED_LEAGUE} isn't in the Sportmonks plan right now ({found} of {len(clubs)} squads returned), "
              "keeping the last contract snapshot")
        return
    if not found:
        sys.exit("Stopping, nothing written: no squads returned")

    eng = engine()
    link = pd.read_sql("SELECT sportmonks_player_id, player_id FROM sportmonks_players WHERE player_id IS NOT NULL", eng)
    df = df.merge(link, on="sportmonks_player_id", how="left")
    df.insert(0, "fetched_on", today)
    for c in ["contract_start", "contract_end"]:
        df[c] = pd.to_datetime(df[c]).dt.date

    print(f"{len(df)} squad entries, {df.contract_end.notna().sum()} with an end date "
          f"({df.contract_end.notna().mean():.1%}), {df.player_id.notna().sum()} linked to our players")
    problems = checks(df, clubs)
    if problems:
        sys.exit("Stopping, nothing written: " + "; ".join(problems))
    if args.dry_run:
        print("Dry run: nothing written.")
        return

    with eng.begin() as conn:
        conn.execute(text(f"CREATE TABLE IF NOT EXISTS {TABLE} (fetched_on date, sportmonks_player_id bigint, team text, "
                          "player_name text, contract_start date, contract_end date, jersey_number integer, "
                          "captain boolean, player_id integer)"))
        conn.execute(text(f"DELETE FROM {TABLE} WHERE fetched_on = :d"), {"d": today})
        df.to_sql(TABLE, conn, if_exists="append", index=False)
    print(f"Saved {len(df)} rows to {TABLE} (snapshot {today})")


if __name__ == "__main__":
    main()
