# Build pre-match team form features from the matches table into form_features.
# Every feature only uses games played before the match it describes.
# Re-running replaces the table. --dry-run builds and checks without writing.

import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent

FORM_WINDOW = 5
LONG_WINDOW = 38
MIN_GAMES = 5    # teams with unknown history need this many games before we trust their averages
REST_CAP = 14    # anything longer than two weeks counts as fully rested

# promoted in 2020-21; the data starts that season so it can't tell us this itself
PROMOTED_2020_21 = {"Leeds", "West Brom", "Fulham"}

# readable column names for the saved table
NAMES = {
    "form_pts": "last5_points",
    "form_gf": "last5_goals_scored",
    "form_ga": "last5_goals_conceded",
    "form_gd": "last5_goal_diff",
    "form_sotf": "last5_shots_on_target",
    "form_sota": "last5_shots_on_target_conceded",
    "venue_pts": "last5_venue_points",
    "venue_gf": "last5_venue_goals_scored",
    "venue_ga": "last5_venue_goals_conceded",
    "long_pts": "last38_points",
    "long_gd": "last38_goal_diff",
    "rest_days": "days_rested",
}

FORM_STATS = ["pts", "gf", "ga", "gd", "sotf", "sota"]
VENUE_STATS = ["pts", "gf", "ga"]
LONG_STATS = ["pts", "gd"]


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

# two rows per match, one from each team's point of view
def to_team_games(m):
    def side(team, opp, gf, ga, sotf, sota, venue, win):
        return pd.DataFrame({
            "match_id": m["match_id"], "season": m["season"], "match_date": m["match_date"],
            "team": m[team], "opponent": m[opp], "venue": venue,
            "gf": m[gf], "ga": m[ga], "sotf": m[sotf], "sota": m[sota],
            "pts": np.select([m["result"] == win, m["result"] == "D"], [3, 1], 0),
        })

    tg = pd.concat([
        side("home_team", "away_team", "home_goals", "away_goals",
             "home_shots_on_target", "away_shots_on_target", "home", "H"),
        side("away_team", "home_team", "away_goals", "home_goals",
             "away_shots_on_target", "home_shots_on_target", "away", "A"),
    ], ignore_index=True)
    tg["gd"] = tg["gf"] - tg["ga"]
    # step 2: each team's games in date order
    return tg.sort_values(["team", "match_date", "match_id"]).reset_index(drop=True)

#unbroken run of PL seasons; history resets when a team comes back up
def add_stints(tg):
    seasons = sorted(tg["season"].unique())
    present = tg.groupby("team")["season"].apply(set)
    rows = []
    for team, played in present.items():
        stint, start, prev = 0, None, None
        for s in seasons:
            if s not in played:
                prev = None
                continue
            if prev is None:
                stint += 1
                start = s
            rows.append((team, s, stint, start))
            prev = s
    stints = pd.DataFrame(rows, columns=["team", "season", "stint", "stint_start"])
    tg = tg.merge(stints, on=["team", "season"])

    first = seasons[0]
    is_promoted = (tg["stint_start"] != first) | tg["team"].isin(PROMOTED_2020_21)
    tg["start_type"] = np.where(is_promoted, "promoted", "unknown")
    return tg.sort_values(["team", "match_date", "match_id"]).reset_index(drop=True)

#per-game averages of promoted teams in their first season, using earlier seasons only
def promoted_priors(tg):
    first_season = tg[(tg["start_type"] == "promoted") & (tg["season"] == tg["stint_start"])]
    seasons = sorted(tg["season"].unique())
    overall, by_venue = {}, {}
    for s in seasons:
        past = first_season[first_season["season"] < s]
        if past.empty:
            continue
        overall[s] = past[FORM_STATS].mean()
        by_venue[s] = past.groupby("venue")[VENUE_STATS].mean()
    return overall, by_venue

# average of the previous `window` games, never including this one
def rolling_before(tg, keys, col, window, prior):
    grouped = tg.groupby(keys)[col]
    total = grouped.transform(lambda x: x.shift(1).rolling(window, min_periods=1).sum()).fillna(0)
    played = grouped.transform(lambda x: x.shift(1).rolling(window, min_periods=1).count()).fillna(0)

    # promoted teams: missing games are filled with the promoted-team prior
    padded = (total + (window - played) * prior) / window
    # unknown history (2020-21 starters): plain average once there are enough games
    plain = (total / played.replace(0, np.nan)).where(played >= min(window, MIN_GAMES))
    return padded.where(prior.notna(), plain)


def add_form(tg, overall, by_venue):
    stint = ["team", "stint"]
    promoted_start = (tg["start_type"] == "promoted").to_numpy()

    def prior_for(stat, venue=None):
        vals = []
        for start, v, promo in zip(tg["stint_start"], tg["venue"], promoted_start):
            if not promo or start not in overall:
                vals.append(np.nan)
            elif venue:
                vals.append(by_venue[start].loc[v, stat])
            else:
                vals.append(overall[start][stat])
        return pd.Series(vals, index=tg.index)

    for stat in FORM_STATS:
        tg[f"form_{stat}"] = rolling_before(tg, stint, stat, FORM_WINDOW, prior_for(stat))
    # step 4: home form for home games, away form for away games
    for stat in VENUE_STATS:
        tg[f"venue_{stat}"] = rolling_before(tg, stint + ["venue"], stat, FORM_WINDOW, prior_for(stat, venue=True))
    # step 5: longer-term strength, carried across seasons within a stint
    for stat in LONG_STATS:
        tg[f"long_{stat}"] = rolling_before(tg, stint, stat, LONG_WINDOW, prior_for(stat))

    # step 6: days since the team's previous league game
    rest = tg.groupby("team")["match_date"].diff().dt.days
    tg["rest_days"] = rest.clip(upper=REST_CAP).fillna(REST_CAP)
    return tg


def to_match_rows(m, tg):
    # step 8: home and away features side by side, plus differences
    feats = [c for c in tg.columns if c.startswith(("form_", "venue_", "long_"))] + ["rest_days"]
    home = tg[tg["venue"] == "home"].set_index("match_id")[feats].add_prefix("home_")
    away = tg[tg["venue"] == "away"].set_index("match_id")[feats].add_prefix("away_")

    out = m[["match_id", "season", "match_date", "home_team", "away_team"]].set_index("match_id")
    out = out.join(home).join(away)
    for f in feats:
        out[f"diff_{f}"] = out[f"home_{f}"] - out[f"away_{f}"]

    feature_cols = [c for c in out.columns if c.startswith(("home_", "away_", "diff_")) and c not in ("home_team", "away_team")]
    out["has_enough_history"] = out[feature_cols].notna().all(axis=1)
    out = out.join(m.set_index("match_id")[["home_goals", "away_goals", "result"]])
    out = out.rename(columns={f"{side}_{old}": f"{side}_{new}"
                              for old, new in NAMES.items() for side in ("home", "away", "diff")})
    return out.reset_index().sort_values(["match_date", "match_id"]).reset_index(drop=True)


def checks(m, tg, features):
    # step 10
    print("\nChecks")
    assert len(features) == len(m), "row count differs from matches"
    print(f"  rows: {len(features)} features vs {len(m)} matches")

    dupes = tg.duplicated(["team", "match_date"]).sum()
    assert dupes == 0, "a team plays twice on one day"
    print("  no team plays twice on the same day, so 'previous games' always means earlier dates")

    # recompute form the slow obvious way for random rows and compare
    rng = np.random.default_rng(0)
    sample = tg[tg["start_type"] == "unknown"].dropna(subset=["form_pts"])
    sample = sample.iloc[rng.choice(len(sample), 300, replace=False)]
    for _, r in sample.iterrows():
        past = tg[(tg["team"] == r["team"]) & (tg["stint"] == r["stint"]) & (tg["match_date"] < r["match_date"])]
        last5 = past.tail(FORM_WINDOW)
        assert np.isclose(last5["pts"].mean(), r["form_pts"]), (r["team"], r["match_date"])
        assert np.isclose(last5["sotf"].mean(), r["form_sotf"])
    print("  300 random rows recomputed from strictly earlier games: all match")

    # if the current game leaked in, form would line up with this game's result much too well
    corr_now = tg[["form_pts", "pts"]].corr().iloc[0, 1]
    print(f"  correlation of form with this game's points: {corr_now:.2f} (low is expected)")

    usable = features["has_enough_history"]
    print(f"  usable rows: {usable.sum()} of {len(features)}; left out: {(~usable).sum()} "
          f"(all from {features.loc[~usable, 'season'].unique().tolist()})")


def spot_check(tg, team="Arsenal", season="2026-27"):
    cols = ["match_date", "opponent", "venue", "gf", "ga", "pts", "form_pts", "form_gf", "form_sotf", "rest_days"]
    games = tg[tg["team"] == team].reset_index(drop=True)
    start = games.index[games["season"] == season][0]
    print(f"\nSpot check: {team}, last 5 games of the previous season then the start of {season}")
    print(games.loc[start - 5:start + 5, cols].round(2).to_string(index=False))


def promoted_check(tg, overall, season="2026-27"):
    promoted = tg[(tg["season"] == season) & (tg["stint_start"] == season)]["team"].unique()
    print(f"\nPromoted in {season}: {list(promoted)}. Prior points per game: {overall[season]['pts']:.2f}")
    first = tg[tg["team"].isin(promoted) & (tg["season"] == season)].groupby("team").head(2)
    print(first[["team", "match_date", "pts", "form_pts", "long_pts"]].round(2).to_string(index=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="build and check without writing to the database")
    args = parser.parse_args()

    eng = engine()
    m = pd.read_sql("SELECT * FROM matches ORDER BY match_date, match_id", eng)
    m["match_date"] = pd.to_datetime(m["match_date"])

    tg = add_stints(to_team_games(m))
    overall, by_venue = promoted_priors(tg)
    tg = add_form(tg, overall, by_venue)
    features = to_match_rows(m, tg)

    checks(m, tg, features)
    spot_check(tg)
    promoted_check(tg, overall)

    if not args.dry_run:
        # step 9
        with eng.begin() as conn:
            features.to_sql("form_features", conn, if_exists="replace", index=False)
        print(f"\nSaved {len(features)} rows, {features.shape[1]} columns to form_features")


if __name__ == "__main__":
    main()
