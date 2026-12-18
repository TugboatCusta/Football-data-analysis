"""PostgreSQL utilities for snapshots and isolated local checks."""
import os
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from sqlalchemy import create_engine

from api.db import engine

SOURCE = engine.url


def tool_path(tool):
    return shutil.which(tool) or Path(r"C:\Program Files\PostgreSQL\18\bin") / (tool + ".exe")


def pg(tool, database, *args):
    env = dict(os.environ, PGHOST=SOURCE.host, PGPORT=str(SOURCE.port), PGUSER=SOURCE.username,
               PGPASSWORD=SOURCE.password or "", PGDATABASE=database, PGCLIENTENCODING="UTF8")
    subprocess.run([tool_path(tool), "--no-password", *args], env=env, check=True)


def local_only():
    if SOURCE.host not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Configure a local PostgreSQL server")


@contextmanager
def restored_database(archive, prefix):
    """Only drop a database created successfully by this invocation."""
    local_only()
    name = prefix + uuid4().hex
    ident = sql.Identifier(name)
    with psycopg.connect(**SOURCE.set(database="postgres").translate_connect_args(
            username="user", database="dbname"), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(ident))
        try:
            pg("pg_restore", name, "--dbname", name, "--no-owner", "--no-acl",
               "--exit-on-error", "--single-transaction", archive)
            db = create_engine(SOURCE.set(database=name))
            try:
                yield db
            finally:
                db.dispose()
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(ident))
