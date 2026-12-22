# Download match data from the Sportmonks API (Premier League, La Liga, Bundesliga, Serie A) and load it into
# sportmonks_* tables: fixtures, player match stats, team match stats, events, injuries/suspensions, players.
# One request returns 50 matches with everything included, so a season is about 8 requests.
# Each page is cached gzipped in Data/Raw/sportmonks/<league>/<season>/; finished seasons are never fetched again,
# the current season is refetched each run so new matches come in.
# The free plan rotates its leagues, so a league can be unavailable for weeks: its saved matches are kept, and the next
# run with access catches up. A reply never replaces fuller saved data for a finished match.
# Premier League matches link to matches.match_id and players to players.player_id (birth date + name);
# other leagues are kept by Sportmonks ids. Needs SPORTMONKS_API_TOKEN in .env.
# Usage: python src/players/Load_sportmonks.py [--leagues "Premier League"] [--seasons 2026-27,2025-26] [--no-fetch] [--dry-run]

import argparse
import gzip
import json
import os
import re
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv
from rapidfuzz import fuzz
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import URL

from Match_players import name_key
from web_indexes import create_indexes

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
RAW_DIR = PROJECT_DIR / "Data" / "Raw" / "sportmonks"
TEAMS_FILE = PROJECT_DIR / "Data" / "Mappings" / "PL" / "teams.csv"
REPORT_FILE = PROJECT_DIR / "Data" / "Reports" / "sportmonks_player_review.csv"

API = "https://api.sportmonks.com/v3"
LEAGUES = {"Premier League": 8, "La Liga": 564, "Bundesliga": 82, "Serie A": 384}
LINKED_LEAGUE = "Premier League"   # the only league with our own matches/players tables
FIRST_SEASON = "2020-21"
FINISHED = {5, 7, 8}   # full time, after extra time, after penalties
INCLUDE = ("participants;lineups.player;lineups.details;events;statistics;formations;scores;"
           "sidelined.sideline;referees.referee")
SOURCE = "sportmonks"

# name score thresholds (0-100) for player linking
DOB_NAME = 60     # same birth date (within a day)
CLUB_NAME = 90    # no birth date match: same club-season + very similar name
CLEAR_GAP = 10    # best candidate must beat the runner-up by this much

POSITIONS = {24: "GK", 25: "DEF", 26: "MID", 27: "FWD"}
# stats left out: percentages (work them out from the counts) and breakdowns
SKIP = {"accurate_passes_percentage", "aerials_won_percentage", "duels_won_percentage", "long_balls_won_percentage",
        "successful_crosses_percentage", "tackles_won_percentage", "tacles_won_percentage", "rating_breakdown",
        "player_rating_breakdown", "successful_dribbles_percentage", "successful_long_passes_percentage",
        "successful_passes_percentage"}
# a few Sportmonks names read better renamed
RENAME = {"cumulative_minutes_played": "minutes_incl_stoppage", "yellowcards": "yellow_cards",
          "redcards": "red_cards", "yellowred_cards": "second_yellows", "man_of_match": "man_of_the_match",
          "aeriels_won": "aerials_won", "aeriels_lost": "aerials_lost", "aerials": "aerials_total",
          "ball_recovery": "ball_recoveries", "turn_over": "turnovers", "saves_insidebox": "saves_inside_box",
          "error_lead_to_goal": "errors_leading_to_goal", "error_lead_to_shot": "errors_leading_to_shot",
          "ball_possession": "possession_pct", "shots_insidebox": "shots_inside_box",
          "shots_outsidebox": "shots_outside_box", "throwins": "throw_ins"}
CARDS = ("yellow_cards", "second_yellows", "red_cards")
# every match has one of these, so a season with only some isn't complete, even if it's the best one so far
EVERY_MATCH = {"man_of_the_match"}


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


class Api:
    def __init__(self):
        load_dotenv(PROJECT_DIR / ".env")
        token = os.getenv("SPORTMONKS_API_TOKEN")
        if not token:
            raise SystemExit("SPORTMONKS_API_TOKEN is missing from .env")
        self.s = requests.Session()
        self.s.headers["Authorization"] = token
        self.requests = 0

    def get(self, path, **params):
        while True:
            r = self.s.get(API + path, params=params, timeout=300)
            self.requests += 1
            if r.status_code == 429:
                wait = int(r.json().get("rate_limit", {}).get("resets_in_seconds", 600)) + 5
                print(f"  hourly limit reached, waiting {wait // 60} min")
                time.sleep(wait)
                continue
            # 401 can mean this league or a bad key; the stat list is in every plan, so it tells them apart
            if r.status_code == 401 and self.s.get(API + "/core/types", params={"per_page": 1}, timeout=60).status_code == 401:
                raise SystemExit("Sportmonks refused the key. Check SPORTMONKS_API_TOKEN and the account.")
            if r.status_code in (401, 403):
                raise PermissionError("no access")
            r.raise_for_status()
            j = r.json()
            # stop just before the limit runs out, then wait for the reset
            rl = j.get("rate_limit") or {}
            if rl.get("remaining", 99) <= 1:
                wait = int(rl.get("resets_in_seconds", 600)) + 5
                print(f"  hourly limit used up after {self.requests} requests, waiting {wait // 60} min")
                time.sleep(wait)
            return j


def write_gz(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    # write beside the file first, so a stopped run can't leave a broken one
    temp = path.with_name(path.name + ".tmp")
    with gzip.open(temp, "wt", encoding="utf-8") as f:
        json.dump(data, f)
    temp.replace(path)


def read_gz(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


# "2024/2025" -> "2024-25"
def season_name(sm_name):
    start = int(sm_name[:4])
    return f"{start}-{str(start + 1)[-2:]}"


def snake(code):
    name = re.sub(r"[^a-z0-9]+", "_", (code or "").lower()).strip("_")
    return RENAME.get(name, name)


# Sportmonks' list of stat and event names, by type_id (fetched once)
def types(api):
    path = RAW_DIR / "types.json.gz"
    if not path.exists():
        out, page = {}, 1
        while True:
            j = api.get("/core/types", per_page=50, page=page)
            out.update({str(t["id"]): t.get("code") or t.get("name") for t in j["data"]})
            if not j.get("pagination", {}).get("has_more"):
                break
            page += 1
        write_gz(path, out)
    return {int(k): v for k, v in read_gz(path).items()}


# a league's seasons, or None when the plan doesn't include it right now
# (Sportmonks answers 200 with a message and no data for a league outside the plan)
def league_seasons(api, league):
    try:
        reply = api.get(f"/football/leagues/{LEAGUES[league]}", include="seasons")
    except PermissionError:
        return None
    return (reply.get("data") or {}).get("seasons")


# how much detail a match has, per section
def detail(fx):
    sizes = {k: len(fx.get(k) or []) for k in ("participants", "scores", "lineups", "statistics", "events", "formations")}
    sizes["player stats"] = sum(len(l.get("details") or []) for l in fx.get("lineups") or [])
    return sizes


# new matches plus any saved ones the reply left out or sent with much less detail (small corrections still come in)
def keep_fuller(new, saved):
    out, kept = {fx["id"]: fx for fx in new}, 0
    for old in saved:
        fx, finished = out.get(old["id"]), old["state_id"] in FINISHED
        if fx is None or (finished and (fx["state_id"] not in FINISHED or
                                        any(2 * detail(fx)[k] < n for k, n in detail(old).items()))):
            out[old["id"]] = old
            kept += finished
    return list(out.values()), kept


def fetch(api, leagues, seasons):
    for league in leagues:
        info = league_seasons(api, league)
        if info is None:
            print(f"{league}: not in the Sportmonks plan right now, keeping the saved matches")
            continue
        for s in sorted(info, key=lambda x: x["name"], reverse=True):
            name = season_name(s["name"])
            if name < FIRST_SEASON or (seasons and name not in seasons):
                continue
            folder = RAW_DIR / league / name
            done = folder / "complete"
            # a finished season that was saved in full is never fetched again
            if done.exists():
                continue
            pages, page = [], 1
            try:
                while True:
                    j = api.get("/football/fixtures", filters=f"fixtureSeasons:{s['id']}", per_page=50,
                                page=page, include=INCLUDE)
                    pages.append(j.get("data") or [])
                    if not j.get("pagination", {}).get("has_more"):
                        break
                    page += 1
            except PermissionError as e:
                print(f"{league} {name}: skipped, {e}")
                continue
            new = [fx for p in pages for fx in p]
            if not new:
                print(f"{league} {name}: no matches returned, keeping what is saved")
                continue
            old_pages = sorted(folder.glob("page_*.json.gz"))
            fixtures, kept = keep_fuller(new, [fx for p in old_pages for fx in read_gz(p)])
            # replace the season's pages only once all of them downloaded
            written = []
            for i in range(0, len(fixtures), 50):
                written.append(folder / f"page_{i // 50 + 1:02d}.json.gz")
                write_gz(written[-1], fixtures[i:i + 50])
            for old in set(old_pages) - set(written):
                old.unlink()
            finished = sum(1 for fx in fixtures if fx["state_id"] in FINISHED)
            if s.get("finished") and not kept:
                done.write_text("")
            print(f"{league} {name}: {len(fixtures)} fixtures, {finished} finished ({len(pages)} requests)"
                  + (f", {kept} kept from the saved copy" if kept else ""))


def value(d):
    v = (d.get("data") or {}).get("value")
    return None if isinstance(v, (dict, list)) else v


# cached pages -> one list of rows per table
def parse(leagues, seasons, type_names):
    fixtures, players, teams, events, sidelined, people = [], [], [], [], [], {}
    for league in leagues:
        for folder in sorted((RAW_DIR / league).glob("*")):
            season = folder.name
            if not folder.is_dir() or (seasons and season not in seasons):
                continue
            for page in sorted(folder.glob("page_*.json.gz")):
                for fx in read_gz(page):
                    if fx["state_id"] not in FINISHED:
                        continue
                    clubs = {p["id"]: (p["name"], p["meta"]["location"]) for p in fx.get("participants", [])}
                    side = {loc: n for n, loc in clubs.values()}
                    goals = {(s["description"], s["score"]["participant"]): s["score"]["goals"] for s in fx.get("scores", [])}
                    forms = {f["location"]: f["formation"] for f in fx.get("formations", [])}
                    refs = {type_names.get(r["type_id"]): (r.get("referee") or {}).get("common_name")
                            or (r.get("referee") or {}).get("name") for r in fx.get("referees", [])}
                    base = {"sportmonks_fixture_id": fx["id"], "league": league, "season": season}
                    fixtures.append({**base, "kickoff_utc": fx["starting_at"], "home_team": side.get("home"),
                                     "away_team": side.get("away"),
                                     "home_goals": goals.get(("CURRENT", "home")), "away_goals": goals.get(("CURRENT", "away")),
                                     "ht_home_goals": goals.get(("1ST_HALF", "home")), "ht_away_goals": goals.get(("1ST_HALF", "away")),
                                     "home_formation": forms.get("home"), "away_formation": forms.get("away"),
                                     "referee": refs.get("referee"), "state_id": fx["state_id"]})

                    # team stats, one row per team
                    per_team = {}
                    for st in fx.get("statistics", []):
                        code = snake(type_names.get(st["type_id"], str(st["type_id"])))
                        if code in SKIP:
                            continue
                        per_team.setdefault(st["participant_id"], {})[code] = value(st)
                    for pid, stats in per_team.items():
                        team, loc = clubs.get(pid, (None, None))
                        teams.append({**base, "team": team, "home_away": loc,
                                      "opponent": side.get("away" if loc == "home" else "home"), **stats})

                    for e in fx.get("events", []):
                        events.append({**base, "team": clubs.get(e.get("participant_id"), (None,))[0],
                                       "event": type_names.get(e["type_id"], str(e["type_id"])),
                                       "minute": e.get("minute"), "extra_minute": e.get("extra_minute"),
                                       "sportmonks_player_id": e.get("player_id"), "player_name": e.get("player_name"),
                                       "related_sportmonks_player_id": e.get("related_player_id"),
                                       "related_player_name": e.get("related_player_name"),
                                       "result": e.get("result"), "info": e.get("info"), "addition": e.get("addition"),
                                       "section": e.get("section"), "sort_order": e.get("sort_order")})

                    for sd in fx.get("sidelined", []):
                        sl = sd.get("sideline") or {}
                        sidelined.append({**base, "team": clubs.get(sd.get("participant_id"), (None,))[0],
                                          "sportmonks_player_id": sd.get("player_id"), "category": sl.get("category"),
                                          "reason": type_names.get(sl.get("type_id") or sd.get("type_id")),
                                          "start_date": sl.get("start_date"), "end_date": sl.get("end_date"),
                                          "games_missed": sl.get("games_missed")})

                    for l in fx.get("lineups", []):
                        stats = {}
                        for d in l.get("details") or []:
                            code = snake(type_names.get(d["type_id"], str(d["type_id"])))
                            if code not in SKIP:
                                stats[code] = value(d)
                        p = l.get("player") or {}
                        if p:
                            people[l["player_id"]] = {"sportmonks_player_id": l["player_id"], "name": p.get("display_name"),
                                                      "full_name": p.get("name"), "common_name": p.get("common_name"),
                                                      "birth_date": p.get("date_of_birth"),
                                                      # seasons are read oldest first, so the newest photo wins;
                                                      # Sportmonks' generic placeholder counts as no photo
                                                      "image_path": None if "placeholder" in (p.get("image_path") or "placeholder")
                                                      else p["image_path"]}
                        # bench players who never came on are left out
                        if not stats.get("minutes_played"):
                            continue
                        team, loc = clubs.get(l["team_id"], (None, None))
                        players.append({**base, "team": team, "home_away": loc,
                                        "opponent": side.get("away" if loc == "home" else "home"),
                                        "sportmonks_player_id": l["player_id"],
                                        "player_name": l.get("player_name") or p.get("display_name"),
                                        "position": POSITIONS.get(l.get("position_id")), "starter": l.get("type_id") == 11,
                                        "formation_field": l.get("formation_field"), "shirt_number": l.get("jersey_number"),
                                        **stats})
    return (pd.DataFrame(fixtures), pd.DataFrame(players), pd.DataFrame(teams), pd.DataFrame(events),
            pd.DataFrame(sidelined), pd.DataFrame(list(people.values())))


# Was the stat really recorded in each league-season? Sportmonks went back and added some stats to a handful of older
# matches, so one value isn't enough: compare the share of matches that have it with the league's best season.
def recorded_seasons(df, stat):
    seen = pd.to_numeric(df[stat], errors="coerce").fillna(0).ne(0)
    games = seen.groupby([df["league"], df["season"], df["sportmonks_fixture_id"]]).any().groupby(level=[0, 1])
    share, n = games.mean(), games.size()
    best = share.groupby(level=0).transform("max")
    if stat in EVERY_MATCH:
        best = best.where(best.eq(0), 1.0)
    # a stat normally seen in every match should be in most of them; a rarer one is allowed to vary more
    need = best * best.ge(0.95).map({True: 0.8, False: 1 / 3})
    # early in a season a rare stat can be low by chance
    chance = best - 3 * (best * (1 - best) / n) ** 0.5
    anything = df[stat].notna().groupby([df["league"], df["season"]]).any()
    return anything & ~(share.lt(need) & share.lt(chance))


# a stat missing for a player/team means 0 in a league-season where Sportmonks records it, unknown where it doesn't
def fill_zeros(df, stat_cols):
    seasons = pd.MultiIndex.from_frame(df[["league", "season"]])
    for c in stat_cols:
        if df[c].dropna().map(lambda v: isinstance(v, bool)).all() and df[c].notna().any():
            df[c] = df[c].fillna(False).astype(bool)
            continue
        recorded = recorded_seasons(df, c).reindex(seasons).to_numpy(dtype=bool)
        df[c] = pd.to_numeric(df[c].where(df[c].notna() | ~recorded, 0), errors="coerce")
    return df


# Cards come from the match events: Sportmonks' own card stats are nearly empty for the Premier League in 2021-24 and
# count second yellows differently from season to season. A second yellow is also a red card, as FPL and
# football-data count it. A match without any events stays unknown.
def cards_from_events(players, events):
    shown = events[events["section"].eq("event")]
    game = players["sportmonks_fixture_id"]
    known = game.isin(shown["sportmonks_fixture_id"])
    by_id = pd.MultiIndex.from_arrays([game, players["sportmonks_player_id"]])
    by_name = pd.MultiIndex.from_arrays([game, players["team"], players["player_name"]])

    def got(kind):
        e = shown[shown["event"].eq(kind)]
        e_id, e_name = e.dropna(subset=["sportmonks_player_id"]), e[e["sportmonks_player_id"].isna()].dropna(subset=["player_name"])
        return (by_id.isin(pd.MultiIndex.from_frame(e_id[["sportmonks_fixture_id", "sportmonks_player_id"]])) |
                by_name.isin(pd.MultiIndex.from_frame(e_name[["sportmonks_fixture_id", "team", "player_name"]])))

    second = got("yellowredcard")
    for col, has in {"yellow_cards": got("yellowcard"), "second_yellows": second, "red_cards": got("redcard") | second}.items():
        players[col] = pd.Series(has, index=players.index).astype(float).where(known)
    return players


# Sportmonks and Transfermarkt both use full club names; compare them without "FC", "AFC" and "&"/"and"
def club_key(name):
    s = re.sub(r"\b(a?fc)\b|&|\band\b", " ", name.lower())
    return " ".join(re.sub(r"[^a-z ]", " ", s).split())


def team_map(names):
    teams = pd.read_csv(TEAMS_FILE)
    by_key = {club_key(n): m for n, m in zip(teams["team_name"], teams["matches_name"])}
    by_key.update({club_key(m): m for m in teams["matches_name"]})
    out = {n: by_key.get(club_key(n)) for n in names}
    missing = sorted(n for n, m in out.items() if m is None)
    if missing:
        raise SystemExit(f"Premier League clubs not matched to teams.csv: {missing}")
    return out


def link_matches(fx, eng, to_name):
    m = pd.read_sql("SELECT match_id, match_date, home_team, away_team FROM matches", eng)
    m["match_date"] = pd.to_datetime(m["match_date"])
    games = fx[["sportmonks_fixture_id", "kickoff_utc", "home_team", "away_team"]].copy()
    # kickoff is UTC; the matches table uses the UK date, so try the same day, then a day either side
    games["match_date"] = pd.to_datetime(games["kickoff_utc"]).dt.normalize()
    games["home_team"] = games["home_team"].map(to_name)
    games["away_team"] = games["away_team"].map(to_name)
    games = games.drop(columns="kickoff_utc").merge(m, on=["match_date", "home_team", "away_team"], how="left")
    for shift in (1, -1):
        todo = games["match_id"].isna()
        if not todo.any():
            break
        alt = games.loc[todo, ["sportmonks_fixture_id", "match_date", "home_team", "away_team"]].copy()
        alt["match_date"] += pd.Timedelta(days=shift)
        alt = alt.merge(m, on=["match_date", "home_team", "away_team"], how="inner")
        games.loc[todo, "match_id"] = games.loc[todo, "sportmonks_fixture_id"].map(dict(zip(alt["sportmonks_fixture_id"], alt["match_id"])))
    return games[["sportmonks_fixture_id", "match_id"]]


# Premier League players -> players.player_id, by birth date + name, else club-season + very similar name
def link_players(pl_rows, people, eng, to_name):
    pl_rows = pl_rows.assign(club=pl_rows["team"].map(to_name))
    sm = pl_rows.groupby("sportmonks_player_id")["minutes_played"].sum().rename("minutes").reset_index()
    sm = sm.merge(people, on="sportmonks_player_id", how="left")
    sm["dob"] = pd.to_datetime(sm["birth_date"], errors="coerce")
    sm_clubs = pl_rows.groupby("sportmonks_player_id").apply(lambda g: set(zip(g["season"], g["club"])), include_groups=False)

    ours = pd.read_sql("SELECT player_id, player_name, known_as, tm_name, birth_date FROM players", eng)
    ours["birth_date"] = pd.to_datetime(ours["birth_date"])
    teams = pd.read_csv(TEAMS_FILE)
    full_to_match = dict(zip(teams["team_name"], teams["matches_name"]))
    pss = pd.read_sql("SELECT player_id, season, team_name FROM player_season_stats", eng)
    pss["club"] = pss["team_name"].map(full_to_match)
    our_clubs = pss.groupby("player_id").apply(lambda g: set(zip(g["season"], g["club"])), include_groups=False)
    ours["keys"] = [[name_key(n) for n in (a, b, c) if isinstance(n, str)]
                    for a, b, c in zip(ours["player_name"], ours["known_as"], ours["tm_name"])]

    def name_score(names, keys):
        return max([max(fuzz.token_set_ratio(name_key(n), k), fuzz.ratio(name_key(n), k))
                    for n in names if isinstance(n, str) for k in keys] or [0])

    # tie-break: straight comparison of full names, so "Jack Fletcher" beats a twin known only as "Fletcher"
    def full_score(names, keys):
        return max([fuzz.ratio(name_key(n), k) for n in names if isinstance(n, str) for k in keys] or [0])

    links, review = [], []
    for p in sm.itertuples():
        names = (p.name, p.full_name, p.common_name)
        cands = []
        if pd.notna(p.dob):
            for o in ours[(ours["birth_date"] - p.dob).abs() <= pd.Timedelta(days=1)].itertuples():
                cands.append((name_score(names, o.keys), full_score(names, o.keys), o.player_id, "dob"))
        if not any(c[0] >= DOB_NAME for c in cands):
            shared = [pid for pid, cs in our_clubs.items() if cs & sm_clubs[p.sportmonks_player_id]]
            for o in ours[ours["player_id"].isin(shared)].itertuples():
                cands.append((name_score(names, o.keys), full_score(names, o.keys), o.player_id, "club"))
        cands.sort(reverse=True)
        best = cands[0] if cands else None
        runner = cands[1][0] if len(cands) > 1 else 0
        ok = best and ((best[3] == "dob" and best[0] >= DOB_NAME) or
                       (best[3] == "club" and best[0] >= CLUB_NAME and best[0] - runner >= CLEAR_GAP))
        if ok:
            links.append((p.sportmonks_player_id, best[2], best[3]))
        else:
            review.append({"sportmonks_player_id": p.sportmonks_player_id, "name": p.name, "full_name": p.full_name,
                           "birth_date": p.dob, "minutes": p.minutes, "best_player_id": best[2] if best else None,
                           "best_score": best[0] if best else None, "best_by": best[3] if best else None})
    links = pd.DataFrame(links, columns=["sportmonks_player_id", "player_id", "link_method"])
    # two Sportmonks ids must never point at the same player, unless Sportmonks lists one person twice
    # (same birth date and near-identical name, e.g. "Luís Guilherme" under two ids)
    clash = links[links.duplicated("player_id", keep=False)]
    info = sm.set_index("sportmonks_player_id")
    same_person = clash.groupby("player_id")["sportmonks_player_id"].transform(
        lambda ids: info.loc[list(ids), "dob"].nunique() == 1 and
        min(fuzz.token_set_ratio(name_key(info.at[a, "full_name"]), name_key(info.at[b, "full_name"]))
            for a in ids for b in ids) >= 90)
    clash = clash[~same_person.astype(bool)]
    if len(clash):
        info = sm.set_index("sportmonks_player_id")
        review += [{"sportmonks_player_id": r.sportmonks_player_id, "name": info.at[r.sportmonks_player_id, "name"],
                    "full_name": info.at[r.sportmonks_player_id, "full_name"],
                    "birth_date": info.at[r.sportmonks_player_id, "dob"], "minutes": info.at[r.sportmonks_player_id, "minutes"],
                    "best_player_id": r.player_id, "best_by": "clash"} for r in clash.itertuples()]
        links = links.drop(clash.index)
    return links, pd.DataFrame(review)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--leagues", default=",".join(LEAGUES), help='e.g. "Premier League,La Liga"')
    ap.add_argument("--seasons", default="", help="e.g. 2026-27,2025-26 (default: all from 2020-21)")
    ap.add_argument("--no-fetch", action="store_true", help="only load what is already saved")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    leagues = [l.strip() for l in args.leagues.split(",")]
    unknown = [l for l in leagues if l not in LEAGUES]
    if unknown:
        raise SystemExit(f"unknown leagues {unknown}; choose from {list(LEAGUES)}")
    seasons = {s.strip() for s in args.seasons.split(",") if s.strip()}
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    api = None if args.no_fetch else Api()
    if api:
        fetch(api, leagues, seasons)
    if not (RAW_DIR / "types.json.gz").exists() and api is None:
        raise SystemExit("stat names not downloaded yet; run once without --no-fetch")
    type_names = types(api)
    if api:
        print(f"requests used: {api.requests}")

    fixtures, players, teams, events, sidelined, people = parse(leagues, seasons, type_names)
    if fixtures.empty:
        raise SystemExit("No fixtures found. Check the cache or fetch data before continuing.")
    eng = engine()

    # a few lineup rows come without a player id (e.g. Stuart Dallas, 13 Leeds matches in 2021-22):
    # take it from the same name at the same club that season
    known = (players.dropna(subset=["sportmonks_player_id"])
             .drop_duplicates(["league", "season", "team", "player_name"])
             .set_index(["league", "season", "team", "player_name"])["sportmonks_player_id"])
    missing = players["sportmonks_player_id"].isna()
    keys = pd.MultiIndex.from_frame(players.loc[missing, ["league", "season", "team", "player_name"]])
    players.loc[missing, "sportmonks_player_id"] = known.reindex(keys).values
    unnamed = events["sportmonks_player_id"].isna()
    keys = pd.MultiIndex.from_frame(events.loc[unnamed, ["league", "season", "team", "player_name"]])
    events.loc[unnamed, "sportmonks_player_id"] = known.reindex(keys).values
    print(f"lineup rows without a player id: {missing.sum()}, filled by name: "
          f"{missing.sum() - players['sportmonks_player_id'].isna().sum()}")

    # Premier League links to our own tables
    pl_fx = fixtures[fixtures["league"] == LINKED_LEAGUE]
    links, review = pd.DataFrame(columns=["sportmonks_player_id", "player_id", "link_method"]), pd.DataFrame()
    fixtures["match_id"] = pd.NA
    if len(pl_fx):
        to_name = team_map(set(pl_fx["home_team"]) | set(pl_fx["away_team"]))
        fixtures = fixtures.drop(columns="match_id").merge(link_matches(pl_fx, eng, to_name), on="sportmonks_fixture_id", how="left")
        links, review = link_players(players[players["league"] == LINKED_LEAGUE], people, eng, to_name)
    people = people.merge(links, on="sportmonks_player_id", how="left")
    players = players.merge(links[["sportmonks_player_id", "player_id"]], on="sportmonks_player_id", how="left")
    players = players.merge(fixtures[["sportmonks_fixture_id", "match_id", "kickoff_utc"]], on="sportmonks_fixture_id", how="left")

    ids = {"sportmonks_fixture_id", "league", "season", "team", "home_away", "opponent", "sportmonks_player_id",
           "player_name", "position", "starter", "formation_field", "shirt_number", "player_id", "match_id", "kickoff_utc"}
    players = cards_from_events(players, events)
    player_stats = sorted(c for c in players.columns if c not in ids)
    # a missing rating means Sportmonks didn't rate the player (short sub spells), not a rating of 0
    players = fill_zeros(players, [c for c in player_stats if c not in ("minutes_played", "rating", *CARDS)])
    players["rating"] = pd.to_numeric(players["rating"], errors="coerce")
    front = ["match_id", "league", "season", "kickoff_utc", "team", "opponent", "home_away", "player_id",
             "sportmonks_player_id", "player_name", "position", "starter", "formation_field", "shirt_number", "minutes_played"]
    players = players[front + [c for c in player_stats if c != "minutes_played"] + ["sportmonks_fixture_id"]]
    team_stats = sorted(c for c in teams.columns if c not in ids)
    teams = fill_zeros(teams, team_stats)
    teams = teams.merge(fixtures[["sportmonks_fixture_id", "match_id", "kickoff_utc"]], on="sportmonks_fixture_id", how="left")
    teams = teams[["match_id", "league", "season", "kickoff_utc", "team", "opponent", "home_away"] + team_stats + ["sportmonks_fixture_id"]]
    events = events.merge(links[["sportmonks_player_id", "player_id"]], on="sportmonks_player_id", how="left")
    sidelined = sidelined.merge(links[["sportmonks_player_id", "player_id"]], on="sportmonks_player_id", how="left")
    tables = {"sportmonks_fixtures": fixtures, "sportmonks_player_matches": players, "sportmonks_team_matches": teams,
              "sportmonks_events": events, "sportmonks_sidelined": sidelined, "sportmonks_players": people}
    for df in tables.values():
        df["source"] = SOURCE

    # report
    print("\nfinished matches and rows per league-season:")
    summary = fixtures.groupby(["league", "season"]).agg(matches=("sportmonks_fixture_id", "size"),
                                                          linked=("match_id", lambda x: x.notna().sum()))
    summary["player_rows"] = players.groupby(["league", "season"]).size()
    summary["team_rows"] = teams.groupby(["league", "season"]).size()
    summary["events"] = events.groupby(["league", "season"]).size()
    summary["sidelined"] = sidelined.groupby(["league", "season"]).size()
    print(summary.fillna(0).astype(int).to_string())
    pl = players[players["league"] == LINKED_LEAGUE]
    if len(pl):
        mins = pl.groupby(pl["player_id"].notna())["minutes_played"].sum()
        print(f"\nPremier League players: {pl['sportmonks_player_id'].nunique():,}, linked {links['player_id'].nunique():,} "
              f"({links['link_method'].value_counts().to_dict()}), to review {len(review)}; "
              f"minutes covered {mins.get(True, 0) / mins.sum():.1%}")
    coverage = players.groupby(["league", "season"])[player_stats].agg(lambda x: x.notna().mean()).T
    print("\nshare of player rows with each stat:")
    print((coverage * 100).round(0).astype(int).to_string())
    if len(review):
        print(review.sort_values("minutes", ascending=False).head(15).to_string(index=False))

    if args.dry_run:
        print("\ndry run: nothing written")
        return
    with eng.begin() as conn:
        if inspect(conn).has_table("sportmonks_fixtures"):
            previous = set(conn.exec_driver_sql("SELECT sportmonks_fixture_id FROM sportmonks_fixtures").scalars())
            missing = previous.difference(fixtures["sportmonks_fixture_id"])
            if missing:
                raise SystemExit(f"Refusing to lose {len(missing)} fixtures. Check cache coverage and filters.")
        for name, df in tables.items():
            df.to_sql(name, conn, if_exists="replace", index=False, chunksize=5000)
        create_indexes(conn, tables)
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    review.to_csv(REPORT_FILE, index=False)
    print(f"\nsaved {', '.join(tables)} and {REPORT_FILE.relative_to(PROJECT_DIR)}")


if __name__ == "__main__":
    main()
