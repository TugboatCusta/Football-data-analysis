"""Offline checks for the diagnostic reports, independent of model training."""
import unittest

import numpy as np
import pandas as pd

from src.pipeline import valuation_evaluation as ev


def example():
    return ev.prepare(pd.DataFrame(dict(
        player_id=[1, 2, 3, 4], season="2025-26", window="Winter", as_of="2025-12-01",
        published="2025-12-17", prior_date="2025-06-01", age=24, minutes=900,
        price_eur=10_000_000, reference_price=10_000_000, forecast_eur=11_000_000,
        position_group="CM", performance_eur=np.array([15, 6, 10, 10]) * 1e6,
        performance_low_eur=np.array([11, 3, 10, 7]) * 1e6,
        performance_high_eur=np.array([16, 8, 14, 10]) * 1e6,
        actual_eur=np.array([10, 9, 11, 10]) * 1e6,
    )))


class EvaluationTests(unittest.TestCase):
    def test_maturity_boundaries(self):
        self.assertEqual([ev.maturity(n) for n in (0, 29, 30, 99, 100)],
                         ["insufficient", "insufficient", "provisional", "provisional", "established"])

    def test_unchanged_is_a_miss_and_range_endpoints_are_neutral(self):
        g = example()
        stats = ev.summary(g)
        self.assertEqual((stats["under"], stats["over"], stats["accuracy_pct"]), (1, 1, 50))
        self.assertEqual(ev.direction(g, ev.peers(g), "under")["correct"], 0)

    def test_matching_never_uses_outcome_or_the_same_player(self):
        g = example()
        g.loc[3, "position_group"] = "GK"
        m = ev.peers(g)
        self.assertEqual(m.peer_ids.tolist(), ["3", "3"])
        g.loc[2, ["actual_eur", "rise"]] = [8e6, False]
        self.assertEqual(ev.peers(g).peer_ids.tolist(), m.peer_ids.tolist())
        for field, value in [("price_eur", 25e6), ("age", 32), ("minutes", 1900),
                             ("as_of", pd.Timestamp("2025-09-25"))]:
            changed = g.copy()
            changed.loc[2, field] = value
            result = ev.direction(changed, ev.peers(changed), "under")
            self.assertEqual(result["matched"], 0)
            self.assertTrue(np.isnan(result["lift_pp"]))

    def test_missing_prices_and_future_publications_are_excluded(self):
        g = example()
        g.loc[0, "actual_eur"] = np.nan
        g.loc[1, "published"] = pd.NaT
        g.loc[2, "published"] = pd.Timestamp("2025-12-19")
        self.assertEqual(ev.resolved(g, pd.Timestamp("2025-12-19")).player_id.tolist(), [4])
        g.loc[3, "published"] = g.loc[3, "as_of"] + pd.Timedelta(days=200)
        # The third outcome is now public. The fourth falls exactly outside the 200-day window.
        self.assertEqual(ev.resolved(g, pd.Timestamp("2026-12-01")).player_id.tolist(), [3])

    def test_earlier_seasons_only_and_same_publication_cutoff(self):
        g = example()
        data = pd.concat([g, g.assign(season="2026-27"), g.assign(season="2027-28")])
        early = ev.earlier_stages(data, "2026-27", 1, pd.Timestamp("2026-12-17"))
        self.assertEqual(len(early), 1)
        self.assertFalse(early[0]["usable"])
        late = ev.earlier_stages(data, "2026-27", 1, pd.Timestamp("2026-12-18"))
        self.assertTrue(late[0]["usable"])
        self.assertEqual(late[0]["reference"], "2025-26")
        self.assertEqual(late[0]["labels"], 2)
        self.assertEqual(ev.earlier_stages(data, "2025-26", 1, pd.Timestamp("2025-12-18")), [])

    def test_cluster_intervals_are_reproducible(self):
        # Identical two-date records within each player should not narrow the interval.
        ids = np.arange(30)
        x = ids % 2
        np.testing.assert_equal(ev.interval(ids, x), ev.interval(ids.repeat(2), x.repeat(2)))
        self.assertTrue(np.isnan(ev.interval([4, 4], [0, 1])).all())

    def test_advisory_checks_preserve_release_thresholds(self):
        for share in (40, 60):
            checks = ev.monitoring(dict(under_pct=share, coverage_pct=75, worst_band_pct=15))
            self.assertEqual(set(checks.values()), {"pass"})
        checks = ev.monitoring(dict(under_pct=69.1, coverage_pct=86.1, worst_band_pct=6.1))
        self.assertEqual(checks["balance_check"], "warning")
        self.assertEqual(checks["coverage_check"], "pass")

    def test_revised_price_is_not_used_for_freshness(self):
        g = example()
        g.loc[0, "reference_price"] = 15e6
        g.loc[1, "prior_date"] = g.loc[1, "as_of"]
        self.assertEqual(ev.prepare(g).freshness.tolist(), ["unknown", "unknown", "181+", "181+"])
