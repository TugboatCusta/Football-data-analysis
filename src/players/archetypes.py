# Playing-style archetypes: which kind of player someone is, such as Stopper or Wing-Back.
# Each archetype adds up a few stats, compared with players in the same position that season. Wingers (W) and number 10s
# (CAM) are judged apart, unlike the percentile bars, because they play so differently. Earlier seasons
# count for less (half, then a quarter), and little playing time pulls a score towards average.
# A tag describes style, not quality. docs/PLAYER_ARCHETYPES.md has the tests behind the rules.
# Stats come from Sportmonks and positions from match_heatmaps. Without positions, the archetypes that need them are
# left out. A stat that wasn't recorded stays unknown, and never counts as 0.

import numpy as np
import pandas as pd

SINCE = "2021-22"       # long balls and lost aerial duels weren't recorded properly before
BAR, HIGH_BAR = 0.5, 0.75   # how far above average a score must be; the less steady archetypes need more
EARLIER = (0.5, 0.25)   # weight of last season and the one before
PULL = 300              # minutes of "average" added to everyone
MIN_MINUTES = 900       # after weighting
FEW_EARLIER = 300       # fewer earlier minutes than this: based on this season only

# archetype: (position, bar, {stat: weight})
RULES = {
    "ball_playing_keeper": ("GK", BAR, {"long_share": -1, "accuracy": 1}),
    "stopper": ("CB", HIGH_BAR, {"tackles": 1, "fouls": .5, "aerials": .5}),
    "ball_playing_defender": ("CB", BAR, {"pass_share": 1, "accuracy": 1}),
    "no_nonsense_full_back": ("FB", HIGH_BAR, {"tackles": 1, "clearances": 1, "key_passes": -.5, "crosses": -.5}),
    "inverted_full_back": ("FB", BAR, {"inside": 1.5, "pass_share": 1, "crosses": -.5}),
    "wing_back": ("FB", BAR, {"high_wide": 1, "crosses": 1, "key_passes": .5}),
    "ball_winning_midfielder": ("CM", BAR, {"tackles_int": 1, "fouls": .5}),
    "box_to_box_midfielder": ("CM", BAR, {"both_ends": 1, "box": 1, "tackles_int": 1}),
    "deep_lying_playmaker": ("CM", BAR, {"pass_share": 1, "accuracy": .5, "long_won": 1}),
    "winger": ("W", BAR, {"wide": 1, "dribbles": 1, "crosses": 1}),
    "inside_forward": ("W", BAR, {"wide": -1, "shots": 1, "box": 1}),
    "wide_playmaker": ("W", BAR, {"key_passes": 1, "pass_share": 1}),
    "advanced_playmaker": ("CAM", BAR, {"key_passes": 1, "pass_share": 1}),
    "shadow_striker": ("CAM", BAR, {"box": 1, "shots": 1, "pass_share": -.5}),
    "ball_carrier": ("CAM", BAR, {"dribbles": 1, "wide": .5}),
    "supporting_forward": ("ST", HIGH_BAR, {"key_passes": 1, "pass_share": 1}),
    "breaking_forward": ("ST", HIGH_BAR, {"offsides": 1, "shots_per_touch": 1, "aerials": -1}),
    "target_forward": ("ST", BAR, {"aerials": 1, "dribbles": -.5}),
}
# used instead when there are no positions; None leaves the archetype out
WITHOUT_POSITIONS = {
    "inverted_full_back": None,
    "inside_forward": None,
    "wing_back": {"crosses": 1, "key_passes": 1},
    "box_to_box_midfielder": {"tackles_int": 1, "dribbles": 1, "shots": .5},
    "winger": {"dribbles": 1, "crosses": 1},
    "shadow_striker": {"shots": 1, "pass_share": -.5},
    "ball_carrier": {"dribbles": 1},
}

COUNTS = ["passes", "accurate_passes", "long_balls", "long_balls_won", "total_crosses", "key_passes", "shots_total",
          "dribble_attempts", "tackles", "interceptions", "clearances", "blocked_shots", "aerials_won", "aerials_lost",
          "fouls", "offsides", "touches"]
ZONES = ["z_mid", "z_inside", "z_high_wide", "z_box", "z_attack", "z_wide", "z_own", "z_final", "z_left", "z_right"]


# how many actions fall in each part of the pitch; cells are numbered as in Load_heatmaps.py (24 by 16, attacking right)
def zones(cells):
    c = np.asarray(cells)
    col, row = c % 24, c // 24
    edge = (row <= 2) | (row >= 13)
    mid = (col >= 10) & (col <= 19)
    return [mid.sum(), (mid & (row >= 4) & (row <= 11)).sum(), ((col >= 17) & edge).sum(), ((col >= 20) & ~edge).sum(),
            (col >= 12).sum(), ((col >= 12) & edge).sum(), (col < 6).sum(), (col >= 18).sum(),
            ((col >= 12) & (row <= 2)).sum(), ((col >= 12) & (row >= 13)).sum()]


# one row per player and match
def load(eng, positions=True):
    stats = ", ".join(f"p.{c}::float AS {c}" for c in COUNTS)
    pm = pd.read_sql(f"""
        SELECT p.player_id, p.season, p.team, p.kickoff_utc, p.home_away AS side, p.sportmonks_player_id, p.minutes_played::float AS minutes,
               m.match_date, m.home_team, t.passes::float AS team_passes, t.possession_pct::float AS possession, {stats}
        FROM sportmonks_player_matches p
        LEFT JOIN sportmonks_team_matches t ON t.sportmonks_fixture_id = p.sportmonks_fixture_id AND t.home_away = p.home_away
        LEFT JOIN matches m ON m.match_id = p.match_id
        WHERE p.league = 'Premier League' AND p.player_id IS NOT NULL AND p.minutes_played > 0 AND p.season >= '{SINCE}'
        ORDER BY p.kickoff_utc, p.player_id""", eng)
    pm["player_id"] = pm["player_id"].astype(int)
    if positions:
        hm = pd.read_sql(f"""SELECT match_date, home_team, side, sportmonks_player_id, cells FROM match_heatmaps
                             WHERE sportmonks_player_id IS NOT NULL AND season >= '{SINCE}'""", eng)
        hm[ZONES] = [zones(c) for c in hm.pop("cells")]
        pm = pm.merge(hm, on=["match_date", "home_team", "side", "sportmonks_player_id"], how="left", validate="many_to_one")
    else:
        pm[ZONES] = np.nan
    return pm


# each player-season's stats, unknown when any of his matches lacks the number.
# Position stats use only the matches that have a heatmap.
def features(pm):
    g = pm.assign(
        n90=pm["minutes"] / 90,
        # his share of the team's passes while he was on the pitch
        team_on=pm["team_passes"] * pm["minutes"] / 90,
        # defending counts against how long the opponent had the ball
        without=pm["minutes"] / 90 * (100 - pm["possession"]) / 50,
        mapped90=(pm["minutes"] / 90).where(pm["z_mid"].notna()),
    ).groupby(["player_id", "season"])
    a = g[COUNTS + ["n90", "team_on", "without"]].sum(min_count=1)
    gaps = pm[COUNTS + ["team_passes", "possession"]].isna().groupby([pm["player_id"], pm["season"]]).any()
    a = a.where(~gaps.rename(columns={"team_passes": "team_on", "possession": "without"}).reindex(columns=a.columns, fill_value=False))
    z = g[ZONES + ["mapped90"]].sum(min_count=1)
    f = pd.DataFrame({
        "minutes": g["minutes"].sum(),
        "pass_share": 100 * a["passes"] / a["team_on"],
        "accuracy": 100 * a["accurate_passes"] / a["passes"],
        "long_share": 100 * a["long_balls"] / a["passes"],
        "long_won": a["long_balls_won"] / a["n90"],
        "crosses": a["total_crosses"] / a["n90"],
        "key_passes": a["key_passes"] / a["n90"],
        "shots": a["shots_total"] / a["n90"],
        "shots_per_touch": 100 * a["shots_total"] / a["touches"],
        "dribbles": a["dribble_attempts"] / a["n90"],
        "offsides": a["offsides"] / a["n90"],
        "fouls": a["fouls"] / a["n90"],
        "aerials": (a["aerials_won"] + a["aerials_lost"]) / a["n90"],
        "tackles": a["tackles"] / a["without"],
        "tackles_int": (a["tackles"] + a["interceptions"]) / a["without"],
        "clearances": (a["clearances"] + a["blocked_shots"]) / a["without"],
        "inside": 100 * z["z_inside"] / z["z_mid"],
        "wide": 100 * z["z_wide"] / z["z_attack"],
        "left_wing": 100 * z["z_left"] / (z["z_left"] + z["z_right"]),
        "high_wide": z["z_high_wide"] / z["mapped90"],
        "box": z["z_box"] / z["mapped90"],
        "both_ends": np.sqrt(z["z_own"] * z["z_final"]) / z["mapped90"],
        "own_end": z["z_own"] / z["mapped90"],
        "far_end": z["z_final"] / z["mapped90"],
    })
    return f.replace([np.inf, -np.inf], np.nan)


# player_id -> position. Transfermarkt's position splits wingers from number 10s; the few it doesn't cover are placed by
# where they attack (number 10s average 40% of their attacking touches out wide, wingers 55%).
WINGERS = {"Left Winger", "Right Winger", "Left Midfield", "Right Midfield"}


def style_groups(eng, f):
    rows = pd.read_sql("""SELECT DISTINCT s.player_id, s.position_group, p.tm_sub_position
                          FROM player_seasons s JOIN players p USING (player_id)""", eng)
    wide = f["wide"].groupby(level="player_id").mean()

    def place(r):
        if r.position_group != "AM":
            return r.position_group
        if r.tm_sub_position in WINGERS:
            return "W"
        return "CAM" if r.tm_sub_position == "Attacking Midfield" or wide.get(r.player_id, 100) < 47 else "W"

    return {r.player_id: place(r) for r in rows.itertuples()}


# which wing he attacks from: "left", "right", or "both" when neither has two thirds of his wide touches
def wing(left_share):
    if pd.isna(left_share):
        return None
    return "left" if left_share >= 66 else "right" if left_share <= 34 else "both"


def rules(positions=True):
    if positions:
        return RULES
    return {k: (g, bar, WITHOUT_POSITIONS.get(k, w)) for k, (g, bar, w) in RULES.items() if WITHOUT_POSITIONS.get(k, w)}


# each season on its own: 0 is average for the position group and 1 is one standard deviation above it.
# groups: player_id -> position group. ranked: the player-seasons that set the average.
def season_scores(f, groups, ranked, positions=True):
    group = pd.Series(f.index.get_level_values("player_id").map(groups), index=f.index)
    inside = f.index.isin(ranked)
    out = {}
    for name, (g, _, weights) in rules(positions).items():
        rows = f[group == g]
        pool = f[(group == g) & inside]
        season, pool_season = rows.index.get_level_values("season"), pool.index.get_level_values("season")

        def against_pool(values, of_pool):
            by = of_pool.groupby(pool_season)
            return (values - by.mean().reindex(season).to_numpy()) / by.std().reindex(season).to_numpy()

        total = sum(w * against_pool(rows[s], pool[s]).clip(-2.5, 2.5) for s, w in weights.items())
        out[name] = against_pool(total, total[total.index.isin(ranked)])
    return pd.DataFrame(out, index=f.index)


# this season blended with the two before it
def blend(now, now_minutes, scores, minutes):
    seasons = sorted(set(scores.index.get_level_values("season")) | set(now.index.get_level_values("season")))
    before = lambda i, lag: (i[0], seasons[seasons.index(i[1]) - lag] if seasons.index(i[1]) >= lag else "")
    weight = pd.DataFrame({c: now_minutes for c in now}).where(now.notna(), 0)
    total = now.fillna(0) * weight
    earlier = pd.Series(0., index=now.index)
    for lag, share in enumerate(EARLIER, 1):
        idx = pd.MultiIndex.from_tuples([before(i, lag) for i in now.index], names=now.index.names)
        s = scores.reindex(idx).set_axis(now.index)
        m = minutes.reindex(idx).fillna(0).set_axis(now.index)
        w = pd.DataFrame({c: m * share for c in now}).where(s.notna(), 0)
        total, weight, earlier = total + s.fillna(0) * w, weight + w, earlier + m * share
    # no score at all where nothing was recorded in any season
    return (total / (weight + PULL)).where(weight > 0), earlier


# His strongest archetype, if it clears its bar. One tag only: second tags were wrong about 1 time in 4 and could contradict
# the first. Earlier seasons can't earn a tag on their own: he must also be at least average for it this season.
def pick(row, this_season, positions=True):
    found = row[this_season >= 0].dropna().sort_values(ascending=False, kind="stable")
    bars = {k: v[1] for k, v in rules(positions).items()}
    return next((k for k, v in found.items() if v >= bars[k]), None)


# The figures that earned a tag: up to three stats from its rule that stand out this season, strongest first, each beside
# the average for his position. One that's about average is left out, unless nothing else supports the tag.
# both_ends is hard to read as a number, so its two halves are shown.
STANDS_OUT = 0.2   # standard deviations from average
SHOWN_AS = {"both_ends": ["own_end", "far_end"]}


def reasons(f, groups, ranked, tags, positions=True):
    pool = f[f.index.isin(ranked)]
    by = [pool.index.get_level_values("season"), pool.index.get_level_values("player_id").map(groups)]
    mean, sd = pool.groupby(by).mean(), pool.groupby(by).std()
    out = {}
    for i, tag in tags.items():
        group, _, weights = rules(positions)[tag]
        key = (i[1], group)
        fit = {s: w * (f.at[i, s] - mean.at[key, s]) / sd.at[key, s] for s, w in weights.items()}
        good = [s for s, v in sorted(fit.items(), key=lambda kv: -kv[1]) if v > 0]
        good = [s for s in good if fit[s] / abs(weights[s]) >= STANDS_OUT] or good[:1]
        good = [x for s in good for x in SHOWN_AS.get(s, [s])][:3]
        out[i] = [[s, round(float(f.at[i, s]), 2), round(float(mean.at[key, s]), 2)] for s in good]
    return out


# status: "tagged", "all_round" (no clear lean), "early" (too few minutes) or "unknown" (nothing to judge him on)
def assign(pm, groups, ranked, positions=True):
    f = features(pm)
    s = season_scores(f, groups, ranked, positions)
    f_ranked = f[f.index.isin(ranked)]
    blended, earlier = blend(s.loc[f_ranked.index], f_ranked["minutes"], s, f["minutes"])
    rows = []
    for i, row in blended.iterrows():
        weighted = f_ranked["minutes"][i] + earlier[i]
        tag = None
        if row.notna().sum() == 0:
            status = "unknown"
        elif weighted < MIN_MINUTES:
            status = "early"
        else:
            tag = pick(row, s.loc[i], positions)
            status = "tagged" if tag else "all_round"
        rows.append((*i, groups.get(i[0]), status, tag, f_ranked["minutes"][i], earlier[i] < FEW_EARLIER))
    out = pd.DataFrame(rows, columns=["player_id", "season", "position_group", "status", "tag", "minutes",
                                      "this_season_only"]).set_index(["player_id", "season"])
    return out, blended, f
