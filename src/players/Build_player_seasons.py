# Build per-season player tables for the Premier League from Sportmonks match stats, FPL and Transfermarkt.
# player_seasons: one row per player per season per club, plus a "season_total" row for players who played
#   for two clubs in a season. is_season_view marks the one row that stands for the player's whole season
#   (their only club row, or the total row); percentiles, player pages and the value model read those rows.
# player_season_percentiles: one row per player-season-stat, ranked within the season and position group.
# Ranked: 900+ minutes in a finished season; in the current season 30% of the club's minutes so far.
# Stats Sportmonks didn't record in a season stay NULL and get no percentile. A total needs the stat in every one of
#   the player's matches, so a few recorded matches never pass for a whole season.
# Re-running replaces both tables. --dry-run checks without writing.

import argparse
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from Load_sportmonks import team_map
from web_indexes import create_indexes

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
TEAMS_FILE = PROJECT_DIR / "Data" / "Mappings" / "PL" / "teams.csv"
REPORT_FILE = PROJECT_DIR / "Data" / "Reports" / "position_groups.csv"

LEAGUE = "Premier League"
MIN_MINUTES = 900          # finished seasons
CURRENT_SHARE = 0.30       # current season: share of the club's possible minutes so far

# Transfermarkt detailed positions -> our 6 groups
GROUPS = {"GK": "Goalkeeper", "CB": "Centre-back", "FB": "Full-back", "CM": "Central midfield",
          "AM": "Winger / attacking mid", "ST": "Striker"}
TM_GROUP = {"Goalkeeper": "GK", "Centre-Back": "CB", "Left-Back": "FB", "Right-Back": "FB",
            "Defensive Midfield": "CM", "Central Midfield": "CM", "Attacking Midfield": "AM",
            "Left Winger": "AM", "Right Winger": "AM", "Left Midfield": "AM", "Right Midfield": "AM",
            "Centre-Forward": "ST", "Second Striker": "ST"}
BROAD_GROUP = {"GK": "GK", "DEF": "CB", "MID": "CM", "FWD": "ST"}

# Sportmonks match columns summed into season totals
COUNTS = ["goals", "assists", "shots_total", "shots_on_target", "big_chances_missed", "big_chances_created",
          "key_passes", "chances_created", "passes", "accurate_passes", "long_balls", "long_balls_won",
          "total_crosses", "accurate_crosses", "passes_in_final_third", "through_balls", "backward_passes",
          "touches", "dribble_attempts", "successful_dribbles", "possession_lost", "dispossessed", "turnovers",
          "tackles", "tackles_won", "interceptions", "clearances", "blocked_shots", "ball_recoveries",
          "aerials_won", "aerials_lost", "aerials_total", "duels_won", "duels_lost", "total_duels", "dribbled_past",
          "errors_leading_to_shot", "errors_leading_to_goal", "fouls", "fouls_drawn", "offsides",
          "yellow_cards", "red_cards", "saves", "saves_inside_box", "goals_conceded", "good_high_claim", "punches",
          "penalties_saved", "penalties_scored", "penalties_missed", "penalties_won", "penalties_committed",
          "own_goals", "hit_woodwork", "man_of_the_match"]
FPL = {"expected_goals": "xg", "expected_assists": "xa", "expected_goal_involvements": "xgi",
       "fpl_bonus": "fpl_bonus", "fpl_bps": "fpl_bps", "fpl_points": "fpl_points"}

# stats on the percentile bars: (stat, category, lower is better, who it applies to)
# per90 = count per 90 minutes; the others are rates or averages worked out below
BARS = [
    ("goals_per90", "Shooting", False, "outfield"), ("shots_total_per90", "Shooting", False, "outfield"),
    ("shots_on_target_per90", "Shooting", False, "outfield"), ("shot_accuracy_pct", "Shooting", False, "outfield"),
    ("big_chances_missed_per90", "Shooting", True, "outfield"), ("xg_per90", "Shooting", False, "outfield"),
    ("assists_per90", "Passing", False, "outfield"), ("key_passes_per90", "Passing", False, "outfield"),
    ("chances_created_per90", "Passing", False, "outfield"), ("big_chances_created_per90", "Passing", False, "outfield"),
    ("xa_per90", "Passing", False, "outfield"), ("accurate_passes_per90", "Passing", False, "all"),
    ("pass_accuracy_pct", "Passing", False, "all"), ("long_balls_won_per90", "Passing", False, "all"),
    ("long_ball_accuracy_pct", "Passing", False, "all"), ("accurate_crosses_per90", "Passing", False, "outfield"),
    ("passes_in_final_third_per90", "Passing", False, "outfield"),
    ("touches_per90", "Possession", False, "outfield"), ("successful_dribbles_per90", "Possession", False, "outfield"),
    ("dribble_success_pct", "Possession", False, "outfield"), ("possession_lost_per90", "Possession", True, "outfield"),
    ("dispossessed_per90", "Possession", True, "outfield"),
    ("tackles_per90", "Defending", False, "outfield"), ("tackles_won_per90", "Defending", False, "outfield"),
    ("interceptions_per90", "Defending", False, "outfield"), ("clearances_per90", "Defending", False, "outfield"),
    ("blocked_shots_per90", "Defending", False, "outfield"), ("ball_recoveries_per90", "Defending", False, "outfield"),
    ("aerials_won_per90", "Defending", False, "outfield"), ("aerial_win_pct", "Defending", False, "outfield"),
    ("duel_win_pct", "Defending", False, "outfield"), ("dribbled_past_per90", "Defending", True, "outfield"),
    ("saves_per90", "Goalkeeping", False, "GK"), ("save_pct", "Goalkeeping", False, "GK"),
    ("saves_inside_box_per90", "Goalkeeping", False, "GK"), ("goals_conceded_per90", "Goalkeeping", True, "GK"),
    ("good_high_claim_per90", "Goalkeeping", False, "GK"), ("punches_per90", "Goalkeeping", False, "GK"),
    ("fouls_per90", "Discipline", True, "outfield"), ("yellow_cards_per90", "Discipline", True, "outfield"),
    ("rating", "Overall", False, "all"),
]
# a rate needs at least this many attempts to count, so 1 of 1 isn't "100%"
RATES = {"shot_accuracy_pct": ("shots_on_target", "shots_total", 10),
         "pass_accuracy_pct": ("accurate_passes", "passes", 100),
         "long_ball_accuracy_pct": ("long_balls_won", "long_balls", 20),
         "dribble_success_pct": ("successful_dribbles", "dribble_attempts", 10),
         "aerial_win_pct": ("aerials_won", "aerial_duels", 10),
         "duel_win_pct": ("duels_won", "total_duels", 20),
         "cross_accuracy_pct": ("accurate_crosses", "total_crosses", 10)}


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


# a start's spot in the formation -> position group, e.g. 4-2-3-1 row 4 = attacking mids, row 2 edges = full-backs
def formation_group(formation, field):
    try:
        rows = [1] + [int(x) for x in formation.split("-")]
        r, c = (int(x) for x in field.split(":"))
    except (AttributeError, ValueError):
        return None
    if r > len(rows) or c > rows[r - 1]:
        return None
    n, last, edge = rows[r - 1], len(rows), c in (1, rows[r - 1])
    if r == 1:
        return "GK"
    if r == 2:
        return "FB" if n >= 4 and edge else "CB"
    if r == last:
        return "AM" if n >= 3 and edge else "ST"
    if n == 5 and edge:
        return "FB"   # wing-backs in a five-man midfield
    if r == last - 1 and last - 2 >= 2:
        return "AM" if n <= 3 or edge else "CM"   # the line behind the strikers in 4-2-3-1, 4-1-4-1...
    return "AM" if n >= 4 and edge else "CM"


def position_groups(pm, eng):
    fx = pd.read_sql("SELECT sportmonks_fixture_id, home_formation, away_formation FROM sportmonks_fixtures", eng)
    starts = pm[pm["starter"]].merge(fx, on="sportmonks_fixture_id")
    starts["formation"] = starts["home_formation"].where(starts["home_away"] == "home", starts["away_formation"])
    starts["group"] = [formation_group(f, p) for f, p in zip(starts["formation"], starts["formation_field"])]
    from_formation = starts.dropna(subset=["group"]).groupby("player_id")["group"].agg(lambda x: x.mode().iloc[0])
    broad = pm.groupby("player_id")["position"].agg(lambda x: x.mode().iloc[0]).map(BROAD_GROUP)

    players = pd.read_sql("SELECT player_id, player_name, tm_sub_position FROM players", eng).set_index("player_id")
    out = pd.DataFrame(index=pm["player_id"].dropna().unique().astype(int))
    out["from_tm"] = players["tm_sub_position"].map(TM_GROUP).reindex(out.index)
    out["from_formation"] = from_formation.reindex(out.index)
    out["from_broad"] = broad.reindex(out.index)
    out["position_group"] = out["from_tm"].fillna(out["from_formation"]).fillna(out["from_broad"])
    out["position_source"] = (out["from_tm"].notna().map({True: "transfermarkt", False: None})
                              .fillna(out["from_formation"].notna().map({True: "formation", False: "broad position"})))
    out["player_name"] = players["player_name"].reindex(out.index)
    return out


def build(eng):
    pm = pd.read_sql(f"SELECT * FROM sportmonks_player_matches WHERE league = '{LEAGUE}' AND player_id IS NOT NULL", eng)
    pm["player_id"] = pm["player_id"].astype(int)
    to_name = team_map(set(pm["team"]))
    pm["club"] = pm["team"].map(to_name)
    pm["rating_x_min"] = pm["rating"] * pm["minutes_played"]
    pm["rated_min"] = pm["minutes_played"].where(pm["rating"].notna())

    # a season where most rows lack the stat has no totals at all, or lists would hold only a few one-match players
    pm[COUNTS] = pm[COUNTS].astype(float)
    pm[COUNTS] = pm[COUNTS].where(pm[COUNTS].notna().groupby(pm["season"]).transform("mean") >= 0.5)

    # club rows: totals per player, season, club (NULL when any of his matches lacks the stat)
    agg = {c: (c, lambda x: x.sum(skipna=False)) for c in COUNTS}
    clubs = pm.groupby(["player_id", "season", "club"]).agg(
        appearances=("sportmonks_fixture_id", "nunique"), starts=("starter", "sum"),
        minutes=("minutes_played", "sum"), rating_x_min=("rating_x_min", "sum"), rated_min=("rated_min", "sum"),
        first_match=("kickoff_utc", "min"), **agg).reset_index()

    # FPL season stats per club (team_name is the Transfermarkt full name)
    teams = pd.read_csv(TEAMS_FILE)
    fpl = pd.read_sql("SELECT player_id, season, team_name, yellow_cards AS fpl_yellow, red_cards AS fpl_red, "
                      + ", ".join(FPL) + " FROM player_season_stats", eng)
    fpl["club"] = fpl["team_name"].map(dict(zip(teams["team_name"], teams["matches_name"])))
    fpl = fpl.rename(columns=FPL).groupby(["player_id", "season", "club"])[
        [*FPL.values(), "fpl_yellow", "fpl_red"]].sum(min_count=1).reset_index()
    clubs = clubs.merge(fpl, on=["player_id", "season", "club"], how="left")
    # eight 2020-21 matches have no card events; FPL counted the cards for those players' seasons
    clubs["yellow_cards"] = clubs["yellow_cards"].fillna(clubs.pop("fpl_yellow"))
    clubs["red_cards"] = clubs["red_cards"].fillna(clubs.pop("fpl_red"))
    clubs["row_type"] = "club"

    # season-total rows for players at two clubs in a season
    moved = clubs.groupby(["player_id", "season"])["club"].transform("nunique") > 1
    sum_cols = ["appearances", "starts", "minutes", "rating_x_min", "rated_min"] + COUNTS + list(FPL.values())
    totals = clubs[moved].sort_values("first_match").groupby(["player_id", "season"]).agg(
        club=("club", lambda x: " -> ".join(x)), first_match=("first_match", "min"),
        **{c: (c, (lambda x: x.sum(skipna=False)) if c in COUNTS else (lambda x: x.sum(min_count=1)))
           for c in sum_cols}).reset_index()
    totals["row_type"] = "season_total"
    rows = pd.concat([clubs, totals], ignore_index=True)
    rows["is_season_view"] = (rows["row_type"] == "season_total") | ~rows.set_index(["player_id", "season"]).index.isin(
        totals.set_index(["player_id", "season"]).index)
    # main club = most minutes that season
    main = clubs.sort_values("minutes").groupby(["player_id", "season"])["club"].last().rename("main_club")
    rows = rows.merge(main.reset_index(), on=["player_id", "season"])

    # share of the club's possible minutes (the club's matches that season x 90)
    fx = pd.read_sql(f"SELECT season, home_team, away_team FROM sportmonks_fixtures WHERE league = '{LEAGUE}'", eng)
    games = pd.concat([fx[["season", "home_team"]].rename(columns={"home_team": "t"}),
                       fx[["season", "away_team"]].rename(columns={"away_team": "t"})])
    games["club"] = games["t"].map(to_name)
    games = games.groupby(["season", "club"]).size().rename("club_matches").reset_index()
    rows = rows.merge(games.rename(columns={"club": "main_club"}), on=["season", "main_club"], how="left")
    rows["minutes_share"] = rows["minutes"] / (rows["club_matches"] * 90)

    # averages, per 90 and rates
    rows["rating"] = (rows["rating_x_min"] / rows["rated_min"]).round(2)
    per90 = rows["minutes"] / 90
    derived = {f"{c}_per90": (rows[c] / per90).round(3) for c in COUNTS + ["xg", "xa", "xgi"]}
    # won + lost, because aerials_total is lower than that before 2026-27 and gave rates above 100%
    made = rows.assign(aerial_duels=rows["aerials_won"] + rows["aerials_lost"])
    for name, (num, den, min_den) in RATES.items():
        derived[name] = (100 * made[num] / made[den]).where(made[den] >= min_den).round(1)
    shots_faced = rows["saves"] + rows["goals_conceded"]
    derived["save_pct"] = (100 * rows["saves"] / shots_faced).where(shots_faced >= 10).round(1)
    rows = pd.concat([rows, pd.DataFrame(derived)], axis=1)

    # who, age, position, value
    who = pd.read_sql("SELECT p.player_id, p.player_name, p.known_as, COALESCE(p.birth_date, s.birth_date::date) AS birth_date "
                      "FROM players p LEFT JOIN (SELECT DISTINCT ON (player_id) player_id, birth_date FROM sportmonks_players "
                      "WHERE player_id IS NOT NULL ORDER BY player_id, birth_date) s USING (player_id)", eng)
    rows = rows.merge(who, on="player_id", how="left")
    season_start = pd.to_datetime(rows["season"].str[:4] + "-09-01")
    birth = pd.to_datetime(rows["birth_date"])
    rows["age"] = ((season_start - birth).dt.days / 365.25).round(1)
    groups = position_groups(pm, eng)
    rows = rows.merge(groups[["position_group", "position_source"]], left_on="player_id", right_index=True, how="left")

    values = pd.read_sql("SELECT player_id, season, MAX(market_value_end_of_season_eur) AS market_value_eur, "
                         "MAX(market_value_date) AS market_value_date FROM player_season_stats GROUP BY 1, 2", eng)
    values = values.sort_values("season")
    seasons = sorted(rows["season"].unique())
    prev = {s: seasons[i - 1] for i, s in enumerate(seasons) if i}
    last = values.assign(season=values["season"].map({v: k for k, v in prev.items()}))
    last = last.dropna(subset=["season"]).rename(columns={"market_value_eur": "prev_market_value_eur"})[
        ["player_id", "season", "prev_market_value_eur"]]
    rows = rows.merge(values, on=["player_id", "season"], how="left").merge(last, on=["player_id", "season"], how="left")
    rows["market_value_change_eur"] = rows["market_value_eur"] - rows["prev_market_value_eur"]

    # who gets ranked
    current = max(seasons)
    rows["ranked"] = rows["is_season_view"] & (
        ((rows["season"] != current) & (rows["minutes"] >= MIN_MINUTES)) |
        ((rows["season"] == current) & (rows["minutes_share"] >= CURRENT_SHARE)))

    front = ["player_id", "season", "player_name", "known_as", "club", "main_club", "row_type", "is_season_view",
             "ranked", "position_group", "position_source", "age", "birth_date", "appearances", "starts", "minutes",
             "minutes_share", "rating"]
    tail = ["market_value_eur", "market_value_date", "prev_market_value_eur", "market_value_change_eur"]
    stats = COUNTS + list(FPL.values()) + [f"{c}_per90" for c in COUNTS + ["xg", "xa", "xgi"]] + list(RATES) + ["save_pct"]
    rows = rows[front + stats + tail].sort_values(["season", "player_id", "row_type"]).reset_index(drop=True)
    return rows, groups


def percentiles(rows):
    view = rows[rows["ranked"]]
    out = []
    for stat, category, lower, applies in BARS:
        pool = view if applies == "all" else view[view["position_group"] == "GK"] if applies == "GK" \
            else view[view["position_group"] != "GK"]
        pool = pool.dropna(subset=[stat])
        if pool.empty:
            continue
        pct = pool.groupby(["season", "position_group"])[stat].rank(pct=True, ascending=not lower, method="average")
        out.append(pd.DataFrame({"player_id": pool["player_id"], "season": pool["season"],
                                 "position_group": pool["position_group"], "stat": stat, "category": category,
                                 "value": pool[stat], "percentile": (100 * pct).round(0).astype(int),
                                 "lower_is_better": lower,
                                 "group_size": pool.groupby(["season", "position_group"])[stat].transform("size")}))
    return pd.concat(out, ignore_index=True)


def checks(rows, eng):
    pm = pd.read_sql(f"SELECT player_id, season, SUM(minutes_played) m, SUM(goals) g, SUM(touches) t "
                     f"FROM sportmonks_player_matches WHERE league = '{LEAGUE}' AND player_id IS NOT NULL GROUP BY 1, 2", eng)
    v = rows[rows["is_season_view"]].merge(pm, on=["player_id", "season"])
    has = v["touches"].notna()
    print(f"season-view totals equal the match table: minutes {(v['minutes'] == v['m']).mean():.1%}, "
          f"goals {(v['goals'] == v['g']).mean():.1%}, touches {(v['touches'] == v['t'])[has].mean():.1%}")

    fpl = pd.read_sql("SELECT player_id, season, SUM(minutes) fm, SUM(goals) fg FROM player_season_stats GROUP BY 1, 2", eng)
    f = rows[rows["is_season_view"]].merge(fpl, on=["player_id", "season"])
    f = f[f["season"] != max(rows["season"])]   # FPL's current season can lag a gameweek
    # Sportmonks counts sub minutes a little higher than FPL, so allow 5% or 30 minutes
    close = (f["minutes"] - f["fm"]).abs() <= (0.05 * f["fm"]).clip(lower=30)
    print(f"agree with FPL: goals {(f['goals'] == f['fg']).mean():.1%}, minutes within 5%/30 min {close.mean():.1%}")
    worst = f.assign(diff=(f["goals"] - f["fg"]).abs()).sort_values("diff", ascending=False).head(5)
    print(worst[["player_name", "season", "club", "goals", "fg", "minutes", "fm"]].to_string(index=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    eng = engine()

    rows, groups = build(eng)
    pct = percentiles(rows)

    view = rows[rows["is_season_view"]]
    print(view.groupby("season").agg(players=("player_id", "size"), ranked=("ranked", "sum"),
                                     movers=("row_type", lambda x: (x == "season_total").sum())).to_string())
    print("\nposition groups:", groups["position_group"].value_counts().to_dict())
    print("placed by:", groups["position_source"].value_counts().to_dict())
    both = groups.dropna(subset=["from_tm", "from_formation"])
    print(f"formation-based group agrees with Transfermarkt for {(both['from_tm'] == both['from_formation']).mean():.0%} "
          f"of the {len(both)} players that have both")
    checks(rows, eng)

    # sense check: top 3 per stat in 2025-26
    for stat, grp in [("shots_total_per90", "ST"), ("aerials_won_per90", "CB"), ("saves_per90", "GK"),
                      ("key_passes_per90", "AM"), ("pass_accuracy_pct", "CM")]:
        top = pct[(pct["season"] == "2025-26") & (pct["stat"] == stat) & (pct["position_group"] == grp)]
        top = top.merge(rows[["player_id", "season", "player_name"]].drop_duplicates(), on=["player_id", "season"])
        print(f"top {stat} ({grp}, 2025-26):", ", ".join(f"{n} {v}" for n, v in
                                                      top.nlargest(3, "value")[["player_name", "value"]].values))

    print(f"\nplayer_seasons rows: {len(rows):,}   percentile rows: {len(pct):,}")
    if args.dry_run:
        print("dry run: nothing written")
        return
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    groups[groups["position_source"] != "transfermarkt"].sort_values("position_group").to_csv(REPORT_FILE)
    with eng.begin() as conn:
        rows.to_sql("player_seasons", conn, if_exists="replace", index=False, chunksize=5000)
        pct.to_sql("player_season_percentiles", conn, if_exists="replace", index=False, chunksize=5000)
        create_indexes(conn, ["player_season_percentiles"])
    print(f"saved player_seasons, player_season_percentiles and {REPORT_FILE.relative_to(PROJECT_DIR)}")


if __name__ == "__main__":
    main()
