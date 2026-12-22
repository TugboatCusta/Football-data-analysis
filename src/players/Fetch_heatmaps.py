# Download this season's team and player heatmap points from SportsAPI Pro.
# The free plan allows 100 requests a day (reset at 00:00 UTC) and about 10 a minute, so each run does what it can and
# the next one carries on. Team heatmaps come first (2 requests a match), then players (1 each), newest matches first.
# Every match is saved in Data/Raw/heatmaps/sportsapipro/<season>/<their match id>.json.gz as soon as it changes.
# Load_heatmaps.py puts the saved files in the database. Needs SPORTSAPIPRO_KEY in .env.
# Usage: python src/players/Fetch_heatmaps.py [--limit 50] [--teams-only] [--dry-run]

import argparse
import os
import re
import time
from datetime import date, datetime, timedelta, timezone

import requests
from dotenv import load_dotenv

from Load_sportmonks import PROJECT_DIR, read_gz, write_gz

API = "https://api.sportsapipro.com/v2/football"
PREMIER_LEAGUE = 17
HEATMAP_DIR = PROJECT_DIR / "Data" / "Raw" / "heatmaps"
FETCHED_DIR = HEATMAP_DIR / "sportsapipro"
SIDES = ("home", "away")
RETRY_DAYS = 7   # a missing heatmap of a recent match may still appear, so ask again


class OutOfRequests(Exception):
    pass


class Api:
    def __init__(self, limit=None):
        load_dotenv(PROJECT_DIR / ".env")
        key = os.getenv("SPORTSAPIPRO_KEY")
        if not key:
            raise SystemExit("SPORTSAPIPRO_KEY is missing from .env")
        self.s = requests.Session()
        self.s.headers["x-api-key"] = key
        self.limit, self.requests, self.left, self.wait, self.last = limit, 0, None, 6.5, 0

    # the reply's data, or None when they have nothing for it (404)
    def get(self, path):
        if self.left == 0 or (self.limit is not None and self.requests >= self.limit):
            raise OutOfRequests
        for attempt in range(3):
            time.sleep(max(0, self.last + self.wait - time.monotonic()))
            self.last = time.monotonic()
            r = self.s.get(API + path, timeout=60)
            self.requests += 1
            left, daily = r.headers.get("X-RateLimit-Remaining"), r.headers.get("X-RateLimit-Limit")
            if left is not None:
                self.left = int(left)
            # paid plans allow 300 a minute
            if daily and int(daily) > 100:
                self.wait = 0.3
            if r.status_code == 429:
                raise OutOfRequests
            if r.status_code == 404:
                return None
            if r.status_code < 500:
                r.raise_for_status()
                return r.json()["data"]
        r.raise_for_status()


def current_season():
    today = date.today()
    start = today.year if today.month >= 7 else today.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


# finished matches of the season, newest first; only pages with something new are asked for
def finished_matches(api, season):
    path = FETCHED_DIR / f"{season}-matches.json.gz"
    saved = read_gz(path) if path.exists() else {"season_id": None, "complete": False, "matches": {}}
    if not saved["season_id"]:
        year = f"{season[2:4]}/{season[-2:]}"
        reply = api.get(f"/tournaments/{PREMIER_LEAGUE}/seasons")
        rows = reply["seasons"] if isinstance(reply, dict) else reply
        saved["season_id"] = next((s["id"] for s in rows if s["year"] == year), None)
        if not saved["season_id"]:
            raise SystemExit(f"SportsAPI Pro has no {year} season yet")
    page = 0
    while True:
        reply = api.get(f"/tournament/{PREMIER_LEAGUE}/season/{saved['season_id']}/events/last/{page}")
        events = [e for e in (reply or {}).get("events", []) if e["status"]["type"] == "finished"]
        new = [e for e in events if str(e["id"]) not in saved["matches"]]
        for e in new:
            saved["matches"][str(e["id"])] = {
                "id": e["id"], "kickoff": datetime.fromtimestamp(e["startTimestamp"], timezone.utc).isoformat(),
                **{s: e[f"{s}Team"]["name"] for s in SIDES}, **{f"{s}_id": e[f"{s}Team"]["id"] for s in SIDES}}
        # until the whole season has been walked once, an already known page doesn't mean the rest is known too
        if not (reply or {}).get("hasNextPage"):
            saved["complete"] = True
            break
        if saved["complete"] and not new:
            break
        page += 1
        write_gz(path, saved)
    write_gz(path, saved)
    return sorted(saved["matches"].values(), key=lambda m: m["kickoff"], reverse=True)


def points(rows):
    return [[round(p["x"], 1), round(p["y"], 1)] for p in rows or []]


def match_file(season, match):
    return FETCHED_DIR / season / f"{match['id']}.json.gz"


def read_match(season, match):
    path = match_file(season, match)
    return read_gz(path) if path.exists() else {**match, "teams": {}, "lineup": None, "players": {}}


# asked before and empty, and too old for it to appear later
def settled(match, value):
    if value is None:
        return False
    recent = datetime.now(timezone.utc) - datetime.fromisoformat(match["kickoff"]) < timedelta(days=RETRY_DAYS)
    return bool(value) or not recent


def fetch_teams(api, season, match):
    saved = read_match(season, match)
    for side in SIDES:
        old = saved["teams"].get(side)
        if old is not None and settled(match, old["players"]):
            continue
        reply = api.get(f"/match/{match['id']}/heatmap/{match[f'{side}_id']}") or {}
        saved["teams"][side] = {"players": points(reply.get("playerPoints")), "goalkeeper": points(reply.get("goalkeeperPoints"))}
        write_gz(match_file(season, match), saved)


def fetch_players(api, season, match):
    saved = read_match(season, match)
    if not settled(match, saved["lineup"]):
        reply = api.get(f"/match/{match['id']}/lineups") or {}
        saved["lineup"] = [{"id": p["player"]["id"], "name": p["player"]["name"], "side": side,
                            "shirt": int(re.sub(r"\D", "", str(p.get("jerseyNumber") or p["player"].get("jerseyNumber") or "")) or 0)}
                           for side in SIDES for p in (reply.get(side) or {}).get("players", [])
                           # substitutes who never came on have no minutes
                           if (p.get("statistics") or {}).get("minutesPlayed")]
        write_gz(match_file(season, match), saved)
    for p in saved["lineup"]:
        if settled(match, saved["players"].get(str(p["id"]))):
            continue
        reply = api.get(f"/players/{p['id']}/match/{match['id']}/heatmap") or {}
        saved["players"][str(p["id"])] = points(reply.get("heatmap"))
        write_gz(match_file(season, match), saved)


def progress(season, matches):
    saved = [read_match(season, m) for m in matches]
    teams = sum(len(s["teams"]) == 2 for s in saved)
    players = sum(s["lineup"] is not None and len(s["players"]) >= len(s["lineup"]) for s in saved)
    return f"{season}: {teams} of {len(matches)} matches have team heatmaps, {players} have all player heatmaps"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, help="most requests to use in this run")
    p.add_argument("--teams-only", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="only show what is saved so far")
    args = p.parse_args()
    season = current_season()
    if args.dry_run:
        path = FETCHED_DIR / f"{season}-matches.json.gz"
        print(progress(season, list(read_gz(path)["matches"].values())) if path.exists() else f"{season}: nothing saved yet")
        return
    api, matches = Api(args.limit), []
    try:
        matches = finished_matches(api, season)
        for step in (fetch_teams,) if args.teams_only else (fetch_teams, fetch_players):
            for match in matches:
                step(api, season, match)
    except OutOfRequests:
        print("Today's requests are used up, the next run carries on from here")
    if matches:
        print(progress(season, matches))
    print(f"{api.requests} requests used" + (f", {api.left} left today" if api.left is not None else ""))


if __name__ == "__main__":
    main()
