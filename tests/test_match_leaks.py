"""Synthetic fixtures test the production feature builders without a running database."""
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "matches"))
import Backtest_matches as bt
import Elo
import Predict_matches as pm


def fixtures():
    return pd.DataFrame([
        dict(match_id=i + 1, season="2023-24" if i < 12 else "2024-25",
             match_date=pd.Timestamp("2023-08-01") + pd.Timedelta(days=7*i if i < 12 else 365 + 7*(i-12)),
             home_team="AB"[i % 2], away_team="BA"[i % 2], home_goals=i % 3, away_goals=1,
             home_shots_on_target=5, away_shots_on_target=4, result="ADH"[i % 3])
        for i in range(24)
    ])


class MatchLeaks(unittest.TestCase):
    def test_result_and_shots_change_only_later_inputs(self):
        original = fixtures()
        altered = original.copy()
        altered.loc[16:, ["home_goals", "home_shots_on_target", "result"]] = [12, 14, "H"]
        def features(data):
            return pm.build_form(data).merge(Elo.build(data)[["match_id", "diff_elo"]], on="match_id")[pm.FEATURES]
        a, b = features(original), features(altered)
        pd.testing.assert_frame_equal(a.iloc[:17], b.iloc[:17])
        self.assertNotEqual(a.diff_elo.iloc[17], b.diff_elo.iloc[17])
        self.assertNotEqual(a.diff_last5_goal_diff.iloc[17], b.diff_last5_goal_diff.iloc[17])

    def test_forest_cannot_read_outcomes_odds_or_postmatch_elo(self):
        self.assertEqual(pm.FEATURES, ["diff_" + name for name in pm.ff.NAMES.values()] + ["diff_elo"])
        self.assertFalse(set(pm.FEATURES) & set(bt.ODDS + ["result", "home_elo_after", "away_elo_after"]))
        m = fixtures()
        with patch.dict(pm.FOREST, n_estimators=10, n_jobs=1):
            model, data = pm.train(pm.build_form(m), Elo.build(m))
            self.assertEqual(list(model.feature_names_in_), pm.FEATURES)
            base = bt.probs(model, data)
            np.testing.assert_allclose(base, bt.probs(model, data.assign(result="A", odds_home=999)))

    def test_season_split_and_odds_benchmark(self):
        m = fixtures()
        d = pm.build_form(m).merge(Elo.build(m)[["match_id", "diff_elo"]], on="match_id")
        d[bt.ODDS] = [2., 3., 4.]
        with patch.object(bt, "FIRST_TEST", "2024-25"), patch.dict(pm.FOREST, n_estimators=10, n_jobs=1):
            with patch.object(bt, "fit", wraps=bt.fit) as spy:
                base = bt.backtest(d)
                self.assertEqual(set(spy.call_args.args[0].season), {"2023-24"})
            d.loc[d.season == "2024-25", ["result", "odds_home"]] = ["H", 10.]
            changed = bt.backtest(d)
            np.testing.assert_allclose(base[bt.PROBS], changed[bt.PROBS])
            self.assertFalse(np.allclose(base[bt.BOOK], changed[bt.BOOK]))

    def test_rounded_live_predictions_pass_but_wrong_ones_do_not(self):
        df = pd.DataFrame({"season": ["2026-27"]})
        now = pd.Timestamp("2026-12-19", tz="UTC")
        live = dict(season="2026-27", kind="live", run_at=now, kickoff_utc=now + pd.Timedelta(hours=1))
        def check(*p):
            backtest = dict(live, kind="backtest", **dict(zip(bt.PROBS, (.5, .3, .2))))
            bt.checks(df, pd.DataFrame([backtest, dict(live, **dict(zip(bt.PROBS, p)))]))
        with redirect_stdout(StringIO()):
            check(.4850, .2934, .2217)   # a real one: rounding makes it 1.0001
            for wrong in ((.485, .293, .223), (.485, .293, None)):
                with self.assertRaises(AssertionError):
                    check(*wrong)
