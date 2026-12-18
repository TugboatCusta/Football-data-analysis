"""Refresh completed Premier League transfers. Use --full to recheck the whole season."""
import argparse
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from sqlalchemy import text

from Load_sportmonks import Api, LINKED_LEAGUE, RAW_DIR, engine, league_seasons, read_gz, team_map


def club_ids(season):
    teams = {p["name"]: p["id"]
             for page in (RAW_DIR / "Premier League" / season).glob("page_*.json.gz")
             for f in read_gz(page) for p in f["participants"]}
    names = team_map(teams)
    ids = {code: names[name] for name, code in teams.items()}
    if len(set(ids.values())) != 20:
        raise RuntimeError("Refresh Premier League fixtures with Load_sportmonks.py first")
    return ids


def windows(start, end):
    while start <= end:
        last = min(end, start.replace(day=monthrange(start.year, start.month)[1]))
        yield start, last
        start = last + timedelta(days=1)


def fetch(period, clubs):
    start, end = period
    api = Api()
    rows = {}
    page = 1
    while True:
        payload = api.get(f"/football/transfers/between/{start}/{end}", page=page,
                          per_page=50, include="player;type;fromTeam;toTeam")
        if "data" not in payload:
            if page == 1 and "no result" in str(payload.get("message", "")).lower():
                break
            raise ValueError(f"Missing transfer data for {start} page {page}")
        for t in payload["data"]:
            src, dst = t.get("from_team_id"), t.get("to_team_id")
            if not t["completed"] or (src not in clubs and dst not in clubs):
                continue
            when = date.fromisoformat(t["date"])
            if not start <= when <= end:
                raise ValueError(f"Unexpected transfer date {when}")
            player = t.get("player") or {}
            rows[t["id"]] = dict(
                id=t["id"], date=when, player=t.get("player_id"),
                name=player.get("display_name") or player.get("name") or player.get("common_name"),
                src=clubs.get(src) or (t.get("fromteam") or {}).get("name"),
                dst=clubs.get(dst) or (t.get("toteam") or {}).get("name"),
                kind=(t.get("type") or {}).get("name"), amount=t.get("amount"),
            )
        pagination = payload["pagination"]
        if not pagination["has_more"]:
            break
        if pagination["current_page"] != page or not payload["data"]:
            raise ValueError("Invalid transfer pagination")
        page += 1
    print(f"{start} to {end}: {len(rows)} completed moves, {api.requests} requests", flush=True)
    return rows


def refresh(full=False):
    # Without access a reply could miss moves and wipe saved ones. The sync date stays, so the next run catches up.
    if league_seasons(Api(), LINKED_LEAGUE) is None:
        print(f"{LINKED_LEAGUE} isn't in the Sportmonks plan right now, keeping the saved transfers")
        return
    db = engine()
    with db.connect() as conn:
        season = conn.scalar(text("SELECT MAX(season) FROM season_schedule"))
        synced = None
        if conn.scalar(text("SELECT to_regclass('sportmonks_transfer_sync')")):
            synced = conn.scalar(text("SELECT through_date FROM sportmonks_transfer_sync WHERE season=:s"),
                                 {"s": season})
    clubs = club_ids(season)
    first = date(int(season[:4]), 7, 1)
    end = min(date.today(), first.replace(year=first.year + 1) - timedelta(days=1))
    start = first if full or not synced else max(first, synced - timedelta(days=30))
    if end < start:
        raise ValueError("Check season_schedule before refreshing transfers")
    rows = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for batch in pool.map(lambda period: fetch(period, clubs), windows(start, end)):
            rows.update(batch)
    # Never publish a partial download. Only replace the dates successfully refreshed.
    with db.begin() as conn:
        conn.execute(text("""CREATE TABLE IF NOT EXISTS sportmonks_transfers (
            id bigint PRIMARY KEY, date date NOT NULL, player bigint, name text,
            src text, dst text, kind text, amount numeric)"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS sportmonks_transfer_sync (
            season text PRIMARY KEY, through_date date NOT NULL)"""))
        params = {"start": start, "end": end}
        if not rows and conn.scalar(text("""SELECT EXISTS(SELECT FROM sportmonks_transfers
            WHERE date BETWEEN :start AND :end)"""), params):
            raise RuntimeError("Empty response would remove saved transfers")
        conn.execute(text("DELETE FROM sportmonks_transfers WHERE date BETWEEN :start AND :end"), params)
        if rows:
            conn.execute(text("""INSERT INTO sportmonks_transfers (id,date,player,name,src,dst,kind,amount)
                VALUES (:id,:date,:player,:name,:src,:dst,:kind,:amount)
                ON CONFLICT (id) DO UPDATE SET date=excluded.date, player=excluded.player,
                name=excluded.name, src=excluded.src, dst=excluded.dst, kind=excluded.kind,
                amount=excluded.amount"""), list(rows.values()))
        conn.execute(text("""INSERT INTO sportmonks_transfer_sync VALUES (:s,:d)
            ON CONFLICT (season) DO UPDATE SET through_date=excluded.through_date"""),
                     {"s": season, "d": end})
    print(f"Saved {len(rows)} unique completed transfers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true")
    refresh(parser.parse_args().full)
