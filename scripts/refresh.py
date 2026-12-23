# Refresh everything in one go: download this season's CSV from football-data.co.uk, then rebuild the tables in order.
# Run it by hand when you want new results (nothing runs on app startup).
# With no new or corrected matches, only refresh FPL fixtures and results, and transfers, unless --force is set. Sportmonks is also
# fetched when played matches still lack its detailed stats, which happens after weeks without the Premier League in
# its free plan.
# If football-data.co.uk is down or sends a broken file, your CSV is kept and everything else still updates.
# A match rebuild that fails partway runs again next time, even with no new matches.
# --dry-run downloads and compares without saving the CSV or running anything.
# --players also refreshes the player tables, contracts and value forecasts afterwards (even with no new matches).
# Then played matches without a heatmap are looked up in pannadata, and with --players the playing styles are worked out
# last, because they use the heatmaps. A problem in either never stops the refresh.

import argparse
import io
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import requests

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "Data" / "Premier-League" / "Matches"
# exists from the moment a match rebuild starts until every step has worked
PENDING = PROJECT_DIR / "Data" / "Raw" / ".rebuild-pending"
URL = "https://www.football-data.co.uk/mmz4281/{code}/E0.csv"

# the site's scores and league table; FPL has results before football-data.co.uk does, so this runs every time
FIXTURES = "src/matches/Load_fpl_fixtures.py"
# order matters: each step reads the tables made by the ones before it
MATCH_INPUTS = [
    "src/matches/Data-to-PostgreSQL.py",
    "src/matches/Form_and_features.py",
    "src/matches/Elo.py",
    FIXTURES,
]
MATCH_OUTPUTS = [
    "src/matches/Predict_matches.py",
    "src/matches/Backtest_matches.py",  # grades finished matches for the Track record page
]

# --players: player tables in their required order, then a contract snapshot and value forecasts
PLAYER_INPUTS = [
    "src/players/Load_fpl_players.py",
    "src/players/Load_tm_players.py",
    "src/players/Load_teams.py",
    "src/players/Match_players.py",
    "src/players/Build_player_tables.py",
]
PLAYER_OUTPUTS = [
    "src/players/Build_player_seasons.py",
    "src/players/Load_contracts.py",
    "src/players/Value_players.py",
]

HEATMAP_IMPORT = "src/players/Import_pannadata.py"
HEATMAP_LOAD = "src/players/Load_heatmaps.py"
ARCHETYPES = "src/players/Build_archetypes.py"


def refresh_steps(matches, players, behind=False):
    if matches:
        yield from MATCH_INPUTS
    else:
        yield FIXTURES
    if players:
        yield from PLAYER_INPUTS
    if matches or players or behind:
        # Relink against current identities even when there are no new results.
        yield "src/players/Load_sportmonks.py" + ("" if matches or behind else " --no-fetch")
    if matches:
        yield from MATCH_OUTPUTS
    yield "src/players/Load_transfers.py"
    if players:
        yield from PLAYER_OUTPUTS


# played matches this season that have no Sportmonks stats yet
def matches_without_stats():
    from sqlalchemy import text
    from api.db import engine
    with engine.connect() as conn:
        if not conn.scalar(text("SELECT to_regclass('sportmonks_fixtures')")):
            return 0
        return conn.scalar(text("""
            SELECT COUNT(*) FROM matches m
            WHERE m.season = (SELECT MAX(season) FROM matches)
              AND NOT EXISTS (SELECT 1 FROM sportmonks_fixtures f WHERE f.match_id = m.match_id)
        """))


# played matches without player heatmaps for both teams: this season's, and all of any season that has none yet.
# A few old matches aren't in pannadata at all, so single gaps in past seasons are left alone.
def matches_without_heatmap():
    from sqlalchemy import text
    from api.db import engine
    with engine.connect() as conn:
        loaded = conn.scalar(text("SELECT to_regclass('match_heatmaps')"))
        has = """(SELECT COUNT(DISTINCT h.side) FROM match_heatmaps h WHERE h.match_date = m.match_date
                   AND h.home_team = m.home_team AND h.away_team = m.away_team
                   AND h.player_name IS NOT NULL)""" if loaded else "0"
        empty = "NOT EXISTS (SELECT 1 FROM match_heatmaps h WHERE h.season = m.season)" if loaded else "TRUE"
        rows = conn.execute(text(f"""SELECT m.season, m.match_date, m.home_team, m.away_team FROM matches m
            WHERE (m.season = (SELECT MAX(season) FROM matches) OR {empty}) AND {has} < 2
            ORDER BY m.match_date, m.home_team"""))
        return [(r.season, f"{r.match_date:%d %b} {r.home_team} v {r.away_team}") for r in rows]


def refresh_heatmaps():
    missing = matches_without_heatmap()
    if not missing:
        return
    print(f"\n{len(missing)} played matches have no heatmap yet, checking pannadata")
    # the load runs even if the download fails: it can use files saved earlier, and it replaces the table all or nothing
    seasons = ",".join(sorted({season for season, _ in missing}))
    for step in (f"{HEATMAP_IMPORT} --seasons {seasons}", HEATMAP_LOAD):
        print(f"\n===== {step} =====", flush=True)
        script, *args = step.split()
        try:
            failed = subprocess.run([sys.executable, str(PROJECT_DIR / script), *args], cwd=PROJECT_DIR,
                                    timeout=600).returncode != 0
        except subprocess.TimeoutExpired:
            failed = True
        if failed:
            print(f"WARNING: {script} failed. Saved heatmaps are kept, and the next refresh tries again.")
    missing = [name for _, name in matches_without_heatmap()]
    if missing:
        more = f" and {len(missing) - 10} more" if len(missing) > 10 else ""
        print(f"\nStill no heatmap: {', '.join(missing[:10])}{more}. pannadata can be a day or two behind.\n"
              "If a match stays missing, run src/players/Fetch_heatmaps.py (100 requests a day), then Load_heatmaps.py.")


# an extra on the player page, so a failure keeps the saved styles and everything else still goes ahead
def refresh_archetypes(heatmaps=True):
    step = ARCHETYPES if heatmaps else f"{ARCHETYPES} --no-heatmaps"
    print(f"\n===== {step} =====", flush=True)
    script, *args = step.split()
    try:
        failed = subprocess.run([sys.executable, str(PROJECT_DIR / script), *args], cwd=PROJECT_DIR,
                                timeout=600).returncode != 0
    except subprocess.TimeoutExpired:
        failed = True
    if failed:
        print(f"WARNING: {script} failed. Saved playing styles are kept, and the next refresh tries again.")


def run_steps(steps):
    for step in steps:
        print(f"\n===== {step} =====", flush=True)
        script, *args = step.split()
        done = subprocess.run([sys.executable, str(PROJECT_DIR / script), *args], cwd=PROJECT_DIR)
        if done.returncode != 0:
            sys.exit(f"{step} failed, stopping. Later steps were not run.")


# a season starts in August, so Jan-Jun belongs to the season that started last year
def current_season(today=None):
    today = today or date.today()
    start = today.year if today.month >= 7 else today.year - 1
    yy, nn = start % 100, (start + 1) % 100
    return f"{yy:02d}{nn:02d}", DATA_DIR / f"PL{yy:02d}-{nn:02d}.csv"


def played_rows(raw_bytes):
    df = pd.read_csv(io.BytesIO(raw_bytes), encoding="utf-8-sig").dropna(how="all")
    missing = {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "FTR"} - set(df.columns)
    if missing:
        raise ValueError(f"the file is missing columns {sorted(missing)}")
    return df.dropna(subset=["FTR"]).reset_index(drop=True)


# the file, how many matches are new, and whether anything differs (a corrected score adds no match)
def download(code, path):
    url = URL.format(code=code)
    print(f"Downloading {url}")
    r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    new = played_rows(r.content)
    old = played_rows(path.read_bytes()) if path.exists() else new.iloc[0:0]
    print(f"  matches in your file: {len(old)}, in the download: {len(new)}")
    if len(new) < len(old):
        raise ValueError("the download has fewer matches than your file")
    if len(new):
        print(f"  latest match in the download: {new['Date'].iloc[-1]} {new['HomeTeam'].iloc[-1]} v {new['AwayTeam'].iloc[-1]}")
    return r.content, len(new) - len(old), not new.equals(old)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="download and compare only")
    parser.add_argument("--force", action="store_true", help="rebuild the tables even if no matches changed")
    parser.add_argument("--players", action="store_true",
                        help="also refresh player tables, contracts, value forecasts and playing styles")
    parser.add_argument("--no-heatmaps", action="store_true", help="skip the match heatmaps, and judge playing styles without them")
    args = parser.parse_args()

    code, path = current_season()
    # FPL has the scores the site shows, so a problem here must not hold those back
    try:
        content, added, changed = download(code, path)
    except (requests.RequestException, ValueError) as e:
        content, added, changed = None, 0, False
        print(f"  {e}")
        print(f"WARNING: football-data.co.uk not updated ({type(e).__name__}), your file is kept. The rest carries on.")

    if args.dry_run:
        print(f"Dry run: {added} new matches{', other rows changed' if changed and not added else ''}, nothing saved.")
        return
    if PENDING.exists():
        print("The last match rebuild didn't finish, running it again")
    refresh_matches = changed or args.force or PENDING.exists()
    if refresh_matches:
        PENDING.parent.mkdir(parents=True, exist_ok=True)
        PENDING.touch()
        if content:
            path.write_bytes(content)
            print(f"Saved {path.name} ({added} new matches)")
    waiting = matches_without_stats()
    if waiting:
        print(f"{waiting} played matches have no Sportmonks stats yet, trying again")
    run_steps(refresh_steps(refresh_matches, args.players, waiting > 0))
    PENDING.unlink(missing_ok=True)
    waiting = matches_without_stats()
    if waiting:
        print(f"\n{waiting} played matches still have no Sportmonks stats. They load once Sportmonks provides them.")
    if not args.no_heatmaps:
        refresh_heatmaps()
    if args.players:
        refresh_archetypes(heatmaps=not args.no_heatmaps)
    print("\nAll done.")


if __name__ == "__main__":
    main()
