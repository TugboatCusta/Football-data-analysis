# Load the saved heatmap points into match_heatmaps: one row per team and per player in each match.
# Points come from Import_pannadata.py (all seasons) and Fetch_heatmaps.py (SportsAPI Pro, this season), which nearly
# agree. A match uses SportsAPI Pro once every team and player there has points, else pannadata, else what SportsAPI Pro has.
# The table is published to the website with the others. HEATMAPS_OFF in scripts/cloud.py takes it off again.
# Rows are keyed by date and clubs, not match_id, so rebuilding the matches table can't move a heatmap to another match.
# Players are linked through their shirt number to sportmonks_player_matches. Run after Load_sportmonks.py.
# Without a Sportmonks line-up (the free plan drops the league for weeks), the club's other line-ups that season are used:
# same shirt and a similar name. A player found in neither keeps the source's name and has no id.
# Usage: python src/players/Load_heatmaps.py [--dry-run]

import argparse
import sys

import pandas as pd
from rapidfuzz import fuzz
from unidecode import unidecode

from Fetch_heatmaps import FETCHED_DIR, HEATMAP_DIR, SIDES
from Load_sportmonks import engine, read_gz, team_map

COLS, ROWS = 24, 16   # the pitch in cells of about 4.4 by 4.3 metres
SAME_NAME = 60   # out of 100
FIELDS = ["season", "match_date", "home_team", "away_team", "side", "sportmonks_player_id", "player_name", "goalkeeper",
          "source", "cells"]


# points run 0-100 from the team's own goal, and from the right touchline to the left;
# cells are numbered left to right, then top to bottom, on a pitch where the team attacks to the right
def cells(points):
    return [min(ROWS - 1, max(0, int((100 - p[1]) / 100 * ROWS))) * COLS + min(COLS - 1, max(0, int(p[0] / 100 * COLS)))
            for p in points]


# the player who wore this shirt for the club in another match that season, if the name fits too (a shirt can change hands)
def regular(wearers, name):
    score = lambda p: fuzz.token_set_ratio(unidecode(name or "").lower(), unidecode(p.player_name or "").lower())
    best = max(wearers, key=score, default=None)
    return best if best is not None and score(best) >= SAME_NAME else None


# both sources in one shape: date, clubs, players by shirt number and, when the source has them, team points
def pannadata_matches():
    for path in sorted((HEATMAP_DIR / "pannadata").glob("*.json.gz")):
        for m in read_gz(path):
            yield {"season": path.name[:7], "source": "pannadata", "date": m["date"], "home": m["home"], "away": m["away"],
                   "players": m["players"], "teams": {}, "complete": True}


def sportsapipro_matches():
    for path in sorted(FETCHED_DIR.glob("*/*.json.gz")):
        m = read_gz(path)
        lineup = m["lineup"] or []
        # an empty reply is saved too, and must not take the place of real points from pannadata
        complete = (len(m["teams"]) == 2 and all(t["players"] for t in m["teams"].values())
                    and bool(lineup) and all(m["players"].get(str(p["id"])) for p in lineup))
        yield {"season": path.parent.name, "source": "sportsapipro", "complete": complete,
               "date": m["kickoff"][:10], "home": m["home"], "away": m["away"],
               "teams": {s: t["players"] for s, t in m["teams"].items()},
               "players": [{**p, "points": m["players"][str(p["id"])]} for p in lineup if str(p["id"]) in m["players"]]}


def build(eng):
    first, second = list(sportsapipro_matches()), list(pannadata_matches())
    if not first and not second:
        return [], []
    to_name = team_map({m[s] for m in first + second for s in SIDES})
    found = {}
    # later ones win: part of a match, then pannadata, then a full match
    for m in [m for m in first if not m["complete"]] + second + [m for m in first if m["complete"]]:
        found[m["season"], to_name[m["home"]], to_name[m["away"]]] = m
    games = pd.read_sql("SELECT match_id, season, match_date, home_team, away_team FROM matches", eng)
    # clubs meet once at each ground per season
    ours = {(g.season, g.home_team, g.away_team): g for g in games.itertuples()}
    lineups = pd.read_sql("""SELECT match_id, home_away, shirt_number, sportmonks_player_id, player_name, position
                             FROM sportmonks_player_matches WHERE match_id IS NOT NULL AND league = 'Premier League'""", eng)
    people = {(p.match_id, p.home_away, p.shirt_number): p for p in lineups.itertuples()}
    clubs = {(g.match_id, side): (g.season, getattr(g, f"{side}_team")) for g in games.itertuples() for side in SIDES}
    wearers = {}
    for p in lineups.dropna(subset=["sportmonks_player_id"]).itertuples():
        wearers.setdefault((*clubs[p.match_id, p.home_away], p.shirt_number), {})[p.sportmonks_player_id] = p
    rows, notes = [], []
    for game, m in found.items():
        g = ours.get(game)
        label = f"{m['season']} {m['date']} {m['home']} v {m['away']}"
        if g is None:
            notes.append(("match", f"{label}: not in the matches table yet"))
            continue
        if abs((pd.Timestamp(m["date"]) - pd.Timestamp(g.match_date)).days) > 1:
            notes.append(("match", f"{label}: our date is {g.match_date}"))
            continue
        key = (m["season"], g.match_date, g.home_team, g.away_team)
        for side in SIDES:
            outfield = []
            for p in (p for p in m["players"] if p["side"] == side and p["points"]):
                known = people.get((g.match_id, side, p["shirt"]))
                if known is None or pd.isna(known.sportmonks_player_id):
                    known = regular(wearers.get((*clubs[g.match_id, side], p["shirt"]), {}).values(), p["name"])
                keeper = known.position == "GK" if known else p.get("keeper", False)
                if not keeper:
                    outfield += p["points"]
                if known is None:
                    notes.append(("player", f"{label}: shirt {p['shirt']} ({p['name']})"))
                rows.append((*key, side, int(known.sportmonks_player_id) if known else None, known.player_name if known else p["name"],
                             keeper, m["source"], cells(p["points"])))
            team = m["teams"].get(side) or outfield
            if team:
                rows.append((*key, side, None, None, False, m["source"], cells(team)))
    return rows, notes


def save(eng, rows):
    raw = eng.raw_connection()
    try:
        with raw.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS match_heatmaps")
            cur.execute("""CREATE TABLE match_heatmaps (season TEXT NOT NULL, match_date DATE NOT NULL, home_team TEXT NOT NULL,
                away_team TEXT NOT NULL, side TEXT NOT NULL, sportmonks_player_id BIGINT, player_name TEXT,
                goalkeeper BOOLEAN NOT NULL, source TEXT NOT NULL, cells SMALLINT[] NOT NULL)""")
            with cur.copy(f"COPY match_heatmaps ({', '.join(FIELDS)}) FROM STDIN") as copy:
                for r in rows:
                    copy.write_row(r)
            cur.execute("CREATE INDEX match_heatmaps_match ON match_heatmaps (home_team, away_team, match_date)")
            cur.execute("ANALYZE match_heatmaps")
        raw.commit()
    finally:
        raw.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true", help="match everything up without writing to the database")
    args = p.parse_args()
    # some names have letters that Windows can't write when the output goes to a file
    sys.stdout.reconfigure(errors="replace")
    eng = engine()
    rows, notes = build(eng)
    if not rows:
        print("No saved heatmaps to load")
        return
    df = pd.DataFrame(rows, columns=FIELDS)
    team = df["player_name"].isna()   # only team rows have no name
    print(pd.DataFrame({"team heatmaps": team.groupby(df["season"]).sum(), "player heatmaps": (~team).groupby(df["season"]).sum()}).to_string())
    for kind, what in (("match", "matches left out"), ("player", "players shown by the source's name only")):
        some = [text for k, text in notes if k == kind]
        if some:
            print(f"{len(some)} {what}, for example: " + "; ".join(some[:5]))
    if args.dry_run:
        print("Dry run, nothing written")
        return
    save(eng, rows)
    print(f"match_heatmaps: {len(rows)} rows")


if __name__ == "__main__":
    main()
