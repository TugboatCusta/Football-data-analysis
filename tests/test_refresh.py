import sys
import unittest
from contextlib import redirect_stdout
from importlib import import_module
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

import pandas as pd
import requests

from scripts import refresh
from scripts.refresh import refresh_steps
from src.matches.Load_fpl_fixtures import check_complete, is_finished, season_of
from src.players import Load_fpl_players
from src.players.Build_player_tables import assign_ids
from src.players.Match_players import review_table

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "players"))
import Value_players  # noqa: E402

validate_keys = import_module("src.matches.Data-to-PostgreSQL").validate_keys


class RefreshTests(unittest.TestCase):
    def test_equal_scores_have_stable_review_shortlist(self):
        people = pd.DataFrame([dict(fpl_code=1, full_name="A", web_name="A", birth_date=pd.Timestamp("2001-01-01"),
                                    position="DEF", minutes=100, seasons="2025-26")])
        review = pd.DataFrame([dict(fpl_code=1, reason="tie")])
        tm = pd.DataFrame(dict(player_id=[1, 2, 3, 4], name=list("ABCD"),
                               position="Defender", date_of_birth=pd.Timestamp("2001-01-01")))
        scores = pd.DataFrame(dict(fpl_code=1, tm_player_id=[2, 4, 1, 3], name_score=60, shared_club_seasons=1))
        for order in (scores, scores.iloc[::-1]):
            top = review_table(review, people, tm, order).top_candidates.iloc[0]
            self.assertEqual([s[0] for s in top.split(" | ")], list("ABC"))

    def test_missing_candidate_details_do_not_stop_review(self):
        people = pd.DataFrame([dict(fpl_code=1, full_name="A", web_name="A", birth_date=pd.Timestamp("2001-01-01"),
                                    position="DEF", minutes=100, seasons="2025-26")])
        review = pd.DataFrame([dict(fpl_code=1, reason="tie")])
        tm = pd.DataFrame(dict(player_id=[1, 2], name=["A", "B"], position=[None, "Defender"],
                               date_of_birth=[pd.Timestamp("2001-01-01"), pd.NaT]))
        scores = pd.DataFrame(dict(fpl_code=1, tm_player_id=[1, 2], name_score=60, shared_club_seasons=1))
        top = review_table(review, people, tm, scores).top_candidates.iloc[0]
        self.assertIn("position unknown", top)
        self.assertIn("born unknown", top)

    def test_preserves_ids_and_never_recycles_absent_code(self):
        old = pd.DataFrame({"player_id": [12, 21], "fpl_code": [100, 200]})
        rows = pd.DataFrame({"fpl_code": [300, 100], "player_name": ["AAA", "Renamed"]})
        self.assertEqual(assign_ids(rows, old).player_id.tolist(), [22, 12])

    def test_reject_ambiguous_identities(self):
        old = pd.DataFrame({"player_id": [1, 2], "fpl_code": [10, 20]})
        for existing, new in [(old, [10, 10]), (old, [10, None]),
                              (old.assign(player_id=1), [10]), (old.assign(fpl_code=10), [20])]:
            with self.assertRaises(ValueError):
                assign_ids(pd.DataFrame({"fpl_code": new}), existing)

    def test_rescheduled_duplicate_is_rejected(self):
        rows = pd.DataFrame({"season": ["2026-27"] * 2, "home_team": ["A", "A"],
                             "away_team": ["B", "B"], "match_date": ["2026-08-09", "2026-08-10"]})
        with self.assertRaises(ValueError):
            validate_keys(rows)
        validate_keys(rows.assign(season=["2025-26", "2026-27"]))

    def test_full_time_score_counts_before_bonus_points(self):
        raw = pd.DataFrame(dict(finished=[True, False, False, False], finished_provisional=[True, True, True, False],
                                team_h_score=[1, 2, None, 1], team_a_score=[0, 2, None, 0]))
        self.assertEqual(is_finished(raw).tolist(), [True, True, False, False])

    def test_dependencies(self):
        for matches in (True, False):
            steps = list(refresh_steps(matches, True))
            relink = next(s for s in steps if "Load_sportmonks" in s)
            self.assertEqual("--no-fetch" in relink, not matches)
            sequence = ["Load_fpl_players", "Load_tm_players", "Load_teams", "Match_players",
                        "Build_player_tables", "Load_sportmonks", "Build_player_seasons", "Value_players"]
            positions = [next(i for i, s in enumerate(steps) if name in s) for name in sequence]
            self.assertEqual(positions, sorted(positions))
        fixtures = "src/matches/Load_fpl_fixtures.py"
        # FPL results load on every refresh, even before football-data.co.uk has them
        self.assertEqual(list(refresh_steps(False, False)), [fixtures, "src/players/Load_transfers.py"])
        for matches in (True, False):
            self.assertEqual(list(refresh_steps(matches, True)).count(fixtures), 1)
        self.assertNotIn("src/players/Build_player_tables.py", list(refresh_steps(True, False)))
        # played matches without detailed stats are fetched even with no new results
        self.assertEqual(list(refresh_steps(False, False, True)),
                         [fixtures, "src/players/Load_sportmonks.py", "src/players/Load_transfers.py"])
        self.assertIn("src/players/Load_sportmonks.py", list(refresh_steps(False, True, True)))


def results(n, home_goals=1):
    return ("Date,HomeTeam,AwayTeam,FTHG,FTAG,FTR\n"
            + "".join(f"01/09/2026,A{i},B,{home_goals},0,H\n" for i in range(n))).encode()


# the whole refresh in a temporary folder: no network, no database, no steps really run
class RefreshRecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.csv = self.folder / refresh.current_season()[1].name
        self.csv.write_bytes(results(10))

    def run_refresh(self, reply, step_fails=False, args=()):
        ran, out = [], StringIO()

        def steps(chosen):
            ran.extend(chosen)
            if step_fails:
                sys.exit("a step failed")

        with (patch.object(refresh, "DATA_DIR", self.folder), patch.object(refresh, "PENDING", self.folder / "pending"),
              patch.object(refresh, "run_steps", steps), patch.object(refresh, "matches_without_stats", lambda: 0),
              patch.object(refresh, "refresh_heatmaps", lambda: ran.append("heatmaps")),
              patch.object(refresh, "refresh_archetypes", lambda heatmaps: ran.append(f"styles, heatmaps {heatmaps}")),
              patch.object(refresh.requests, "get", **reply), patch.object(sys, "argv", ["refresh", *args]),
              redirect_stdout(out)):
            if step_fails:
                with self.assertRaises(SystemExit):
                    refresh.main()
            else:
                refresh.main()
        return "src/matches/Elo.py" in ran, ran, out.getvalue()

    def sends(self, content):
        return {"return_value": MagicMock(content=content)}

    def test_failed_rebuild_runs_again(self):
        self.assertTrue(self.run_refresh(self.sends(results(12)), step_fails=True)[0])
        self.assertTrue(self.run_refresh(self.sends(results(12)))[0])
        self.assertFalse(self.run_refresh(self.sends(results(12)))[0])

    def test_corrected_score_rebuilds(self):
        self.assertFalse(self.run_refresh(self.sends(results(10)))[0])
        self.assertTrue(self.run_refresh(self.sends(results(10, 2)))[0])

    def test_source_problems_keep_the_file_and_carry_on(self):
        problems = [{"side_effect": requests.ConnectionError("down")}, self.sends(b""),
                    self.sends(b"<html>sorry</html>"), self.sends(results(9))]
        for reply in problems:
            rebuilt, ran, out = self.run_refresh(reply)
            self.assertFalse(rebuilt)
            self.assertEqual(ran, [refresh.FIXTURES, "src/players/Load_transfers.py", "heatmaps"])
            self.assertIn("WARNING: football-data.co.uk not updated", out)
            self.assertEqual(self.csv.read_bytes(), results(10))
        # --force still rebuilds, from the saved file
        self.assertTrue(self.run_refresh(problems[0], args=["--force"])[0])
        self.assertEqual(self.csv.read_bytes(), results(10))

    def test_heatmaps_can_be_left_out(self):
        self.assertNotIn("heatmaps", self.run_refresh(self.sends(results(10)), args=["--no-heatmaps"])[1])

    def test_playing_styles_come_last_with_players(self):
        same = self.sends(results(10))
        self.assertEqual(self.run_refresh(same, args=["--players"])[1][-2:], ["heatmaps", "styles, heatmaps True"])
        self.assertEqual(self.run_refresh(same, args=["--players", "--no-heatmaps"])[1][-1], "styles, heatmaps False")

    def test_dry_run_changes_nothing(self):
        self.assertEqual(self.run_refresh(self.sends(results(12)), args=["--dry-run"])[1], [])
        self.assertEqual([p.name for p in self.folder.iterdir()], [self.csv.name])
        self.assertEqual(self.csv.read_bytes(), results(10))


class HeatmapStepTests(unittest.TestCase):
    def run_step(self, before, after, run):
        with (patch.object(refresh, "matches_without_heatmap", side_effect=[before, after]),
              patch.object(refresh.subprocess, "run", **run) as ran, redirect_stdout(StringIO()) as out):
            refresh.refresh_heatmaps()
        return [c.args[0][1:] for c in ran.call_args_list], out.getvalue()

    def test_nothing_runs_when_every_match_has_one(self):
        self.assertEqual(self.run_step([], [], {}), ([], ""))

    def test_downloads_every_season_that_has_none(self):
        ran, _ = self.run_step([("2025-26", "A v B"), ("2024-25", "A v B"), ("2025-26", "C v D")], [],
                               {"return_value": MagicMock(returncode=0)})
        self.assertEqual(ran[0][1:], ["--seasons", "2024-25,2025-26"])

    def test_downloads_only_this_season_then_loads(self):
        ran, out = self.run_step([("2026-27", "A v B"), ("2026-27", "C v D")], [("2026-27", "C v D")],
                                 {"return_value": MagicMock(returncode=0)})
        self.assertEqual([Path(c[0]).name for c in ran], ["Import_pannadata.py", "Load_heatmaps.py"])
        self.assertEqual(ran[0][1:], ["--seasons", "2026-27"])
        self.assertIn("Still no heatmap: C v D.", out)
        self.assertNotIn("WARNING", out)

    def test_a_problem_is_a_warning_and_the_load_still_runs(self):
        match = [("2026-27", "A v B")]
        for run in ({"return_value": MagicMock(returncode=1)},
                    {"side_effect": refresh.subprocess.TimeoutExpired("x", 1)}):
            ran, out = self.run_step(match, match, run)
            self.assertEqual((len(ran), out.count("WARNING")), (2, 2))


class ArchetypeStepTests(unittest.TestCase):
    def run_step(self, run, **options):
        with patch.object(refresh.subprocess, "run", **run) as ran, redirect_stdout(StringIO()) as out:
            refresh.refresh_archetypes(**options)
        return ran.call_args.args[0][2:], out.getvalue()

    def test_heatmaps_switch_is_passed_on(self):
        fine = {"return_value": MagicMock(returncode=0)}
        self.assertEqual(self.run_step(fine)[0], [])
        args, out = self.run_step(fine, heatmaps=False)
        self.assertEqual(args, ["--no-heatmaps"])
        self.assertNotIn("WARNING", out)

    def test_a_problem_is_only_a_warning(self):
        for run in ({"return_value": MagicMock(returncode=1)},
                    {"side_effect": refresh.subprocess.TimeoutExpired("x", 1)}):
            self.assertIn("failed. Saved playing styles are kept", self.run_step(run)[1])


class NewSeasonTests(unittest.TestCase):
    def test_season_comes_from_fpl_dates(self):
        self.assertEqual(season_of("2026-08-21T19:00:00Z"), "2026-27")
        self.assertEqual(season_of("2099-08-14T19:00:00Z"), "2099-00")
        with self.assertRaises(SystemExit):
            season_of(None)
        feed = {"events": [{"deadline_time": "2027-08-13T17:30:00Z"}]}
        self.assertEqual(Load_fpl_players.seasons_to(feed)[::7], ["2020-21", "2027-28"])

    def test_incomplete_fixture_list_is_refused(self):
        games = pd.DataFrame([(h, a) for h in range(20) for a in range(20) if h != a], columns=["team_h", "team_a"])
        check_complete(games)
        for bad in (games.iloc[0:0], games.iloc[1:], games.assign(team_h=games["team_h"].replace(0, 1))):
            with self.assertRaises(SystemExit):
                check_complete(bad)

    def test_values_wait_for_a_reviewed_season(self):
        source = MagicMock(matches=pd.DataFrame({"season": ["2026-27", "2098-99"]}))
        out = StringIO()
        with (patch.object(Value_players.vd, "load", return_value=source), redirect_stdout(out),
              patch.object(Value_players, "live_rows", side_effect=AssertionError("must not forecast"))):
            Value_players.run(None)
        self.assertIn("WARNING: player values not updated, 2098-99", out.getvalue())

    def test_archive_gaps(self):
        missing = requests.HTTPError(response=MagicMock(status_code=404))
        with patch.object(Load_fpl_players, "read_csv", side_effect=missing), redirect_stdout(StringIO()):
            self.assertTrue(Load_fpl_players.load_gameweeks("2027-28", {"events": []}).empty)
            with self.assertRaises(requests.HTTPError):
                Load_fpl_players.load_gameweeks("2026-27")
        with patch.object(Load_fpl_players, "read_csv", lambda url: pd.DataFrame({"GW": [1, 10]})):
            self.assertEqual(len(Load_fpl_players.load_gameweeks("2026-27", {"events": []})), 2)
            with self.assertRaises(SystemExit):
                Load_fpl_players.load_gameweeks("2026-27")
