# Fetch Transfermarkt market value graphs through Firecrawl by default (owner permission, 18 Dec 2026).
# --provider scrapingbee selects the backup explicitly. Both providers share the same dated JSON cache.
# --outdated-only selects missing or >180-day-old prices, including players outside the model.
# Existing database prices win on overlapping dates. Load_tm_players merges the cache on full reloads.
# --test fetches one uncached player. --dry-run can spend credits. --cached-only never does.
# --max-credits limits basic requests per run. Failed attempts count towards the limit.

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
from sqlalchemy import inspect, text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from Build_player_seasons import engine  # noqa: E402

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
ROOT = PROJECT_DIR / "Data" / "Raw" / "transfermarkt" / "values"
CACHE = ROOT / date.today().isoformat()
TABLE = "raw_tm_valuations"
KEYS = ["player_id", "date"]
BEE = "https://app.scrapingbee.com/api/v1/"
FIRE = "https://api.firecrawl.dev/v2"
GRAPH = "https://www.transfermarkt.com/ceapi/marketValueDevelopment/graph/{}"
BERLIN = ZoneInfo("Europe/Berlin")
PAUSE = 7  # one request at a time, under 10 requests per minute


def api_key(provider="firecrawl"):
    load_dotenv(PROJECT_DIR / ".env")
    variable = f"{provider.upper()}_API_KEY"
    key = os.getenv(variable)
    if not key:
        sys.exit(f"Add {variable}=... to .env first.")
    return key


# the usage check is free; it returns the plan's credits and what has been used
def credits_left(key, provider="firecrawl"):
    try:
        if provider == "firecrawl":
            r = requests.get(FIRE + "/team/credit-usage", headers={"Authorization": f"Bearer {key}"}, timeout=30)
            r.raise_for_status()
            return int(r.json()["data"]["remainingCredits"])
        r = requests.get(BEE + "usage", params={"api_key": key}, timeout=30)
        r.raise_for_status()
        u = r.json()
        return u["max_api_credit"] - u["used_api_credit"]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        sys.exit(f"Cannot verify {provider} credits. No player requests made.")


# Prioritize players without a published value, then those with the most minutes.
def players(eng):
    return pd.read_sql(text("""
        SELECT DISTINCT ON (p.tm_player_id) p.tm_player_id, p.player_name, s.minutes,
               (SELECT MAX(v.date) FROM raw_tm_valuations v WHERE v.player_id = p.tm_player_id
                       AND v.market_value_in_eur > 0 AND v.date <= CURRENT_DATE) AS latest
        FROM players p JOIN player_season_stats s USING (player_id)
        WHERE s.season = (SELECT MAX(season) FROM player_season_stats) AND p.tm_player_id IS NOT NULL
        ORDER BY p.tm_player_id, s.minutes DESC NULLS LAST
    """), eng).assign(priced=lambda d: d.latest.notna()).sort_values(
        ["priced", "minutes", "tm_player_id"], ascending=[True, False, True])


def freshness(eng):
    # Keep model inputs separate from prices imported since the last training run.
    frame = pd.read_sql(text("""
        SELECT p.player_id, p.tm_player_id, p.player_name, v.minutes, v.as_of,
               v.price_date, v.price_eur, v.performance_label, v.run_at,
               t.date AS latest, t.market_value_in_eur AS latest_eur
        FROM player_value_predictions v JOIN players p USING (player_id)
        LEFT JOIN LATERAL (
            SELECT date, market_value_in_eur FROM raw_tm_valuations
            WHERE player_id = p.tm_player_id AND market_value_in_eur > 0 AND date <= CURRENT_DATE
            ORDER BY date DESC LIMIT 1
        ) t ON TRUE
        WHERE v.run_at = (SELECT MAX(run_at) FROM player_value_predictions)
          AND v.kind = 'current'
        ORDER BY v.minutes DESC, p.player_id
    """), eng)
    frame["model_age_days"] = (pd.to_datetime(frame.as_of) - pd.to_datetime(frame.price_date)).dt.days
    frame["latest_age_days"] = (pd.Timestamp.today().normalize() - pd.to_datetime(frame.latest)).dt.days
    return frame


def stale_players(frame):
    # Missing prices have their own --missing-only queue. Recheck the latest
    # date so an interrupted refresh can resume before retraining.
    return frame[(frame.minutes >= 450) & (frame.model_age_days > 180) & (frame.latest_age_days > 180)]


def outdated_players(frame, today):
    age = (pd.Timestamp(today) - pd.to_datetime(frame.latest)).dt.days
    return frame[frame.latest.isna() | age.gt(180)]


# his newest saved response: today's only with --refresh, else from any day
def saved(tm_id, refresh=False):
    paths = [CACHE / f"{tm_id}.json"] if refresh else sorted(ROOT.glob(f"*/{tm_id}.json"))
    return next((p for p in reversed(paths) if p.exists()), None)


class Refused(RuntimeError):
    pass


class NoPrice(ValueError):
    """The provider returned a valid graph without any published price."""


def fetch(key, tm_id, refresh=False, provider="firecrawl"):
    if provider not in ("firecrawl", "scrapingbee"):
        raise ValueError("Unknown market value provider")
    path = saved(tm_id, refresh)
    if path:
        return json.loads(path.read_text(encoding="utf-8")), False
    path = CACHE / f"{tm_id}.json"
    if not key:
        raise RuntimeError("No cached response")
    url = GRAPH.format(tm_id)
    try:
        if provider == "firecrawl":
            r = requests.post(FIRE + "/scrape", headers={"Authorization": f"Bearer {key}"},
                              json={"url": url, "formats": ["rawHtml"], "onlyMainContent": False,
                                    "maxAge": 0, "timeout": 45000}, timeout=60)
        else:
            r = requests.get(BEE, params={"api_key": key, "url": url, "render_js": "false"}, timeout=90)
    except requests.RequestException:
        # Request exceptions can contain the account key in the URL.
        raise RuntimeError(f"{provider} request failed") from None
    if r.status_code != 200:
        raise Refused(f"HTTP {r.status_code}")
    try:
        data = r.json()
        if provider == "firecrawl":
            doc = data["data"]
            meta = doc["metadata"]
            if not data.get("success") or meta.get("statusCode") != 200 or meta.get("sourceURL") != url:
                raise Refused("Firecrawl returned an unexpected source or upstream status")
            data = json.loads(doc["rawHtml"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Refused("Expected a JSON market value graph") from None
    if not isinstance(data, dict) or not isinstance(data.get("list"), list):
        raise Refused("Missing market value graph")
    points = rows(tm_id, data)
    if not points:
        raise NoPrice("No positive market values published")
    if len({p["date"] for p in points}) != len(points):
        raise ValueError("Duplicate price dates")
    CACHE.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(data), encoding="utf-8")
    temp.replace(path)
    return data, True


# the graph's points: x is midnight German time in milliseconds, y the value in euros, verein the club at the time.
# Read in UTC, every date would land a day early and miss the matching Kaggle rows.
def rows(tm_id, data):
    out = []
    for p in data.get("list", []):
        # Transfermarkt plots "no value" as 0: missing, not a price
        if not isinstance(p, dict) or not isinstance(p.get("y"), (int, float)) or p["y"] < 0:
            raise ValueError("Invalid market value")
        if not p["y"]:
            continue
        if not isinstance(p.get("x"), (int, float)) or not 0 < p["x"] < 1e13:
            raise ValueError("Invalid market value timestamp")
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


def validate_history(conn, prices):
    # A missing cache on a later full import must not erase published history.
    if prices.empty or prices[KEYS].isna().any().any() or prices.duplicated(KEYS).any():
        raise ValueError("Expected one Transfermarkt price per player and date")
    if not prices.market_value_in_eur.fillna(0).gt(0).all():
        raise ValueError("Expected positive Transfermarkt values")
    if inspect(conn).has_table(TABLE):
        conn.execute(text("LOCK TABLE raw_tm_valuations IN SHARE ROW EXCLUSIVE MODE"))
        old = pd.read_sql(text("SELECT player_id, date FROM raw_tm_valuations"), conn)
        lost = pd.MultiIndex.from_frame(old).difference(pd.MultiIndex.from_frame(prices[KEYS]))
        if len(lost):
            raise ValueError(f"Import would remove {len(lost)} price dates. Check the Transfermarkt cache and source.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["firecrawl", "scrapingbee"], default="firecrawl")
    ap.add_argument("--test", action="store_true", help="fetch one player and print his values")
    ap.add_argument("--dry-run", action="store_true", help="fetch and check, don't write to the database")
    ap.add_argument("--max-credits", type=int, default=600)
    minutes = ap.add_mutually_exclusive_group()
    minutes.add_argument("--min-minutes", type=int, default=0, help="only players with at least this many minutes")
    minutes.add_argument("--unused-only", action="store_true", help="only players with zero recorded minutes")
    ap.add_argument("--pause", type=float, default=PAUSE, help="seconds between paid requests")
    ap.add_argument("--stop-on-block", action="store_true", help="also stop on network and validation errors")
    ap.add_argument("--cached-only", action="store_true", help="use saved responses only, spend nothing")
    scope = ap.add_mutually_exclusive_group()
    scope.add_argument("--outdated-only", action="store_true", help="missing prices or prices older than 180 days")
    scope.add_argument("--missing-only", action="store_true", help="only players without any published price")
    scope.add_argument("--stale-only", action="store_true",
                       help="refresh prices over 180 days old for players with 450+ model minutes")
    scope.add_argument("--freshness-report", action="store_true",
                       help="save a local CSV of model and latest price ages without any provider calls")
    ap.add_argument("--refresh", action="store_true", help="refetch players saved on earlier days, for newer values")
    args = ap.parse_args()
    if args.max_credits < 0 or args.pause < 0:
        ap.error("Credits and pause must be non-negative")

    eng = engine()
    if args.freshness_report:
        report = freshness(eng)
        path = ROOT.parent / "price_freshness.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        report.to_csv(path, index=False, encoding="utf-8-sig")
        print(f"{len(report)} model players, {len(stale_players(report))} in the stale queue. Saved {path}")
        return
    if args.stale_only:
        args.refresh = True
        todo = stale_players(freshness(eng))
        if todo.empty:
            print("No stale prices remain for this run.")
            return
    else:
        todo = players(eng)
    if args.missing_only:
        todo = todo[~todo.priced]
    if args.outdated_only:
        args.refresh = True
        todo = outdated_players(todo, date.today())
    played = todo.minutes.fillna(0)
    todo = todo[played.eq(0) if args.unused_only else played >= args.min_minutes]
    if todo.empty:
        print("No linked players match these filters.")
        return
    todo = todo.assign(cached=[bool(saved(i, args.refresh)) for i in todo.tm_player_id])
    if args.test:
        todo = todo[todo.cached == args.cached_only].head(1)
        if todo.empty:
            sys.exit("No eligible player for this test. No request made.")
    cached = int(todo.cached.sum())
    need = len(todo) - cached
    key = None if args.cached_only or not need or not args.max_credits else api_key(args.provider)
    left = credits_left(key, args.provider) if key else 0
    budget = 0 if args.cached_only else min(args.max_credits, left)
    if args.cached_only:
        print(f"Cache only: {cached} of {len(todo)} players saved. No provider calls.")
    else:
        balance = f"Credits left: {left}." if key else "No provider calls."
        print(f"{args.provider}: {balance} Players: {len(todo)} ({cached} saved), up to {need} credits needed, cap {budget}.")
    if not args.cached_only and need > budget:
        print(f"Only the first {budget} uncached players will be fetched.")

    found, attempts, failed, empty = [], 0, [], []
    stopped = False
    for r in todo.sort_values("cached", ascending=False, kind="stable").itertuples():
        if not r.cached:
            if attempts >= budget:
                break
            if attempts:
                time.sleep(args.pause)
            # Verification pages can cost a credit even when parsing fails.
            attempts += 1
        try:
            data, paid = fetch(None if r.cached else key, r.tm_player_id, args.refresh, args.provider)
            points = rows(r.tm_player_id, data)
            found.extend(points)
            if paid:
                print(f"{attempts}/{min(need, budget)} {r.player_name}: {max(p['date'] for p in points)}", flush=True)
        except NoPrice:
            empty.append(r.player_name)
            print(f"{r.player_name}: no published price")
        except (RuntimeError, ValueError, OSError) as e:
            failed.append((r.player_name, str(e)))
            if isinstance(e, Refused) or args.test or args.stop_on_block or len(failed) >= 5:
                stopped = True
                break

    if empty:
        print(f"Graphs without published prices: {len(empty)}")
    df = pd.DataFrame(found)
    for name, err in failed[:5]:
        print(f"  {name}: {err}")
    if df.empty:
        if empty and not failed:
            print("No published values found. Database unchanged.")
            return
        sys.exit("No values returned. Check the cached responses before spending more credits.")
    print(f"Basic requests attempted: {attempts}. {df.player_id.nunique()} players, {len(df)} values, "
          f"latest {df.date.max()}, after June 2026: {(df.date > date(2026, 6, 10)).sum()}. Failed: {len(failed)}")
    if args.test:
        print(df.tail(8).to_string(index=False))
    if not df.market_value_in_eur.gt(0).all():
        raise ValueError("Expected positive Transfermarkt values")
    df = df.sort_values("market_value_in_eur").drop_duplicates(KEYS, keep="last")
    if args.dry_run or args.test:
        if stopped:
            sys.exit("Stopped early. Successful responses are cached.")
        return
    with eng.begin() as conn:
        conn.execute(text("LOCK TABLE raw_tm_valuations IN SHARE ROW EXCLUSIVE MODE"))
        have = pd.read_sql(text(f"SELECT player_id, date FROM {TABLE}"), conn)
        new = df.merge(have, on=KEYS, how="left", indicator=True)
        new = new[new["_merge"] == "left_only"].drop(columns="_merge")
        new.to_sql(TABLE, conn, if_exists="append", index=False)
    print(f"Added {len(new)} new values to {TABLE}. Current prices are available on the next API request.")
    if stopped:
        sys.exit("Stopped early. Successful responses were imported.")


if __name__ == "__main__":
    main()
