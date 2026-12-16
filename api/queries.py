# Database queries for the API. Each function takes an open connection and returns plain Python data;
# main.py decides which URL calls which function.
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text


# Times go out as UTC ISO strings ending in Z, so the page can show each visitor their own time
def utc_iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def count_matches(conn):
    return conn.execute(text("SELECT COUNT(*) FROM matches")).scalar_one()


# This season's gameweeks, all of them, grouped by gameweek; next_gameweek is the first not yet finished.
# Scores only appear once FPL marks a match finished; postponed matches with no date are left out.
def get_fixtures(conn):
    next_gw = conn.execute(text(
        "SELECT MIN(gameweek) FROM season_schedule WHERE NOT finished AND gameweek IS NOT NULL"
    )).scalar()
    # season over: show up to the last gameweek
    if next_gw is None:
        next_gw = conn.execute(text("SELECT MAX(gameweek) FROM season_schedule")).scalar()
    last_gw = conn.execute(text("SELECT MAX(gameweek) FROM season_schedule")).scalar()
    loaded_at = conn.execute(text("SELECT MAX(loaded_at) FROM season_schedule")).scalar()
    rows = conn.execute(text("""
        SELECT gameweek, kickoff_utc, home_team, away_team, home_goals, away_goals, finished
        FROM season_schedule
        WHERE gameweek IS NOT NULL
        ORDER BY gameweek, kickoff_utc, home_team
    """)).mappings().all()

    # every gameweek gets a list, so a blank gameweek (no matches) shows up empty instead of missing
    gameweeks = {str(n): [] for n in range(1, last_gw + 1)} if last_gw else {}
    for r in rows:
        gameweeks[str(r["gameweek"])].append({
            "kickoff": utc_iso(r["kickoff_utc"]),
            "home_team": r["home_team"],
            "away_team": r["away_team"],
            "home_goals": r["home_goals"] if r["finished"] else None,
            "away_goals": r["away_goals"] if r["finished"] else None,
            "finished": r["finished"],
        })
    return {"next_gameweek": next_gw, "last_gameweek": last_gw, "loaded_at": utc_iso(loaded_at), "gameweeks": gameweeks}


# League table from finished matches: points, then goal difference, then goals scored, then name.
# form is the last five results, oldest first (W/D/L).
def get_table(conn):
    rows = conn.execute(text("""
        WITH games AS (
            SELECT home_team AS team, kickoff_utc, home_goals AS gf, away_goals AS ga FROM season_schedule WHERE finished
            UNION ALL
            SELECT away_team, kickoff_utc, away_goals, home_goals FROM season_schedule WHERE finished
        ),
        results AS (
            SELECT *,
                   CASE WHEN gf > ga THEN 'W' WHEN gf = ga THEN 'D' ELSE 'L' END AS res,
                   ROW_NUMBER() OVER (PARTITION BY team ORDER BY kickoff_utc DESC) AS recent
            FROM games
        )
        SELECT team,
               COUNT(*) AS played,
               COUNT(*) FILTER (WHERE res = 'W') AS won,
               COUNT(*) FILTER (WHERE res = 'D') AS drawn,
               COUNT(*) FILTER (WHERE res = 'L') AS lost,
               SUM(gf) AS goals_for,
               SUM(ga) AS goals_against,
               SUM(gf - ga) AS goal_difference,
               SUM(CASE res WHEN 'W' THEN 3 WHEN 'D' THEN 1 ELSE 0 END) AS points,
               STRING_AGG(res, '' ORDER BY kickoff_utc) FILTER (WHERE recent <= 5) AS form
        FROM results
        GROUP BY team
        ORDER BY points DESC, goal_difference DESC, goals_for DESC, team
    """)).mappings().all()
    return [{"position": i + 1, **{k: (int(v) if k not in ("team", "form") else v) for k, v in r.items()}} for i, r in enumerate(rows)]


# Highest Transfermarkt values at the end of the latest season that has them.
# A player who moved mid-season has two club rows, so keep the one with the latest value date.
def get_top_values(conn, limit):
    season = conn.execute(text(
        "SELECT MAX(season) FROM player_season_stats WHERE market_value_end_of_season_eur IS NOT NULL"
    )).scalar()
    rows = conn.execute(text("""
        SELECT * FROM (
            SELECT DISTINCT ON (s.player_id)
                   p.player_name, COALESCE(t.matches_name, s.team_name) AS club,
                   s.market_value_end_of_season_eur AS value_eur, s.market_value_date
            FROM player_season_stats s
            JOIN players p USING (player_id)
            LEFT JOIN teams t ON t.team_name = s.team_name
            WHERE s.season = :season AND s.market_value_end_of_season_eur IS NOT NULL
            ORDER BY s.player_id, s.market_value_date DESC NULLS LAST, s.minutes DESC
        ) one_row_per_player
        ORDER BY value_eur DESC, player_name
        LIMIT :limit
    """), {"season": season, "limit": limit}).mappings().all()
    return {
        "season": season,
        "players": [{
            "player_name": r["player_name"],
            "club": r["club"],
            "value_eur": int(r["value_eur"]),
            "value_date": r["market_value_date"].isoformat() if r["market_value_date"] else None,
        } for r in rows],
    }


# Chances for upcoming matches from the latest prediction run (older runs stay in the table but aren't shown).
# No filters: the next gameweek. gameweek and/or team narrow it down.
# Returns None when there are no predictions yet; raises LookupError for an unknown team.
def get_predictions(conn, gameweek=None, team=None):
    if conn.execute(text("SELECT to_regclass('match_predictions')")).scalar() is None:
        return None
    run = conn.execute(text("""
        SELECT run_at, model_name, trained_up_to FROM match_predictions
        ORDER BY run_at DESC LIMIT 1
    """)).mappings().first()
    if run is None:
        return None

    if team is not None:
        teams = conn.execute(text("""
            SELECT home_team FROM match_predictions WHERE run_at = :run
            UNION SELECT away_team FROM match_predictions WHERE run_at = :run
            ORDER BY 1
        """), {"run": run["run_at"]}).scalars().all()
        if team not in teams:
            raise LookupError(f"Unknown team '{team}'. Valid names: {', '.join(teams)}")
    elif gameweek is None:
        gameweek = conn.execute(text(
            "SELECT MIN(gameweek) FROM match_predictions WHERE run_at = :run"
        ), {"run": run["run_at"]}).scalar()

    rows = conn.execute(text("""
        SELECT gameweek, kickoff_utc, home_team, away_team, prob_home, prob_draw, prob_away,
               predicted_result, home_elo, away_elo
        FROM match_predictions
        WHERE run_at = :run
          AND (CAST(:gw AS INTEGER) IS NULL OR gameweek = :gw)
          AND (CAST(:team AS TEXT) IS NULL OR :team IN (home_team, away_team))
        ORDER BY kickoff_utc NULLS LAST, home_team
    """), {"run": run["run_at"], "gw": gameweek, "team": team}).mappings().all()

    return {
        "model": run["model_name"],
        "predicted_at": utc_iso(run["run_at"]),
        "trained_up_to": run["trained_up_to"].date().isoformat() if run["trained_up_to"] else None,
        "gameweek": int(gameweek) if gameweek is not None else None,
        "team": team,
        "predictions": [{
            "gameweek": int(r["gameweek"]) if r["gameweek"] is not None else None,
            "kickoff": utc_iso(r["kickoff_utc"]),
            "home_team": r["home_team"],
            "away_team": r["away_team"],
            "home_win": round(r["prob_home"], 3),
            "draw": round(r["prob_draw"], 3),
            "away_win": round(r["prob_away"], 3),
            "pick": r["predicted_result"],
            "home_elo": round(r["home_elo"]),
            "away_elo": round(r["away_elo"]),
        } for r in rows],
    }


# One fixture for the match page: the fixture, the Genie's chances, both teams' table rows,
# their last five results, recent meetings and, once played, the match stats.
# Team names are the short ones used in season_schedule (e.g. "Man City").
# on (a date) picks the match played that day, which can be from an earlier season: those come from the
# matches table and have no gameweek, prediction or current table position. Raises LookupError if there's no such match.
def get_match(conn, home, away, on=None):
    # this season's fixture; with a date, only if it was played within a day of it (UK date v UTC date)
    fx = conn.execute(text("""
        SELECT season, gameweek, kickoff_utc, home_goals, away_goals, finished
        FROM season_schedule WHERE home_team = :h AND away_team = :a
          AND (CAST(:on AS DATE) IS NULL
               OR (kickoff_utc AT TIME ZONE 'UTC')::date BETWEEN CAST(:on AS DATE) - 1 AND CAST(:on AS DATE) + 1)
        ORDER BY kickoff_utc DESC NULLS LAST LIMIT 1
    """), {"h": home, "a": away, "on": on}).mappings().first()
    current = fx is not None
    if fx is None and on is not None:
        # an earlier season's match: only the results table has it; its kick-off time is UK local
        old = conn.execute(text("""
            SELECT season, match_date, kickoff_time, home_goals, away_goals FROM matches
            WHERE home_team = :h AND away_team = :a AND match_date = :on
        """), {"h": home, "a": away, "on": on}).mappings().first()
        if old:
            kick = datetime.combine(old["match_date"], old["kickoff_time"] or time(15), tzinfo=ZoneInfo("Europe/London"))
            fx = {"season": old["season"], "gameweek": None, "kickoff_utc": kick,
                  "home_goals": old["home_goals"], "away_goals": old["away_goals"], "finished": True}
    if fx is None:
        raise LookupError(f"No match {home} v {away}" + (f" on {on}." if on else " this season."))
    # form and meetings count only matches before this one
    # match_date is the UK date, so take the kick-off's UTC date rather than the database session's local one
    before = fx["kickoff_utc"].astimezone(timezone.utc).date() if fx["kickoff_utc"] else None

    pred = conn.execute(text("""
        SELECT prob_home, prob_draw, prob_away, predicted_result, home_elo, away_elo, trained_up_to
        FROM match_predictions
        WHERE run_at = (SELECT MAX(run_at) FROM match_predictions) AND home_team = :h AND away_team = :a
    """), {"h": home, "a": away}).mappings().first() if current and conn.execute(text("SELECT to_regclass('match_predictions')")).scalar() else None

    # the league table is this season's, so an older match shows no positions
    table = {r["team"]: r for r in get_table(conn)} if current else {}

    def last_five(team):
        rows = conn.execute(text("""
            SELECT match_date, home_team, away_team, home_goals, away_goals FROM matches
            WHERE :t IN (home_team, away_team) AND (CAST(:d AS DATE) IS NULL OR match_date < :d)
            ORDER BY match_date DESC LIMIT 5
        """), {"t": team, "d": before}).mappings().all()
        out = []
        for r in reversed(rows):  # oldest first, like the table's form column
            home_side = r["home_team"] == team
            gf, ga = (r["home_goals"], r["away_goals"]) if home_side else (r["away_goals"], r["home_goals"])
            out.append({
                "date": r["match_date"].isoformat(),
                "opponent": r["away_team"] if home_side else r["home_team"],
                "venue": "H" if home_side else "A",
                "goals_for": gf, "goals_against": ga,
                "result": "W" if gf > ga else "D" if gf == ga else "L",
            })
        return out

    meetings = conn.execute(text("""
        SELECT season, match_date, home_team, away_team, home_goals, away_goals FROM matches
        WHERE ((home_team = :h AND away_team = :a) OR (home_team = :a AND away_team = :h))
          AND (CAST(:d AS DATE) IS NULL OR match_date < :d)
        ORDER BY match_date DESC LIMIT 6
    """), {"h": home, "a": away, "d": before}).mappings().all()

    stats = None
    if fx["finished"] and before:
        s = conn.execute(text("""
            SELECT * FROM matches WHERE home_team = :h AND away_team = :a AND match_date = :d
        """), {"h": home, "a": away, "d": before}).mappings().first()
        if s:
            num = lambda v: float(v) if v is not None else None  # xG is missing before 2022-23: stays null
            stats = {
                "half_time": [s["ht_home_goals"], s["ht_away_goals"]],
                "xg": [num(s["home_xg"]), num(s["away_xg"])],
                "shots": [s["home_shots"], s["away_shots"]],
                "shots_on_target": [s["home_shots_on_target"], s["away_shots_on_target"]],
                "corners": [s["home_corners"], s["away_corners"]],
                "fouls": [s["home_fouls"], s["away_fouls"]],
                "yellow_cards": [s["home_yellows"], s["away_yellows"]],
                "red_cards": [s["home_reds"], s["away_reds"]],
                "referee": s["referee"],
            }

    def team_side(name):
        t = table.get(name)
        return {
            "name": name,
            "position": t["position"] if t else None,
            "played": t["played"] if t else None,
            "points": t["points"] if t else None,
            "goal_difference": t["goal_difference"] if t else None,
            "last_five": last_five(name),
        }

    return {
        "season": fx["season"],
        "current_season": current,
        "gameweek": fx["gameweek"],
        "kickoff": utc_iso(fx["kickoff_utc"]),
        "finished": fx["finished"],
        "score": [fx["home_goals"], fx["away_goals"]] if fx["finished"] else None,
        "home": team_side(home),
        "away": team_side(away),
        "prediction": {
            "home_win": round(pred["prob_home"], 3), "draw": round(pred["prob_draw"], 3), "away_win": round(pred["prob_away"], 3),
            "pick": pred["predicted_result"], "home_elo": round(pred["home_elo"]), "away_elo": round(pred["away_elo"]),
            "trained_up_to": pred["trained_up_to"].date().isoformat() if pred["trained_up_to"] else None,
        } if pred else None,
        "meetings": [{
            "season": m["season"], "date": m["match_date"].isoformat(),
            "home_team": m["home_team"], "away_team": m["away_team"],
            "home_goals": m["home_goals"], "away_goals": m["away_goals"],
        } for m in meetings],
        "stats": stats,
    }


# A club's players this season (FPL stats), with each player's latest Transfermarkt value.
# team is the short name used in season_schedule (e.g. "Man City"). Raises LookupError for an unknown team.
# Values stop at June 2026, so new signings can have none: value_eur stays null, never zero.
def get_squad(conn, team):
    club = conn.execute(text("SELECT team_name FROM teams WHERE matches_name = :t"), {"t": team}).scalar()
    if club is None:
        raise LookupError(f"Unknown team '{team}'.")
    season = conn.execute(text("SELECT MAX(season) FROM player_season_stats")).scalar()
    rows = conn.execute(text("""
        SELECT p.player_name, p.known_as, p.fpl_position, p.nationality,
               DATE_PART('year', AGE(CURRENT_DATE, p.birth_date))::int AS age,
               s.starts, s.minutes, s.goals, s.assists, s.expected_goals, s.expected_assists,
               s.clean_sheets, s.saves, s.fpl_points, s.fpl_price_end,
               v.market_value_eur, v.value_date
        FROM player_season_stats s
        JOIN players p USING (player_id)
        LEFT JOIN LATERAL (
            SELECT market_value_eur, value_date FROM player_values pv
            WHERE pv.player_id = s.player_id ORDER BY value_date DESC LIMIT 1
        ) v ON true
        WHERE s.season = :season AND s.team_name = :club
        ORDER BY CASE p.fpl_position WHEN 'GKP' THEN 1 WHEN 'DEF' THEN 2 WHEN 'MID' THEN 3 ELSE 4 END,
                 s.minutes DESC NULLS LAST, p.player_name
    """), {"season": season, "club": club}).mappings().all()
    num = lambda v: float(v) if v is not None else None
    return {
        "team": team,
        "club": club,
        "season": season,
        "players": [{
            "name": r["player_name"],
            "short_name": r["known_as"] or r["player_name"],
            "position": r["fpl_position"],
            "nationality": r["nationality"],
            "age": r["age"],
            "starts": r["starts"],
            "minutes": r["minutes"],
            "goals": r["goals"],
            "assists": r["assists"],
            "xg": num(r["expected_goals"]),
            "xa": num(r["expected_assists"]),
            "clean_sheets": r["clean_sheets"],
            "saves": r["saves"],
            "fpl_points": r["fpl_points"],
            "fpl_price": num(r["fpl_price_end"]),
            "value_eur": int(r["market_value_eur"]) if r["market_value_eur"] is not None else None,
            "value_date": r["value_date"].isoformat() if r["value_date"] else None,
        } for r in rows],
    }
