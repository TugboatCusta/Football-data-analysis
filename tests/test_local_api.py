"""Read-only integration checks. Start the populated local API on port 8000 first."""
import unittest

import requests


class PremierLeagueTests(unittest.TestCase):
    def get(self, path, expected=200, **params):
        response = requests.get(f"http://127.0.0.1:8000/{path}", params=params, timeout=30)
        self.assertEqual(response.status_code, expected, response.url)
        return response.json()

    def test_schedule_and_match_pages(self):
        data = self.get("fixtures")
        games = [g for week in data["gameweeks"].values() for g in week]
        pairs = {(g["home_team"], g["away_team"]) for g in games}
        self.assertEqual(len(pairs), len(games))
        self.assertIn(str(data["next_gameweek"]), data["gameweeks"])
        for g in games:
            for k in ("home_goals", "away_goals"):
                self.assertEqual(g[k] is not None, g["finished"])
        for finished in {g["finished"] for g in games}:
            game = next(g for g in games if g["finished"] == finished)
            match = self.get("match", home=game["home_team"], away=game["away_team"])
            self.assertEqual(match["finished"], finished)
            if finished:
                self.assertEqual(match["score"], [game["home_goals"], game["away_goals"]])

    def test_club_profiles(self):
        table = self.get("table")
        self.assertEqual(len({r["team"] for r in table}), 20)
        for row in table:
            team = row["team"]
            with self.subTest(team=team):
                club = self.get("team", name=team)
                self.assertEqual(club["team"], team)
                games = [g for g in club["fixtures"] if g["season"] == club["season"]]
                self.assertEqual(len(games), 38)
                self.assertEqual(sum(g["finished"] for g in games), row["played"])
                self.assertEqual(club["squad"], self.get("squad", team=team))

    def test_league_and_player(self):
        seasons = self.get("league/seasons")
        self.assertIn(seasons["current"], seasons["seasons"])
        for view in ("home", "away", "last5"):
            self.assertEqual(len(self.get("table", view=view)), 20)
        for kind in ("teams", "players"):
            self.assertTrue(self.get("leaders/" + kind)["cards"])
        player = self.get("players/top-values")["players"][0]
        self.assertIn(player["id"], {p["id"] for p in self.get("players")})
        self.assertEqual(self.get("player", id=player["id"])["id"], player["id"])

    def test_predictions(self):
        schedule = self.get("fixtures")
        week = schedule["next_gameweek"]
        games = schedule["gameweeks"][str(week)]
        upcoming = {(g["home_team"], g["away_team"]) for g in games if not g["finished"]}
        if not upcoming:
            self.skipTest("No upcoming games in the selected week")
        predictions = self.get("predictions", gameweek=week)["predictions"]
        self.assertTrue(predictions)
        for p in predictions:
            self.assertIn((p["home_team"], p["away_team"]), upcoming)
            values = [p[key] for key in ("home_win", "draw", "away_win")]
            self.assertTrue(all(0 <= v <= 1 for v in values))
            # The API rounds each outcome separately to three decimals.
            self.assertAlmostEqual(sum(values), 1, delta=0.0016)

    def test_validation(self):
        self.get("team", 404, name="Unknown FC")
        self.get("predictions", 422, gameweek=39)
        self.get("table", 422, view="invalid")
