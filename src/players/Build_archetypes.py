# Save each ranked player's playing style to player_archetypes: one row per player and season (rules in archetypes.py).
# Run after Build_player_seasons.py and Load_heatmaps.py; scripts/refresh.py --players does this last.
# --no-heatmaps leaves out everything that comes from the match heatmaps, and so does a season that mostly lacks them.
# Re-running replaces the table in one go. --dry-run counts the tags without writing.

import argparse
import json

import pandas as pd

import archetypes as at
from Build_player_seasons import engine
from web_indexes import create_indexes

ENOUGH = 0.5   # share of a season's player-matches that need a heatmap
FIELDS = ["player_id", "season", "style_group", "status", "tag", "minutes", "matches", "this_season_only", "wing",
          "uses_positions", "reasons"]


def has_positions(eng):
    with eng.connect() as conn:
        return conn.exec_driver_sql("SELECT to_regclass('public.match_heatmaps')").scalar() is not None


def build(eng, positions=True):
    positions = positions and has_positions(eng)
    pm = at.load(eng, positions)
    if pm.empty:
        raise SystemExit("No player matches to judge styles on. Run Load_sportmonks.py first.")
    share = pm["z_mid"].notna().groupby(pm["season"]).mean()
    if positions and (share < ENOUGH).any():
        print(f"Too few heatmaps in {', '.join(share.index[share < ENOUGH])}, so styles are judged without positions")
        positions = False
        pm[at.ZONES] = float("nan")
    ranked = pd.read_sql("SELECT player_id, season FROM player_seasons WHERE is_season_view AND ranked", eng)
    ranked = pd.MultiIndex.from_frame(ranked)
    groups = at.style_groups(eng, at.features(pm))
    tags, _, f = at.assign(pm, groups, ranked, positions)
    why = at.reasons(f, groups, ranked, tags["tag"].dropna(), positions)
    matches = pm.groupby(["player_id", "season"]).size()
    rows = []
    for i, r in tags.iterrows():
        tag = r["tag"] if isinstance(r["tag"], str) else None
        side = at.wing(f.at[i, "left_wing"]) if r["position_group"] == "W" else None
        rows.append((int(i[0]), i[1], r["position_group"], r["status"], tag, int(r["minutes"]), int(matches[i]),
                     bool(r["this_season_only"]), side, positions, json.dumps(why.get(i, []))))
    return rows


def save(eng, rows):
    with eng.begin() as conn:
        # a busy website query must not hang the refresh
        conn.exec_driver_sql("SET LOCAL lock_timeout = '30s'")
        conn.exec_driver_sql("DROP TABLE IF EXISTS player_archetypes")
        conn.exec_driver_sql("""CREATE TABLE player_archetypes (player_id INTEGER NOT NULL, season TEXT NOT NULL,
            style_group TEXT NOT NULL, status TEXT NOT NULL, tag TEXT, minutes INTEGER NOT NULL, matches INTEGER NOT NULL,
            this_season_only BOOLEAN NOT NULL, wing TEXT, uses_positions BOOLEAN NOT NULL, reasons JSONB NOT NULL,
            CHECK ((status = 'tagged') = (tag IS NOT NULL)))""")
        conn.exec_driver_sql(f"INSERT INTO player_archetypes ({', '.join(FIELDS)}) "
                             f"VALUES ({', '.join(['%s'] * len(FIELDS))})", rows)
        create_indexes(conn, ["player_archetypes"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true", help="count the tags without writing to the database")
    p.add_argument("--no-heatmaps", action="store_true", help="judge styles without the match heatmaps")
    args = p.parse_args()
    eng = engine()
    rows = build(eng, not args.no_heatmaps)
    if not rows:
        raise SystemExit("No ranked players, so the saved styles are kept")
    df = pd.DataFrame(rows, columns=FIELDS)
    print(pd.crosstab(df["season"], df["status"]).to_string())
    now = df[df["season"] == df["season"].max()]
    print(f"\n{now['season'].iloc[0]}:\n{now['tag'].value_counts().to_string()}")
    if args.dry_run:
        print("Dry run, nothing written")
        return
    save(eng, rows)
    print(f"player_archetypes: {len(rows)} rows")


if __name__ == "__main__":
    main()
