# Score the match predictor on games it never saw, for the site's Track record page.
# Backtest: for each season from 2023-24, the frozen model (Predict_matches.py: 12 diff_ form columns + diff_elo,
# depth 5, leaf 5) is trained on every earlier season only and predicts that season's played matches.
# Live: every finished match that had a stored prediction is graded with the latest run made before kickoff.
# Bookmaker odds (margin removed) and the training seasons' base rates are stored beside each match as yardsticks;
# they are never model inputs.
# Pre-season table: before each season's first game, every fixture is predicted from what was known then (form and
# Elo at the end of the previous season; promoted clubs get Form_and_features' promoted priors and Elo.py's promoted
# start), and expected points (3 x win + 1 x draw) are summed into a predicted table, set beside the actual one.
# Replaces match_prediction_scores and preseason_tables on each run. Run after Predict_matches.py.
# --dry-run scores and prints only.

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent))
import Form_and_features as ff  # noqa: E402
import Predict_matches as pm  # noqa: E402
from Predict_matches import DEPTH, FEATURES, LABELS, LEAF, MODEL_NAME  # noqa: E402

FIRST_TEST = "2023-24"
TABLE = "match_prediction_scores"
TABLES = "preseason_tables"
ODDS = ["odds_home", "odds_draw", "odds_away"]
PROBS = ["prob_home", "prob_draw", "prob_away"]
BOOK = ["book_home", "book_draw", "book_away"]
BASE = ["base_home", "base_draw", "base_away"]


def load(eng):
    df = pd.read_sql("""
        SELECT f.*, e.diff_elo, m.odds_home, m.odds_draw, m.odds_away
        FROM form_features f
        JOIN elo_ratings e USING (match_id)
        JOIN matches m USING (match_id)
        ORDER BY f.match_date, f.match_id
    """, eng)
    df["match_date"] = pd.to_datetime(df["match_date"])
    df[ODDS] = df[ODDS].astype(float)
    return df


# the same forest Predict_matches.train() fits; trained on all earlier matches, as the notebook's final test was
def fit(train):
    assert not set(ODDS) & set(FEATURES), "odds must never be inputs"
    model = RandomForestClassifier(n_estimators=500, max_depth=DEPTH, min_samples_leaf=LEAF,
                                   max_features="sqrt", random_state=0, n_jobs=-1)
    return model.fit(train[FEATURES], train["result"])


def probs(model, x):
    order = [list(model.classes_).index(c) for c in LABELS]
    return model.predict_proba(x[FEATURES])[:, order]


# 1/odds scaled to add up to 1 (removes the bookmaker's margin); missing odds stay missing
def book(d):
    raw = 1 / d[ODDS].to_numpy()
    return raw / raw.sum(axis=1, keepdims=True)


def backtest(df):
    seasons = sorted(s for s in df["season"].unique() if s >= FIRST_TEST)
    out = []
    for season in seasons:
        train, test = df[df["season"] < season], df[df["season"] == season].copy()
        test[PROBS] = probs(fit(train), test)
        test[BOOK] = book(test)
        test[BASE] = train["result"].value_counts(normalize=True).reindex(LABELS).to_numpy()
        out.append(test.assign(kind="backtest", run_at=pd.NaT))
    return pd.concat(out, ignore_index=True)


# each club's points, goal difference and position from played matches (points, then goal difference, then goals)
def standings(m):
    home = m.assign(team=m.home_team, gf=m.home_goals, ga=m.away_goals, pts=m.result.map({"H": 3, "D": 1, "A": 0}))
    away = m.assign(team=m.away_team, gf=m.away_goals, ga=m.home_goals, pts=m.result.map({"A": 3, "D": 1, "H": 0}))
    t = pd.concat([home, away]).groupby("team").agg(played=("pts", "size"), points=("pts", "sum"), gf=("gf", "sum"), ga=("ga", "sum"))
    t["gd"] = t.gf - t.ga
    t = t.sort_values(["points", "gd", "gf"], ascending=False)
    t["position"] = np.arange(1, len(t) + 1)
    return t


# season-start Elo: each club's rating before its first game of the season (already pulled for the summer)
def start_elo(elo, season):
    e = elo[elo["season"] == season].sort_values(["match_date", "match_id"])
    long = pd.concat([e[["home_team", "home_elo"]].set_axis(["team", "elo"], axis=1),
                      e[["away_team", "away_elo"]].set_axis(["team", "elo"], axis=1)], ignore_index=True)
    return long.groupby("team", sort=False)["elo"].first()


def preseason(df, eng):
    m, _, elo, sched = pm.load(eng)
    elo = elo.drop(columns="season", errors="ignore").merge(m[["match_id", "season"]], on="match_id")
    current = m["season"].max()
    out = []
    for season in sorted(s for s in m["season"].unique() if s >= FIRST_TEST):
        before = m[m["season"] < season]
        if season == current:
            # this season's full fixture list, played or not, from FPL
            fx = sched[sched["season"] == season][["fpl_fixture_id", "kickoff_utc", "home_team", "away_team"]]
        else:
            done = m[m["season"] == season]
            fx = pd.DataFrame({"fpl_fixture_id": done["match_id"].to_numpy(), "home_team": done["home_team"].to_numpy(),
                               "away_team": done["away_team"].to_numpy(),
                               "kickoff_utc": pd.to_datetime(done["match_date"]).dt.tz_localize("UTC").to_numpy()})
        fx = fx.assign(season=season).sort_values(["kickoff_utc", "home_team"]).reset_index(drop=True)
        assert len(fx) == 380, f"{season}: {len(fx)} fixtures"
        # every fixture is treated as the club's next game after last season: nothing from this season is known
        x = pm.fixture_form(before, fx)
        ratings = start_elo(elo, season)
        x["diff_elo"] = x["home_team"].map(ratings).to_numpy() - x["away_team"].map(ratings).to_numpy()
        assert x[FEATURES].notna().all().all(), f"{season}: missing pre-season inputs"
        p = probs(fit(df[df["season"] < season]), x)
        exp = pd.concat([pd.Series(3 * p[:, 0] + p[:, 1], index=x["home_team"]),
                         pd.Series(3 * p[:, 2] + p[:, 1], index=x["away_team"])]).groupby(level=0).sum()
        t = exp.rename("predicted_points").sort_values(ascending=False).to_frame()
        t["predicted_position"] = np.arange(1, len(t) + 1)
        t = t.join(standings(m[m["season"] == season]), how="left")
        out.append(t.reset_index(names="team").assign(season=season, complete=season != current))
    return pd.concat(out, ignore_index=True)


# stored live predictions for matches now played: the latest run before kickoff
def live(eng, df):
    with eng.connect() as conn:
        if not conn.execute(text("SELECT to_regclass('match_predictions')")).scalar():
            return pd.DataFrame()
    p = pd.read_sql("""
        SELECT DISTINCT ON (season, home_team, away_team) season, home_team, away_team, kickoff_utc, run_at,
               prob_home, prob_draw, prob_away
        FROM match_predictions
        WHERE run_at < kickoff_utc
        ORDER BY season, home_team, away_team, run_at DESC
    """, eng)
    played = p.merge(df.drop(columns=PROBS, errors="ignore"), on=["season", "home_team", "away_team"])
    if played.empty:
        return played
    played[BOOK] = book(played)
    for season, part in played.groupby("season"):
        base = df[df["season"] < season]["result"].value_counts(normalize=True).reindex(LABELS).to_numpy()
        played.loc[part.index, BASE] = base
    return played.assign(kind="live")


def log_loss(d, cols):
    idx = d["result"].map({c: i for i, c in enumerate(LABELS)}).to_numpy()
    p = d[cols].to_numpy()[np.arange(len(d)), idx]
    return -np.log(np.clip(p, 1e-15, 1)).mean()


def right(d, cols):
    return (np.array(LABELS)[d[cols].to_numpy().argmax(axis=1)] == d["result"]).mean()


def summary(scores):
    rows = []
    for (kind, season), d in scores.groupby(["kind", "season"]):
        odds = d.dropna(subset=BOOK)
        rows.append({"kind": kind, "season": season, "matches": len(d),
                     "genie_right": right(d, PROBS), "genie_ll": log_loss(d, PROBS),
                     "book_right": right(odds, BOOK), "book_ll": log_loss(odds, BOOK),
                     "base_ll": log_loss(d, BASE), "home_right": (d["result"] == "H").mean()})
    return pd.DataFrame(rows)


def checks(df, scores):
    print("\nChecks")
    assert scores[PROBS].notna().all().all() and np.allclose(scores[PROBS].sum(axis=1), 1)
    print("  probabilities add up to 1 for every graded match")
    bt = scores[scores["kind"] == "backtest"]
    played = df[df["season"] >= FIRST_TEST].groupby("season").size()
    assert bt.groupby("season").size().equals(played), "a played match is missing from the backtest"
    print(f"  backtest covers every played match from {FIRST_TEST}: {len(bt)}")
    lv = scores[scores["kind"] == "live"]
    assert (lv["run_at"] < lv["kickoff_utc"]).all() if len(lv) else True
    print(f"  live calls graded: {len(lv)}, all made before kickoff")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="score and print without writing to the database")
    args = ap.parse_args()

    eng = ff.engine()
    df = load(eng)
    scores = pd.concat([backtest(df), live(eng, df)], ignore_index=True)
    checks(df, scores)
    print("\n" + summary(scores).round(3).to_string(index=False))
    tables = preseason(df, eng)
    for season, t in tables.groupby("season"):
        miss = (t.predicted_position - t.position).abs()
        top6 = len(set(t.nsmallest(6, "predicted_position").team) & set(t.nsmallest(6, "position").team))
        print(f"\n{season}: average miss {miss.mean():.1f} places, top six {top6}/6, champions "
              f"predicted {t.loc[t.predicted_position.idxmin(), 'team']}, actual {t.loc[t.position.idxmin(), 'team']}")
    print(tables[tables.season == tables.season.min()].sort_values("predicted_position")
          [["team", "predicted_points", "predicted_position", "points", "position"]].round(1).to_string(index=False))

    out = scores[["kind", "season", "match_id", "match_date", "home_team", "away_team", "result", "run_at",
                  *PROBS, *BOOK, *BASE]].assign(model_name=MODEL_NAME)
    out[PROBS + BOOK + BASE] = out[PROBS + BOOK + BASE].astype(float).round(4)
    if args.dry_run:
        return
    with eng.begin() as conn:
        out.to_sql(TABLE, conn, if_exists="replace", index=False)
        tables.assign(predicted_points=tables.predicted_points.round(1)).to_sql(TABLES, conn, if_exists="replace", index=False)
    print(f"\nSaved {len(out)} rows to {TABLE} and {len(tables)} to {TABLES}")


if __name__ == "__main__":
    main()
