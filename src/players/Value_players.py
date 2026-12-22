# Player values (hybrid valuation plan, Phase 6): this season's forecasts plus the held-out backtest, appended as a
# new run so older runs stay for rollback.
# 1. Rerun the held-out evaluation (valuation_hybrid.py): blend weights and ranges come from it, and its label gate
#    decides whether performance labels (above/below his price) are written at all.
# 2. Refit A Ridge, A CatBoost and B Ridge on every price published so far, with the settings tuned for this season,
#    and forecast every eligible player as of the day after the latest data.
# Writes player_value_predictions (kind 'current' and 'backtest') and player_value_model_runs.
# --dry-run prints without writing.

import argparse
import json
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import text

import valuation_data as vd
import valuation_hybrid as vh
import valuation_models as vm
from Build_player_seasons import GROUPS as POSITION_NAMES, engine

RISING_AGE, RISING_MINUTES, LATE_CAREER = 23, 900, 31
# performance labels only from 450 minutes this season below that there's too little football
LABEL_MINUTES = 450

# the Genie's football value is a Ridge fit on standardised inputs, so it splits exactly into one effect per input,
# measured from the average training row; the profile shows them grouped into parts of the game
PARTS = {
    "Attacking": ["goals90", "assists90", "shots_total90", "shots_on_target90", "key_passes90", "big_chances_created90",
                  "successful_dribbles90", "xg90", "xa90", "bonus90", "pct_goals90", "pct_assists90", "pct_key_passes90"],
    "Defending": ["tackles_won90", "interceptions90", "clearances90", "duels_won90", "aerials_won90",
                  "ball_recoveries90", "clean_sheets90", "pct_interceptions90", "pct_duels_won90"],
    "Goalkeeping": ["saves90", "pct_saves90"],
    "Match ratings": ["rating", "rating_sd", "previous_rating", "pct_rating"],
    "Playing time and role": ["share", "start_share", "minutes_k", "captain_share", "previous_share"],
    "Age and experience": ["age", "age_sq", "young", "older", "experience"],
    "Club strength": ["elo", "ppg"],
    "Market level": ["market_level"],
}
NAMES = {
    "goals90": "goals", "assists90": "assists", "shots_total90": "shots", "shots_on_target90": "shots on target",
    "key_passes90": "key passes", "big_chances_created90": "big chances created", "successful_dribbles90": "dribbles",
    "xg90": "expected goals", "xa90": "expected assists", "bonus90": "FPL bonus points", "pct_goals90": "goals rank",
    "pct_assists90": "assists rank", "pct_key_passes90": "key passes rank", "tackles_won90": "tackles won",
    "interceptions90": "interceptions", "clearances90": "clearances", "duels_won90": "duels won",
    "aerials_won90": "aerials won", "ball_recoveries90": "ball recoveries", "clean_sheets90": "clean sheets",
    "pct_interceptions90": "interceptions rank", "pct_duels_won90": "duels rank", "saves90": "saves",
    "pct_saves90": "saves rank", "rating": "match rating", "rating_sd": "rating consistency",
    "previous_rating": "last season's rating", "pct_rating": "rating rank", "share": "share of minutes",
    "start_share": "starts", "minutes_k": "minutes", "captain_share": "captaincy", "previous_share": "last season's minutes",
    "age": "age", "age_sq": "age", "young": "age", "older": "age", "experience": "Premier League experience",
    "elo": "club strength (Elo)", "ppg": "club points per game", "market_level": "overall market level",
}
PART_OF = {c: part for part, cols in PARTS.items() for c in cols}


def live_rows(src, rows):
    today = max(src.matches.day.max(), src.prices.day.max()) + pd.Timedelta(days=1)
    season = src.matches.season.max()
    live = vd.features(src, season, today).assign(actual=np.nan, published=pd.NaT, changed=False)
    both = vm.prepare(pd.concat([rows, live], ignore_index=True))
    return both[both.day < today].reset_index(drop=True), both[both.day == today].reset_index(drop=True), season, today


def fit_live(rows, live, kind, settings, today):
    cols = vm.MARKET if kind == "A" else vm.PERFORMANCE
    train = rows[rows.actual.notna() & (rows.published < today)]
    if kind == "A":
        train, live = train[train.prior.notna()], live[live.prior.notna()]
    x_train, (x_live,) = vm.design(train, [live], cols)
    out = pd.DataFrame(index=live.index)
    learners = ("Ridge", "CatBoost") if kind == "A" else ("Ridge",)
    for learner in learners:
        model = vm.fit(kind, learner, settings[learner], x_train, train)
        out[f"{kind}_{learner}"] = vm.to_eur(live, model.predict(x_live), kind)
        if kind == "B":
            # log B = baseline + sum of effects, each effect measured from the average training row
            mean = x_train.mean(axis=0)
            out.attrs["baseline"] = float(np.exp(model.intercept_ + model.coef_ @ mean))
            out.attrs["effects"] = pd.DataFrame((x_live - mean) * model.coef_, index=live.index,
                                                columns=vm.design_columns(train, cols))
    return out


def part_of(column):
    base = column.removeprefix("missing_")
    if column.startswith("pos_"):
        return "Position"
    if column.startswith("window_"):
        return "Market level"
    return PART_OF.get(base, "Other")


# per player: the Genie's value as a typical player's value times one factor per part of the game, times the
# adjustment to players priced alike; and the next-update forecast as its weighted members
def breakdowns(d, effects, baseline, weights):
    parts = effects.T.groupby(effects.columns.map(part_of)).sum().T
    out = []
    for i, r in d.iterrows():
        e = effects.loc[i]
        rows = []
        for part, total in parts.loc[i].sort_values(key=abs, ascending=False).items():
            inside = e[e.index.map(part_of) == part]
            top = inside[inside.abs() > 0.01].sort_values(key=abs, ascending=False)
            # the inputs that pushed it most, in the part's direction, named once. Position and market level are
            # one-hot or general inputs: name his own position, or nothing
            if part == "Position":
                names = [POSITION_NAMES.get(r.pos, r.pos)]
            elif part == "Market level":
                names = []
            else:
                names = list(dict.fromkeys(NAMES.get(c.removeprefix("missing_"), c)
                                           for c in top[np.sign(top) == np.sign(total)].index))[:3]
            rows.append({"part": part, "factor": round(float(np.exp(total)), 4), "top": names})
        members = None
        if pd.notna(r.get("C")):
            members = [{"member": m, "weight": float(w), "value_eur": int(round(r[m] * 1e6))}
                       for m, w in weights.items() if w > 0]
        out.append(json.dumps({"baseline_eur": int(round(baseline * 1e6)), "parts": rows,
                               "adjust": round(float(r.B_corrected / r.B_Ridge), 4),
                               "calibrated": bool(r.B_corrected != r.B_peer),
                               "members": members}))
    return out


def forecast(live, backtest, weights, previous):
    d = live.copy()
    last = backtest[backtest.season == previous]
    priced = d.prior.notna()
    d.loc[priced, "C"] = d.loc[priced, vh.MEMBERS].to_numpy() @ np.array(list(weights.values()))
    d.loc[priced, "C_low"], d.loc[priced, "C_high"] = vh.ranges(last, d[priced], "C")
    d["B_peer"] = vh.correct_b(d)
    season = d.season.iloc[0]
    start = min(d.day.min(), vd.forecast_dates(season)[0])
    d["B_corrected"] = vh.calibrate_performance(d, backtest, season, start)
    d["B_low"], d["B_high"] = vh.ranges(last.dropna(subset=["B_corrected"]), d, "B_corrected")
    return d


def euros(v):
    return v.mul(1e6).round().astype("Int64")


def table(d, kind, run_at, labels_on):
    out = pd.DataFrame({
        "run_at": run_at, "kind": kind, "player_id": d[vd.ID].astype(int), "season": d.season, "as_of": d.day.dt.date,
        "window": d.window, "position_group": d.pos, "club": d.get("club"), "age": d.age.round(1),
        "minutes": d.minutes.astype("Int64"), "price_eur": euros(d.prior),
        "price_date": pd.to_datetime(d.get("prior_day")).dt.date if "prior_day" in d else None,
        "forecast_eur": euros(d.C), "forecast_low_eur": euros(d.C_low), "forecast_high_eur": euros(d.C_high),
        "performance_eur": euros(d.B_corrected), "performance_low_eur": euros(d.B_low),
        "performance_high_eur": euros(d.B_high),
        "actual_eur": euros(d.actual) if kind == "backtest" else pd.NA,
        "published": d.published.dt.date if kind == "backtest" else pd.NaT,
        "late_career": d.age >= LATE_CAREER,
        # 23 or under, 900+ minutes, and even the low end of the forecast is above his price
        "rising_star": (d.age <= RISING_AGE) & (d.minutes >= RISING_MINUTES) & (d.C_low > d.prior),
        # only when the whole likely range is on one side of his price, and only if the backtest passed the gate
        "performance_label": np.where(d.minutes >= LABEL_MINUTES,
                                      np.select([d.B_low > d.prior, d.B_high < d.prior], ["above", "below"], None), None)
        if labels_on else None,
        "breakdown": d["breakdown"] if "breakdown" in d else None,
    })
    return out


def checks(cur):
    f = cur.forecast_eur.notna()
    assert cur.loc[f, ["forecast_low_eur", "forecast_high_eur", "price_eur"]].notna().all().all(), "forecast without range"
    assert (cur.loc[f, "forecast_low_eur"] <= cur.loc[f, "forecast_eur"]).all()
    assert (cur.loc[f, "forecast_eur"] <= cur.loc[f, "forecast_high_eur"]).all()
    assert cur.performance_low_eur.notna().all(), "performance value without range"
    for c in ("forecast_eur", "performance_eur", "price_eur"):
        assert (cur[c].dropna() > 0).all(), f"a zero in {c} would break 'missing means missing'"
    assert not cur.player_id.duplicated().any()
    assert not (cur.rising_star & (cur.age > RISING_AGE)).any()
    labelled = cur.performance_label.notna()
    assert cur.loc[labelled, "price_eur"].notna().all() and (cur.loc[labelled, "minutes"] >= LABEL_MINUTES).all()


def main():
    # A player name outside the console's code page must not abort publication.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="forecast and print without writing to the database")
    args = ap.parse_args()
    pd.set_option("display.width", 200)

    run(engine(), args.dry_run)


def run(db, dry_run=False):
    src = vd.load(db)
    # a new season needs its test seasons reviewed first; until then the last forecasts stay and the refresh carries on
    if (new := src.matches.season.max()) not in vm.TESTS:
        print(f"WARNING: player values not updated, {new} isn't in TESTS in valuation_models.py yet")
        return
    rows, live, season, today = live_rows(src, vd.build(src))
    both, b_all, settings = vh.forecasts(rows)
    backtest, weights = vh.hybrid(both, b_all)
    print(f"Forecasting {len(live)} players as of {today.date()} ({season}); weights {weights[season]}")

    members = live.join(fit_live(rows, live, "A", settings[("A", season)], today))
    b_fit = fit_live(rows, live, "B", settings[("B", season)], today)
    members = members.join(b_fit)
    cur = forecast(members, backtest, weights[season], vm.previous_season(season))
    cur["breakdown"] = breakdowns(cur, b_fit.attrs["effects"], b_fit.attrs["baseline"], weights[season])
    # the breakdown must rebuild the stored value exactly
    check = cur.breakdown.map(json.loads).map(lambda b: b["baseline_eur"] * np.prod([p["factor"] for p in b["parts"]]) * b["adjust"])
    assert np.allclose(check, cur.B_corrected * 1e6, rtol=0.01), "breakdown doesn't add up to the Genie's value"

    run_at = datetime.now(timezone.utc)
    clubs = src.matches.sort_values("day").drop_duplicates(vd.ID, keep="last").set_index(vd.ID).club
    scored = backtest[backtest.season.isin(vm.TESTS)].assign(club=lambda d: d[vd.ID].map(clubs))
    # the gate on the players the site would label; release is judged on complete seasons only (owner,
    # 18 Dec 2026), the season in progress is printed and stored but too small to judge
    label_gate = vh.gate(scored, min_minutes=LABEL_MINUTES)
    complete = label_gate[label_gate.season < season]
    labels_on = bool(len(complete) and complete.passes.all())
    print("Label gate for the performance value:\n" + label_gate.to_string(index=False))
    print(f"Performance labels {'ON' if labels_on else 'OFF'}\n")
    current = table(cur, "current", run_at, labels_on)
    checks(current)
    out = pd.concat([current, table(scored.assign(prior_day=pd.NaT), "backtest", run_at, labels_on)], ignore_index=True)

    metrics = vh.scores(scored, ["prior", "A_Ridge", "C", "B_corrected"])
    runs = metrics.assign(run_at=run_at, as_of=today.date(), weights=json.dumps({s: {k: float(v) for k, v in w.items()}
                                                                                 for s, w in weights.items()}),
                          label_gate=label_gate.to_json(orient="records"), labels_on=labels_on)
    print(metrics.to_string(index=False))
    print(f"\nCurrent: {current.forecast_eur.notna().sum()} forecasts, {len(current)} performance values, "
          f"{int(current.rising_star.sum())} rising stars, {int(current.late_career.sum())} late career, "
          f"{int((current.performance_label == 'above').sum())} above / {int((current.performance_label == 'below').sum())} below price")
    print(cur.loc[current.rising_star.to_numpy(), ["display_name", "club", "age", "prior", "C", "C_low"]].round(1).to_string(index=False))

    if dry_run:
        return settings, scored
    with db.begin() as conn:
        # columns added after the first runs; older runs keep NULL there
        for t, c in (("player_value_predictions", "performance_label TEXT"), ("player_value_model_runs", "label_gate TEXT"),
                     ("player_value_model_runs", "labels_on BOOLEAN"),
                     ("player_value_predictions", "breakdown TEXT")):
            if conn.execute(text("SELECT to_regclass(:t)"), {"t": t}).scalar() is not None:
                conn.execute(text(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {c}"))
        out.to_sql("player_value_predictions", conn, if_exists="append", index=False)
        runs.to_sql("player_value_model_runs", conn, if_exists="append", index=False)
        conn.execute(text("CREATE INDEX IF NOT EXISTS player_value_predictions_run ON player_value_predictions (run_at, kind, player_id)"))
    print(f"\nSaved run {run_at:%Y-%m-%d %H:%M} UTC: {len(out)} rows")
    return settings, scored


if __name__ == "__main__":
    main()
