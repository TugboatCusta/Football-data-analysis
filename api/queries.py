# Database queries for the API. Each function takes an open connection and returns plain Python data;
# main.py decides which URL calls which function.
from datetime import timezone

from sqlalchemy import text


# Times go out as UTC ISO strings ending in Z, so the page can show each visitor their own time
def utc_iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def count_matches(conn):
    return conn.execute(text("SELECT COUNT(*) FROM matches")).scalar_one()


# This season's gameweeks from 1 up to the next one, grouped by gameweek.
# Scores only appear once FPL marks a match finished; postponed matches with no date are left out.
def get_fixtures(conn):
    next_gw = conn.execute(text(
        "SELECT MIN(gameweek) FROM season_schedule WHERE NOT finished AND gameweek IS NOT NULL"
    )).scalar()
    # season over: show up to the last gameweek
    if next_gw is None:
        next_gw = conn.execute(text("SELECT MAX(gameweek) FROM season_schedule")).scalar()
    loaded_at = conn.execute(text("SELECT MAX(loaded_at) FROM season_schedule")).scalar()
    rows = conn.execute(text("""
        SELECT gameweek, kickoff_utc, home_team, away_team, home_goals, away_goals, finished
        FROM season_schedule
        WHERE gameweek IS NOT NULL AND gameweek <= :next_gw
        ORDER BY gameweek, kickoff_utc, home_team
    """), {"next_gw": next_gw}).mappings().all()

    # every gameweek gets a list, so a blank gameweek (no matches) shows up empty instead of missing
    gameweeks = {str(n): [] for n in range(1, next_gw + 1)} if next_gw else {}
    for r in rows:
        gameweeks[str(r["gameweek"])].append({
            "kickoff": utc_iso(r["kickoff_utc"]),
            "home_team": r["home_team"],
            "away_team": r["away_team"],
            "home_goals": r["home_goals"] if r["finished"] else None,
            "away_goals": r["away_goals"] if r["finished"] else None,
            "finished": r["finished"],
        })
    return {"next_gameweek": next_gw, "loaded_at": utc_iso(loaded_at), "gameweeks": gameweeks}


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
