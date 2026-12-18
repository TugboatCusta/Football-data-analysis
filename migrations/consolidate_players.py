"""Migrate legacy player tables without deleting them. Defaults to a rolled-back rehearsal."""
import argparse

from sqlalchemy import inspect

from api.db import engine
from src.players.Match_players import ACCEPTED, REVIEW, CREATE_LINKS

LEGACY = ("player_matches", "player_match_review", "player_values")
ARCHIVE = "fotgenie_legacy"
LINKS = "player_identity_links"


def verify_decisions(conn, schema):
    for source, status, columns in [(LEGACY[0], "accepted", ACCEPTED), (LEGACY[1], "review", REVIEW)]:
        fields = ", ".join(columns)
        old = f"SELECT {fields} FROM {schema}.{source}"
        new = f"SELECT {fields} FROM public.{LINKS} WHERE status = '{status}'"
        if conn.exec_driver_sql(f"""
            ({old} EXCEPT ALL {new}) UNION ALL ({new} EXCEPT ALL {old}) LIMIT 1
        """).first():
            raise ValueError(f"{status} decision details differ. Stopping before archival.")


def migrate(conn):
    conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
    tables = set(inspect(conn).get_table_names(schema="public"))
    if not tables.intersection(LEGACY) and LINKS in tables:
        print("Identity decisions already consolidated")
        return
    if not set(LEGACY) <= tables:
        raise ValueError("Expected all three original tables. Check the database and migration state.")
    conn.exec_driver_sql("LOCK TABLE public.players, public.raw_tm_valuations IN SHARE MODE")
    for table in LEGACY:
        conn.exec_driver_sql(f"LOCK TABLE public.{table} IN ACCESS EXCLUSIVE MODE")
    if LINKS not in tables:
        conn.exec_driver_sql(CREATE_LINKS)
        for source, status, columns in [(LEGACY[0], "accepted", ACCEPTED), (LEGACY[1], "review", REVIEW)]:
            names = ", ".join(columns)
            conn.exec_driver_sql(f"""INSERT INTO public.{LINKS} (status, {names})
                                   SELECT '{status}', {names} FROM public.{source}""")
    else:
        conn.exec_driver_sql(f"LOCK TABLE public.{LINKS} IN SHARE MODE")
    verify_decisions(conn, "public")
    if conn.exec_driver_sql("""
        SELECT 1 FROM public.players p FULL JOIN public.player_identity_links l USING (fpl_code)
        WHERE p.fpl_code IS NULL OR l.fpl_code IS NULL
           OR p.tm_player_id IS DISTINCT FROM l.tm_player_id
           OR p.match_method IS DISTINCT FROM COALESCE(l.match_method, 'not matched') LIMIT 1
    """).first():
        raise ValueError("Links disagree with existing player identities")
    if conn.exec_driver_sql("""
        SELECT player_id, value_date, market_value_eur FROM public.player_values
        EXCEPT ALL
        SELECT p.player_id, v.date, v.market_value_in_eur
        FROM public.players p JOIN public.raw_tm_valuations v ON p.tm_player_id = v.player_id
        WHERE v.market_value_in_eur > 0 AND v.date <= CURRENT_DATE LIMIT 1
    """).first():
        raise ValueError("Raw history is missing a previously served price")
    conn.exec_driver_sql(f"CREATE SCHEMA IF NOT EXISTS {ARCHIVE}")
    for table in LEGACY:
        conn.exec_driver_sql(f"ALTER TABLE public.{table} SET SCHEMA {ARCHIVE}")
    verify_decisions(conn, ARCHIVE)
    print(conn.exec_driver_sql("SELECT status, count(*) FROM player_identity_links GROUP BY status").all())
    print("Active tables:", len(inspect(conn).get_table_names(schema="public")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="commit the verified migration")
    args = parser.parse_args()
    if engine.url.host not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit("Only local PostgreSQL databases are supported")
    with engine.connect() as connection:
        migrate(connection)
        if args.apply:
            connection.commit()
            print("Committed")
        else:
            connection.rollback()
            print("Rehearsal rolled back")
