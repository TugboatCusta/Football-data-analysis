"""Shared PostgreSQL configuration for the standalone match jobs."""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

PROJECT_DIR = Path(__file__).resolve().parents[2]


def db_url(database: str | None = None) -> URL:
    load_dotenv(PROJECT_DIR / ".env")
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        database=database if database is not None else os.getenv("PGDATABASE", "football"),
    )


def engine():
    return create_engine(db_url())
