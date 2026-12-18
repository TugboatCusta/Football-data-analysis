# Database engine for the API, built from the PG* settings in .env
# (same settings the scripts in src/ use)
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

PROJECT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_DIR / ".env")

# pool_pre_ping checks a pooled connection still works before using it
engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        database=os.getenv("PGDATABASE", "football"),
    ),
    pool_pre_ping=True,
    # Neon's pooled address shares connections between requests, which breaks statements prepared on one of them
    connect_args={"prepare_threshold": None},
)
