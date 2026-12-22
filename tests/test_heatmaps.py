"""Heatmap cells, saved progress and the match endpoint."""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "players"))
import Fetch_heatmaps as fetch  # noqa: E402
import Load_heatmaps as load  # noqa: E402
from Load_heatmaps import COLS, ROWS, cells, regular  # noqa: E402
from api import main, queries  # noqa: E402
from scripts.snapshot import TABLES  # noqa: E402


class FakeApi:
    def __init__(self, allowed):
        self.allowed, self.asked = allowed, []

    def get(self, path):
        if len(self.asked) == self.allowed:
            raise fetch.OutOfRequests
        self.asked.append(path)
        if path.endswith("lineups"):
            person = lambda i, minutes: {"player": {"id": i, "name": f"P{i}"}, "jerseyNumber": str(i), "statistics": {"minutesPlayed": minutes}}
            return {"home": {"players": [person(1, 90), person(2, 0)]}, "away": {"players": [person(3, 10)]}}
        if path.startswith("/players"):
            return {"heatmap": [{"x": 1.0, "y": 2.0}]}
        return {"playerPoints": [{"x": 50.0, "y": 50.0}], "goalkeeperPoints": []}


class HeatmapFiles(unittest.TestCase):
    def test_cells_put_the_left_wing_on_top_and_attack_to_the_right(self):
        self.assertEqual(cells([[0, 100]]), [0])
        self.assertEqual(cells([[100, 100]]), [COLS - 1])
        self.assertEqual(cells([[0, 0]]), [(ROWS - 1) * COLS])
        self.assertEqual(cells([[100, 0]]), [ROWS * COLS - 1])
        # corners are taken from just outside the pitch in some records
        self.assertEqual(cells([[101, -1]]), [ROWS * COLS - 1])

    def test_player_without_a_lineup_needs_the_shirt_and_the_name(self):
        old, new = SimpleNamespace(player_name="Robert Sánchez"), SimpleNamespace(player_name="Emiliano Martínez")
        self.assertIs(regular([old, new], "E. Martinez"), new)
        self.assertIs(regular([old, new], "R. Sánchez"), old)
        self.assertIsNone(regular([old], "E. Martínez"))
        self.assertIsNone(regular([], "E. Martínez"))

    def test_empty_reply_does_not_count_as_a_full_match(self):
        full = {"kickoff": "2026-12-20T14:00:00+00:00", "home": "A", "away": "B", "players": {"1": [[1, 2]], "2": [[3, 4]]},
                "teams": {s: {"players": [[1, 2]], "goalkeeper": []} for s in fetch.SIDES},
                "lineup": [{"id": 1, "name": "P", "side": "home", "shirt": 1}, {"id": 2, "name": "Q", "side": "away", "shirt": 1}]}
        no_player = {**full, "players": {"1": [[1, 2]], "2": []}}
        no_team = {**full, "teams": {**full["teams"], "away": {"players": [], "goalkeeper": []}}}
        with tempfile.TemporaryDirectory() as folder, patch.object(load, "FETCHED_DIR", Path(folder)):
            for i, m in enumerate((full, no_player, no_team)):
                fetch.write_gz(Path(folder) / "2026-27" / f"{i}.json.gz", m)
            self.assertEqual([m["complete"] for m in load.sportsapipro_matches()], [True, False, False])

    def test_download_carries_on_where_it_stopped(self):
        match = {"id": 9, "kickoff": "2026-01-01T15:00:00+00:00", "home": "A", "away": "B", "home_id": 1, "away_id": 2}
        with tempfile.TemporaryDirectory() as folder, patch.object(fetch, "FETCHED_DIR", Path(folder)):
            first = FakeApi(1)
            with self.assertRaises(fetch.OutOfRequests):
                fetch.fetch_teams(first, "2025-26", match)
            second = FakeApi(99)
            fetch.fetch_teams(second, "2025-26", match)
            fetch.fetch_players(second, "2025-26", match)
            self.assertEqual(first.asked + second.asked, [
                "/match/9/heatmap/1", "/match/9/heatmap/2", "/match/9/lineups",
                "/players/1/match/9/heatmap", "/players/3/match/9/heatmap"])   # not the unused substitute
            third = FakeApi(0)
            fetch.fetch_teams(third, "2025-26", match)
            fetch.fetch_players(third, "2025-26", match)

    def test_only_a_recent_empty_heatmap_is_asked_for_again(self):
        now = datetime.now(timezone.utc)
        self.assertFalse(fetch.settled({"kickoff": (now - timedelta(days=1)).isoformat()}, []))
        self.assertTrue(fetch.settled({"kickoff": (now - timedelta(days=30)).isoformat()}, []))
        self.assertFalse(fetch.settled({"kickoff": (now - timedelta(days=30)).isoformat()}, None))

    def test_heatmaps_are_published(self):
        self.assertIn("match_heatmaps", TABLES)


class HeatmapApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = create_engine(main.engine.url, connect_args={"options": "-c default_transaction_read_only=on"})
        cls.addClassCleanup(db.dispose)
        cls.enterClassContext(patch.object(main, "engine", db))
        cls.client = cls.enterClassContext(TestClient(main.app))
        with db.connect() as conn:
            cls.loaded = conn.execute(text("SELECT to_regclass('match_heatmaps')")).scalar()

    def test_match_with_heatmaps(self):
        if not self.loaded:
            self.skipTest("match_heatmaps isn't loaded here")
        where = {"home": "Burnley", "away": "Man City", "date": "2023-08-11"}
        self.assertIs(self.client.get("/match", params=where).json()["heatmap"], True)
        d = self.client.get("/match/heatmap", params=where).json()
        for side in ("home", "away"):
            self.assertGreaterEqual(len(d[side]["players"]), 11)
            every = d[side]["cells"] + [c for p in d[side]["players"] for c in p["cells"]]
            self.assertTrue(all(0 <= c < COLS * ROWS for c in every))
            # the goalkeeper is listed first and isn't part of the team's map
            self.assertEqual(len(d[side]["cells"]), sum(len(p["cells"]) for p in d[side]["players"][1:]))

    def test_player_without_an_id_is_not_taken_for_the_team(self):
        rows = [dict(side="home", id=None, name="A. New", cells=[1]), dict(side="home", id=None, name=None, cells=[2, 3])]
        conn = MagicMock()
        conn.execute.return_value.mappings.return_value.all.return_value = rows
        with patch.object(queries, "_has_heatmap", return_value=True):
            d = queries.get_match_heatmap(conn, "A", "B", "2026-12-20")
        self.assertEqual(d["home"], {"cells": [2, 3], "players": [{"id": None, "name": "A. New", "cells": [1]}]})

    def test_match_without_heatmap(self):
        self.assertEqual(self.client.get("/match/heatmap", params={"home": "Arsenal", "away": "Nobody", "date": "2023-08-11"}).status_code, 404)

    def test_site_without_the_table_leaves_the_section_out(self):
        with patch.object(queries, "_has_heatmap", return_value=None):
            m = self.client.get("/match", params={"home": "Burnley", "away": "Man City", "date": "2023-08-11"}).json()
        self.assertIsNone(m["heatmap"])


if __name__ == "__main__":
    unittest.main()
