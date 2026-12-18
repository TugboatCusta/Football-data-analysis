"""Read-only integration checks against the configured development database."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from api import main


class PremierLeagueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = create_engine(main.engine.url, connect_args={"options": "-c default_transaction_read_only=on"})
        cls.addClassCleanup(db.dispose)
        cls.enterClassContext(patch.object(main, "engine", db))
        cls.client = cls.enterClassContext(TestClient(main.app))

    def get(self, path, expected=200, **params):
        response = self.client.get(f"/{path}", params=params)
        self.assertEqual(response.status_code, expected, response.url)
        return response.json()

    def test_directory_compression_preserves_data(self):
        plain = self.client.get("/players/directory", headers={"Accept-Encoding": "identity"})
        zipped = self.client.get("/players/directory", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(plain.status_code, 200)
        self.assertEqual(zipped.status_code, 200)
        self.assertNotIn("content-encoding", plain.headers)
        self.assertEqual(zipped.headers["content-encoding"], "gzip")
        self.assertLess(int(zipped.headers["content-length"]), len(plain.content))
        self.assertEqual(zipped.json(), plain.json())

    def test_value_rankings_use_nearest_range_boundary(self):
        board = self.get("values", top=50)
        top = self.get("values", top=5)
        for side in ("undervalued", "overvalued"):
            rows = board[side]
            self.assertEqual(top[side], rows[:5])
            for row in rows:
                gap = (row["performance_low_eur"] - row["price_eur"] if side == "undervalued"
                       else row["price_eur"] - row["performance_high_eur"])
                self.assertEqual(row["gap_eur"], gap)
                self.assertGreaterEqual(gap, 0)
                self.assertGreaterEqual(row["minutes"], 450)
                self.assertTrue(row["price_date"])
                # the list leads with the next price, so every labelled player needs one
                self.assertGreater(row["forecast_eur"], 0)
            self.assertEqual(rows, sorted(rows, key=lambda row: (-row["gap_eur"], row["id"])))

    def test_profile_matches_value_board(self):
        row = self.get("values")["undervalued"][0]
        player = self.get("player", id=row["id"])
        for key in ("price_eur", "forecast_eur", "performance_eur", "performance_label"):
            self.assertEqual(player["valuation"][key], row[key])
        self.assertEqual(player["model_values"][-1]["value_eur"], row["performance_eur"])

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
        directory = {p["id"]: p for p in self.get("players/directory")["players"]}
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
                for player in club["squad"]["players"]:
                    for field in ("minutes", "starts", "goals", "assists", "xg", "xa", "saves", "fpl_points"):
                        self.assertEqual(player[field], directory[player["id"]][field], (player["name"], field))

    def test_directory_matches_profile_season_totals(self):
        directory = self.get("players/directory")
        players = {p["id"]: p for p in directory["players"]}
        self.assertEqual(len(players), len(directory["players"]))
        # Check all registered players in one query, including those without a season row.
        with main.engine.connect() as conn:
            rows = conn.exec_driver_sql("""
                SELECT s.player_id, ps.minutes, ps.starts, ps.goals, ps.assists, ps.saves,
                       ps.xg, ps.xa, ps.goals_per90, s.fpl_points, s.clean_sheets
                FROM player_season_stats s LEFT JOIN player_seasons ps
                  ON ps.player_id = s.player_id AND ps.season = s.season AND ps.is_season_view
                WHERE s.season = %s
            """, (directory["season"],)).mappings().all()
        self.assertEqual(set(players), {r["player_id"] for r in rows})
        for row in rows:
            player = players[row["player_id"]]
            with self.subTest(player=player["name"]):
                for field in ("minutes", "starts", "goals", "assists", "saves", "fpl_points", "clean_sheets"):
                    self.assertEqual(player[field], row[field], field)
                for field in ("xg", "xa", "goals_per90"):
                    value = row[field]
                    self.assertEqual(player[field], None if value is None else round(float(value), 2), field)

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
