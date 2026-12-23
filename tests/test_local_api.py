"""Read-only integration checks against the configured development database."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from api import main, queries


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
                # the list shows the next price, so every labelled player needs one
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
            if not finished:
                for side in ("home", "away"):
                    self.assertTrue(all(p["photos"] for p in match[side]["preview"]["players"] if p["rated"]))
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
                self.assertTrue(all(p["photos"] for p in club["leaders"]))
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

    def test_styles(self):
        styles = self.get("styles")
        self.assertEqual(len(styles["teams"]), 20)
        for team, t in styles["teams"].items():
            with self.subTest(team=team):
                main = [k for k in t["tags"] if k != "Crosses"]
                self.assertTrue(main)
                self.assertFalse({"Direct", "Short"} <= set(main))
                self.assertTrue(main == ["Mixed"] or "Mixed" not in main)
                self.assertGreaterEqual(t["games"], 10)
        for key in ("possession", "long", "crosses", "aerials"):
            values = [t[key] for t in styles["teams"].values()]
            self.assertTrue(min(values) < styles["average"][key] < max(values), key)

    def test_club_style(self):
        table = self.get("table")
        for row in table:
            with self.subTest(team=row["team"]):
                d = self.get("team/style", name=row["team"])
                fixtures = [g for g in self.get("team", name=row["team"])["fixtures"] if g["season"] == d["season"] and g["finished"]]
                want = {(g["date"], g["away"] if g["home"] == row["team"] else g["home"]) for g in fixtures}
                self.assertTrue({(m["date"], m["opponent"]) for m in d["matches"]} <= want)
                self.assertEqual(sum(f["matches"] for f in d["formations"]), sum(m["formation"] is not None for m in d["matches"]))
                self.assertEqual(len({p["id"] or p["name"] for p in d["eleven"]}), 11)
                self.assertLessEqual(max(p["starts"] for p in d["eleven"]), d["formations"][0]["matches"])
                for s in d["seasons"]:
                    # long balls weren't recorded properly that season, so it's a gap and never a zero
                    self.assertEqual(s["tags"] is None, s["season"] == "2020-21")
        # a left-back and a right-back who have started there all season must not swap sides between home and away
        places = {p["name"]: p["slot"] for p in self.get("team/style", name="Liverpool")["eleven"]}
        self.assertEqual(places.get("Milos Kerkez", "2:1"), "2:1")
        self.get("team/style", 404, name="Unknown FC")

    def test_played_differently(self):
        find = lambda **q: self.get("match", **q)
        # a finished season: "usual" moves with every new match, so this season's flags can come and go
        match = find(home="Newcastle", away="Leicester", date="2023-05-22")
        leicester = next(x for x in match["played_differently"] if x["team"] == "Leicester")
        self.assertTrue(leicester["possession"]["flag"] and leicester["possession"]["value"] < leicester["possession"]["expected"])
        self.assertTrue(leicester["long"]["flag"] and leicester["long"]["value"] > leicester["long"]["expected"])
        with main.engine.connect() as conn:
            red = conn.exec_driver_sql("""SELECT home_team AS home, away_team AS away, match_date::text AS date FROM matches
                WHERE season = '2025-26' AND home_reds + away_reds > 0 ORDER BY match_date LIMIT 3""").mappings().all()
            old = conn.exec_driver_sql("""SELECT home_team AS home, away_team AS away, match_date::text AS date FROM matches
                WHERE season = '2020-21' ORDER BY match_date LIMIT 1""").mappings().one()
        for q in [*red, old]:
            self.assertEqual(find(**q)["played_differently"], [])
        self.assertAlmostEqual(queries._fit([(1, 0), (1, 1), (1, 2)], [1, 3, 5])[1], 2)

    def test_style_rules(self):
        clubs = {f"C{i}": {"possession": 60 - i, "long": 10 + i, "crosses": 4} for i in range(20)}
        tags = queries._style_tags(clubs)
        self.assertEqual([t for t in clubs if "Possession" in tags[t]], [f"C{i}" for i in range(6)])
        # C6 edges past C5: not clearly, so both keep what they had; then clearly, so they swap
        close = {**clubs, "C5": {**clubs["C5"], "possession": 54.4}, "C6": {**clubs["C6"], "possession": 54.8}}
        self.assertEqual("Possession" in queries._style_tags(close, tags)["C5"], True)
        self.assertEqual("Possession" in queries._style_tags(close, tags)["C6"], False)
        clear = {**clubs, "C5": {**clubs["C5"], "possession": 53}, "C6": {**clubs["C6"], "possession": 56}}
        self.assertEqual("Possession" in queries._style_tags(clear, tags)["C5"], False)
        self.assertEqual("Possession" in queries._style_tags(clear, tags)["C6"], True)

    def test_styles_before_ten_matches(self):
        real = queries._season_styles
        current = self.get("league/seasons")["current"]
        with patch.object(queries, "_season_styles", lambda conn, s: None if s == current else real(conn, s)):
            styles = self.get("styles")
        self.assertTrue(styles["previous"])
        self.assertLess(styles["season"], current)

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

    def test_playing_styles(self):
        with main.engine.connect() as conn:
            if not conn.execute(text("SELECT to_regclass('player_archetypes')")).scalar():
                self.skipTest("Playing styles aren't built here")

            def someone(where):
                return conn.execute(text(f"""
                    SELECT s.player_id, s.season FROM player_seasons s
                    LEFT JOIN player_archetypes a ON a.player_id = s.player_id AND a.season = s.season
                    WHERE s.is_season_view AND {where} ORDER BY s.season DESC, s.player_id LIMIT 1""")).first()

            cases = {
                "tagged": someone("a.tag IS NOT NULL"),
                "changed clubs": someone("a.tag IS NOT NULL AND s.row_type = 'season_total'"),
                "all_round": someone("a.status = 'all_round' AND a.style_group = 'GK'"),
                "early": someone("a.status = 'early'"),
                "unranked": someone("NOT s.ranked AND s.season > '2020-21'"),
                "no_data": someone("s.season = '2020-21'"),
            }
        for name, found in cases.items():
            if found is None:
                continue
            with self.subTest(name):
                style = self.get("player/season", id=found[0], season=found[1])["style"]
                self.assertEqual(style["status"], "tagged" if name == "changed clubs" else name)
                if style.get("tag"):
                    self.assertTrue(1 <= len(style["reasons"]) <= 3)
        pid, season = cases["tagged"]
        style = self.get("player", id=pid)["style"]
        self.assertEqual((style["season"], style["current"]), (season, season == self.get("league/seasons")["current"]))

    def test_player_page_works_without_playing_styles(self):
        with main.engine.connect() as conn, patch.object(queries, "_has_styles", return_value=False):
            pid, season = conn.execute(text("SELECT player_id, season FROM player_seasons WHERE is_season_view LIMIT 1")).one()
            self.assertIsNone(self.get("player", id=pid)["style"])
            self.assertIsNone(self.get("player/season", id=pid, season=season)["style"])

    def test_aerial_success_never_passes_100(self):
        with main.engine.connect() as conn:
            self.assertEqual(conn.execute(text("SELECT COUNT(*) FROM player_seasons WHERE aerial_win_pct > 100")).scalar(), 0)
            pid, season = conn.execute(text("""SELECT player_id, season FROM player_seasons
                WHERE is_season_view AND ranked AND aerial_win_pct IS NOT NULL ORDER BY season, player_id LIMIT 1""")).one()
        bar = next(b for b in self.get("player/season", id=pid, season=season)["bars"] if b["stat"] == "aerial_win_pct")
        self.assertAlmostEqual(bar["value"], 100 * bar["parts"][0] / bar["parts"][1], delta=.06)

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

    def test_previews_match_the_table_while_match_data_is_behind(self):
        # FPL has results days before football-data.co.uk, so take the newest 12 matches away. The temporary table
        # hides the real one on this connection only, and is rolled back.
        with create_engine(main.engine.url).connect() as conn:
            self.addCleanup(conn.engine.dispose)
            conn.exec_driver_sql("""
                CREATE TEMP TABLE matches ON COMMIT DROP AS SELECT * FROM public.matches
                WHERE match_id NOT IN (SELECT match_id FROM public.matches ORDER BY match_date DESC, match_id DESC LIMIT 12)
            """)
            table = {r["team"]: r for r in queries.get_table(conn)}
            season = queries.get_current_season(conn)
            behind = 0
            for team, row in table.items():
                with self.subTest(team=team):
                    record = queries.fixture_preview(conn, season, team, True)["season"]
                    self.assertEqual([record[k] for k in ("games", "wins", "draws", "losses")],
                                     [row[k] for k in ("played", "won", "drawn", "lost")])
                    behind += record["games"] - record["xg_games"]
                    if record["xg_games"]:
                        self.assertIsNotNone(record["xg"])
            self.assertGreaterEqual(behind, 24)
            fixture = conn.exec_driver_sql("SELECT home_team, away_team FROM season_schedule WHERE NOT finished "
                                           "ORDER BY kickoff_utc LIMIT 1").first()
            if fixture:
                match = queries.get_match(conn, *fixture)
                for side in ("home", "away"):
                    form = "".join(g["result"] for g in match[side]["last_five"])
                    # early in a season the last five still include last season's games
                    self.assertTrue(form.endswith(table[match[side]["name"]]["form"]), (match[side]["name"], form))
            conn.rollback()

    def test_validation(self):
        self.get("team", 404, name="Unknown FC")
        self.get("predictions", 422, gameweek=39)
        self.get("table", 422, view="invalid")
