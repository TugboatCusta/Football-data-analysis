"""Exercise both refreshes on a disposable copy of local development data."""
from contextlib import redirect_stdout
from importlib import import_module
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from unittest.mock import patch

import pandas as pd
from sqlalchemy.exc import IntegrityError

from api import queries
from migrations.consolidate_players import migrate, LEGACY
from src.pipeline.postgres import SOURCE, local_only, pg, restored_database
from src.players import Build_player_tables as players
from src.players import Match_players as matcher
from src.players.web_indexes import INDEXES

matches = import_module("src.matches.Data-to-PostgreSQL")


def mappings(conn):
    return (
        dict(conn.exec_driver_sql("SELECT fpl_code, player_id FROM players").all()),
        {(season, home, away): id_ for season, home, away, id_ in conn.exec_driver_sql(
            "SELECT season, home_team, away_team, match_id FROM matches")},
    )


def check_cache(db):
    with patch.object(sys, "path", [str(Path("src/players").resolve()), *sys.path]):
        import Load_sportmonks as sm
        import Build_player_seasons as seasons
        import Build_archetypes as archetypes

    with TemporaryDirectory(dir=Path.cwd()) as directory:
        for module, args in [(sm, ["--no-fetch"]), (seasons, [])]:
            report = Path(directory) / module.REPORT_FILE.name
            with (patch.object(module, "engine", return_value=db),
                  patch.object(module, "REPORT_FILE", report),
                  patch.object(sys, "argv", [module.__name__, *args]),
                  redirect_stdout(StringIO())):
                module.main()
            print(f"Completed {module.__name__} on copy")
        with redirect_stdout(StringIO()):
            archetypes.save(db, archetypes.build(db))
        print("Completed Build_archetypes on copy")
    with db.connect() as conn:
        expected = {name for definitions in INDEXES.values() for name in definitions}
        found = set(conn.exec_driver_sql("SELECT indexrelname FROM pg_stat_user_indexes").scalars())
        if expected - found:
            raise AssertionError(f"Missing indexes after refresh: {expected - found}")
        print(f"Verified {len(expected)} indexes after refresh")
        for table in ("sportmonks_fixtures", "sportmonks_player_matches", "player_seasons",
                      "player_season_percentiles", "player_archetypes"):
            count = conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one()
            assert count > 0
            print(table, count)


def check_prices(db):
    with patch.object(sys, "path", [str(Path("src/players").resolve()), *sys.path]):
        from Load_tm_values import validate_history
    # Uncommitted prices are visible only to these API queries on the copy.
    with db.connect() as conn:
        prices = pd.read_sql("SELECT * FROM raw_tm_valuations", conn)
        validate_history(conn, prices)
        try:
            validate_history(conn, prices.iloc[1:])
        except ValueError as exc:
            assert "remove 1 price dates" in str(exc)
        else:
            raise AssertionError("An incomplete import passed")
        pid, tm_id, club, today = conn.exec_driver_sql("""
            SELECT p.player_id, p.tm_player_id, t.matches_name, CURRENT_DATE
            FROM players p JOIN player_season_stats s USING (player_id)
            JOIN teams t ON t.team_name = s.team_name
            JOIN player_value_predictions f ON f.player_id = p.player_id
            WHERE s.season = (SELECT MAX(season) FROM player_season_stats)
              AND f.run_at = (SELECT MAX(run_at) FROM player_value_predictions)
              AND f.kind = 'current' AND f.price_eur IS NOT NULL AND p.tm_player_id IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM raw_tm_valuations v
                              WHERE v.player_id = p.tm_player_id AND v.date >= CURRENT_DATE)
            ORDER BY p.player_id LIMIT 1
        """).one()
        original = queries.get_player(conn, pid)
        conn.exec_driver_sql("""
            INSERT INTO raw_tm_valuations (player_id, date, market_value_in_eur)
            VALUES (%s, CURRENT_DATE, 12345000), (%s, CURRENT_DATE + 1, 99999000)
        """, (tm_id, tm_id))
        current = queries.get_player(conn, pid)
        assert current["values"] == original["values"] + [{"date": today.isoformat(), "value_eur": 12345000}]
        assert current["valuation"] == original["valuation"]
        assert current["seasons"] == original["seasons"]
        for data in (queries.get_squad(conn, club), queries.get_player_directory(conn)):
            row = next(p for p in data["players"] if p["id"] == pid)
            assert (row["value_date"], row["value_eur"]) == (today.isoformat(), 12345000)
        print("Prices updated without a rebuild. Future prices excluded and model inputs preserved.")


def check_identities(db):
    with db.begin() as conn:
        migrate(conn)
        migrate(conn)
        original = conn.exec_driver_sql("SELECT * FROM player_identity_links ORDER BY fpl_code").all()
        # Reject a missing code before replacing previously recorded decisions.
        accepted = pd.read_sql("SELECT * FROM player_identity_links WHERE status='accepted'", conn)
        review = pd.read_sql("SELECT * FROM player_identity_links WHERE status='review'", conn)
        incomplete = pd.concat([accepted, review.iloc[1:]])
        try:
            matcher.save_decisions(conn, incomplete.fpl_code, accepted, review.iloc[1:])
        except ValueError as exc:
            assert "Incomplete player feed" in str(exc)
        else:
            raise AssertionError("Incomplete identity feed accepted")
        assert conn.exec_driver_sql("SELECT * FROM player_identity_links ORDER BY fpl_code").all() == original
    with (TemporaryDirectory() as directory, patch.object(matcher, "REPORT_DIR", Path(directory)),
          patch.object(matcher, "engine", return_value=db), patch.object(sys, "argv", ["Match_players.py"]),
          redirect_stdout(StringIO())):
        matcher.main()
        assert len(pd.read_csv(Path(directory) / "player_match_review.csv")) == len(review)
    with db.connect() as conn:
        # The migration checks every field before the matcher runs. Recomputing
        # the shortlist now uses an explicit tie break for equal name scores.
        refreshed = conn.exec_driver_sql("SELECT * FROM player_identity_links ORDER BY fpl_code").all()
        for old, new in zip(original, refreshed, strict=True):
            before, after = old._asdict(), new._asdict()
            if before["status"] == "review":
                assert bool(before.pop("top_candidates")) == bool(after.pop("top_candidates"))
            assert before == after, old.fpl_code
        assert all(conn.exec_driver_sql(f"SELECT to_regclass('public.{name}')").scalar() is None
                   for name in LEGACY)
        print("Matcher reproduced all decisions and review CSV count")


def check(db):
    check_identities(db)
    check_prices(db)
    results = matches.load_all_seasons()
    with db.begin() as conn:
        ids, fixtures = mappings(conn)
        matches.save_matches(conn, results)
        with redirect_stdout(StringIO()):
            players.rebuild(conn)
        assert mappings(conn) == (ids, fixtures)
        print(f"Baseline preserved: {len(ids)} players, {len(fixtures)} fixtures")
        print("Historical prices:", conn.exec_driver_sql("SELECT count(*) FROM raw_tm_valuations").scalar_one())

    if "--cache" in sys.argv:
        check_cache(db)

    row = results.iloc[0]
    fixture = (row.season, row.home_team, row.away_team)
    code, absent = sorted(ids)[:2]
    new_code = max(ids) + 1
    with db.begin() as conn:
        edited = results.iloc[::-1].copy()
        edited.loc[row.name, "match_date"] = row.match_date.replace(year=1990)
        extra = results.iloc[[0]].assign(home_team="New test club")
        matches.save_matches(conn, pd.concat([edited, extra]))
        conn.exec_driver_sql("UPDATE raw_fpl_players SET first_name='Renamed' WHERE code=%s", (code,))
        conn.exec_driver_sql("DELETE FROM raw_fpl_players WHERE code=%s", (absent,))
        conn.exec_driver_sql("CREATE TEMP TABLE newcomer AS SELECT * FROM raw_fpl_players "
                             "WHERE season=(SELECT MAX(season) FROM raw_fpl_players) AND position IS NOT NULL LIMIT 1")
        conn.exec_driver_sql("UPDATE newcomer SET code=%s, id=99999999, first_name='AAA'", (new_code,))
        conn.exec_driver_sql("INSERT INTO raw_fpl_players SELECT * FROM newcomer")
        with redirect_stdout(StringIO()):
            players.rebuild(conn)
        updated, scheduled = mappings(conn)
        assert ids.items() <= updated.items() and updated[new_code] > max(ids.values())
        assert fixtures.items() <= scheduled.items() and len(scheduled) == len(fixtures) + 1
        assert conn.exec_driver_sql("SELECT player_name FROM players WHERE player_id=%s",
                                    (ids[code],)).scalar_one().startswith("Renamed")
        assert conn.exec_driver_sql("SELECT match_date FROM matches WHERE match_id=%s",
                                    (fixtures[fixture],)).scalar_one().year == 1990
        print("Passed rename, absence, additions, reordering and reschedule")

    # Force a late failure in each transaction after an earlier update.
    with db.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE player_season_stats ADD CHECK (false) NOT VALID")
        conn.exec_driver_sql("UPDATE raw_fpl_players SET first_name='Rollback' WHERE code=%s", (code,))
        before = conn.exec_driver_sql("SELECT count(*) FROM player_season_stats").scalar_one()
    for which in ("players", "matches"):
        try:
            with db.begin() as conn, redirect_stdout(StringIO()):
                if which == "players":
                    players.rebuild(conn)
                else:
                    bad = extra.assign(home_team="Invalid", result="X")
                    matches.save_matches(conn, pd.concat([results, bad]))
        except (IntegrityError, pd.errors.DatabaseError) as exc:
            # pandas wraps SQLAlchemy exceptions from to_sql.
            failure = exc if isinstance(exc, IntegrityError) else exc.__cause__
            if not isinstance(failure, IntegrityError) or failure.orig.sqlstate != "23514":
                raise
        else:
            raise AssertionError("Expected a check violation")
    with db.connect() as conn:
        assert mappings(conn) == (updated, scheduled)
        assert conn.exec_driver_sql("SELECT count(*) FROM player_season_stats").scalar_one() == before
        assert conn.exec_driver_sql("SELECT player_name FROM players WHERE player_id=%s",
                                    (ids[code],)).scalar_one().startswith("Renamed")
        assert conn.exec_driver_sql("SELECT match_date FROM matches WHERE match_id=%s",
                                    (fixtures[fixture],)).scalar_one().year == 1990
        print("Both failed refreshes rolled back")


def main():
    local_only()
    with TemporaryDirectory() as folder:
        dump = Path(folder) / "copy.dump"
        pg("pg_dump", SOURCE.database, "-Fc", "-Z0", "--table=public.*", "--file", dump)
        with restored_database(dump, "refresh_check_") as db:
            check(db)


if __name__ == "__main__":
    main()
