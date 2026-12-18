import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import pandas as pd

from src.players import Load_tm_values as values
from src.players.Load_tm_players import arrival_ids


class MarketValuesTests(unittest.TestCase):
    def test_outdated_includes_missing_and_strictly_older_than_180_days(self):
        today = pd.Timestamp("2026-12-19")
        frame = pd.DataFrame({"latest": [None, today - pd.Timedelta(days=180),
                                         today - pd.Timedelta(days=181), today]})
        self.assertEqual(values.outdated_players(frame, today).index.tolist(), [0, 2])

    def test_stale_queue_skips_missing_fresh_and_already_updated_prices(self):
        frame = pd.DataFrame(dict(
            minutes=[450, 449, 500, 500, 500, 500],
            model_age_days=[181, 181, 180, 220, None, 210],
            latest_age_days=[181, 181, 181, 15, 400, None],
        ))
        self.assertEqual(values.stale_players(frame).index.tolist(), [0])

    def test_freshness_report_never_contacts_provider(self):
        frame = pd.DataFrame(dict(minutes=[500], model_age_days=[210], latest_age_days=[2]))
        with patch("sys.argv", ["values", "--freshness-report"]), patch.object(values, "engine"), \
                patch.object(values, "freshness", return_value=frame), patch.object(values, "api_key") as key:
            values.main()
            key.assert_not_called()
            self.get.assert_not_called()
            self.assertTrue((values.ROOT.parent / "price_freshness.csv").exists())

    def test_requires_unambiguous_birth_date_and_name(self):
        fpl = pd.DataFrame([dict(code=1, first_name="Luis", second_name="Silva", birth_date="2000-01-01",
                                 known_name=None, web_name="Silva")])
        tm = pd.DataFrame(dict(player_id=[7, 8], name=["Luís Silva", "Luis Silva"],
                               date_of_birth=["2000-01-01", "2000-01-02"]))
        self.assertEqual(arrival_ids(tm, fpl), {7})
        tm["date_of_birth"] = "2000-01-01"
        self.assertEqual(arrival_ids(tm, fpl), set())

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name) / "values"
        self.enterContext(patch.multiple(values, ROOT=root, CACHE=root / "today"))
        self.get = self.enterContext(patch.object(values.requests, "get"))
        self.get.return_value.status_code = 200
        self.graph = {"list": [{"x": 1704063600000, "y": 100000}]}
        self.get.return_value.json.return_value = self.graph
        self.post = self.enterContext(patch.object(values.requests, "post"))
        self.post.return_value.status_code = 200
        self.post.return_value.json.return_value = self.response(1)

    def response(self, player, graph=None):
        return {"success": True, "data": {
            "metadata": {"sourceURL": values.GRAPH.format(player), "statusCode": 200},
            "rawHtml": json.dumps(self.graph if graph is None else graph),
        }}

    def test_default_uses_firecrawl_bearer_and_fresh_raw_html(self):
        self.get.return_value.json.return_value = {"data": {"remainingCredits": 17}}
        self.assertEqual(values.credits_left("key"), 17)
        values.fetch("key", 1)
        for call in [self.get.call_args, self.post.call_args]:
            self.assertEqual(call.kwargs["headers"], {"Authorization": "Bearer key"})
        self.assertEqual(self.post.call_args.kwargs["json"]["maxAge"], 0)
        self.assertEqual(self.post.call_args.kwargs["json"]["formats"], ["rawHtml"])

    def test_wrong_player_never_enters_cache_or_uses_backup(self):
        with self.assertRaises(values.Refused):
            values.fetch("key", 2)
        self.get.assert_not_called()
        self.assertIsNone(values.saved(2))

    def test_empty_graph_does_not_mask_later_requests(self):
        self.post.return_value.json.side_effect = [self.response(1, {"list": []}), self.response(2)]
        self.run_cli("--max-credits", "2")
        self.assertIsNone(values.saved(1))
        self.assertTrue(values.saved(2))

    def test_explicit_scrapingbee_shares_cache(self):
        values.fetch("key", 1, provider="scrapingbee")
        self.get.assert_called_once()
        self.assertEqual(values.fetch(None, 1), (self.graph, False))
        self.post.assert_not_called()

    def test_cache_reuse_and_berlin_date(self):
        data, paid = values.fetch("key", 1)
        self.assertTrue(paid)
        self.assertEqual(str(values.rows(1, data)[0]["date"]), "2024-01-01")
        self.assertFalse(values.fetch(None, 1)[1])
        self.post.assert_called_once()
        self.get.assert_not_called()

    def run_cli(self, *args):
        players = pd.DataFrame(dict(tm_player_id=[1, 2, 3], player_name=list("ABC"), minutes=90, priced=False))
        with patch("sys.argv", ["values", "--dry-run", "--pause", "0", *args]), patch.multiple(
            values, engine=Mock(), players=Mock(return_value=players),
            api_key=Mock(return_value="key"), credits_left=Mock(return_value=20)
        ):
            values.main()

    def test_live_probe_skips_saved_player(self):
        values.fetch("key", 1)
        self.post.return_value.json.return_value = self.response(2)
        self.run_cli("--test")
        self.assertTrue(values.saved(2))
        self.assertIsNone(values.saved(3))

    def test_refusal_stops_and_is_not_cached(self):
        self.post.return_value.json.side_effect = [self.response(1), ValueError("HTML")]
        with self.assertRaisesRegex(SystemExit, "Stopped early"):
            self.run_cli()
        self.assertEqual(self.post.call_count, 2)
        self.assertTrue(values.saved(1))
        self.assertIsNone(values.saved(2))

    def test_failed_attempt_counts_toward_cap(self):
        self.post.return_value.json.return_value = self.response(1, {"list": [{"y": -1}]})
        with self.assertRaises(SystemExit):
            self.run_cli("--max-credits", "1")
        self.post.assert_called_once()
        self.assertIsNone(values.saved(1))
