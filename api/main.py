# FastAPI app for the analytics backend: the URLs, their inputs and their errors.
# The SQL lives in api/queries.py.
# Run from the project folder: .venv\Scripts\python -m uvicorn api.main:app --reload
from datetime import date

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from api import queries
from api.db import engine

app = FastAPI(title="Premier League Analytics API")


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
    except Exception as e:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": engine.url.database, "detail": str(e)},
        )


# This season's gameweeks, past and future, with results once matches finish
@app.get("/fixtures")
def fixtures():
    with engine.connect() as conn:
        return queries.get_fixtures(conn)


# League table from this season's finished matches
@app.get("/table")
def table():
    with engine.connect() as conn:
        return queries.get_table(conn)


# Highest end-of-season market values
@app.get("/players/top-values")
def top_values(limit: int = Query(5, ge=1, le=50)):
    with engine.connect() as conn:
        return queries.get_top_values(conn, limit)


# Chances for upcoming matches from the latest prediction run.
# No filters gives the next gameweek; ?gameweek=20 and/or ?team=Arsenal narrow it down.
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


# A club's players this season with FPL stats and latest Transfermarkt value: ?team=Brentford
@app.get("/squad")
def squad(team: str):
    with engine.connect() as conn:
        try:
            return queries.get_squad(conn, team)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
