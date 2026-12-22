# FastAPI app for the analytics backend: the URLs, their inputs and their errors.
# The SQL lives in api/queries.py.
# Run from the project folder: .venv\Scripts\python -m uvicorn api.main:app --reload
from datetime import date

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from api import queries
from api.db import engine

app = FastAPI(title="Premier League Analytics API")
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=4)


# Any database problem in an endpoint becomes a clear 503 instead of a crash
@app.exception_handler(SQLAlchemyError)
def database_error(request, exc):
    return JSONResponse(status_code=503, content={"status": "error", "detail": "Database unavailable or query failed", "error": str(exc.__class__.__name__)})


# Checks the database answers and counts matches so you can see it's the right one
@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            matches = queries.count_matches(conn)
        return {"status": "ok", "database": engine.url.database, "matches": matches}
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "detail": "Database unavailable or query failed"},
        )


# This season's gameweeks, past and future, with results once matches finish
@app.get("/fixtures")
def fixtures():
    with engine.connect() as conn:
        return queries.get_fixtures(conn)


# League table: this season by default; ?season=2023-24 for a past one, ?view=home|away|last5 to filter
@app.get("/table")
def table(season: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"), view: str = Query("all", pattern="^(all|home|away|last5)$")):
    with engine.connect() as conn:
        if season and season not in queries.get_league_seasons(conn)["seasons"]:
            raise HTTPException(404, "No table for that season")
        return queries.get_table(conn, season, view)


@app.get("/team")
def team(name: str):
    with engine.connect() as conn:
        try:
            return queries.get_team(conn, name)
        except LookupError:
            raise HTTPException(404, "Club not found")


# Every club's style of play tags and the numbers behind them
@app.get("/styles")
def styles():
    with engine.connect() as conn:
        return queries.get_styles(conn)


# One club's results, formations and past styles for its Style of play tab: ?name=Arsenal
@app.get("/team/style")
def team_style(name: str):
    with engine.connect() as conn:
        try:
            return queries.get_team_style(conn, name)
        except LookupError:
            raise HTTPException(404, "Club not found")


# Seasons the league page can show, newest first
@app.get("/league/seasons")
def league_seasons():
    with engine.connect() as conn:
        return queries.get_league_seasons(conn)


# Highest end-of-season market values
@app.get("/players/top-values")
def top_values(limit: int = Query(5, ge=1, le=50)):
    with engine.connect() as conn:
        return queries.get_top_values(conn, limit)


# Chances for upcoming matches from the latest prediction run.
# No filters gives the next gameweek; ?gameweek=20 and/or ?team=Arsenal narrow it down.
# Rising stars from the latest Value_players.py run, plus the forecast's accuracy on past seasons: ?limit=
@app.get("/values")
def values(limit: int = Query(10, ge=1, le=50), top: int = Query(5, ge=1, le=50)):
    with engine.connect() as conn:
        result = queries.get_value_board(conn, limit, top)
    if result is None:
        raise HTTPException(status_code=404, detail="No player values yet. Run src/players/Value_players.py first.")
    return result


# How the match predictor and value model did on games and prices they hadn't seen (Track record page)
@app.get("/track-record")
def track_record():
    with engine.connect() as conn:
        return queries.get_track_record(conn)


@app.get("/predictions")
def predictions(gameweek: int | None = Query(None, ge=1, le=38), team: str | None = None):
    with engine.connect() as conn:
        try:
            result = queries.get_predictions(conn, gameweek, team)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
    if result is None:
        raise HTTPException(status_code=404, detail="No predictions yet. Run src/matches/Predict_matches.py first.")
    return result


# One fixture for the match page: ?home=Brentford&away=Newcastle (short names, as in /fixtures)
# &date=2025-08-17 picks the match played that day, including earlier seasons
@app.get("/match")
def match(home: str, away: str, date: date | None = None):
    with engine.connect() as conn:
        try:
            return queries.get_match(conn, home, away, date)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))


# Where both teams and their players were involved: ?home=Arsenal&away=Chelsea&date=2025-08-17
@app.get("/match/heatmap")
def match_heatmap(home: str, away: str, date: date):
    with engine.connect() as conn:
        try:
            return queries.get_match_heatmap(conn, home, away, date)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))


# A club's current squad with season totals, FPL points and latest Transfermarkt values.
@app.get("/squad")
def squad(team: str):
    with engine.connect() as conn:
        try:
            return queries.get_squad(conn, team)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))


# Every player with Premier League minutes since 2020-21, for the search box
@app.get("/players")
def players():
    with engine.connect() as conn:
        return queries.get_player_index(conn)


# Players directory: every player registered this season, one row each
@app.get("/players/directory")
def player_directory():
    with engine.connect() as conn:
        return queries.get_player_directory(conn)


# One player's page: who he is, his seasons and his market value history: ?id=92
@app.get("/player")
def player(id: int):
    with engine.connect() as conn:
        try:
            return queries.get_player(conn, id)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))


# One season of a player: key numbers, percentile bars against his position, his matches: ?id=92&season=2025-26
@app.get("/player/season")
def player_season(id: int, season: str = Query(..., pattern=r"^\d{4}-\d{2}$")):
    with engine.connect() as conn:
        try:
            return queries.get_player_season(conn, id, season)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))


# Stat leaders for a season: every card's top three, or with ?stat= one card's full ranked list
@app.get("/leaders/{kind}")
def leaders(kind: str, season: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"), stat: str | None = Query(None, pattern=r"^[a-z0-9_]+$")):
    if kind not in ("players", "teams"):
        raise HTTPException(404, "Leaders are for players or teams")
    with engine.connect() as conn:
        seasons = queries.get_league_seasons(conn)
        season = season or seasons["current"]
        if season not in seasons["seasons"]:
            raise HTTPException(404, "No stats for that season")
        try:
            return (queries.get_player_leaders if kind == "players" else queries.get_team_leaders)(conn, season, stat)
        except LookupError:
            raise HTTPException(404, "No such stat for that season")
