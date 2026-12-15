# FastAPI app for the analytics backend: the URLs, their inputs and their errors.
# The SQL lives in api/queries.py.
# Run from the project folder: .venv\Scripts\python -m uvicorn api.main:app --reload
from fastapi import FastAPI, Query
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


# This season's gameweeks up to the next one, with results once matches finish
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
