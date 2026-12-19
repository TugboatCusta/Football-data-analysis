import unittest
from importlib import import_module

import pandas as pd

from scripts.refresh import refresh_steps
from src.matches.Load_fpl_fixtures import is_finished
from src.players.Build_player_tables import assign_ids
from src.players.Match_players import review_table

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
