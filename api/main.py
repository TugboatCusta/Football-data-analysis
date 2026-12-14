# FastAPI app for the analytics backend
# Run from the project folder: .venv\Scripts\python -m uvicorn api.main:app --reload
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from api.db import engine

app = FastAPI(title="Premier League Analytics API")


# Checks the database answers and counts matches so you can see it's the right one
@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            matches = conn.execute(text("SELECT COUNT(*) FROM matches")).scalar_one()
        return {"status": "ok", "database": engine.url.database, "matches": matches}
    except Exception as e:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": engine.url.database, "detail": str(e)},
        )
