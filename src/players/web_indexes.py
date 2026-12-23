"""PostgreSQL indexes shared by the initial migration and table-replacing loaders."""

INDEXES = {
    "sportmonks_player_matches": {
        "web_pm_match": "(match_id) WHERE match_id IS NOT NULL",
        "web_pm_player": "(player_id) WHERE player_id IS NOT NULL",
        "web_pm_ratings": "(season) WHERE league = 'Premier League' AND rating IS NOT NULL",
    },
    "sportmonks_events": {
        "web_fixture_events": "(sportmonks_fixture_id) WHERE section = 'event'",
    },
    "sportmonks_sidelined": {
        "web_player_absences": "(player_id) WHERE category IN ('injury', 'suspended')",
    },
    "player_season_percentiles": {
        "web_percentile_player": "(player_id, season)",
        "web_percentile_group": "(season, position_group)",
    },
    "player_archetypes": {
        "web_archetype_player": "(player_id, season)",
    },
}


def create_indexes(conn, tables):
    for table in tables:
        if table not in INDEXES:
            continue
        for name, definition in INDEXES[table].items():
            conn.exec_driver_sql(f"CREATE INDEX IF NOT EXISTS {name} ON public.{table} {definition}")
        conn.exec_driver_sql(f"ANALYZE public.{table}")


if __name__ == "__main__":
    from api.db import engine

    if engine.url.host not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit("Use a local PostgreSQL database")
    with engine.begin() as connection:
        connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
        create_indexes(connection, INDEXES)
    print("Website indexes ready")
