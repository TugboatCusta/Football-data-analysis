# Leak tests for src/players/valuation_data.py (a forecast row may only use data from before its date) and for the
# performance value's same-day correction in valuation_hybrid.py (it may not depend on who is re-priced later).
# Needs the local database (same as test_local_api.py).

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "players"))
import valuation_data as vd  # noqa: E402
import valuation_hybrid as vh  # noqa: E402
import valuation_models as vm  # noqa: E402

# one date per window over the test seasons, plus this season
DAYS = [(s, d) for s in ("2023-24", "2024-25", "2025-26") for d in vd.forecast_dates(s)] + \
       [("2026-27", vd.forecast_dates("2026-27")[0])]


def same(a, b):
    a, b = a.reset_index(drop=True), b.reset_index(drop=True)
    pd.testing.assert_frame_equal(a[sorted(a.columns)], b[sorted(b.columns)], check_dtype=False)


class ValuationLeaks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = vd.load()
        cls.rows = vd.build(cls.src)

    def test_replay_with_data_cut_at_the_date(self):
        # rebuilding a past date from only what existed then gives the same rows
        for season, day in DAYS:
            with self.subTest(day=day.date()):
                same(vd.features(self.src, season, day), vd.features(self.src.before(day), season, day))

    def test_future_changes_dont_move_past_rows(self):
        for season, day in DAYS[::3]:
            with self.subTest(day=day.date()):
                s = self.src
                later = lambda f: f.day >= day  # noqa: E731
                m, p, e = s.matches.copy(), s.prices.copy(), s.elo.copy()
                m.loc[later(m), ["goals", "rating", "minutes_played"]] = [20, 10.0, 90]
                p.loc[later(p), "actual"] *= 50
                e.loc[later(e), "elo"] += 500
                hurt = pd.DataFrame({vd.ID: m[later(m)][vd.ID].head(200).to_numpy(), "season": season, "day": day})
                changed = vd.Sources(m, p, s.moves, e, pd.concat([s.injuries, hurt], ignore_index=True))
                same(vd.features(s, season, day), vd.features(changed, season, day))

    def test_labels_come_after_the_inputs(self):
        r = self.rows
        self.assertTrue((r.prior_day.dropna() < r.loc[r.prior_day.notna(), "day"]).all())
        labelled = r[r.actual.notna()]
        self.assertTrue((labelled.published >= labelled.day).all())
        self.assertTrue((labelled.published < labelled.day + pd.Timedelta(days=vd.LABEL_DAYS)).all())
        self.assertFalse(r.duplicated([vd.ID, "day"]).any())

    def test_missing_stays_missing(self):
        r = self.rows
        # no expected goals before 2022-23, and never a zero price
        self.assertTrue(r.loc[r.season < "2022-23", ["xg90", "xa90", "delta_xg"]].isna().all().all())
        self.assertTrue((r.actual.dropna() > 0).all() and (r.prior.dropna() > 0).all())
        self.assertTrue(r.loc[r.season == r.season.min(), "experience"].isna().all())
        self.assertFalse(np.isinf(r.select_dtypes("number")).any().any())


class PerformanceCorrection(unittest.TestCase):
    SEASON = "2024-25"

    @classmethod
    def setUpClass(cls):
        cls.rows = vm.prepare(vd.build(vd.load()))
        depths, vm.DEPTHS = vm.DEPTHS, [4]  # one CatBoost depth keeps the test quick; only B Ridge is checked
        try:
            cls.out, _, _, cls.every = vm.fold(cls.rows, cls.SEASON, "B", full=True)
            # hide half of this season's outcomes, as if Transfermarkt hadn't re-priced those players yet
            masked = cls.rows.copy()
            season = masked.index[(masked.season == cls.SEASON) & masked.actual.notna()]
            hide = season[::2]
            masked.loc[hide, "actual"], masked.loc[hide, "published"] = np.nan, pd.NaT
            cls.hidden = masked.loc[hide, [vd.ID, "day"]]
            _, _, _, cls.every_masked = vm.fold(masked, cls.SEASON, "B", full=True)
        finally:
            vm.DEPTHS = depths

    def test_every_eligible_row_is_predicted(self):
        season = self.rows[self.rows.season == self.SEASON]
        self.assertEqual(len(self.every), len(season))
        self.assertGreater(len(self.every), len(self.out))  # includes rows with no later price
        self.assertFalse(self.every.duplicated(vh.KEY).any())

    def test_peer_outcomes_dont_move_the_correction(self):
        a = self.every.assign(B_corrected=vh.correct_b(self.every)).sort_values(vh.KEY).reset_index(drop=True)
        b = self.every_masked.assign(B_corrected=vh.correct_b(self.every_masked)).sort_values(vh.KEY).reset_index(drop=True)
        same(a, b)

    def test_backtest_and_live_use_the_same_correction(self):
        # the live run calls correct_b on its snapshot; outcome columns must not matter to it
        d = self.every.assign(actual=1.0, published=pd.Timestamp("2030-01-01"))
        pd.testing.assert_series_equal(vh.correct_b(self.every), vh.correct_b(d))

    def test_prices_are_dated_before_the_forecast(self):
        r = self.rows[self.rows.season == self.SEASON]
        self.assertTrue((r.prior_day.dropna() < r.loc[r.prior_day.notna(), "day"]).all())


if __name__ == "__main__":
    unittest.main()
