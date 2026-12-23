"""How far the archetype tags can be trusted, on past seasons in the local database. Read only.

python tests/check_archetypes.py later | without (no positions) | changes (week to week) | list (this season's tags)
"""
import sys

import pandas as pd

sys.path.insert(0, "src/players")
sys.stdout.reconfigure(errors="replace")
import archetypes as at  # noqa: E402
from Build_player_seasons import engine  # noqa: E402

FIRST, REST = 600, 600


def people(eng, pm):
    rows = pd.read_sql("""SELECT player_id, season, ranked, COALESCE(known_as, player_name) AS name
                          FROM player_seasons WHERE is_season_view""", eng)
    groups = at.style_groups(eng, at.features(pm))
    names = rows.drop_duplicates("player_id").set_index("player_id")["name"].to_dict()
    return groups, names, rows[rows["ranked"]].set_index(["player_id", "season"]).index


# tag players on their first 600 minutes plus earlier seasons, then look at the rest of that season on its own
def later(pm, groups, ranked, positions=True):
    before = pm.groupby(["player_id", "season"])["minutes"].cumsum() - pm["minutes"]
    f, start, rest = at.features(pm), at.features(pm[before < FIRST]), at.features(pm[before >= FIRST])
    known = at.season_scores(f, groups, ranked, positions)
    first = at.season_scores(start, groups, start.index.intersection(ranked), positions)
    tagged, _ = at.blend(first, start["minutes"], known, f["minutes"])
    after = at.season_scores(rest, groups, rest.index.intersection(ranked), positions)
    keep = rest.index[(rest["minutes"] >= REST) & rest.index.isin(ranked)].intersection(tagged.index)
    rows = []
    for i in keep:
        tag = at.pick(tagged.loc[i], first.loc[i], positions)
        if tag:
            rows.append((i[1], tag, after.loc[i, tag]))
    return pd.DataFrame(rows, columns=["season", "tag", "after"])


# replay a season week by week and count how often a player's tag changes
def changes(pm, groups, season):
    now = pm[pm["season"] == season]
    weeks = pd.date_range(now["kickoff_utc"].min()[:10], now["kickoff_utc"].max()[:10], freq="14D")[5:]
    # blending only looks two seasons back
    past = pm[pm["season"].isin(sorted(s for s in pm["season"].unique() if s < season)[-2:])]
    old = past.groupby(["player_id", "season"])["minutes"].sum()
    old = list(old.index[old >= 900])
    seen = []
    for day in weeks:
        part = now[now["kickoff_utc"] < str(day.date())]
        games = part.groupby("team")["kickoff_utc"].nunique()
        mins = part.groupby("player_id")["minutes"].sum()
        need = part.groupby("player_id")["team"].last().map(games) * 90 * 0.3
        ranked = [(p, season) for p in mins.index[mins >= need]]
        tags, _, _ = at.assign(pd.concat([past, part]), groups, pd.MultiIndex.from_tuples(ranked + old))
        tags = tags.xs(season, level="season")
        seen.append(tags["tag"].where(tags["status"].ne("all_round"), "all_round").where(tags["status"].ne("early")))
    t = pd.concat(seen, axis=1).dropna()
    moved = t.ne(t.shift(axis=1)).iloc[:, 1:].sum(axis=1)
    return len(weeks), len(t), moved


def main():
    eng = engine()
    part = sys.argv[1] if len(sys.argv) > 1 else "later"
    pm = at.load(eng, positions=part != "without")
    groups, names, ranked = people(eng, pm)
    current = pm["season"].max()
    if part in ("later", "without"):
        for positions in [part == "later"]:
            d = later(pm[pm["season"] < current], groups, ranked, positions)
            d["wrong"] = d["after"] < 0
            d["when"] = d["season"].map(lambda s: "check 2025-26" if s == "2025-26" else "2021-22 to 2024-25")
            print("\nWITH POSITIONS" if positions else "\nWITHOUT POSITIONS (heatmaps off)")
            t = d.groupby(["tag", "when"])["wrong"].agg(["size", "mean"]).unstack().round(2)
            print(t.reindex([k for k in at.RULES if k in t.index]).to_string())
            print(d.groupby("when")["wrong"].agg(["size", "mean"]).round(3).to_string())
    elif part == "changes":
        n, players, moved = changes(pm, groups, "2025-26")
        print(f"2025-26, every two weeks ({n} checks), {players} players tagged throughout: {(moved == 0).mean():.0%} never "
              f"changed tag, {(moved == 1).mean():.0%} once, {(moved > 1).mean():.0%} more often; {moved.sum() / players:.2f} changes each")
    else:
        tags, _, _ = at.assign(pm, groups, ranked)
        t = tags.xs(current, level="season")
        print(t["status"].value_counts().to_dict(), "this season only:", t["this_season_only"].sum())
        for g, rows in t.groupby("position_group"):
            print("\n==", g, len(rows))
            for k, r in rows.assign(k=rows["tag"].fillna(rows["status"])).groupby("k"):
                print(f"  {k} {len(r)}:", ", ".join(names[i] for i in r.index))


if __name__ == "__main__":
    main()
