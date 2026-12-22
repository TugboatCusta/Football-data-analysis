# Turn the pannadata event file (github.com/peteowen1/pannadata) into heatmap points.
# The project has no licence and the events are Opta's. The owner chose to show the heatmaps on the live site anyway
# (22 December 2026); HEATMAPS_OFF in scripts/cloud.py takes them off again.
# Their file is updated daily. One season is read from it online in seconds; for several, the whole file (about 320 MB)
# is downloaded first and deleted afterwards. scripts/refresh.py runs this when a match has no heatmap.
# The points nearly match SportsAPI Pro's once cards, substitutions, balls out of play and deleted events are
# left out: 96% fall in the same pitch cell (40 team heatmaps), and the rest mostly moved 1-2 metres.
# Writes Data/Raw/heatmaps/pannadata/<season>.json.gz. Load_heatmaps.py puts them in the database.
# Usage: python src/players/Import_pannadata.py --seasons 2026-27 [--events events_EPL.parquet]

import argparse
import gzip
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import requests

OUT_DIR = Path(__file__).resolve().parent.parent.parent / "Data" / "Raw" / "heatmaps" / "pannadata"
RELEASE = "https://github.com/peteowen1/pannadata/releases/download/opta-latest/"
NOT_ACTIONS = (5, 17, 18, 19, 43, 58, 65, 84, 90, 91)   # out of play, cards, substitutions, deleted, referee and video checks


def download(url, path):
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for part in r.iter_content(1 << 20):
                f.write(part)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seasons", required=True)
    p.add_argument("--events", default=RELEASE + "events_EPL.parquet")
    args = p.parse_args()
    if "," not in args.seasons or not args.events.startswith("https://"):
        return build(args.seasons, args.events)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "events.parquet"
        download(args.events, path)
        build(args.seasons, str(path))


def build(seasons, events):
    db = duckdb.connect()
    db.execute("INSTALL httpfs; LOAD httpfs")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    seasons = [s.strip() for s in seasons.split(",")]
    names = {s: f"{s[:4]}-20{s[-2:]}" for s in seasons}
    keep = "competition = 'EPL' AND season IN (" + ",".join(f"'{n}'" for n in names.values()) + ")"
    # one read of each file for all seasons
    db.execute(f"""CREATE TABLE lineups AS SELECT DISTINCT season, match_id, player_id, player_name, team_id, team_name,
        team_position AS side, shirt_number::INT AS shirt, position, left(match_date, 10) AS day
        FROM read_parquet('{RELEASE}opta_lineups.parquet') WHERE {keep}""")
    db.execute(f"""CREATE TABLE events AS SELECT season, match_id, player_id, period_id::INT AS half, round(x, 1) AS x, round(y, 1) AS y
        FROM read_parquet(?) WHERE {keep} AND player_name <> '' AND x IS NOT NULL
        AND type_id NOT IN {NOT_ACTIONS}""", [events])
    for season, name in names.items():
        matches = {}
        rows = db.execute("""
            SELECT l.match_id, any_value(l.day), any_value(l.team_name), l.side, l.player_id, any_value(l.player_name),
                   any_value(l.shirt), any_value(l.position) = 'Goalkeeper', list([e.x, e.y, e.half])
            FROM lineups l JOIN events e USING (season, match_id, player_id) WHERE l.season = ?
            GROUP BY l.match_id, l.side, l.player_id ORDER BY 1, 4, 5""", [name]).fetchall()
        for match, day, team, side, _, player, shirt, keeper, points in rows:
            m = matches.setdefault(match, {"id": match, "date": day, "players": []})
            m[side] = team
            m["players"].append({"name": player, "side": side, "shirt": shirt, "keeper": bool(keeper), "points": points})
        path = OUT_DIR / f"{season}.json.gz"
        if not matches:
            print(f"{season}: nothing in the file, keeping what is saved")
            continue
        if path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as f:
                saved = len(json.load(f))
            if len(matches) < saved:
                print(f"{season}: only {len(matches)} matches in the file, keeping the {saved} saved")
                continue
        # written beside the old file first, so a run that is cut off can't damage it
        part = path.with_name(path.name + ".tmp")
        with gzip.open(part, "wt", encoding="utf-8") as f:
            json.dump(list(matches.values()), f)
        os.replace(part, path)
        print(f"{season}: {len(matches)} matches, {len(rows)} player heatmaps, {path.stat().st_size / 1e6:.1f} MB")
    # Windows can't delete the downloaded file while it's open
    db.close()


if __name__ == "__main__":
    main()
