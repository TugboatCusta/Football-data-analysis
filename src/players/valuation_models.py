# Models A (market change) and B (performance value) for the hybrid valuation plan, Phase 2.
# Ridge and CatBoost are fitted on the same rows with the same inputs. Folds: train on seasons up to two before the
# test season, tune on the season before it, test on it. Nothing published on or after the test season's first
# forecast date is used for training or tuning.
# Run it to print the fold table: .venv\Scripts\python src/players/valuation_models.py

import numpy as np
import pandas as pd
from catboost import CatBoostRegressor
from sklearn.linear_model import Ridge

import valuation_data as vd

TESTS = ["2023-24", "2024-25", "2025-26", "2026-27"]
SCORED = TESTS[:3]  # 2026-27 is reported apart: only part of its labels exist yet
AGE_BANDS = [0, 21, 25, 29, 99]
PRICE_BANDS = [0, 5, 15, 40, 1000]  # €m
GROUPS = ["pos", "window"]
COMMON = ["age", "age_sq", "young", "older", "share", "start_share", "minutes_k", "rating", "elo", "ppg", "experience"]
# A: how his price moves, starting from the last one
MARKET = COMMON + ["log_prior", "days_since", "momentum", "share_change", "start_change", "recent_share",
                   "form_rating", "rating_change", "delta_goals", "delta_assists", "delta_xg", "delta_xa",
                   "injury_share"]
# B: what his football says, with the market's general level but never his own price or his club's name
PERFORMANCE = COMMON + ["market_level", "captain_share", "rating_sd", "previous_rating", "previous_share",
                        *[s + "90" for s in vd.STATS + vd.FPL], *["pct_" + c for c in vd.PERCENTILES]]
# expected goals only exist from 2022-23: a "missing" flag would tell the model the era, not the player
NO_FLAG = {"xg90", "xa90", "delta_xg", "delta_xa"}
ALPHAS = [1, 10, 30, 100, 300, 1000, 3000]
DEPTHS = [4, 6, 8]
CAT_PARAMS = dict(iterations=600, learning_rate=0.05, l2_leaf_reg=5, random_seed=42,
                  verbose=False, thread_count=4, allow_writing_files=False)


def previous_season(season):
    y = int(season[:4]) - 1
    return f"{y}-{str(y + 1)[-2:]}"


def leave_one_out_median(s):
    a = s.to_numpy()
    known = ~np.isnan(a)
    return pd.Series([np.nanmedian(np.where(np.arange(len(a)) == i, np.nan, a)) if known.sum() > 1 else np.nan
                      for i in range(len(a))], index=s.index)


def prepare(rows):
    r = rows.copy()
    # the market's level on the day: median last price of the other players in the snapshot (all published before
    # it). His own price is left out, so B stays independent of it.
    r["market_level"] = r.groupby("day").log_prior.transform(leave_one_out_median)
    r["experience"] = r.experience.astype(float)
    r["age_band"] = pd.cut(r.age, AGE_BANDS, labels=["≤21", "22-25", "26-29", "30+"])
    r["price_band"] = pd.cut(r.actual, PRICE_BANDS, labels=["<€5m", "€5-15m", "€15-40m", "€40m+"])
    return r


# standardised inputs from the training rows, missing values as the training mean plus a flag, groups one-hot
def design(train, others, cols):
    num = train[cols].astype(float)
    mean, std = num.mean(), num.std()
    keep = [c for c in cols if std[c] > 1e-9]
    flags = [c for c in keep if c not in NO_FLAG and train[c].isna().any()]

    def encode(d):
        z = ((d[keep].astype(float) - mean[keep]) / std[keep]).clip(-6, 6)
        parts = [z.fillna(0), d[flags].isna().astype(float).add_prefix("missing_")]
        for g in GROUPS:
            parts.append(pd.get_dummies(d[g], dtype=float).reindex(columns=sorted(train[g].unique()),
                                                                    fill_value=0).add_prefix(g + "_"))
        return pd.concat(parts, axis=1).to_numpy()
    return encode(train), [encode(o) for o in others]


# the names of design()'s columns, in the same order (for explaining a Ridge fit input by input)
def design_columns(train, cols):
    num = train[cols].astype(float)
    keep = [c for c in cols if num[c].std() > 1e-9]
    flags = [c for c in keep if c not in NO_FLAG and train[c].isna().any()]
    return keep + ["missing_" + c for c in flags] + [f"{g}_{v}" for g in GROUPS for v in sorted(train[g].unique())]


# each player-season counts once, however many forecast dates he appears on
def weights(d):
    return (1 / d.groupby([vd.ID, "season"]).day.transform("size")).to_numpy()


def target(d, kind):
    return np.log(d.actual / d.prior) if kind == "A" else np.log(d.actual)


def to_eur(d, z, kind):
    return d.prior.to_numpy() * np.exp(z) if kind == "A" else np.exp(z)


def fit(kind, learner, setting, x, d):
    w, y = weights(d), target(d, kind)
    if learner == "Ridge":
        return Ridge(alpha=setting).fit(x, y, sample_weight=w)
    return CatBoostRegressor(depth=setting, **CAT_PARAMS).fit(x, y, sample_weight=w)


def mae(d, pred):
    return np.abs(pred - d.actual.to_numpy()).mean()


# one test season: tune on the season before, refit on the training seasons, predict the test rows.
# full=True also returns predictions for every row of the test season, outcome known or not (for same-day peer groups)
def fold(rows, test_season, kind, full=False):
    cols = MARKET if kind == "A" else PERFORMANCE
    usable = rows[rows.actual.notna() & (rows.prior.notna() if kind == "A" else True)]
    test = usable[usable.season == test_season]
    start = rows[rows.season == test_season].day.min()
    cal_season = previous_season(test_season)
    early = usable[usable.published < start]
    cal = early[early.season == cal_season]
    train = early[early.season < cal_season]
    assert train.published.max() < start and cal.published.max() < start
    every = rows[(rows.season == test_season) & (rows.prior.notna() if kind == "A" else True)]
    x_train, (x_cal, x_test, x_every) = design(train, [cal, test, every], cols)
    every_out = every[[vd.ID, "day", "prior"]].copy()
    out = test[[vd.ID, "display_name", "season", "window", "day", "published", "pos", "age", "age_band",
                "price_band", "prior", "actual", "changed", "new_to_pl", "minutes"]].copy()
    cal_out = cal[[vd.ID, "season", "window", "day", "pos", "price_band", "prior", "actual"]].copy()
    chosen = {}
    for learner, settings in (("Ridge", ALPHAS), ("CatBoost", DEPTHS)):
        # the setting that does best on the tuning season, judged in euros
        scores = {s: mae(cal, to_eur(cal, fit(kind, learner, s, x_train, train).predict(x_cal), kind)) for s in settings}
        best = min(scores, key=scores.get)
        model = fit(kind, learner, best, x_train, train)
        out[f"{kind}_{learner}"] = to_eur(test, model.predict(x_test), kind)
        cal_out[f"{kind}_{learner}"] = to_eur(cal, model.predict(x_cal), kind)
        every_out[f"{kind}_{learner}"] = to_eur(every, model.predict(x_every), kind)
        chosen[learner] = best
    out["baseline"] = baseline(train, test, kind)
    cal_out["baseline"] = baseline(train, cal, kind)
    if full:
        return out, cal_out, chosen, every_out
    return out, cal_out, chosen


# A: the last price stays. B: the typical price for his position and age, at the market's level on the day
def baseline(train, test, kind):
    if kind == "A":
        return test.prior.to_numpy()
    gap = (np.log(train.actual) - train.market_level).groupby([train.pos, train.age_band], observed=True).median()
    keys = pd.MultiIndex.from_arrays([test.pos, test.age_band])
    fallback = (np.log(train.actual) - train.market_level).median()
    return np.exp(test.market_level.to_numpy() + gap.reindex(keys).fillna(fallback).to_numpy())


def metrics(d, col):
    pred, act = d[col].to_numpy(), d.actual.to_numpy()
    err = np.log(pred) - np.log(act)
    return {"rows": len(d), "avg_miss_m": np.abs(pred - act).mean(), "median_pct_miss": np.median(np.abs(pred / act - 1)) * 100,
            "log_r2": 1 - (err ** 2).sum() / ((np.log(act) - np.log(act).mean()) ** 2).sum()}


def run(rows=None):
    rows = prepare(rows if rows is not None else vd.build(vd.load()))
    preds, cals, settings = {"A": [], "B": []}, {"A": [], "B": []}, []
    for kind in ("A", "B"):
        for season in TESTS:
            out, cal_out, chosen = fold(rows, season, kind)
            preds[kind].append(out)
            cals[kind].append(cal_out.assign(test_season=season))
            settings.append({"model": kind, "test": season, "ridge_alpha": chosen["Ridge"], "cat_depth": chosen["CatBoost"]})
    return ({k: pd.concat(v, ignore_index=True) for k, v in preds.items()},
            {k: pd.concat(v, ignore_index=True) for k, v in cals.items()}, pd.DataFrame(settings))


def table(preds, subset=None):
    out = []
    for kind, d in preds.items():
        d = d if subset is None else d[subset(d)]
        for season, part in d.groupby("season"):
            for col in ("baseline", f"{kind}_Ridge", f"{kind}_CatBoost"):
                out.append({"model": kind, "season": season, "method": col.split("_")[-1], **metrics(part, col)})
    return pd.DataFrame(out).round(3)


# the plan's rule: 5% lower average miss, overall and in at least 2 of the 3 scored seasons
def beats(t, kind, new, old):
    t = t[(t.model == kind) & t.season.isin(SCORED)].pivot(index="season", columns="method", values="avg_miss_m")
    gain = 1 - t[new] / t[old]
    return {"rule": f"{kind}: {new} beats {old}", "avg_gain_pct": round(gain.mean() * 100, 1),
            "seasons_won": int((gain >= 0.05).sum()), "passes": bool(gain.mean() >= 0.05 and (gain >= 0.05).sum() >= 2)}


# B's lean by band: median of estimate / price - 1 (negative = too low). By the real price, any honest estimate
# leans towards the middle; by its own estimate, a lean means the estimate itself is off.
def lean(d, col, by="price_band"):
    if by == "estimate_band":
        d = d.assign(estimate_band=pd.cut(d[col], PRICE_BANDS, labels=["<€5m", "€5-15m", "€15-40m", "€40m+"]))
    return d.groupby(["season", by], observed=True).apply(
        lambda g: pd.Series({"rows": len(g), "median_lean_pct": round(np.median(g[col] / g.actual - 1) * 100, 1),
                             "share_above_pct": round((g[col] > g.actual).mean() * 100, 1)})).reset_index()


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    preds, cals, settings = run()
    t = table(preds)
    print(t.to_string(index=False))
    print("\nPrice changed at the update only:")
    print(table(preds, lambda d: d.changed).query("season in @SCORED").to_string(index=False))
    print("\nTuned settings:\n" + settings.to_string(index=False))
    print("\nRules:")
    for kind in ("A", "B"):
        for a, b in (("Ridge", "baseline"), ("CatBoost", "Ridge")):
            print(beats(t, kind, a, b))
    print("\nB (Ridge) lean by price band:")
    print(lean(preds["B"][preds["B"].season.isin(SCORED)], "B_Ridge").to_string(index=False))
    print("\nB (Ridge) lean by its own estimate:")
    print(lean(preds["B"][preds["B"].season.isin(SCORED)], "B_Ridge", "estimate_band").to_string(index=False))
