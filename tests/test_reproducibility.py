import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from scripts import publish
from src.pipeline import evaluate, training_snapshot as snap
from scripts.train import vm, vh


class Reproducibility(unittest.TestCase):
    def test_forecast_clock_ignored_but_changed_price_detected(self):
        row = dict(kind="current", player_id=7, as_of="2026-12-18", run_at="first", price_eur=10)
        result = evaluate.differences("player_value_predictions", [row], [dict(row, run_at="second")])
        self.assertFalse(result["fields"])
        result = evaluate.differences("player_value_predictions", [row], [dict(row, price_eur=11)])
        self.assertEqual(result["fields"], {"price_eur": 1})
        with self.assertRaises(ValueError):
            evaluate.differences("player_value_predictions", [row], [row, row])

    def test_checksum_rejects_modified_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            files = {}
            for name in ["inputs.dump", "warmup.csv", "teams.csv", "reference.json.gz", "elo-check.json.gz"]:
                (folder / name).write_bytes(b"original")
                files[name] = snap.digest(folder / name)
            snap.write_json(folder / "manifest.json", dict(version=1, files=files))
            (folder / "inputs.dump").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Checksum"):
                snap.validate(folder)

    def test_publication_requires_complete_groups(self):
        for incomplete in ({"fees": [1]}, {"match_predictions": [1]}, {"player_value_model_runs": [1]}):
            with self.assertRaises(ValueError):
                publish.selected(incomplete)

    def test_held_out_extremes_do_not_change_training_transform(self):
        train = pd.DataFrame(dict(age=[21, 26, 29], pos=["GK", "GK", "FW"], window="Spring"))
        before, _ = vm.design(train, [], ["age"])
        after, (test,) = vm.design(train, [train.assign(age=999, pos="new")], ["age"])
        np.testing.assert_array_equal(before, after)
        self.assertEqual(test.shape, before.shape)
        self.assertTrue((test[:, 0] == 6).all())

    def test_calibration_excludes_labels_arriving_on_first_test_day(self):
        seasons = ["2022-23", "2023-24"]
        day = pd.Timestamp("2023-09-25")
        a = pd.DataFrame(dict(player_id=[1, 2, 3], season=[seasons[0], seasons[0], seasons[1]],
                              day=[day - pd.Timedelta(days=120)] * 2 + [day],
                              published=[day - pd.Timedelta(days=1), day, day + pd.Timedelta(days=1)],
                              prior=10., actual=[10., 30., 20.], A_Ridge=30., A_CatBoost=25.,
                              B_Ridge=20., age=25, pos="FW", window="Autumn", minutes=900))
        with patch.object(vh, "SEASONS", seasons):
            base, w = vh.hybrid(a, a)
            changed = a.copy()
            changed.loc[1:, "actual"] = 1000.
            replay, weights = vh.hybrid(changed, changed)
        self.assertEqual(w, weights)
        np.testing.assert_allclose(base.B_corrected, replay.B_corrected)
        self.assertEqual(w[seasons[1]]["prior"], 1)
        np.testing.assert_allclose(base[["C", "C_low", "C_high"]], replay[["C", "C_low", "C_high"]])

    def test_performance_correction_eligibility_and_publication_cutoff(self):
        start = pd.Timestamp("2026-09-25")
        past = pd.DataFrame(dict(
            season=["2025-26"] * 5 + ["2026-27"], window=["Winter"] * 4 + ["Spring", "Winter"],
            minutes=[900, 900, 1500, 900, 900, 900], prior=[10, 10, 10, 20, 10, 10],
            B_peer=10., B_corrected=1000., actual=[20, 100, 100, 100, 100, 100],
            published=start + pd.to_timedelta([-1, 0, -1, -1, -1, -1], unit="D")))
        test = pd.DataFrame(dict(window="Winter", minutes=[900, 899, 900, 900, 900, 900],
                                 prior=[5., 10., 5.01, np.nan, 60., 10.], B_peer=10.))
        result = vh.calibrate_performance(test, past, "2026-27", start)
        adjusted = 10 * 2 ** (1 / 51)
        np.testing.assert_allclose(result, [10, 10, adjusted, 10, 10, adjusted])
        self.assertTrue(test.B_peer.eq(10).all())

    def test_brier_is_multiclass_sum(self):
        row = dict(kind="backtest", result="H", season="2025-26")
        for name in ("prob", "book", "base"):
            row.update({name+"_home": .6, name+"_draw": .3, name+"_away": .1})
        scores = evaluate.matches([row])
        self.assertAlmostEqual(scores[0]["brier"], .26)
        self.assertEqual(scores[0]["calibration"][0]["accuracy"], 1)
