# Database queries for the API. Each function takes an open connection and returns plain Python data;
# main.py decides which URL calls which function.
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text


# Times go out as UTC ISO strings ending in Z, so the page can show each visitor their own time
def utc_iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def count_matches(conn):
    return conn.execute(text("SELECT COUNT(*) FROM matches")).scalar_one()


# This season's gameweeks, all of them, grouped by gameweek; next_gameweek is the first not yet finished.
# Scores only appear at full time (Load_fpl_fixtures.py sets finished); postponed matches with no date are left out.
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
            "kickoff": _sm_iso(r["kickoff_utc"]),
            "home_team": r["home_team"],
            "away_team": r["away_team"],
            "home_goals": r["home_goals"] if r["finished"] else None,
            "away_goals": r["away_goals"] if r["finished"] else None,
            "finished": r["finished"],
        })
    return {"next_gameweek": next_gw, "last_gameweek": last_gw, "loaded_at": utc_iso(loaded_at), "gameweeks": gameweeks}


# League table from finished matches: points, then goal difference, then goals scored, then name.
# form is the last five results, oldest first (W/D/L).
# Points taken off by the league, by season; the table subtracts them after the results
DEDUCTIONS = {"2023-24": {"Everton": 8, "Nott'm Forest": 4}}
VIEWS = ("all", "home", "away", "last5")


def get_current_season(conn):
    return conn.execute(text("SELECT MAX(season) FROM season_schedule")).scalar()


# Every result, one source per season: FPL for this season (what the league table shows, and available first),
# football-data.co.uk for past seasons. Dates are UK dates in both, so links and "before this match" checks agree.
RESULTS = """(
    SELECT season, (kickoff_utc AT TIME ZONE 'Europe/London')::date AS match_date,
           home_team, away_team, home_goals, away_goals
    FROM season_schedule WHERE finished
    UNION ALL
    SELECT season, match_date, home_team, away_team, home_goals, away_goals
    FROM matches WHERE season < (SELECT MAX(season) FROM season_schedule)
) results"""


def get_league_seasons(conn):
    current = get_current_season(conn)
    past = [r[0] for r in conn.execute(text("SELECT DISTINCT season FROM matches WHERE season < :s ORDER BY season DESC"), {"s": current})]
    return {"current": current, "seasons": [current, *past]}


# League table for a season. view: all, home, away, or last5 (each team's last five games only).
# This season reads season_schedule (as the site always has); past seasons read matches.
def get_table(conn, season=None, view="all"):
    current = get_current_season(conn)
    season = season or current
    if season == current:
        source = """SELECT home_team, away_team, home_goals, away_goals,
                           kickoff_utc AT TIME ZONE 'Europe/London' AS played_at
                    FROM season_schedule WHERE finished AND season = :season"""
    else:
        source = """SELECT home_team, away_team, home_goals, away_goals, (match_date + COALESCE(kickoff_time, TIME '15:00')) AS played_at
                    FROM matches WHERE season = :season AND home_goals IS NOT NULL"""
    side = {"home": "WHERE venue = 'H'", "away": "WHERE venue = 'A'", "last5": "WHERE recent <= 5"}.get(view, "")
    rows = conn.execute(text(f"""
        WITH src AS ({source}),
        games AS (
            SELECT home_team AS team, 'H' AS venue, played_at, home_goals AS gf, away_goals AS ga, away_team AS opponent FROM src
            UNION ALL
            SELECT away_team, 'A', played_at, away_goals, home_goals, home_team FROM src
        ),
        numbered AS (
            SELECT *, CASE WHEN gf > ga THEN 'W' WHEN gf = ga THEN 'D' ELSE 'L' END AS res,
                   ROW_NUMBER() OVER (PARTITION BY team ORDER BY played_at DESC) AS recent
            FROM games
        ),
        picked AS (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY team ORDER BY played_at DESC) AS in_view FROM numbered {side}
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
               STRING_AGG(res, '' ORDER BY in_view DESC) FILTER (WHERE in_view <= 5) AS form,
               JSON_AGG(JSON_BUILD_OBJECT(
                   'opponent', opponent, 'home', venue = 'H', 'gf', gf, 'ga', ga,
                   'date', CAST(played_at AS DATE)
               ) ORDER BY in_view DESC) FILTER (WHERE in_view <= 5) AS form_matches
        FROM picked
        GROUP BY team
    """), {"season": season}).mappings().all()

    # deductions only apply to the whole-season table
    cut = DEDUCTIONS.get(season, {}) if view == "all" else {}
    table = [{k: int(v) if k not in ("team", "form", "form_matches") else v for k, v in r.items()} for r in rows]
    for t in table:
        t["deducted"] = cut.get(t["team"], 0)
        t["points"] -= t["deducted"]
    table.sort(key=lambda t: (-t["points"], -t["goal_difference"], -t["goals_for"], t["team"]))

    # this season only: each team's next opponent
    nxt = {}
    if season == current:
        for r in conn.execute(text("""
            SELECT DISTINCT ON (team) team, opponent, home, away, kickoff_utc FROM (
                SELECT home_team AS team, away_team AS opponent, home_team AS home, away_team AS away, kickoff_utc
                FROM season_schedule WHERE NOT finished AND NOT started
                UNION ALL
                SELECT away_team, home_team, home_team, away_team, kickoff_utc
                FROM season_schedule WHERE NOT finished AND NOT started
            ) x ORDER BY team, kickoff_utc
        """)).mappings():
            nxt[r["team"]] = {"opponent": r["opponent"], "home": r["home"], "away": r["away"], "kickoff": utc_iso(r["kickoff_utc"])}
    return [{"position": i + 1, **t, "next": nxt.get(t["team"])} for i, t in enumerate(table)]


# Highest Transfermarkt values at the end of the latest season that has them.
# A player who moved mid-season has two club rows, so keep the one with the latest value date.
def get_top_values(conn, limit):
    season = conn.execute(text(
        "SELECT MAX(season) FROM player_season_stats WHERE market_value_end_of_season_eur IS NOT NULL"
    )).scalar()
    rows = conn.execute(text("""
        SELECT * FROM (
            SELECT DISTINCT ON (s.player_id)
                   s.player_id, p.player_name, COALESCE(t.matches_name, s.team_name) AS club,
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
            "id": r["player_id"],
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
            "kickoff": _sm_iso(r["kickoff_utc"]),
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


# Sportmonks records for a completed Premier League fixture.
def match_report(conn, match_id):
    players = conn.execute(text("""
        SELECT sportmonks_fixture_id, sportmonks_player_id, pm.player_id::integer AS player_id,
               team, home_away AS side, pm.player_name AS name, starter, formation_field AS slot,
               captain, rating, man_of_the_match AS award,
               minutes_played AS minutes, goals, assists, yellow_cards, red_cards, second_yellows,
               shots_total, shots_on_target, chances_created, big_chances_missed,
               passes, accurate_passes, key_passes, accurate_crosses, successful_dribbles,
               tackles, interceptions, clearances, ball_recoveries, duels_won, aerials_won,
               saves, saves_inside_box, penalties_saved,
               pl.fpl_code, sp.image_path,
               -- this season's kit only suits this season's matches; older games lead with Sportmonks' face crop
               (pm.season = (SELECT MAX(season) FROM player_season_stats) AND EXISTS (
                   SELECT 1 FROM player_season_stats s WHERE s.player_id = pm.player_id AND s.season = pm.season
               )) AS current
        FROM sportmonks_player_matches pm
        LEFT JOIN players pl ON pl.player_id = pm.player_id
        LEFT JOIN sportmonks_players sp USING (sportmonks_player_id)
        WHERE match_id = :id AND league = 'Premier League'
        ORDER BY starter DESC, formation_field, pm.player_name
    """), {"id": match_id}).mappings().all()
    if not players:
        return {"players": [], "events": []}
    photo_cols = ("fpl_code", "image_path", "current")
    players = [{**{k: v for k, v in p.items() if k not in photo_cols},
                "photos": _photos(p["fpl_code"], p["image_path"], p["current"])} for p in players]
    sides = {p["team"]: p["side"] for p in players}
    events = conn.execute(text("""
        SELECT team, event AS kind, minute, extra_minute AS extra, player_id::integer AS player_id,
               player_name AS name, related_player_name AS related, result, info, addition,
               sportmonks_player_id, related_sportmonks_player_id
        FROM sportmonks_events WHERE sportmonks_fixture_id = :fixture AND section = 'event'
        ORDER BY minute, COALESCE(extra_minute, 0), sort_order
    """), {"fixture": players[0]["sportmonks_fixture_id"]}).mappings()
    ids = {p["sportmonks_player_id"]: p["player_id"] for p in players}
    return {"players": players, "events": [
        {**e, "side": sides.get(e["team"]), "related_id": ids.get(e["related_sportmonks_player_id"])}
        for e in events
    ]}


def fixture_preview(conn, season, team, at_home):
    """League games already played and current squad form for an upcoming fixture."""
    # results come from FPL like the league table; xG and ratings arrive later with the matches row
    games = conn.execute(text("""
        SELECT m.match_id, s.home_team = :team AS home, s.home_goals, s.away_goals, m.home_xg, m.away_xg
        FROM season_schedule s LEFT JOIN matches m USING (season, home_team, away_team)
        WHERE s.season = :season AND s.finished AND :team IN (home_team, away_team)
        ORDER BY s.kickoff_utc DESC, s.fpl_fixture_id DESC
    """), {"season": season, "team": team}).mappings().all()

    def summary(rows):
        n = len(rows)
        if not n:
            return None
        def values(metric, opponent=False):
            return [g[("home_" if g["home"] != opponent else "away_") + metric] for g in rows]
        # xG averages cover the games that have it; xg_games says how many, so a gap is never hidden
        def average(xs):
            known = [x for x in xs if x is not None]
            return round(float(sum(known)) / len(known), 2) if known else None
        gf, ga = values("goals"), values("goals", True)
        wins = sum(a > b for a, b in zip(gf, ga))
        draws = sum(a == b for a, b in zip(gf, ga))
        return {
            "games": n, "wins": wins, "draws": draws, "losses": n - wins - draws,
            "points_per_game": round((3 * wins + draws) / n, 2),
            "scored": average(gf), "conceded": average(ga), "clean": ga.count(0),
            "xg": average(values("xg")), "xga": average(values("xg", True)),
            "xg_games": sum(g["home_xg"] is not None and g["away_xg"] is not None for g in rows),
        }

    rows = conn.execute(text("""
        WITH recent AS (
            SELECT p.player_id, COUNT(*) AS appearances, SUM(p.minutes_played) AS minutes,
                   ROUND(AVG(p.rating)::numeric, 2) AS rating, COUNT(p.rating) AS rated,
                   SUM(p.goals) AS goals, SUM(p.assists) AS assists,
                   COUNT(*) FILTER (WHERE p.starter) AS starts
            FROM sportmonks_player_matches p JOIN matches m USING (match_id)
            WHERE p.match_id = ANY(:ids)
              AND (CASE WHEN p.home_away = 'home' THEN m.home_team ELSE m.away_team END) = :team
            GROUP BY p.player_id
        )
        SELECT p.player_id AS id, p.player_name AS name, p.fpl_position AS position,
               s.fpl_points, s.fpl_price_end AS price, ps.minutes AS season_minutes,
               ps.xg, ps.xa,
               r.rating, r.rated, r.starts, r.appearances, r.minutes, r.goals, r.assists, p.fpl_code, img.image_path
        FROM player_season_stats s JOIN players p USING (player_id)
        JOIN teams t ON t.team_name = s.team_name
        JOIN player_seasons ps ON ps.player_id = s.player_id AND ps.season = s.season AND ps.is_season_view
        LEFT JOIN recent r ON r.player_id = s.player_id
        """ + SM_PHOTO + """
        WHERE s.season = :season AND t.matches_name = :team AND ps.minutes > 0
        ORDER BY r.rating DESC NULLS LAST, r.minutes DESC NULLS LAST, p.player_name
    """), {"team": team, "season": season, "ids": [g["match_id"] for g in games if g["match_id"]][:5]}).mappings()
    players = [{**{k: v for k, v in p.items() if k not in ("fpl_code", "image_path")},
                "photos": _photos(p["fpl_code"], p["image_path"], True)} for p in rows]
    result = {"season": summary(games), "recent": summary(games[:5]), "players": players}
    if at_home is None:
        result.update(home=summary([g for g in games if g["home"]]),
                      away=summary([g for g in games if not g["home"]]))
    else:
        result["venue"] = summary([g for g in games if g["home"] == at_home])
    return result


def get_team(conn, team):
    club = conn.execute(text("""
        SELECT team_name, tm_club_id FROM teams WHERE matches_name = :team
    """), {"team": team}).mappings().first()
    if not club:
        raise LookupError(team)
    seasons = get_league_seasons(conn)
    current = seasons["current"]
    history = []
    for season in seasons["seasons"]:
        row = next((r for r in get_table(conn, season) if r["team"] == team), None)
        if row:
            history.append({"season": season, **row})

    fixtures = conn.execute(text("""
        SELECT season, home_team AS home, away_team AS away, home_goals AS hg, away_goals AS ag,
               kickoff_utc AS kickoff, (kickoff_utc AT TIME ZONE 'Europe/London')::date AS date, finished
        FROM season_schedule WHERE season = :season AND :team IN (home_team, away_team)
        UNION ALL
        SELECT season, home_team, away_team, home_goals, away_goals, NULL, match_date, TRUE
        FROM matches WHERE season < :season AND :team IN (home_team, away_team)
        ORDER BY date, kickoff
    """), {"season": current, "team": team}).mappings().all()

    # Use one provider per season. A move between two PL clubs appears on both profiles.
    synced = {}
    transfers = []
    if conn.scalar(text("SELECT to_regclass('sportmonks_transfer_sync')")):
        for s, through in conn.execute(text("SELECT season, through_date FROM sportmonks_transfer_sync")):
            if s not in seasons["seasons"]:
                continue
            synced[s] = through
            rows = conn.execute(text("""
                SELECT t.date, COALESCE(t.dst = :team, FALSE) AS incoming,
                       COALESCE(t.name, p.full_name, 'Unknown player') AS name,
                       p.player_id::integer AS id, t.kind, t.amount AS fee,
                       CASE WHEN t.dst = :team THEN t.src ELSE t.dst END AS other
                FROM sportmonks_transfers t
                LEFT JOIN sportmonks_players p ON p.sportmonks_player_id = t.player
                WHERE :team IN (t.src,t.dst) AND t.date BETWEEN :start AND :through
                ORDER BY t.date DESC, t.name, incoming DESC, other, fee, id, t.kind
            """), {"team": team, "start": datetime(int(s[:4]), 7, 1).date(), "through": through}).mappings()
            transfers.extend({**r, "season": s[2:].replace("-", "/")} for r in rows)

    # Keep Transfermarkt's own season assignments, including summer boundary moves.
    moves = conn.execute(text("""
        SELECT tr.transfer_season AS season, tr.transfer_date AS date,
               tr.to_club_id = :club AS incoming, tr.player_name AS name,
               tr.transfer_fee AS fee, p.player_id AS id,
               CASE WHEN tr.to_club_id = :club THEN tr.from_club_name ELSE tr.to_club_name END AS other
        FROM raw_tm_transfers tr LEFT JOIN players p ON p.tm_player_id = tr.player_id
        WHERE :club IN (tr.from_club_id, tr.to_club_id)
          AND tr.transfer_season = ANY(:labels) AND tr.transfer_date <= CURRENT_DATE
        ORDER BY tr.transfer_date DESC, tr.player_name, incoming DESC, other, fee, id
    """), {"club": club["tm_club_id"], "labels": [s[2:].replace("-", "/") for s in seasons["seasons"] if s not in synced]}).mappings()
    transfers.extend(dict(r) for r in moves)
    preview = fixture_preview(conn, current, team, None)
    return {
        "team": team, "club": club["team_name"], "season": current, "seasons": seasons["seasons"],
        "sportmonks_transfer_dates": synced,
        "history": history, "fixtures": [{**f, "kickoff": utc_iso(f["kickoff"])} for f in fixtures],
        "transfers": transfers, "leaders": [p for p in preview["players"] if p["rated"] and p["rated"] >= 2][:4],
        "stats": {"Season": preview["season"], "Last 5": preview["recent"], "Home": preview["home"],
                  "Away": preview["away"]},
        "squad": get_squad(conn, team),
    }


# --- Style of play -------------------------------------------------------------------------------------------
# Possession and passing are separate questions, so a club can have a tag for each.
STYLE_SINCE = "2021-22"   # long passes weren't recorded properly in 2020-21
STYLE_GAMES = 10          # fewer matches than this say too little
STYLE_TOP = 6
# tag: the number it uses, whether high or low earns it, and how far past the line a club must be to gain or lose it
STYLE_RULES = {
    "Possession": ("possession", 1, 0.5),
    "Direct": ("long", 1, 0.2),
    "Short": ("long", -1, 0.2),
    "Crosses": ("crosses", 1, 0.1),
}
STYLE_SUMS = """COUNT(*) AS games, AVG(t.possession_pct)::float AS possession,
    100.0 * SUM(t.long_passes) FILTER (WHERE t.passes > 0) / NULLIF(SUM(t.passes) FILTER (WHERE t.long_passes IS NOT NULL), 0) AS long,
    100.0 * SUM(t.total_crosses) FILTER (WHERE t.passes > 0) / NULLIF(SUM(t.passes) FILTER (WHERE t.total_crosses IS NOT NULL), 0) AS crosses"""
STYLE_TEAM = "CASE WHEN t.home_away = 'home' THEN m.home_team ELSE m.away_team END"


# clubs: {name: {"possession": .., "long": .., "crosses": ..}}. With earlier tags, a club keeps or misses a tag
# until it is clearly past the line, so near-ties don't swap tags every week.
def _style_tags(clubs, before=None):
    tags = {team: [] for team in clubs}
    for tag, (key, sign, margin) in STYLE_RULES.items():
        values = {team: sign * float(c[key]) for team, c in clubs.items() if c[key] is not None}
        ranked = sorted(values, key=lambda team: (-values[team], team))
        if len(ranked) <= STYLE_TOP:
            continue
        if before is None:
            chosen = set(ranked[:STYLE_TOP])
        else:
            line = (values[ranked[STYLE_TOP - 1]] + values[ranked[STYLE_TOP]]) / 2
            chosen = {team for team in ranked
                      if values[team] > line + (-margin if tag in before.get(team, []) else margin)}
        for team in chosen:
            tags[team].append(tag)
    return tags


# "Mixed" is for clubs with no possession or passing tag; crossing is an extra on top
def _with_mixed(tags):
    main = [t for t in tags if t != "Crosses"] or ["Mixed"]
    return main + [t for t in tags if t == "Crosses"]


def _season_styles(conn, season):
    rows = conn.execute(text(f"""
        SELECT {STYLE_TEAM} AS team, COUNT(*) OVER (PARTITION BY {STYLE_TEAM} ORDER BY m.match_date, m.match_id) AS n,
               t.possession_pct::float AS possession, t.long_passes AS lp, t.passes AS ps, t.total_crosses AS cr, a.won AS aerials
        FROM sportmonks_team_matches t JOIN matches m ON m.match_id = t.match_id
        -- both clubs' duels won, because the source's own total is recorded differently from season to season
        LEFT JOIN (SELECT match_id, SUM(aerials_won) AS won FROM sportmonks_player_matches
                   WHERE league = 'Premier League' AND season = :season GROUP BY match_id) a ON a.match_id = t.match_id
        WHERE t.league = 'Premier League' AND t.season = :season
        ORDER BY m.match_date, m.match_id, team
    """), {"season": season}).mappings().all()
    matches = defaultdict(list)
    for r in rows:
        matches[r["team"]].append(r)

    def upto(n):
        out = {}
        for team, games in matches.items():
            games = games[:n]
            def share(key):
                both = [(g[key], g["ps"]) for g in games if g[key] is not None and g["ps"]]
                return 100 * float(sum(a for a, _ in both)) / float(sum(b for _, b in both)) if both else None
            def mean(key):
                known = [float(g[key]) for g in games if g[key] is not None]
                return sum(known) / len(known) if known else None
            out[team] = {"games": len(games), "possession": mean("possession"), "long": share("lp"),
                         "crosses": share("cr"), "aerials": mean("aerials")}
        return out

    if not matches or min(map(len, matches.values())) < STYLE_GAMES:
        return None
    # replay the season, so today's tags depend only on the matches and not on when they were last worked out
    tags = None
    for n in range(STYLE_GAMES, max(map(len, matches.values())) + 1):
        clubs = upto(n)
        tags = _style_tags(clubs, tags)
    return clubs, tags


# Every club's tags and numbers: this season's once all clubs have played enough, last season's until then
def get_styles(conn):
    seasons = get_league_seasons(conn)
    current, found, season = seasons["current"], None, None
    for season in [s for s in seasons["seasons"] if s >= STYLE_SINCE][:2]:
        found = _season_styles(conn, season)
        if found:
            break
    if not found:
        return {"season": None, "previous": False, "average": {}, "teams": {}}
    clubs, tags = found
    keys = ["possession", "long", "crosses", "aerials"]
    known = {k: sorted((c[k] for c in clubs.values() if c[k] is not None), reverse=True) for k in keys}
    # long balls beyond what this much possession usually goes with
    pairs = [(c["possession"], c["long"]) for c in clubs.values() if c["possession"] is not None and c["long"] is not None]
    extra = {}
    if len(pairs) == len(clubs):
        mx, my = (sum(p[i] for p in pairs) / len(pairs) for i in (0, 1))
        slope = sum((x - mx) * (y - my) for x, y in pairs) / (sum((x - mx) ** 2 for x, _ in pairs) or 1)
        extra = {team: c["long"] - my - slope * (c["possession"] - mx) for team, c in clubs.items()}
    order = sorted(extra.values(), reverse=True)
    return {
        "season": season, "previous": season != current,
        "average": {k: round(sum(v) / len(v), 1) if v else None for k, v in known.items()},
        "teams": {team: {
            "tags": _with_mixed(tags[team]), "games": c["games"],
            **{k: None if c[k] is None else round(c[k], 1) for k in keys},
            **{k + "_rank": None if c[k] is None else known[k].index(c[k]) + 1 for k in keys},
            "extra_long_rank": order.index(extra[team]) + 1 if extra else None,
        } for team, c in sorted(clubs.items())},
    }


# The most-used player in each position of a formation. Nobody can fill two positions, so this picks the eleven that
# adds up to the most starts there; a tie goes to the player with more starts overall.
def _usual_eleven(starts):
    by_slot, total, latest = defaultdict(Counter), Counter(), {}
    for s in starts:
        who = s["player_id"] or -s["sportmonks_player_id"]
        by_slot[s["slot"]][who] += 1
        total[who] += 1
        latest[who] = s
    slots = sorted(by_slot)
    if len(slots) != 11:
        return None
    # best total for each set of filled positions, adding one player at a time
    best = {0: (0, ())}
    for who in sorted(total):
        grown = dict(best)
        for filled, (score, picks) in best.items():
            for i, slot in enumerate(slots):
                n = by_slot[slot][who]
                if not n or filled >> i & 1:
                    continue
                key, value = filled | 1 << i, score + 1000 * n + total[who]
                if key not in grown or value > grown[key][0]:
                    grown[key] = (value, (*picks, (slot, who)))
        best = grown
    full = best.get((1 << 11) - 1)
    return full and [{
        "slot": slot, "id": latest[who]["player_id"], "name": latest[who]["name"], "starts": by_slot[slot][who],
        "photos": _photos(latest[who]["fpl_code"], latest[who]["image_path"], True),
    } for slot, who in sorted(full[1])]


# One club's matches and formations this season, and its tags in earlier seasons
def get_team_style(conn, team):
    if not conn.scalar(text("SELECT 1 FROM teams WHERE matches_name = :team"), {"team": team}):
        raise LookupError(team)
    current = get_current_season(conn)
    matches = [dict(r) for r in conn.execute(text("""
        SELECT m.match_id, m.match_date AS date, m.home_team = :team AS home,
               CASE WHEN m.home_team = :team THEN m.away_team ELSE m.home_team END AS opponent,
               CASE WHEN m.home_team = :team THEN m.home_goals ELSE m.away_goals END AS scored,
               CASE WHEN m.home_team = :team THEN m.away_goals ELSE m.home_goals END AS conceded,
               CASE WHEN m.home_team = :team THEN f.home_formation ELSE f.away_formation END AS formation
        FROM matches m LEFT JOIN sportmonks_fixtures f ON f.match_id = m.match_id
        WHERE m.season = :season AND :team IN (m.home_team, m.away_team) AND m.home_goals IS NOT NULL
        ORDER BY m.match_date, m.match_id
    """), {"team": team, "season": current}).mappings()]
    formations = Counter(m["formation"] for m in matches if m["formation"]).most_common()
    eleven = None
    if formations:
        ids = {m["match_id"]: m["home"] for m in matches if m["formation"] == formations[0][0]}
        rows = conn.execute(text("""
            SELECT pm.match_id, pm.home_away = 'home' AS home, pm.sportmonks_player_id, pm.player_id::integer AS player_id,
                   pm.player_name AS name, pm.formation_field AS slot, pl.fpl_code, sp.image_path
            FROM sportmonks_player_matches pm
            LEFT JOIN players pl ON pl.player_id = pm.player_id
            LEFT JOIN sportmonks_players sp USING (sportmonks_player_id)
            WHERE pm.match_id = ANY(:ids) AND pm.league = 'Premier League' AND pm.starter AND pm.formation_field IS NOT NULL
            ORDER BY pm.kickoff_utc, pm.match_id, pm.sportmonks_player_id
        """), {"ids": list(ids)}).mappings().all()
        own = [dict(r) for r in rows if r["home"] == ids[r["match_id"]]]
        # places in a line count from the right for home teams and from the left for away teams; make them all read
        # from the left, or the two sides of the pitch get mixed up
        width = Counter((r["match_id"], r["slot"].split(":")[0]) for r in own)
        for r in own:
            line, place = r["slot"].split(":")
            r["slot"] = f"{line}:{width[r['match_id'], line] + 1 - int(place) if r['home'] else place}"
        eleven = _usual_eleven(own)

    past = defaultdict(dict)
    for r in conn.execute(text(f"""
        SELECT t.season, {STYLE_TEAM} AS team, {STYLE_SUMS}
        FROM sportmonks_team_matches t JOIN matches m ON m.match_id = t.match_id
        WHERE t.league = 'Premier League' AND t.season >= :since AND t.season < :season GROUP BY 1, 2
    """), {"since": STYLE_SINCE, "season": current}).mappings():
        past[r["season"]][r["team"]] = r
    played = conn.execute(text("""
        SELECT DISTINCT season FROM matches WHERE season < :season AND :team IN (home_team, away_team) ORDER BY season DESC
    """), {"season": current, "team": team}).scalars()
    seasons = []
    for season in played:
        clubs = past.get(season, {})
        own = clubs.get(team)
        # seasons without usable numbers stay in the list as a gap
        if not own or own["possession"] is None or own["long"] is None:
            seasons.append({"season": season, "tags": None})
            continue
        longs = [float(c["long"]) for c in clubs.values() if c["long"] is not None]
        tags = [t for t in _with_mixed(_style_tags(clubs)[team]) if t != "Crosses"]
        seasons.append({"season": season, "tags": tags, "possession": round(own["possession"], 1),
                        "long": round(float(own["long"]), 1), "long_average": round(sum(longs) / len(longs), 1)})
    return {
        "team": team, "season": current,
        "matches": [{k: v for k, v in m.items() if k != "match_id"} for m in matches],
        "formations": [{"shape": shape, "matches": n} for shape, n in formations], "eleven": eleven, "seasons": seasons,
    }


# Least squares: the weights that best turn each row of inputs into its target
def _fit(rows, targets):
    n = len(rows[0])
    grid = [[sum(r[i] * r[j] for r in rows) for j in range(n)] + [sum(r[i] * y for r, y in zip(rows, targets))] for i in range(n)]
    for i in range(n):
        pivot = max(range(i, n), key=lambda k: abs(grid[k][i]))
        grid[i], grid[pivot] = grid[pivot], grid[i]
        for k in range(n):
            if k != i:
                by = grid[k][i] / grid[i][i]
                grid[k] = [a - by * b for a, b in zip(grid[k], grid[i])]
    return [grid[i][n] / grid[i][i] for i in range(n)]


# Clubs whose possession or long balls in one match were far from what both clubs' usual styles and the venue point to.
# "Far" is more than two standard deviations, about 1 match in 20. A red card changes the numbers on its own, so those
# matches are never flagged.
def get_played_differently(conn, match):
    if match["season"] < STYLE_SINCE or match["home_reds"] or match["away_reds"]:
        return []
    # usual: the club's other matches that season
    rows = conn.execute(text("""
        WITH t AS (
            SELECT season, match_id, home_away = 'home' AS home, possession_pct::float AS possession,
                   (100.0 * long_passes / passes)::float AS long,
                   CASE WHEN home_away = 'home' THEN m.home_team ELSE m.away_team END AS team
            FROM sportmonks_team_matches s JOIN matches m USING (match_id, season)
            WHERE s.league = 'Premier League' AND season >= :since AND passes > 0
              AND possession_pct IS NOT NULL AND long_passes IS NOT NULL
        ), u AS (
            SELECT *, COUNT(*) OVER w - 1 AS others,
                   (SUM(possession) OVER w - possession) / NULLIF(COUNT(*) OVER w - 1, 0) AS usual_possession,
                   (SUM(long) OVER w - long) / NULLIF(COUNT(*) OVER w - 1, 0) AS usual_long
            FROM t WINDOW w AS (PARTITION BY season, team)
        )
        SELECT a.match_id, a.home, a.team, a.possession, a.long, a.usual_possession, a.usual_long,
               b.usual_possession AS their_possession, b.usual_long AS their_long
        FROM u a JOIN u b ON b.match_id = a.match_id AND b.home <> a.home
        WHERE LEAST(a.others, b.others) >= :least
        ORDER BY a.match_id, a.home DESC
    """), {"since": STYLE_SINCE, "least": STYLE_GAMES - 1}).mappings().all()
    own = [i for i, r in enumerate(rows) if r["match_id"] == match["match_id"]]
    if not own:
        return []
    inputs = [(1.0, r["usual_possession"], r["their_possession"], r["usual_long"], r["their_long"], float(r["home"])) for r in rows]
    found = {i: {} for i in own}
    for key in ("possession", "long"):
        weights = _fit(inputs, [r[key] for r in rows])
        expected = [sum(w * x for w, x in zip(weights, line)) for line in inputs]
        spread = math.sqrt(sum((r[key] - e) ** 2 for r, e in zip(rows, expected)) / len(rows))
        for i in own:
            found[i][key] = {"value": round(rows[i][key], 1), "usual": round(rows[i]["usual_" + key], 1),
                             "expected": round(expected[i], 1), "flag": abs(rows[i][key] - expected[i]) > 2 * spread}
    out = []
    for i in own:
        if not any(v["flag"] for v in found[i].values()):
            continue
        shapes = conn.execute(text("""
            SELECT m.match_id, CASE WHEN m.home_team = :team THEN f.home_formation ELSE f.away_formation END AS shape
            FROM sportmonks_fixtures f JOIN matches m USING (match_id)
            WHERE m.season = :season AND :team IN (m.home_team, m.away_team) ORDER BY m.match_date, m.match_id
        """), {"team": rows[i]["team"], "season": match["season"]}).all()
        usual = Counter(s for _, s in shapes if s).most_common(1)
        out.append({"team": rows[i]["team"], **found[i],
                    "formation": next((s for n, s in shapes if n == match["match_id"]), None),
                    "usual_formation": usual[0][0] if usual else None})
    return out


# the match's rows in match_heatmaps; a database without the table answers None and the site hides the section
HEATMAP_MATCH = """
    FROM match_heatmaps h WHERE h.home_team = :h AND h.away_team = :a
      AND h.match_date BETWEEN CAST(:on AS DATE) - 1 AND CAST(:on AS DATE) + 1
"""


def _has_heatmap(conn, home, away, on):
    if not conn.execute(text("SELECT to_regclass('match_heatmaps')")).scalar():
        return None
    return conn.execute(text(f"SELECT EXISTS (SELECT 1 {HEATMAP_MATCH})"), {"h": home, "a": away, "on": on}).scalar()


# Where each team and player was involved: one pitch cell number per action (see src/players/Load_heatmaps.py).
# The team's own row has no name; a player Sportmonks hasn't listed has no id.
def get_match_heatmap(conn, home, away, on):
    if not _has_heatmap(conn, home, away, on):
        raise LookupError(f"No heatmap for {home} v {away} on {on}.")
    rows = conn.execute(text(f"""
        SELECT h.side, h.sportmonks_player_id AS id, h.player_name AS name, h.cells {HEATMAP_MATCH}
        ORDER BY h.goalkeeper DESC, cardinality(h.cells) DESC, h.player_name
    """), {"h": home, "a": away, "on": on}).mappings().all()
    return {side: {
        "cells": next((r["cells"] for r in rows if r["side"] == side and r["name"] is None), []),
        "players": [{"id": r["id"], "name": r["name"], "cells": r["cells"]} for r in rows if r["side"] == side and r["name"] is not None],
    } for side in ("home", "away")}


def get_match(conn, home, away, on=None):
    """Look up the current fixture or an earlier meeting by match date."""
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
        SELECT prob_home, prob_draw, prob_away, predicted_result, home_elo, away_elo, trained_up_to, trained_on_matches
        FROM match_predictions
        WHERE run_at = (SELECT MAX(run_at) FROM match_predictions) AND home_team = :h AND away_team = :a
    """), {"h": home, "a": away}).mappings().first() if current and conn.execute(text("SELECT to_regclass('match_predictions')")).scalar() else None

    table = {r["team"]: r for r in get_table(conn)} if current and not fx["finished"] else {}

    def last_five(team):
        rows = conn.execute(text(f"""
            SELECT match_date, home_team, away_team, home_goals, away_goals FROM {RESULTS}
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

    meetings = conn.execute(text(f"""
        SELECT season, match_date, home_team, away_team, home_goals, away_goals FROM {RESULTS}
        WHERE ((home_team = :h AND away_team = :a) OR (home_team = :a AND away_team = :h))
          AND (CAST(:d AS DATE) IS NULL OR match_date < :d)
        ORDER BY match_date DESC LIMIT :limit
    """), {"h": home, "a": away, "d": before, "limit": 100}).mappings().all()

    stats = None
    report = {"players": [], "events": []}
    different = []
    if fx["finished"] and before:
        s = conn.execute(text("""
            SELECT * FROM matches WHERE home_team = :h AND away_team = :a AND match_date = :d
        """), {"h": home, "a": away, "d": before}).mappings().first()
        if s:
            report = match_report(conn, s["match_id"])
            different = get_played_differently(conn, s)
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
            "preview": None if fx["finished"] else fixture_preview(conn, fx["season"], name, name == home),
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
            "training_games": pred["trained_on_matches"],
            "pick": pred["predicted_result"], "home_elo": round(pred["home_elo"]), "away_elo": round(pred["away_elo"]),
            "trained_up_to": pred["trained_up_to"].date().isoformat() if pred["trained_up_to"] else None,
        } if pred else None,
        "meetings": [{
            "season": m["season"], "date": m["match_date"].isoformat(),
            "home_team": m["home_team"], "away_team": m["away_team"],
            "home_goals": m["home_goals"], "away_goals": m["away_goals"],
        } for m in meetings],
        "stats": stats,
        "played_differently": different,
        "heatmap": _has_heatmap(conn, home, away, before) if fx["finished"] and before else None,
        **report,
    }


# Raw player_id is a Transfermarkt ID. Keep positive observations only, with
# the same highest-price tie break as valuation_data.load for duplicate dates.
TM_PRICES = """
    SELECT player_id AS tm_player_id, date AS value_date, market_value_in_eur AS market_value_eur
    FROM raw_tm_valuations WHERE market_value_in_eur > 0 AND date <= CURRENT_DATE
"""
LATEST_PRICE = f"""
    LEFT JOIN (
        SELECT DISTINCT ON (tm_player_id) tm_player_id, market_value_eur, value_date
        FROM ({TM_PRICES}) prices
        ORDER BY tm_player_id, value_date DESC, market_value_eur DESC
    ) v ON v.tm_player_id = p.tm_player_id
"""


# FPL supplies the roster. Use the same whole-season row as the profile, including
# both clubs after a transfer. Keep registrations without appearances in the list.
SEASON_VIEW = """
        LEFT JOIN player_seasons ps ON ps.player_id = s.player_id AND ps.season = s.season AND ps.is_season_view
"""


# A club's players this season with each player's latest Transfermarkt value.
# team is the short name used in season_schedule (e.g. "Man City"). Raises LookupError for an unknown team.
def get_squad(conn, team):
    club = conn.execute(text("SELECT team_name FROM teams WHERE matches_name = :t"), {"t": team}).scalar()
    if club is None:
        raise LookupError(f"Unknown team '{team}'.")
    season = conn.execute(text("SELECT MAX(season) FROM player_season_stats")).scalar()
    rows = conn.execute(text("""
        SELECT s.player_id, p.player_name, p.known_as, p.fpl_position, p.nationality,
               DATE_PART('year', AGE(CURRENT_DATE, p.birth_date))::int AS age,
               ps.starts, ps.minutes, ps.goals, ps.assists, ps.xg, ps.xa,
               s.clean_sheets, ps.saves, s.fpl_points, s.fpl_price_end,
               v.market_value_eur, v.value_date, fc.forecast_eur
        FROM player_season_stats s
        JOIN players p USING (player_id)
        """ + SEASON_VIEW + LATEST_PRICE + _forecast_join(conn) + """
        WHERE s.season = :season AND s.team_name = :club
        ORDER BY CASE p.fpl_position WHEN 'GKP' THEN 1 WHEN 'DEF' THEN 2 WHEN 'MID' THEN 3 ELSE 4 END,
                 ps.minutes DESC NULLS LAST, p.player_name
    """), {"season": season, "club": club}).mappings().all()
    num = lambda v: float(v) if v is not None else None
    return {
        "team": team,
        "club": club,
        "season": season,
        "players": [{
            "id": r["player_id"],
            "name": r["player_name"],
            "short_name": r["known_as"] or r["player_name"],
            "position": r["fpl_position"],
            "nationality": r["nationality"],
            "age": r["age"],
            "starts": r["starts"],
            "minutes": r["minutes"],
            "goals": r["goals"],
            "assists": r["assists"],
            "xg": _num(r["xg"], 2),
            "xa": _num(r["xa"], 2),
            "clean_sheets": r["clean_sheets"],
            "saves": r["saves"],
            "fpl_points": r["fpl_points"],
            "fpl_price": num(r["fpl_price_end"]),
            "value_eur": int(r["market_value_eur"]) if r["market_value_eur"] is not None else None,
            "value_date": r["value_date"].isoformat() if r["value_date"] else None,
            # predicted next Transfermarkt value (src/players/Value_players.py); null without a recent price
            "forecast_eur": _int(r["forecast_eur"]),
        } for r in rows],
    }


# ---- players ----

# every player with Premier League minutes since 2020-21, newest club first, for the search box
def get_player_index(conn):
    rows = conn.execute(text("""
        SELECT DISTINCT ON (s.player_id) s.player_id, p.player_name, p.known_as, s.main_club, s.season
        FROM player_seasons s JOIN players p USING (player_id)
        ORDER BY s.player_id, s.season DESC
    """)).mappings().all()
    return [{"id": r["player_id"], "name": r["player_name"], "short_name": r["known_as"] or r["player_name"],
             "club": r["main_club"], "season": r["season"]} for r in rows]


# One row per registered player, with season totals and the latest dated Transfermarkt value.
def get_player_directory(conn):
    season = conn.execute(text("SELECT MAX(season) FROM player_season_stats")).scalar()
    rows = conn.execute(text("""
        SELECT s.player_id, p.player_name, p.known_as, p.fpl_position, p.nationality, p.fpl_code, img.image_path,
               DATE_PART('year', AGE(CURRENT_DATE, p.birth_date))::int AS age,
               t.matches_name AS club, ps.starts, ps.minutes, ps.goals, ps.assists,
               ps.xg, ps.xa, s.clean_sheets, s.fpl_points, s.fpl_price_end,
               ps.appearances, ps.rating, ps.position_group, ps.club AS club_path, ps.ranked,
               ps.shots_total, ps.successful_dribbles, ps.goals_per90, ps.key_passes, ps.big_chances_created,
               ps.pass_accuracy_pct, ps.tackles_won, ps.interceptions, ps.ball_recoveries, ps.duels_won,
               ps.saves, ps.goals_conceded, ps.save_pct, ps.shots_on_target, ps.chances_created,
               ps.clearances, ps.blocked_shots, ps.aerials_won,
               v.market_value_eur, v.value_date
        FROM player_season_stats s
        JOIN players p USING (player_id)
        LEFT JOIN teams t ON t.team_name = s.team_name
        """ + SEASON_VIEW + """
        LEFT JOIN (
            SELECT player_id, MAX(image_path) AS image_path FROM sportmonks_players GROUP BY player_id
        ) img ON img.player_id = p.player_id
        """ + LATEST_PRICE + """
        WHERE s.season = :season
        ORDER BY s.fpl_points DESC NULLS LAST, ps.minutes DESC NULLS LAST, p.player_name
    """), {"season": season}).mappings().all()
    return {
        "season": season,
        "players": [{
            "id": r["player_id"],
            "name": r["player_name"],
            "short_name": r["known_as"] or r["player_name"],
            "photos": _photos(r["fpl_code"], r["image_path"], True),
            "club": r["club"],
            # "Chelsea -> Man City" marks a mid-season move; totals cover both clubs
            "moved_from": r["club_path"].split(" -> ")[0] if r["club_path"] and " -> " in r["club_path"] else None,
            "position": r["fpl_position"],
            "position_group": r["position_group"],
            "nationality": r["nationality"],
            "age": r["age"],
            "apps": _count(r["appearances"]),
            "starts": r["starts"],
            "minutes": r["minutes"],
            "goals": r["goals"],
            "assists": r["assists"],
            "xg": _num(r["xg"], 2),
            "xa": _num(r["xa"], 2),
            "clean_sheets": r["clean_sheets"],
            "fpl_points": r["fpl_points"],
            "fpl_price": _num(r["fpl_price_end"], 1),
            "rating": _num(r["rating"], 2),
            # per-90 and percentage stats only rank with enough minutes (900+ or 30% of the club's)
            "ranked": bool(r["ranked"]),
            "shots": _count(r["shots_total"]),
            "dribbles": _count(r["successful_dribbles"]),
            "shots_on_target": _count(r["shots_on_target"]),
            "chances_created": _count(r["chances_created"]),
            "clearances": _count(r["clearances"]),
            "blocked_shots": _count(r["blocked_shots"]),
            "aerials_won": _count(r["aerials_won"]),
            "goals_per90": _num(r["goals_per90"], 2),
            "key_passes": _count(r["key_passes"]),
            "big_chances_created": _count(r["big_chances_created"]),
            "pass_pct": _num(r["pass_accuracy_pct"], 1),
            "tackles_won": _count(r["tackles_won"]),
            "interceptions": _count(r["interceptions"]),
            "recoveries": _count(r["ball_recoveries"]),
            "duels_won": _count(r["duels_won"]),
            "saves": _count(r["saves"]),
            "conceded": _count(r["goals_conceded"]),
            # a save rate only means something for goalkeepers
            "save_pct": _num(r["save_pct"], 1) if r["fpl_position"] == "GKP" else None,
            "value_eur": int(r["market_value_eur"]) if r["market_value_eur"] is not None else None,
            "value_date": r["value_date"].isoformat() if r["value_date"] else None,
        } for r in rows],
    }


def _count(v):
    return int(v) if v is not None else None


# Player photos, best first; the page tries each and falls back to initials.
# The Premier League's own headshots (keyed by the FPL code) are refreshed every season and on transfers,
# so they lead for players in this season's squads; Sportmonks' older crops lead for players who left.
PL_PHOTO = "https://resources.premierleague.com/premierleague25/photos/players/110x140/{}.png"


def _photos(fpl_code, sm_image, current):
    pl = PL_PHOTO.format(int(fpl_code)) if fpl_code is not None else None
    order = [pl, sm_image] if current else [sm_image, pl]
    return [u for u in order if u]


# one Sportmonks photo per player (a few players have two Sportmonks ids)
SM_PHOTO = """LEFT JOIN LATERAL (
            SELECT MAX(image_path) AS image_path FROM sportmonks_players sp WHERE sp.player_id = p.player_id
        ) img ON true"""


# Sportmonks kick-offs are stored as text in UTC ("2025-08-17 15:30:00")
def _sm_iso(v):
    return v.replace(" ", "T") + "Z" if isinstance(v, str) else utc_iso(v)


def _num(v, digits=None):
    if v is None:
        return None
    v = float(v)
    return round(v, digits) if digits is not None else v


# who the player is, his seasons (one row per club, plus an all-clubs row for a season split between two),
# and his Transfermarkt value history
def get_player(conn, player_id):
    p = conn.execute(text("""
        SELECT p.player_id, p.player_name, p.known_as, p.nationality, p.height_in_cm, p.preferred_foot,
               p.tm_sub_position, p.fpl_position, p.fpl_code, p.birth_date, img.image_path,
               DATE_PART('year', AGE(CURRENT_DATE, p.birth_date))::int AS age,
               EXISTS (SELECT 1 FROM player_season_stats s WHERE s.player_id = p.player_id
                       AND s.season = (SELECT MAX(season) FROM player_season_stats)) AS current
        FROM players p
        """ + SM_PHOTO + """
        WHERE p.player_id = :id
    """), {"id": player_id}).mappings().first()
    if p is None:
        raise LookupError(f"No player with id {player_id}.")

    seasons = conn.execute(text("""
        SELECT season, club, main_club, row_type, is_season_view, ranked, position_group, appearances, starts, minutes,
               goals, assists, xg, xa, rating, yellow_cards, red_cards, market_value_eur
        FROM player_seasons WHERE player_id = :id
        ORDER BY season DESC, row_type = 'season_total' DESC, minutes DESC
    """), {"id": player_id}).mappings().all()

    # club now: this season's FPL squad if he's in one, else his last Premier League club
    now = conn.execute(text("""
        SELECT t.matches_name FROM player_season_stats s JOIN teams t ON t.team_name = s.team_name
        WHERE s.player_id = :id ORDER BY s.season DESC, s.minutes DESC NULLS LAST LIMIT 1
    """), {"id": player_id}).scalar()
    shirt = conn.execute(text("""
        SELECT shirt_number FROM sportmonks_player_matches WHERE player_id = :id AND shirt_number IS NOT NULL
        ORDER BY kickoff_utc DESC LIMIT 1
    """), {"id": player_id}).scalar()
    values = conn.execute(text(f"""
        SELECT value_date, MAX(market_value_eur) AS market_value_eur
        FROM ({TM_PRICES}) prices JOIN players p USING (tm_player_id)
        WHERE p.player_id = :id GROUP BY value_date ORDER BY value_date
    """), {"id": player_id}).mappings().all()
    latest_season = conn.execute(text("SELECT MAX(season) FROM player_seasons")).scalar()
    # Sportmonks keeps one row per match missed; a spell is one category + reason + start date.
    # "doubtful" is left out: its dates are unreliable (multi-year spells on clubs he never played for)
    injuries = conn.execute(text("""
        SELECT category, reason, start_date, MAX(end_date) AS end_date, MAX(games_missed) AS games_missed,
               MIN(team) AS team
        FROM sportmonks_sidelined
        WHERE player_id = :id AND category IN ('injury', 'suspended')
        GROUP BY category, reason, start_date
        ORDER BY start_date DESC
    """), {"id": player_id}).mappings().all()

    view = [s for s in seasons if s["is_season_view"]]
    return {
        "id": p["player_id"],
        "name": p["player_name"],
        "short_name": p["known_as"] or p["player_name"],
        "photos": _photos(p["fpl_code"], p["image_path"], p["current"]),
        "club": now or (view[0]["main_club"] if view else None),
        "position": p["tm_sub_position"],
        "position_group": view[0]["position_group"] if view else None,
        "nationality": p["nationality"],
        "birth_date": p["birth_date"].isoformat() if p["birth_date"] else None,
        "age": p["age"],
        "height_cm": int(p["height_in_cm"]) if p["height_in_cm"] else None,
        "foot": p["preferred_foot"],
        "style": _latest_style(conn, player_id, latest_season),
        "shirt": int(shirt) if shirt is not None else None,
        "latest_season": latest_season,
        "seasons": [{
            "season": s["season"], "club": s["club"], "main_club": s["main_club"],
            "all_clubs": s["row_type"] == "season_total", "season_view": s["is_season_view"],
            "appearances": s["appearances"], "starts": int(s["starts"]), "minutes": s["minutes"],
            "goals": _count(s["goals"]), "assists": _count(s["assists"]), "xg": _num(s["xg"], 2), "xa": _num(s["xa"], 2),
            "rating": _num(s["rating"], 2), "yellow_cards": _count(s["yellow_cards"]), "red_cards": _count(s["red_cards"]),
            "value_eur": int(s["market_value_eur"]) if s["market_value_eur"] is not None else None,
        } for s in seasons],
        "values": [{"date": v["value_date"].isoformat(), "value_eur": int(v["market_value_eur"])} for v in values],
        "injuries": [{
            "category": i["category"], "reason": i["reason"], "team": i["team"],
            "start": str(i["start_date"])[:10] if i["start_date"] else None,
            "end": str(i["end_date"])[:10] if i["end_date"] else None,
            "games_missed": _count(i["games_missed"]),
        } for i in injuries],
        "contract": _contract(conn, player_id),
        "valuation": get_player_valuation(conn, player_id),
        "model_values": get_model_values(conn, player_id),
    }


# ---- player values (src/players/Value_players.py) ----
# Each run appends; pages read the newest. "current" rows are this season's forecasts, "backtest" rows are held-out
# checks of earlier seasons.

def _value_run(conn):
    if conn.execute(text("SELECT to_regclass('player_value_predictions')")).scalar() is None:
        return None
    return conn.execute(text("SELECT MAX(run_at) FROM player_value_predictions")).scalar()


def _forecast_join(conn):
    run = _value_run(conn)
    if run is None:
        return "LEFT JOIN (SELECT NULL::int AS player_id, NULL::bigint AS forecast_eur) fc ON false"
    return f"""LEFT JOIN player_value_predictions fc
        ON fc.player_id = s.player_id AND fc.kind = 'current' AND fc.run_at = '{run.isoformat()}'"""


def _int(v):
    return int(v) if v is not None else None


def _date(v):
    return v.isoformat() if v is not None else None


def _value(r):
    return {
        "as_of": _date(r["as_of"]), "minutes": _int(r["minutes"]), "age": _num(r["age"], 1),
        "price_eur": _int(r["price_eur"]), "price_date": _date(r["price_date"]),
        "forecast_eur": _int(r["forecast_eur"]), "forecast_low_eur": _int(r["forecast_low_eur"]),
        "forecast_high_eur": _int(r["forecast_high_eur"]),
        "performance_eur": _int(r["performance_eur"]), "performance_low_eur": _int(r["performance_low_eur"]),
        "performance_high_eur": _int(r["performance_high_eur"]),
        "late_career": bool(r["late_career"]), "rising_star": bool(r["rising_star"]),
        # "above" / "below" his price, only written when the run's label gate passed (older runs: absent)
        "performance_label": r.get("performance_label"),
    }


# how far off the forecast was on seasons it never saw, for the "how accurate" note
def _value_accuracy(conn, run):
    rows = conn.execute(text("""
        SELECT season, method, rows, avg_miss_m, median_pct_miss, range_holds_pct FROM player_value_model_runs
        WHERE run_at = :run AND method IN ('C', 'B_corrected') ORDER BY season
    """), {"run": run}).mappings().all()
    return [{"season": r["season"], "model": "forecast" if r["method"] == "C" else "performance", "rows": r["rows"],
             "avg_miss_eur": _int(round(r["avg_miss_m"] * 1e6)), "median_pct_miss": _num(r["median_pct_miss"], 1),
             "range_holds_pct": _num(r["range_holds_pct"], 1)} for r in rows]


def get_player_valuation(conn, player_id):
    run = _value_run(conn)
    if run is None:
        return None
    r = conn.execute(text("""
        SELECT * FROM player_value_predictions WHERE run_at = :run AND kind = 'current' AND player_id = :id
    """), {"run": run, "id": player_id}).mappings().first()
    if r is None:
        return None
    # how the Genie got its numbers (src/players/Value_players.py breakdowns); runs before 18 Dec 2026 have none
    breakdown = json.loads(r["breakdown"]) if r.get("breakdown") else None
    return {"run_at": utc_iso(run), **_value(r), "accuracy": _value_accuracy(conn, run), "breakdown": breakdown}


# the model's performance value over time for the profile chart: held-out backtest values (each made only from data
# before its date) plus today's, from the latest run; empty when there is no run
def get_model_values(conn, player_id):
    run = _value_run(conn)
    if run is None:
        return []
    rows = conn.execute(text("""
        SELECT as_of, performance_eur, performance_low_eur, performance_high_eur FROM player_value_predictions
        WHERE run_at = :run AND player_id = :id AND performance_eur IS NOT NULL
        ORDER BY as_of
    """), {"run": run, "id": player_id}).mappings().all()
    return [{"date": _date(r["as_of"]), "value_eur": _int(r["performance_eur"]),
             "low_eur": _int(r["performance_low_eur"]), "high_eur": _int(r["performance_high_eur"])} for r in rows]


# runs before 18 Dec 2026 have no performance_label column
def _has_labels(conn):
    return conn.execute(text("""SELECT 1 FROM information_schema.columns
        WHERE table_name = 'player_value_predictions' AND column_name = 'performance_label'""")).first() is not None


# the home panel: labelled players, rising stars (23 or under, 900+ minutes, even the low end of the forecast above
# his price) and the top prices
def get_value_board(conn, limit=10, top_limit=5):
    run = _value_run(conn)
    if run is None:
        return None
    rows = conn.execute(text("""
        SELECT v.*, p.player_name, p.known_as, p.fpl_code, img.image_path
        FROM player_value_predictions v JOIN players p USING (player_id)
        """ + SM_PHOTO + """
        WHERE v.run_at = :run AND v.kind = 'current' AND v.rising_star
        ORDER BY v.forecast_eur::float / v.price_eur DESC
        LIMIT :limit
    """), {"run": run, "limit": limit}).mappings().all()
    # the highest current prices, with each player's forecast for the next update (NULL when he has none)
    top = conn.execute(text("""
        SELECT v.*, p.player_name, p.known_as, p.fpl_code, NULL AS image_path
        FROM player_value_predictions v JOIN players p USING (player_id)
        WHERE v.run_at = :run AND v.kind = 'current' AND v.price_eur IS NOT NULL
        ORDER BY v.price_eur DESC, v.forecast_eur DESC NULLS LAST
        LIMIT :top
    """), {"run": run, "top": top_limit}).mappings().all()
    # Rank by the euro gap to the nearest edge of the performance interval.
    # Apply the ordering before LIMIT so the website gets the true top picks.
    labelled = {label: conn.execute(text(f"""
        SELECT v.*, p.player_name, p.known_as, p.fpl_code, NULL AS image_path, {gap} AS gap_eur
        FROM player_value_predictions v JOIN players p USING (player_id)
        WHERE v.run_at = :run AND v.kind = 'current' AND v.performance_label = :label
        ORDER BY gap_eur DESC NULLS LAST, v.player_id
        LIMIT :top
    """), {"run": run, "label": label, "top": top_limit}).mappings().all()
        for label, gap in (("above", "v.performance_low_eur - v.price_eur"),
                           ("below", "v.price_eur - v.performance_high_eur"))} if _has_labels(conn) else {"above": [], "below": []}
    as_of = conn.execute(text("SELECT MAX(as_of) FROM player_value_predictions WHERE run_at = :run AND kind = 'current'"),
                         {"run": run}).scalar()
    row = lambda r: {"id": r["player_id"], "name": r["player_name"], "short_name": r["known_as"] or r["player_name"],
                     "club": r["club"], "photos": _photos(r["fpl_code"], r["image_path"], True), **_value(r)}
    return {
        "run_at": utc_iso(run), "as_of": _date(as_of),
        "top": [row(r) for r in top],
        "undervalued": [dict(row(r), gap_eur=_int(r["gap_eur"])) for r in labelled["above"]],
        "overvalued": [dict(row(r), gap_eur=_int(r["gap_eur"])) for r in labelled["below"]],
        "rising_stars": [row(r) for r in rows],
        "accuracy": _value_accuracy(conn, run),
    }


# his contract from the newest Sportmonks squad snapshot (src/players/Load_contracts.py); None if not listed
def _contract(conn, player_id):
    if conn.execute(text("SELECT to_regclass('sportmonks_contracts')")).scalar() is None:
        return None
    c = conn.execute(text("""
        SELECT fetched_on, team, contract_start, contract_end, jersey_number FROM sportmonks_contracts
        WHERE player_id = :id AND fetched_on = (SELECT MAX(fetched_on) FROM sportmonks_contracts)
        ORDER BY contract_end DESC NULLS LAST LIMIT 1
    """), {"id": player_id}).mappings().first()
    if c is None:
        return None
    return {"team": c["team"], "start": c["contract_start"].isoformat() if c["contract_start"] else None,
            "end": c["contract_end"].isoformat() if c["contract_end"] else None,
            "checked_on": c["fetched_on"].isoformat()}


# a percentage's makings, so the Totals view can say "412 of 480"
RATE_PARTS = {"shot_accuracy_pct": ("shots_on_target", "shots_total"), "pass_accuracy_pct": ("accurate_passes", "passes"),
              "long_ball_accuracy_pct": ("long_balls_won", "long_balls"), "dribble_success_pct": ("successful_dribbles", "dribble_attempts"),
              "aerial_win_pct": ("aerials_won", "aerial_duels"), "duel_win_pct": ("duels_won", "total_duels"),
              "save_pct": ("saves", None)}


# ---- playing styles (src/players/Build_archetypes.py) ----
# A database without the table answers None, and the site leaves styles out.

def _has_styles(conn):
    return conn.execute(text("SELECT to_regclass('player_archetypes')")).scalar() is not None


# the tag beside his name: this season's, or from the last season he played enough in until he has this season
def _latest_style(conn, player_id, latest_season):
    if not _has_styles(conn):
        return None
    r = conn.execute(text("""
        SELECT season, style_group, tag, matches, this_season_only FROM player_archetypes
        WHERE player_id = :id ORDER BY season DESC LIMIT 1
    """), {"id": player_id}).mappings().first()
    if r is None or r["tag"] is None:
        return None
    return {**r, "current": r["season"] == latest_season}


# status: "tagged", "all_round", "early" (ranked, but too few minutes over the seasons that count), "unranked",
# or "no_data" (a season before the stats it needs). None when a ranked player hasn't been judged yet.
def _season_style(conn, player_id, season, ranked):
    if not _has_styles(conn):
        return None
    first = conn.execute(text("SELECT MIN(season) FROM player_archetypes")).scalar()
    if first is None or season < first:
        return {"status": "no_data"} if first else None
    r = conn.execute(text("""
        SELECT style_group, status, tag, minutes, matches, this_season_only, wing, reasons FROM player_archetypes
        WHERE player_id = :id AND season = :season
    """), {"id": player_id, "season": season}).mappings().first()
    if r is None:
        return None if ranked else {"status": "unranked"}
    if r["status"] == "unknown":
        return {"status": "no_data"}
    return {**r, "reasons": [{"stat": stat, "value": value, "average": average} for stat, value, average in r["reasons"]]}


# one season of a player: key numbers, the percentile bars against his position, and his matches
def get_player_season(conn, player_id, season):
    s = conn.execute(text("""
        SELECT * FROM player_seasons WHERE player_id = :id AND season = :season AND is_season_view
    """), {"id": player_id, "season": season}).mappings().first()
    if s is None:
        raise LookupError(f"No {season} Premier League season for player {player_id}.")
    # won + lost, like Build_player_seasons.py: Sportmonks' own total is too low before 2026-27
    won, lost = s["aerials_won"], s["aerials_lost"]
    s = {**s, "aerial_duels": won + lost if won is not None and lost is not None else None}
    group = s["position_group"]

    # the bars this position is ranked on, the group's median (the bar's halfway line), and where the player falls (ranked players only)
    stats = conn.execute(text("""
        SELECT stat, category, lower_is_better, MAX(group_size) AS group_size,
               PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY value) AS median
        FROM player_season_percentiles WHERE season = :season AND position_group = :g
        GROUP BY stat, category, lower_is_better
    """), {"season": season, "g": group}).mappings().all()
    pct = dict(conn.execute(text("""
        SELECT stat, percentile FROM player_season_percentiles WHERE player_id = :id AND season = :season
    """), {"id": player_id, "season": season}).all())
    latest = conn.execute(text("SELECT MAX(season) FROM player_seasons")).scalar()

    bars = []
    for b in stats:
        stat = b["stat"]
        value = s[stat]
        if stat.endswith("_per90"):
            total = s[stat[:-6]]
            parts = None
        else:
            total = value
            num, den = RATE_PARTS.get(stat, (None, None))
            if stat == "save_pct":
                parts = [s["saves"], (s["saves"] or 0) + (s["goals_conceded"] or 0)] if s["saves"] is not None else None
            elif num:
                parts = [s[num], s[den]] if s[num] is not None else None
            else:
                parts = None
        bars.append({
            "stat": stat, "category": b["category"], "lower_is_better": b["lower_is_better"],
            "value": _num(value, 2), "total": _num(total, 2),
            "parts": [_num(x) for x in parts] if parts else None,
            "percentile": pct.get(stat), "group_size": b["group_size"], "median": _num(b["median"], 2),
        })

    matches = conn.execute(text("""
        SELECT pm.kickoff_utc, pm.home_away, pm.opponent, pm.starter, pm.minutes_played, pm.goals, pm.assists,
               pm.rating, pm.yellow_cards, pm.red_cards, pm.team,
               m.match_date, m.home_team, m.away_team, f.home_goals, f.away_goals
        FROM sportmonks_player_matches pm
        JOIN sportmonks_fixtures f USING (sportmonks_fixture_id)
        LEFT JOIN matches m ON m.match_id = pm.match_id
        WHERE pm.player_id = :id AND pm.season = :season AND pm.league = 'Premier League'
        ORDER BY pm.kickoff_utc DESC
    """), {"id": player_id, "season": season}).mappings().all()

    def match_row(r):
        home = r["home_away"] == "home"
        gf, ga = (r["home_goals"], r["away_goals"]) if home else (r["away_goals"], r["home_goals"])
        # short club names come from the results table; a match it doesn't have yet keeps Sportmonks' name and no link
        opp = (r["away_team"] if home else r["home_team"]) if r["home_team"] else r["opponent"]
        return {
            "kickoff": _sm_iso(r["kickoff_utc"]), "date": r["match_date"].isoformat() if r["match_date"] else None,
            "venue": "H" if home else "A", "opponent": opp, "linked": r["home_team"] is not None,
            "club": (r["home_team"] if home else r["away_team"]) if r["home_team"] else r["team"],
            "goals_for": gf, "goals_against": ga,
            "result": None if gf is None else "W" if gf > ga else "D" if gf == ga else "L",
            "started": bool(r["starter"]), "minutes": int(r["minutes_played"]),
            "goals": _count(r["goals"]), "assists": _count(r["assists"]), "rating": _num(r["rating"], 1),
            "yellow": bool(r["yellow_cards"]), "red": bool(r["red_cards"]),
        }

    return {
        "season": season,
        "current": season == latest,
        "club": s["club"],
        "all_clubs": s["row_type"] == "season_total",
        "position_group": group,
        "ranked": bool(s["ranked"]),
        "style": _season_style(conn, player_id, season, bool(s["ranked"])),
        "summary": {
            "appearances": s["appearances"], "starts": int(s["starts"]), "minutes": s["minutes"],
            "minutes_share": _num(s["minutes_share"], 3),
            "goals": _count(s["goals"]), "assists": _count(s["assists"]), "xg": _num(s["xg"], 2), "xa": _num(s["xa"], 2),
            "rating": _num(s["rating"], 2), "yellow_cards": _count(s["yellow_cards"]), "red_cards": _count(s["red_cards"]),
            "saves": _count(s["saves"]), "goals_conceded": _count(s["goals_conceded"]),
            "fpl_points": _count(s["fpl_points"]), "man_of_the_match": _count(s["man_of_the_match"]),
        },
        "bars": bars,
        "matches": [match_row(r) for r in matches],
    }


# ---- league leaders ----
# One entry per stat card: (key, label, section, column, kind, decimals, extra)
# kind "total" ranks everyone; "per90"/"pct"/"avg" rank only players with enough minutes (player_seasons.ranked:
# 900 minutes, or 30% of the club's minutes this season). extra: "gk" = goalkeepers only, "low" = lower is better.
PLAYER_CARDS = [
    ("goals", "Top scorer", "Top stats", "goals", "total", 0, ""),
    ("assists", "Assists", "Top stats", "assists", "total", 0, ""),
    ("goals_assists", "Goals + assists", "Top stats", "goals_assists", "total", 0, ""),
    ("rating", "Rating", "Top stats", "rating", "avg", 2, ""),
    ("minutes", "Minutes played", "Top stats", "minutes", "total", 0, ""),
    ("man_of_the_match", "Player of the match", "Top stats", "man_of_the_match", "total", 0, ""),
    ("fpl_points", "FPL points", "Top stats", "fpl_points", "total", 0, ""),
    ("goals_per90", "Goals per 90", "Attack", "goals_per90", "per90", 2, ""),
    ("xg", "Expected goals (xG)", "Attack", "xg", "total", 1, ""),
    ("xg_per90", "xG per 90", "Attack", "xg_per90", "per90", 2, ""),
    ("shots_per90", "Shots per 90", "Attack", "shots_total_per90", "per90", 1, ""),
    ("shots_on_target_per90", "Shots on target per 90", "Attack", "shots_on_target_per90", "per90", 1, ""),
    ("big_chances_missed", "Big chances missed", "Attack", "big_chances_missed", "total", 0, ""),
    ("penalties_won", "Penalties won", "Attack", "penalties_won", "total", 0, ""),
    ("chances_created", "Chances created", "Passing", "chances_created", "total", 0, ""),
    ("big_chances_created", "Big chances created", "Passing", "big_chances_created", "total", 0, ""),
    ("key_passes_per90", "Key passes per 90", "Passing", "key_passes_per90", "per90", 1, ""),
    ("accurate_passes_per90", "Accurate passes per 90", "Passing", "accurate_passes_per90", "per90", 1, ""),
    ("long_balls_per90", "Accurate long balls per 90", "Passing", "long_balls_won_per90", "per90", 1, ""),
    ("accurate_crosses_per90", "Accurate crosses per 90", "Passing", "accurate_crosses_per90", "per90", 1, ""),
    ("xa", "Expected assists (xA)", "Passing", "xa", "total", 1, ""),
    ("xa_per90", "xA per 90", "Passing", "xa_per90", "per90", 2, ""),
    ("xgi_per90", "xG + xA per 90", "Passing", "xgi_per90", "per90", 2, ""),
    ("dribbles_per90", "Successful dribbles per 90", "Possession", "successful_dribbles_per90", "per90", 1, ""),
    ("touches_per90", "Touches per 90", "Possession", "touches_per90", "per90", 1, ""),
    ("fouls_drawn_per90", "Fouls won per 90", "Possession", "fouls_drawn_per90", "per90", 1, ""),
    ("defensive_contribution_per90", "Defensive contributions per 90", "Defence", "defensive_contribution_per90", "per90", 1, ""),
    ("tackles_won_per90", "Tackles won per 90", "Defence", "tackles_won_per90", "per90", 1, ""),
    ("interceptions_per90", "Interceptions per 90", "Defence", "interceptions_per90", "per90", 1, ""),
    ("clearances_per90", "Clearances per 90", "Defence", "clearances_per90", "per90", 1, ""),
    ("blocks_per90", "Blocks per 90", "Defence", "blocked_shots_per90", "per90", 1, ""),
    ("recoveries_per90", "Recoveries per 90", "Defence", "ball_recoveries_per90", "per90", 1, ""),
    ("aerials_won_per90", "Aerial duels won per 90", "Defence", "aerials_won_per90", "per90", 1, ""),
    ("penalties_committed", "Penalties conceded", "Defence", "penalties_committed", "total", 0, ""),
    ("errors_leading_to_shot", "Errors leading to a shot", "Defence", "errors_leading_to_shot", "total", 0, ""),
    ("clean_sheets", "FPL clean sheets", "Goalkeeping", "clean_sheets", "total", 0, "gk"),
    ("save_pct", "Save percentage", "Goalkeeping", "save_pct", "pct", 1, "gk"),
    ("saves_per90", "Saves per 90", "Goalkeeping", "saves_per90", "per90", 1, "gk"),
    ("goals_conceded_per90", "Goals conceded per 90", "Goalkeeping", "goals_conceded_per90", "per90", 2, "gk low"),
    ("high_claims_per90", "High claims per 90", "Goalkeeping", "good_high_claim_per90", "per90", 1, "gk"),
    ("penalties_saved", "Penalty saves", "Goalkeeping", "penalties_saved", "total", 0, "gk"),
    ("fouls_per90", "Fouls committed per 90", "Discipline", "fouls_per90", "per90", 1, ""),
    ("yellow_cards", "Yellow cards", "Discipline", "yellow_cards", "total", 0, ""),
    ("red_cards", "Red cards", "Discipline", "red_cards", "total", 0, ""),
]

# team cards: (key, label, section, column, decimals, extra); every team plays, so no minimum
TEAM_CARDS = [
    ("rating", "Rating", "Top stats", "rating", 2, ""),
    ("goals_per_match", "Goals per match", "Top stats", "goals_per_match", 1, ""),
    ("conceded_per_match", "Goals conceded per match", "Top stats", "conceded_per_match", 1, "low"),
    ("possession", "Average possession", "Top stats", "possession", 1, "pct"),
    ("clean_sheets", "Clean sheets", "Top stats", "clean_sheets", 0, ""),
    ("shots_per_match", "Shots per match", "Attack", "shots_total", 1, ""),
    ("shots_on_target_per_match", "Shots on target per match", "Attack", "shots_on_target", 1, ""),
    ("shots_inside_box_per_match", "Shots inside the box per match", "Attack", "shots_inside_box", 1, ""),
    ("big_chances_created", "Big chances created", "Attack", "big_chances_created_total", 0, ""),
    ("corners_per_match", "Corners per match", "Attack", "corners", 1, ""),
    ("passes_per_match", "Passes per match", "Passing", "passes", 0, ""),
    ("pass_accuracy", "Pass accuracy", "Passing", "pass_accuracy", 1, "pct"),
    ("long_passes_per_match", "Accurate long passes per match", "Passing", "successful_long_passes", 1, ""),
    ("crosses_per_match", "Accurate crosses per match", "Passing", "accurate_crosses", 1, ""),
    ("tackles_per_match", "Tackles per match", "Defence", "tackles", 1, ""),
    ("interceptions_per_match", "Interceptions per match", "Defence", "interceptions", 1, ""),
    ("saves_per_match", "Saves per match", "Defence", "saves", 1, ""),
    ("fouls_per_match", "Fouls per match", "Discipline", "fouls", 1, ""),
    ("yellow_cards", "Yellow cards", "Discipline", "yellow_cards_total", 0, ""),
    ("red_cards", "Red cards", "Discipline", "red_cards_total", 0, ""),
]
SECTIONS = ["Top stats", "Attack", "Passing", "Possession", "Defence", "Goalkeeping", "Discipline"]


def _ranked(rows, key, low=False):
    # shared ranks for ties ("1, 1, 3"); rows without a value are left out, never counted as 0
    rows = sorted((r for r in rows if r.get(key) is not None), key=lambda r: (r[key] if low else -r[key], r["sort_name"]))
    out, last, rank = [], None, 0
    for i, r in enumerate(rows):
        if r[key] != last:
            rank, last = i + 1, r[key]
        out.append((rank, r))
    return out


def _player_rows(conn, season):
    rows = conn.execute(text("""
        SELECT ps.*, fpl.clean_sheets, fpl.defensive_contribution
        FROM player_seasons ps
        LEFT JOIN (
            SELECT player_id, season, SUM(clean_sheets) AS clean_sheets, SUM(defensive_contribution) AS defensive_contribution
            FROM player_season_stats GROUP BY player_id, season
        ) fpl ON fpl.player_id = ps.player_id AND fpl.season = ps.season
        WHERE ps.season = :season AND ps.is_season_view
    """), {"season": season}).mappings().all()
    out = []
    for r in rows:
        d = dict(r)
        d["goals_assists"] = None if d["goals"] is None and d["assists"] is None else (d["goals"] or 0) + (d["assists"] or 0)
        dc = d["defensive_contribution"]
        d["defensive_contribution_per90"] = float(dc) * 90 / d["minutes"] if dc is not None and d["minutes"] else None
        d["sort_name"] = d["player_name"]
        out.append(d)
    return out


def _player_entry(rank, r, col, decimals):
    v = r[col]
    return {"rank": rank, "id": r["player_id"], "name": r["player_name"],
            "club": r["club"].split(" -> ")[-1], "position_group": r["position_group"], "minutes": _count(r["minutes"]),
            "value": _num(v, decimals) if decimals else _count(v)}


# Without stat: every card's top three (cards with no data that season are dropped). With stat: the full ranked list.
def get_player_leaders(conn, season, stat=None):
    rows = _player_rows(conn, season)
    cards = []
    for key, label, section, col, kind, dec, extra in PLAYER_CARDS:
        if stat and key != stat:
            continue
        # totals list only players who registered one (a list of 400 zeros says nothing); rates need enough minutes
        pool = [r for r in rows if (r["ranked"] if kind != "total" else (r[col] or 0) > 0) and ("gk" not in extra or r["position_group"] == "GK")]
        ranked = _ranked([{**r, col: float(r[col]) if r[col] is not None else None} for r in pool], col, "low" in extra)
        if not ranked:
            continue
        entries = ranked if stat else ranked[:3]
        cards.append({"key": key, "label": label, "section": section, "kind": kind, "decimals": dec, "lower_is_better": "low" in extra,
                      "unit": "%" if kind == "pct" else "", "count": len(ranked),
                      "rows": [_player_entry(rk, r, col, dec) for rk, r in entries]})
    if stat and not cards:
        raise LookupError(stat)
    return {"season": season, "sections": SECTIONS, "cards": cards[0] if stat else cards}


def _team_rows(conn, season):
    current = get_current_season(conn)
    results = {t["team"]: t for t in get_table(conn, season)}
    # a few recorded matches must not pass for a season, so a number needs the stat in every match
    def whole(how, col):
        return f"CASE WHEN COUNT({col}) = COUNT(*) THEN {how}({col}) END"
    stats = conn.execute(text(f"""
        SELECT CASE WHEN tm.home_away = 'home' THEN m.home_team ELSE m.away_team END AS team,
               COUNT(*) AS games,
               AVG(possession_pct) AS possession, AVG(shots_total) AS shots_total, AVG(shots_on_target) AS shots_on_target,
               AVG(shots_inside_box) AS shots_inside_box, {whole("SUM", "big_chances_created")} AS big_chances_created_total,
               AVG(corners) AS corners, AVG(passes) AS passes,
               100.0 * SUM(successful_passes) / NULLIF(SUM(passes), 0) AS pass_accuracy,
               {whole("AVG", "successful_long_passes")} AS successful_long_passes, AVG(accurate_crosses) AS accurate_crosses,
               AVG(tackles) AS tackles, AVG(interceptions) AS interceptions, AVG(saves) AS saves, AVG(fouls) AS fouls,
               SUM(yellow_cards) AS yellow_cards_total, SUM(red_cards) AS red_cards_total
        FROM sportmonks_team_matches tm JOIN matches m ON m.match_id = tm.match_id
        WHERE tm.league = 'Premier League' AND tm.season = :season
        GROUP BY 1
    """), {"season": season}).mappings().all()
    ratings = dict(conn.execute(text("""
        SELECT CASE WHEN pm.home_away = 'home' THEN m.home_team ELSE m.away_team END, AVG(pm.rating)
        FROM sportmonks_player_matches pm JOIN matches m ON m.match_id = pm.match_id
        WHERE pm.league = 'Premier League' AND pm.season = :season AND pm.rating IS NOT NULL
        GROUP BY 1
    """), {"season": season}).all())
    sheets = dict(conn.execute(text(f"""
        WITH src AS ({"SELECT home_team, away_team, home_goals, away_goals FROM season_schedule WHERE finished" if season == current
                      else "SELECT home_team, away_team, home_goals, away_goals FROM matches WHERE season = :season AND home_goals IS NOT NULL"})
        SELECT team, COUNT(*) FILTER (WHERE ga = 0) FROM (
            SELECT home_team AS team, away_goals AS ga FROM src UNION ALL SELECT away_team, home_goals FROM src
        ) g GROUP BY team
    """), {"season": season}).all())
    out = []
    for s in stats:
        d = {k: (float(v) if v is not None and k != "team" else v) for k, v in s.items()}
        t = results.get(d["team"])
        if t and t["played"]:
            d["goals_per_match"] = t["goals_for"] / t["played"]
            d["conceded_per_match"] = t["goals_against"] / t["played"]
        d["clean_sheets"] = sheets.get(d["team"])
        d["rating"] = float(ratings[d["team"]]) if d["team"] in ratings else None
        d["sort_name"] = d["team"]
        out.append(d)
    return out


def get_team_leaders(conn, season, stat=None):
    rows = _team_rows(conn, season)
    cards = []
    for key, label, section, col, dec, extra in TEAM_CARDS:
        if stat and key != stat:
            continue
        ranked = _ranked(rows, col, "low" in extra)
        if not ranked:
            continue
        entries = ranked if stat else ranked[:3]
        cards.append({"key": key, "label": label, "section": section, "decimals": dec, "lower_is_better": "low" in extra,
                      "unit": "%" if "pct" in extra else "", "count": len(ranked),
                      "rows": [{"rank": rk, "team": r["team"], "value": _num(r[col], dec) if dec else _count(r[col])} for rk, r in entries]})
    if stat and not cards:
        raise LookupError(stat)
    return {"season": season, "sections": SECTIONS, "cards": cards[0] if stat else cards}


# Track record: how the match predictor and the value model did on games and prices they hadn't seen.
# Settings for the match model were picked using 2024-25, so only seasons from 2025-26 are fully untouched.
MATCH_UNSEEN_FROM = "2025-26"
LABELS = ["H", "D", "A"]


def _match_scores(conn):
    if conn.execute(text("SELECT to_regclass('match_prediction_scores')")).scalar() is None:
        return None
    rows = conn.execute(text("""
        SELECT kind, season, match_date, home_team, away_team, result, run_at,
               prob_home, prob_draw, prob_away, book_home, book_draw, book_away, base_home, base_draw, base_away
        FROM match_prediction_scores ORDER BY match_date
    """)).mappings().all()
    if not rows:
        return None

    def triple(r, p):
        return [r[f"{p}_home"], r[f"{p}_draw"], r[f"{p}_away"]]

    def score(rs, p):
        rs = [r for r in rs if r[f"{p}_home"] is not None]
        if not rs:
            return None
        right = sum(LABELS[max(range(3), key=lambda i: triple(r, p)[i])] == r["result"] for r in rs)
        ll = -sum(math.log(max(triple(r, p)[LABELS.index(r["result"])], 1e-15)) for r in rs) / len(rs)
        return {"right_pct": round(100 * right / len(rs), 1), "log_loss": round(ll, 3)}

    groups = {}
    for r in rows:
        groups.setdefault((r["kind"], r["season"]), []).append(r)
    seasons = [{"kind": kind, "season": season, "matches": len(rs), "unseen": kind == "live" or season >= MATCH_UNSEEN_FROM,
                "genie": score(rs, "prob"), "bookmaker": score(rs, "book"),
                "base_rates": score(rs, "base")["log_loss"],
                "always_home_pct": round(100 * sum(r["result"] == "H" for r in rs) / len(rs), 1)}
               for (kind, season), rs in sorted(groups.items(), key=lambda g: (g[0][0] != "live", g[0][1]), reverse=True)]

    # calibration on the untouched backtest seasons: each of the three chances, binned by 10 points
    bins = {}
    for r in rows:
        if r["kind"] != "backtest" or r["season"] < MATCH_UNSEEN_FROM:
            continue
        for i, p in enumerate(triple(r, "prob")):
            b = bins.setdefault(min(int(p * 10), 9), [0, 0.0, 0])
            b[0] += 1
            b[1] += p
            b[2] += LABELS[i] == r["result"]
    calibration = [{"from_pct": k * 10, "to_pct": k * 10 + 10, "n": n, "said_pct": round(100 * s / n, 1),
                    "happened_pct": round(100 * h / n, 1)} for k, (n, s, h) in sorted(bins.items()) if n >= 20]

    live = [r for r in rows if r["kind"] == "live"][-10:][::-1]
    latest = [{"date": _date(r["match_date"]), "home_team": r["home_team"], "away_team": r["away_team"], "result": r["result"],
               "predicted_at": utc_iso(r["run_at"]), "chances": [round(100 * p) for p in triple(r, "prob")],
               "pick": LABELS[max(range(3), key=lambda i: triple(r, "prob")[i])]} for r in live]
    return {"seasons": seasons, "calibration": calibration, "latest": latest, "unseen_from": MATCH_UNSEEN_FROM}


def _value_record(conn):
    run = _value_run(conn)
    if run is None:
        return None
    rows = conn.execute(text("""
        SELECT season, method, rows, avg_miss_m, median_pct_miss, range_holds_pct, as_of, label_gate, labels_on
        FROM player_value_model_runs WHERE run_at = :run AND method IN ('C', 'prior') ORDER BY season DESC
    """), {"run": run}).mappings().all()
    if not rows:
        return None
    current = max(r["season"] for r in rows)
    by = {}
    for r in rows:
        by.setdefault(r["season"], {})[r["method"]] = r
    seasons = [{"season": s, "complete": s < current, "checks": m["C"]["rows"],
                "genie": {"avg_miss_eur": _int(round(m["C"]["avg_miss_m"] * 1e6)), "median_pct_miss": _num(m["C"]["median_pct_miss"], 1),
                          "range_holds_pct": _num(m["C"]["range_holds_pct"], 1)},
                "no_change": {"avg_miss_eur": _int(round(m["prior"]["avg_miss_m"] * 1e6)),
                              "median_pct_miss": _num(m["prior"]["median_pct_miss"], 1)} if "prior" in m else None}
               for s, m in by.items() if "C" in m]
    gate = json.loads(rows[0]["label_gate"]) if rows[0]["label_gate"] else []
    labels = [{"season": g["season"], "complete": g["season"] < current, "undervalued": g["above"], "overvalued": g["below"],
               "under_rose_pct": g["above_rose_pct"], "all_rose_pct": g["all_rose_pct"],
               "over_fell_pct": g["below_fell_pct"], "all_fell_pct": g["all_fell_pct"], "passes": g["passes"]}
              for g in sorted(gate, key=lambda g: g["season"], reverse=True)]
    return {"run_at": utc_iso(run), "as_of": _date(rows[0]["as_of"]), "seasons": seasons,
            "labels": labels, "labels_on": bool(rows[0]["labels_on"])}


# predicted table made before each season's first game, beside the actual (or current) one
def _preseason_tables(conn):
    if conn.execute(text("SELECT to_regclass('preseason_tables')")).scalar() is None:
        return None
    rows = conn.execute(text("""
        SELECT season, complete, team, predicted_points, predicted_position, played, points, gd, position
        FROM preseason_tables ORDER BY season DESC, predicted_position
    """)).mappings().all()
    seasons = {}
    for r in rows:
        seasons.setdefault(r["season"], {"season": r["season"], "complete": bool(r["complete"]), "teams": []})["teams"].append({
            "team": r["team"], "predicted_points": _num(r["predicted_points"], 1), "predicted_position": _int(r["predicted_position"]),
            "played": _int(r["played"]), "points": _int(r["points"]), "gd": _int(r["gd"]), "position": _int(r["position"])})
    for s in seasons.values():
        t = [x for x in s["teams"] if x["position"] is not None]
        miss = [abs(x["predicted_position"] - x["position"]) for x in t]
        top = lambda key: {x["team"] for x in sorted(t, key=lambda x: x[key])[:6]}
        s["average_miss"] = round(sum(miss) / len(miss), 1) if miss else None
        s["top_six_right"] = len(top("predicted_position") & top("position")) if t else None
        s["within_two"] = sum(m <= 2 for m in miss)
    return list(seasons.values())


def get_track_record(conn):
    return {"matches": _match_scores(conn), "values": _value_record(conn), "tables": _preseason_tables(conn)}
