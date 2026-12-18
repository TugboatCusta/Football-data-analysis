# Predict home/draw/away chances for every unplayed fixture in season_schedule and save them to match_predictions.
# Model: the random forest picked by season-by-season testing (12 diff_ form columns + diff_elo, depth 5, leaf 5),
# retrained on every finished match each run.
# Form features come from the same code as Form_and_features.py; each fixture is treated as the team's next game.
# Elo is each team's rating after its latest match.
# Each run is added to the table with its own run time, so older predictions are kept for checking later.
# Run order: Data-to-PostgreSQL.py, Form_and_features.py, Elo.py, Load_fpl_fixtures.py, then this.
# --dry-run predicts and prints without writing to the database.

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent))
import Form_and_features as ff  # noqa: E402

MODEL_NAME = "random_forest_elo_v1"
FEATURES = [f"diff_{c}" for c in ff.NAMES.values()] + ["diff_elo"]
DEPTH, LEAF = 5, 5
FOREST = dict(n_estimators=500, max_depth=DEPTH, min_samples_leaf=LEAF,
              max_features="sqrt", random_state=0, n_jobs=-1)
LABELS = ["H", "D", "A"]


def load(eng):
    m = pd.read_sql("SELECT * FROM matches ORDER BY match_date, match_id", eng)
    m["match_date"] = pd.to_datetime(m["match_date"])
    form = pd.read_sql("SELECT * FROM form_features ORDER BY match_date, match_id", eng)
    elo = pd.read_sql("SELECT * FROM elo_ratings ORDER BY match_date, match_id", eng)
    form["match_date"] = pd.to_datetime(form["match_date"])
    elo["match_date"] = pd.to_datetime(elo["match_date"])
    sched = pd.read_sql("SELECT * FROM season_schedule", eng)
    sched["kickoff_utc"] = pd.to_datetime(sched["kickoff_utc"], utc=True)
    return m, form, elo, sched


# fixtures in the schedule that are not in the matches table yet
def upcoming_fixtures(m, sched):
    played = set(zip(m["season"], m["home_team"], m["away_team"]))
    is_played = [k in played for k in zip(sched["season"], sched["home_team"], sched["away_team"])]
    todo = sched[~np.array(is_played)].copy()

    # finished or in progress on FPL but not loaded into matches yet: skip, the result is (nearly) known
    not_loaded = todo[todo["started"].astype(bool)]
    if len(not_loaded):
        print(f"Skipping {len(not_loaded)} started/finished matches missing from the matches table "
              "(re-run Data-to-PostgreSQL.py when the CSV updates):")
        print(not_loaded[["kickoff_utc", "home_team", "away_team"]].to_string(index=False))
    todo = todo[~todo["started"].astype(bool)]
    return todo.sort_values(["kickoff_utc", "home_team"], na_position="last").reset_index(drop=True)


# split fixtures into groups where no team appears twice, so each fixture is that team's next game
def batches(todo):
    groups = []
    for i, r in todo.iterrows():
        for g in groups:
            if r.home_team not in g["teams"] and r.away_team not in g["teams"]:
                g["rows"].append(i)
                g["teams"] |= {r.home_team, r.away_team}
                break
        else:
            groups.append({"rows": [i], "teams": {r.home_team, r.away_team}})
    return [g["rows"] for g in groups]


# Form_and_features steps, with unplayed fixtures added as games that have no stats
def build_form(m, extra=None):
    games = m if extra is None else pd.concat([m, extra], ignore_index=True)
    tg = ff.to_team_games(games)
    if extra is not None:
        tg.loc[tg["match_id"].isin(extra["match_id"]), "pts"] = np.nan
    tg = ff.add_stints(tg)
    overall, by_venue = ff.promoted_priors(tg)
    tg = ff.add_form(tg, overall, by_venue)
    return ff.to_match_rows(games, tg)


def fixture_form(m, todo):
    last_played = m["match_date"].max()
    # a postponed match with no date yet gets the day after the latest result
    dates = todo["kickoff_utc"].dt.tz_convert(None).dt.normalize().fillna(last_played + pd.Timedelta(days=1))
    extra = pd.DataFrame({
        "match_id": -todo["fpl_fixture_id"].to_numpy(),
        "season": todo["season"], "match_date": dates,
        "home_team": todo["home_team"], "away_team": todo["away_team"],
    })
    rows = []
    for idx in batches(todo):
        feats = build_form(m, extra.loc[idx])
        rows.append(feats[feats["match_id"] < 0])
    out = pd.concat(rows, ignore_index=True)

    # days rested counts from the team's previous fixture, played or still to come
    out = out.set_index("match_id").loc[extra["match_id"]].reset_index()
    for side in ("home", "away"):
        out[f"{side}_days_rested"] = [days_rested(m, extra, r.match_id, getattr(r, f"{side}_team")) for r in out.itertuples()]
    out["diff_days_rested"] = out["home_days_rested"] - out["away_days_rested"]
    return out


def days_rested(m, extra, match_id, team):
    me = extra[extra["match_id"] == match_id].iloc[0]
    if pd.isna(me["match_date"]):
        return ff.REST_CAP
    before = pd.concat([
        m.loc[(m["home_team"] == team) | (m["away_team"] == team), "match_date"],
        extra.loc[((extra["home_team"] == team) | (extra["away_team"] == team)) & (extra["match_date"] < me["match_date"]), "match_date"],
    ])
    before = before[before < me["match_date"]]
    if before.empty:
        return ff.REST_CAP
    return min((me["match_date"] - before.max()).days, ff.REST_CAP)


# each team's rating after its latest match
def current_elo(elo):
    long = pd.concat([
        elo[["match_date", "match_id", "home_team", "home_elo_after"]].set_axis(["date", "id", "team", "elo"], axis=1),
        elo[["match_date", "match_id", "away_team", "away_elo_after"]].set_axis(["date", "id", "team", "elo"], axis=1),
    ])
    return long.sort_values(["date", "id"]).groupby("team")["elo"].last()


def train(form, elo):
    data = form[form["has_enough_history"].astype(bool)].merge(elo[["match_id", "diff_elo"]], on="match_id")
    model = RandomForestClassifier(**FOREST)
    model.fit(data[FEATURES], data["result"])
    return model, data


def checks(m, form, todo, fx):
    print("\nChecks")
    # same code path as Form_and_features.py, so played matches must come out identical
    again = build_form(m).set_index("match_id")
    saved = form.set_index("match_id")
    cols = [c for c in FEATURES if c != "diff_elo"]
    diff = (again.loc[saved.index, cols] - saved[cols]).abs().max().max()
    print(f"  form rebuilt here vs form_features table, largest difference: {diff:.2e}")
    assert diff < 1e-9, "form features differ from form_features"

    assert len(fx) == len(todo), "lost a fixture"
    assert fx[FEATURES].notna().all().all(), "missing feature values"
    print(f"  {len(fx)} fixtures, all features filled")
    assert np.allclose(fx[["prob_home", "prob_draw", "prob_away"]].sum(axis=1), 1)
    print("  probabilities add up to 1 for every fixture")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="predict and print without writing to the database")
    args = parser.parse_args()

    run(ff.engine(), args.dry_run)


def run(eng, dry_run=False):
    m, form, elo, sched = load(eng)
    todo = upcoming_fixtures(m, sched)
    if todo.empty:
        if not sched.empty and sched["finished"].notna().all() and sched["finished"].all():
            print("Season complete. No fixtures to predict.")
            return
        sys.exit("No unplayed fixtures in season_schedule.")
    print(f"Unplayed fixtures to predict: {len(todo)}")

    model, data = train(form, elo)
    print(f"Trained on {len(data)} matches up to {data['match_date'].max():%Y-%m-%d}")

    fx = fixture_form(m, todo)
    ratings = current_elo(elo)
    fx["home_elo"] = fx["home_team"].map(ratings)
    fx["away_elo"] = fx["away_team"].map(ratings)
    fx["diff_elo"] = fx["home_elo"] - fx["away_elo"]

    order = [list(model.classes_).index(c) for c in LABELS]
    probs = model.predict_proba(fx[FEATURES])[:, order]
    fx["prob_home"], fx["prob_draw"], fx["prob_away"] = probs.T
    fx["predicted_result"] = np.array(LABELS)[probs.argmax(axis=1)]

    checks(m, form, todo, fx)

    out = pd.DataFrame({
        "run_at": datetime.now(timezone.utc),
        "fpl_fixture_id": todo["fpl_fixture_id"].to_numpy(),
        "season": todo["season"].to_numpy(),
        "gameweek": todo["gameweek"].astype("Int64").to_numpy(),
        "kickoff_utc": todo["kickoff_utc"].to_numpy(),
        "home_team": fx["home_team"], "away_team": fx["away_team"],
        "home_elo": fx["home_elo"].round(1), "away_elo": fx["away_elo"].round(1),
        "prob_home": fx["prob_home"].round(4), "prob_draw": fx["prob_draw"].round(4), "prob_away": fx["prob_away"].round(4),
        "predicted_result": fx["predicted_result"],
        "model_name": MODEL_NAME,
        "trained_on_matches": len(data),
        "trained_up_to": data["match_date"].max(),
    })
    assert (out["home_team"].to_numpy() == todo["home_team"].to_numpy()).all()

    nxt = out["gameweek"].dropna().min()
    show = out[out["gameweek"] == nxt] if pd.notna(nxt) else out.head(10)
    print(f"\nNext gameweek ({nxt}):" if pd.notna(nxt) else "\nFirst 10 fixtures:")
    print(show[["kickoff_utc", "home_team", "away_team", "prob_home", "prob_draw", "prob_away", "predicted_result"]]
          .to_string(index=False))
    print("\nPredicted results across all unplayed fixtures:", out["predicted_result"].value_counts().to_dict())

    if not dry_run:
        with eng.begin() as conn:
            out.to_sql("match_predictions", conn, if_exists="append", index=False)
            # the API reads the latest run, so keep that lookup fast as runs pile up
            conn.execute(text("CREATE INDEX IF NOT EXISTS match_predictions_run_at ON match_predictions (run_at)"))
        print(f"\nAdded {len(out)} rows to match_predictions (run_at {out['run_at'].iloc[0]:%Y-%m-%d %H:%M} UTC)")


if __name__ == "__main__":
    main()
