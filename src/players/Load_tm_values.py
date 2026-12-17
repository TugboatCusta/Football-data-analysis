# Fetch newer Transfermarkt market values (the Kaggle copy stops in June 2026) through ScrapingBee,
# with Transfermarkt's permission (owner, 18 Dec 2026). One basic request per player (1 credit: no JS
# rendering, no premium proxy) to the market value history JSON. Each response is cached under
# Data/Raw/transfermarkt/values/<date>/. A player saved on any earlier day is skipped, so a rerun only spends
# credits on players still missing (Transfermarkt's bot check refuses runs part way); --refresh refetches them.
# Adds values to raw_tm_valuations only where that player and date aren't there yet (the Kaggle row wins; they
# matched exactly in testing). Load_tm_players.py replaces that table, so it calls merge_scraped() to re-add these
# from the cache. Club id and league code aren't in the graph and stay NULL. Rerun Build_player_tables.py afterwards.
# --test fetches one player and prints it. --dry-run fetches and checks without writing to the database.
# --max-credits caps what one run may spend (default 600 of the account's 1,000).

import argparse
import json
import os
import sys
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from Build_player_seasons import engine  # noqa: E402

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
ROOT = PROJECT_DIR / "Data" / "Raw" / "transfermarkt" / "values"
CACHE = ROOT / date.today().isoformat()
TABLE = "raw_tm_valuations"
KEYS = ["player_id", "date"]
BEE = "https://app.scrapingbee.com/api/v1/"
GRAPH = "https://www.transfermarkt.com/ceapi/marketValueDevelopment/graph/{}"
BERLIN = ZoneInfo("Europe/Berlin")
PAUSE = 1.5  # seconds between requests, to stay gentle on Transfermarkt


def api_key():
    load_dotenv(PROJECT_DIR / ".env")
    key = os.getenv("SCRAPINGBEE_API_KEY")
    if not key:
        sys.exit("Add SCRAPINGBEE_API_KEY=... to .env first.")
    return key


# the usage check is free; it returns the plan's credits and what has been used
def credits_left(key):
    r = requests.get(BEE + "usage", params={"api_key": key}, timeout=30)
    r.raise_for_status()
    u = r.json()
    return u["max_api_credit"] - u["used_api_credit"]


# this season's players with a Transfermarkt id, most-played first so a short budget covers the regulars
def players(eng):
    return pd.read_sql(text("""
        SELECT DISTINCT ON (p.tm_player_id) p.tm_player_id, p.player_name, s.minutes
        FROM players p JOIN player_season_stats s USING (player_id)
        WHERE s.season = (SELECT MAX(season) FROM player_season_stats) AND p.tm_player_id IS NOT NULL
        ORDER BY p.tm_player_id, s.minutes DESC NULLS LAST
    """), eng).sort_values("minutes", ascending=False, na_position="last")


# his newest saved response: today's only with --refresh, else from any day
def saved(tm_id, refresh=False):
    paths = [CACHE / f"{tm_id}.json"] if refresh else sorted(ROOT.glob(f"*/{tm_id}.json"))
    return next((p for p in reversed(paths) if p.exists()), None)


def fetch(key, tm_id, refresh=False):
    path = saved(tm_id, refresh)
    if path:
        return json.loads(path.read_text(encoding="utf-8")), False
    path = CACHE / f"{tm_id}.json"
    r = requests.get(BEE, params={"api_key": key, "url": GRAPH.format(tm_id), "render_js": "false"}, timeout=90)
    if r.status_code != 200:
        raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
    try:
        data = r.json()
    except ValueError:
        # ScrapingBee charges for these: keep the body to see what Transfermarkt sent instead
        (ROOT.parent / "failed").mkdir(parents=True, exist_ok=True)
        (ROOT.parent / "failed" / f"{tm_id}.txt").write_text(r.text, encoding="utf-8")
        raise RuntimeError(f"not JSON ({len(r.text)} characters), saved under failed/")
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return data, True


# the graph's points: x is midnight German time in milliseconds, y the value in euros, verein the club at the time.
# Read in UTC, every date would land a day early and miss the matching Kaggle rows.
def rows(tm_id, data):
    out = []
    for p in data.get("list", []):
        # Transfermarkt plots "no value" as 0: missing, not a price
        if not p.get("y"):
            continue
        day = datetime.fromtimestamp(p["x"] / 1000, tz=BERLIN).date()
        out.append({"player_id": int(tm_id), "date": day, "market_value_in_eur": int(p["y"]),
                    "current_club_name": p.get("verein")})
    return out


# every cached player, from his newest response (no requests, so no credits)
def cached_rows():
    newest = {}
    for path in sorted(ROOT.glob("*/*.json")):
        newest[path.stem] = path
    out = []
    for tm_id, path in newest.items():
        out += rows(tm_id, json.loads(path.read_text(encoding="utf-8")))
    return pd.DataFrame(out, columns=["player_id", "date", "market_value_in_eur", "current_club_name"])


# vals plus scraped values for player-dates it doesn't have yet
def merge_scraped(vals, scraped=None):
    scraped = cached_rows() if scraped is None else scraped
    if scraped.empty:
        return vals
    new = scraped.merge(vals[KEYS], on=KEYS, how="left", indicator=True)
    new = new[new["_merge"] == "left_only"].drop(columns="_merge")
    print(f"Scraped Transfermarkt values added: {len(new)} (latest {new['date'].max() if len(new) else '-'})")
    return pd.concat([vals, new], ignore_index=True).sort_values(KEYS, ignore_index=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="fetch one player and print his values")
    ap.add_argument("--dry-run", action="store_true", help="fetch and check, don't write to the database")
    ap.add_argument("--max-credits", type=int, default=600)
    ap.add_argument("--min-minutes", type=int, default=0, help="only players with at least this many minutes")
    ap.add_argument("--pause", type=float, default=PAUSE, help="seconds between paid requests")
    ap.add_argument("--stop-on-block", action="store_true", help="stop at the first refused request (each is charged)")
    ap.add_argument("--cached-only", action="store_true", help="use saved responses only, spend nothing")
    ap.add_argument("--refresh", action="store_true", help="refetch players saved on earlier days, for newer values")
    args = ap.parse_args()

    key, eng = api_key(), engine()
    left = credits_left(key)
    todo = players(eng)
    todo = todo[todo.minutes.fillna(0) >= args.min_minutes]
    if args.test:
        todo = todo.head(1)
    cached = sum(saved(i, args.refresh) is not None for i in todo.tm_player_id)
    need = len(todo) - cached
    budget = 0 if args.cached_only else min(args.max_credits, left)
    print(f"Credits left: {left}. Players: {len(todo)} ({cached} saved), up to {need} credits needed, cap {budget}.")
    if need > budget:
        print(f"Only the first {budget} uncached players will be fetched.")

    found, spent, failed = [], 0, []
    for r in todo.itertuples():
        # over budget: skip players not saved yet, but still read the saved ones
        if spent >= budget and not saved(r.tm_player_id, args.refresh):
            continue
        try:
            data, paid = fetch(key, r.tm_player_id, args.refresh)
        except Exception as e:
            # ScrapingBee only charges for successful requests
            failed.append((r.player_name, str(e)))
            if args.test or args.stop_on_block or len(failed) >= 5 and not found:
                sys.exit(f"Stopping: {failed[-1]}")
            continue
        spent += paid
        found += rows(r.tm_player_id, data)
        if paid:
            time.sleep(args.pause)

    df = pd.DataFrame(found)
    if df.empty:
        sys.exit("No values returned. Check the cached responses before spending more credits.")
    print(f"Spent {spent} credits. {df.player_id.nunique()} players, {len(df)} values, "
          f"latest {df.date.max()}, after June 2026: {(df.date > date(2026, 6, 10)).sum()}. Failed: {len(failed)}")
    for name, err in failed[:5]:
        print(f"  {name}: {err}")
    if args.test:
        print(df.tail(8).to_string(index=False))
    assert (df.market_value_in_eur > 0).all(), "a zero value would break 'missing means missing'"
    if args.dry_run or args.test:
        return
    with eng.begin() as conn:
        have = pd.read_sql(text(f"SELECT player_id, date FROM {TABLE}"), conn)
        new = df.merge(have, on=KEYS, how="left", indicator=True)
        new = new[new["_merge"] == "left_only"].drop(columns="_merge")
        new.to_sql(TABLE, conn, if_exists="append", index=False)
    print(f"Added {len(new)} new values to {TABLE}. Now run Build_player_tables.py to update player_values.")


if __name__ == "__main__":
    main()
