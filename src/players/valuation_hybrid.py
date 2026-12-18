# Hybrid C (hybrid valuation plan, Phase 3): V3's blend recipe (README_VALUATION.md section 3) on the newer A/B
# folds. Members: last price, A Ridge, A CatBoost, B Ridge. Weights in 5% steps that sum to one, learned only from
# earlier seasons' held-out forecasts published before the season's first forecast date; with none, 100% last price.
# Ranges come from the previous season's held-out errors, by window and age group.
# Run it to print the evaluation: .venv\Scripts\python src/players/valuation_hybrid.py

import numpy as np
import pandas as pd

import valuation_data as vd
import valuation_models as vm

SEASONS = ["2022-23"] + vm.TESTS  # 2022-23 only feeds the weights and ranges of 2023-24
MEMBERS = ["prior", "A_Ridge", "A_CatBoost", "B_Ridge"]
BOOTSTRAP_SEED = 1701
KEY = [vd.ID, "day"]
COVER = 0.8
MIN_GROUP = 30
BANDS = ["<€5m", "€5-15m", "€15-40m", "€40m+"]


# A's and B's held-out forecasts for every season, paired on player and forecast date
def forecasts(rows):
    a, b, b_out, settings = [], [], [], {}
    for season in SEASONS:
        out, _, settings[("A", season)] = vm.fold(rows, season, "A")
        a.append(out)
        # B for every eligible row of the season, so the same-day correction sees the same players the live run
        # does, not only those Transfermarkt later re-priced (that would leak future membership)
        out, _, settings[("B", season)], every = vm.fold(rows, season, "B", full=True)
        b_out.append(out)
        b.append(every.assign(season=season))
    a, b, b_out = (pd.concat(x, ignore_index=True) for x in (a, b, b_out))
    both = a.merge(b_out[KEY + ["B_Ridge", "B_CatBoost", "actual"]], on=KEY, how="left", suffixes=("", "_b"),
                   validate="1:1")
    assert (both.actual == both.actual_b).all(), "A and B rows disagree on the outcome"
    return both.drop(columns="actual_b"), b, settings


# every nonnegative mix in 5% steps, in V3's order; the first lowest average miss wins
GRID = np.array([(i, j, k, 20 - i - j - k) for i in range(21) for j in range(21 - i) for k in range(21 - i - j)]) / 20


def learn(val):
    v = val.dropna(subset=MEMBERS + ["actual"])
    if v.empty:
        return np.array([1.0, 0, 0, 0])
    err = np.abs(v[MEMBERS].to_numpy() @ GRID.T - v.actual.to_numpy()[:, None]).mean(axis=0)
    return GRID[err.argmin()]


def age_group(d):
    g = np.select([d.age <= 23, d.age <= 30], ["≤23", "24-30"], "31+")
    return np.where((g == "31+") & (d.pos == "GK"), "31+ GK", g)


# the 80% range: per window and age group from last season's absolute log errors (30 rows or more), else per
# window, else all of them; V3's conformal quantile
def quantile(errors):
    n = len(errors)
    return np.quantile(errors, min(1, np.ceil(COVER * (n + 1)) / n), method="higher")


def ranges(cal, test, col):
    err = np.abs(np.log(cal[col] / cal.actual))
    cal = cal.assign(err=err, group=age_group(cal))
    q_all = quantile(cal.err)
    q_window = {w: quantile(g.err) for w, g in cal.groupby("window") if len(g) >= MIN_GROUP}
    q_group = {k: quantile(g.err) for k, g in cal.groupby(["window", "group"]) if len(g) >= MIN_GROUP}
    q = [q_group.get((w, g), q_window.get(w, q_all)) for w, g in zip(test.window, age_group(test))]
    return test[col] * np.exp(-np.array(q)), test[col] * np.exp(np.array(q))


# B on its own drifts with the market level from season to season, so last season's errors can't correct it.
# Instead line it up with prices already known on the forecast date: the median log(price / B) in his price band
# among every player on that same day. A label then means "his football looks worth more (or less) than players
# priced like him right now". No labels or later data are used. Unpriced players take that day's overall shift.
CORRECT_BANDS = [0, 2, 5, 10, 20, 40, 80, 1000]  # €m


def correct_b(test):
    band = pd.Series(pd.cut(test.prior, CORRECT_BANDS, labels=False), index=test.index)
    gap = np.log(test.prior / test.B_Ridge)
    shift = gap.groupby([test.day, band]).transform("median")
    return test.B_Ridge * np.exp(shift.fillna(gap.groupby(test.day).transform("median")))


def calibrate_performance(test, history, season, start):
    """Apply the historical correction only to regulars priced above €5m."""
    past = history[(history.season < season) & (history.published < start)]
    eligible = (test.minutes >= 900) & (test.prior > 5)
    if past.empty or not eligible.any():
        return test.B_peer.copy()

    def groups(d):
        return pd.MultiIndex.from_arrays([
            d.window, np.searchsorted([900, 1500, 2500], d.minutes, side="right"),
            pd.cut(d.prior, vm.PRICE_BANDS, labels=False),
        ])

    # Use errors before historical calibration so corrections never compound.
    errors = np.log(past.actual / past.B_peer)
    stats = errors.groupby(groups(past)).agg(["median", "size"])
    shift = stats["median"] * stats["size"] / (stats["size"] + 50)
    result = test.B_peer.copy()
    result.loc[eligible] *= np.exp(shift.reindex(groups(test[eligible])).fillna(0).to_numpy())
    return result


def hybrid(both, b_all):
    out, weights = [], {}
    for season in SEASONS:
        test = both[both.season == season].copy()
        start = test.day.min()
        val = pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=both.columns)
        val = val[val.published < start] if len(val) else val
        w = learn(val)
        weights[season] = dict(zip(MEMBERS, w))
        test["C"] = test[MEMBERS].to_numpy() @ w
        # shift from every eligible player that day, then join back to the scored rows
        every = b_all[b_all.season == season]
        every = every.assign(B_peer=correct_b(every))
        test = test.merge(every[KEY + ["B_peer"]], on=KEY, how="left", validate="1:1")
        test["B_corrected"] = calibrate_performance(test, val, season, start)
        if out:
            last = val[val.season == vm.previous_season(season)]
            assert last.published.max() < start, "ranges may only use errors published before the season starts"
            test["C_low"], test["C_high"] = ranges(last, test, "C")
            test["B_low"], test["B_high"] = ranges(last.dropna(subset=["B_corrected"]), test, "B_corrected")
        out.append(test)
    return pd.concat(out, ignore_index=True), weights


# paired difference in average miss, resampling whole players (V3: 10,000 draws, seed 1701)
def bootstrap(d, new, old, draws=10_000):
    diff = (np.abs(d[new] - d.actual) - np.abs(d[old] - d.actual)).groupby(d[vd.ID]).agg(["sum", "size"])
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    pick = rng.integers(0, len(diff), size=(draws, len(diff)))
    stats = diff["sum"].to_numpy()[pick].sum(1) / diff["size"].to_numpy()[pick].sum(1)
    return np.percentile(stats, [2.5, 97.5])


def scores(d, cols):
    out = []
    for season, part in d.groupby("season"):
        for c in cols:
            p = part.dropna(subset=[c])
            row = {"season": season, "method": c, "rows": len(p),
                   "avg_miss_m": np.abs(p[c] - p.actual).mean(),
                   "median_pct_miss": np.median(np.abs(p[c] / p.actual - 1)) * 100}
            if c + "_low" in p:
                row["range_holds_pct"] = p.actual.between(p[c + "_low"], p[c + "_high"]).mean() * 100
            out.append(row)
    return pd.DataFrame(out).round(3)


# the label gate for B (corrected), fixed before results: per season, above/below labels within a 40/60 split,
# the range holds at least 75% of prices, and no price band leans more than 15% (median signed error)
# min_minutes / min_price (€m, exclusive) check the population the site would label; they filter after prediction
# and calibration, never before
def gate(d, min_minutes=0, min_price=0):
    rows = []
    d = d.dropna(subset=["B_low", "prior"])
    d = d[(d.minutes >= min_minutes) & (d.prior > min_price)]
    for season, p in d.groupby("season"):
        above, below = p.B_low > p.prior, p.B_high < p.prior
        labelled = above.sum() + below.sum()
        lean = p.groupby(pd.cut(p.prior, vm.PRICE_BANDS, labels=BANDS), observed=True).apply(
            lambda g: np.median(g.B_corrected / g.actual - 1) * 100)
        share = 100 * above.sum() / labelled if labelled else np.nan
        holds = p.actual.between(p.B_low, p.B_high).mean() * 100
        rows.append({"season": season, "labelled": int(labelled), "above": int(above.sum()), "below": int(below.sum()),
                     "above_share_pct": round(share, 1), "range_holds_pct": round(holds, 1),
                     "worst_band_lean_pct": round(lean.abs().max(), 1),
                     # how often the next price moved the labelled way, against every player
                     "above_rose_pct": round(100 * (p.actual[above] > p.prior[above]).mean(), 1),
                     "below_fell_pct": round(100 * (p.actual[below] < p.prior[below]).mean(), 1),
                     "all_rose_pct": round(100 * (p.actual > p.prior).mean(), 1),
                     "all_fell_pct": round(100 * (p.actual < p.prior).mean(), 1),
                     "passes": bool(40 <= share <= 60 and holds >= 75 and lean.abs().max() <= 15)})
    return pd.DataFrame(rows)


# Rising stars: 23 or under with 900+ minutes, listed when even the low end of C's range is above his price.
# Backtest: how often a listed player's next price rose, against every eligible player of that age.
def rising(d):
    rows = []
    young = d.dropna(subset=["C_low", "prior"])
    young = young[(young.age <= 23) & (young.minutes >= 900)]
    for season, p in young.groupby("season"):
        listed = p[p.C_low > p.prior]
        rows.append({"season": season, "eligible": len(p), "listed": len(listed),
                     "listed_rose_pct": round((listed.actual > listed.prior).mean() * 100, 1) if len(listed) else None,
                     "all_eligible_rose_pct": round((p.actual > p.prior).mean() * 100, 1)})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    rows = vm.prepare(vd.build(vd.load()))
    both, b_all, _ = forecasts(rows)
    d, weights = hybrid(both, b_all)
    scored = d[d.season.isin(vm.TESTS)]
    print("Forecasts and distinct player-price pairs per season:")
    print(scored.groupby("season").agg(forecasts=(vd.ID, "size"),
          pairs=("published", lambda s: len(set(zip(scored.loc[s.index, vd.ID], s))))).to_string())
    print("\nWeights (learned on earlier held-out forecasts):")
    print(pd.DataFrame(weights).T.round(2).to_string())
    cols = MEMBERS + ["B_corrected", "C"]
    print("\nAll rows:\n" + scores(scored, cols).to_string(index=False))
    print("\nPrice changed at the update:\n" + scores(scored[scored.changed], cols).to_string(index=False))
    main = scored[scored.season.isin(vm.SCORED)]
    for label, part in [("€40m+ now", main[main.prior >= 40]), ("new to the Premier League", main[main.new_to_pl == True]),  # noqa: E712
                        ("under 900 minutes", main[main.minutes < 900])]:
        print(f"\n{label}:\n" + scores(part.assign(season="2023-26"), ["prior", "A_Ridge", "C"]).to_string(index=False))
    t = scores(main, ["A_Ridge", "C", "prior"]).pivot(index="season", columns="method", values="avg_miss_m")
    gain = 1 - t.C / t.A_Ridge
    lo, hi = bootstrap(main, "C", "A_Ridge")
    print(f"\nRule C beats A Ridge: average gain {gain.mean() * 100:.1f}%, seasons with 5%+: {(gain >= .05).sum()}, "
          f"C minus A miss 95% interval €{lo:.3f}m to €{hi:.3f}m -> "
          f"{'PASS' if gain.mean() >= .05 and (gain >= .05).sum() >= 2 and hi < 0 else 'FAIL'}")
    lo, hi = bootstrap(main, "C", "prior")
    print(f"C minus last price: 95% interval €{lo:.3f}m to €{hi:.3f}m")
    print("\nLabel gate for B (corrected):\n" + gate(scored).to_string(index=False))
    print("\nRising stars backtest:\n" + rising(scored).to_string(index=False))
