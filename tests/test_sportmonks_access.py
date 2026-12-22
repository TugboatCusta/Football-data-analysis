# The Sportmonks free plan rotates its leagues: losing access must never remove saved data or stop the refresh.
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

with patch.object(sys, "path", [str(Path("src/players").resolve()), *sys.path]):
    import Load_contracts as contracts
    import Load_sportmonks as sm
    import Load_transfers as transfers

# what Sportmonks really sends (HTTP 200) for a league outside the plan
NO_ACCESS = {"message": "No result(s) found matching your request."}
SEASONS = {"data": {"seasons": [{"id": 1, "name": "2026/2027", "finished": False}]}}


def match(id_, state=5, players=11):
    return {"id": id_, "state_id": state, "participants": [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}],
            "statistics": [{}] * 20, "events": [{}] * 6, "scores": [{}] * 4, "formations": [{}] * 2,
            "lineups": [{"details": [{}] * 10}] * players}


class FakeApi:
    requests = 0

    def __init__(self, league=SEASONS, fixtures=None, squad=None):
        self.league, self.fixtures, self.squad = league, fixtures, squad

    def get(self, path, **params):
        if "/leagues/" in path:
            return self.league
        if "/squads/" in path:
            return self.squad
        if "/transfers/" in path:
            raise AssertionError("transfers requested without access")
        return self.fixtures


class SportmonksAccessTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for module in (sm, transfers):
            p = patch.object(module, "RAW_DIR", Path(folder.name))
            p.start()
            self.addCleanup(p.stop)
        self.season = Path(folder.name) / "Premier League" / "2026-27"
        sm.write_gz(self.season / "page_01.json.gz", [match(1), match(2, state=1)])

    def fetch(self, api):
        with redirect_stdout(StringIO()) as out:
            sm.fetch(api, ["Premier League"], set())
        saved = {fx["id"]: fx for p in self.season.glob("page_*.json.gz") for fx in sm.read_gz(p)}
        return saved, out.getvalue()

    def test_no_access_keeps_saved_matches(self):
        for api in (FakeApi(league=NO_ACCESS), FakeApi(fixtures=NO_ACCESS), FakeApi(fixtures={"data": [], **NO_ACCESS})):
            saved, out = self.fetch(api)
            self.assertEqual(saved, {1: match(1), 2: match(2, state=1)})
            self.assertIn("keeping", out)

    def test_refused_league_is_skipped_but_a_bad_key_stops(self):
        for league, stat_list, expected in ((403, 200, None), (401, 200, None), (401, 401, SystemExit)):
            with patch.dict("os.environ", SPORTMONKS_API_TOKEN="x"):
                api = sm.Api()
            api.s = MagicMock()
            api.s.get = lambda url, **_: MagicMock(status_code=stat_list if url.endswith("/core/types") else league)
            if expected:
                with self.assertRaises(expected):
                    sm.league_seasons(api, "Premier League")
            else:
                self.assertIsNone(sm.league_seasons(api, "Premier League"))

    def test_access_again_adds_matches_and_corrections(self):
        new = [match(1, players=10), match(2), match(3)]
        saved, _ = self.fetch(FakeApi(fixtures={"data": new}))
        self.assertEqual(saved, {fx["id"]: fx for fx in new})

    def test_thin_reply_does_not_replace_full_match(self):
        for thin in (match(1, players=0), {"id": 1, "state_id": 5}, match(1, state=1)):
            saved, out = self.fetch(FakeApi(fixtures={"data": [thin, match(3)]}))
            self.assertEqual(saved[1], match(1))
            self.assertIn(3, saved)
            self.assertIn("kept from the saved copy", out)

    def test_contracts_keep_last_snapshot(self):
        with (patch.object(sm, "Api", lambda: FakeApi(NO_ACCESS, squad={"data": []})),
              patch.object(contracts, "engine", side_effect=AssertionError("database touched")),
              patch.object(sys, "argv", ["Load_contracts.py"]), redirect_stdout(StringIO()) as out):
            contracts.main()
        self.assertIn("keeping the last contract snapshot", out.getvalue())
        self.assertFalse(list(sm.RAW_DIR.glob("squads/**/*.gz")))

    def test_empty_squads_with_access_still_stop(self):
        with (patch.object(sm, "Api", lambda: FakeApi(squad={"data": []})),
              patch.object(sys, "argv", ["Load_contracts.py"]), redirect_stdout(StringIO()),
              self.assertRaises(SystemExit)):
            contracts.main()

    def test_transfers_left_alone(self):
        with (patch.object(transfers, "Api", lambda: FakeApi(NO_ACCESS)),
              patch.object(transfers, "engine", side_effect=AssertionError("database touched")),
              redirect_stdout(StringIO()) as out):
            transfers.refresh()
        self.assertIn("keeping the saved transfers", out.getvalue())
