"""Safeguards of the online update script, without network access."""
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from scripts import cloud


class CloudTests(unittest.TestCase):
    def test_neon_address(self):
        t = cloud.target_settings("postgresql://me:p%40ss@ep-x-pooler.ap-southeast-1.aws.neon.tech/site?sslmode=require")
        self.assertEqual((t["PGHOST"], t["PGPASSWORD"], t["PGDATABASE"], t["PGSSLMODE"]),
                         ("ep-x.ap-southeast-1.aws.neon.tech", "p@ss", "site", "require"))
        # a remote address without the option still has to be encrypted
        self.assertEqual(cloud.target_settings("postgres://me:x@db.example/site")["PGSSLMODE"], "require")
        for bad in ("me:x@host/site", "postgresql://host/site", "https://me:x@host/site"):
            with self.assertRaises(SystemExit) as e:
                cloud.target_settings(bad)
            self.assertNotIn("x@host", str(e.exception))

    def test_working_database_is_never_the_target(self):
        s = cloud.SOURCE
        with (patch.dict("os.environ", SITE_DATABASE_URL=f"postgresql://u:p@{s.host}/{s.database}"),
              patch.object(cloud.psycopg, "connect") as connect, self.assertRaises(SystemExit)):
            cloud.publish()
        connect.assert_not_called()

    def test_older_machine_cannot_overwrite_saved_data(self):
        store = MagicMock()
        store.latest.return_value = {"key": "state/new.tar"}
        with TemporaryDirectory() as folder:
            marker = Path(folder) / "marker"
            marker.write_text("state/old.tar")
            with patch.object(cloud, "MARKER", marker), patch.object(cloud, "pg") as pg, self.assertRaises(SystemExit):
                cloud.save(store)
        pg.assert_not_called()
        store.upload.assert_not_called()

    def test_public_log_hides_provider_output(self):
        script = ("print('===== src/a.py =====');print('Secret Player 12.5m');"
                  "print('Basic requests attempted: 3. 3 players, Secret');raise ValueError('Secret club')")
        with redirect_stdout(StringIO()) as out:
            code = cloud.run_private(MagicMock(), "refresh", ["-c", script])
        self.assertEqual(code, 1)
        self.assertNotIn("Secret", out.getvalue())
        for line in ("===== src/a.py =====", "Basic requests attempted: 3", "ValueError"):
            self.assertIn(line, out.getvalue())

    def test_failed_refresh_changes_nothing_online(self):
        with (patch.dict("os.environ", SITE_DATABASE_URL="x"), patch.object(cloud, "run_private", return_value=1),
              patch.object(cloud, "save") as save, patch.object(cloud, "publish") as publish,
              self.assertRaises(SystemExit)):
            cloud.update(MagicMock(), "refresh", 0)
        save.assert_not_called()
        publish.assert_not_called()

    def test_heatmaps_can_be_switched_off_online(self):
        for value, off in (("", False), ("true", True)):
            with (patch.dict("os.environ", SITE_DATABASE_URL="x", HEATMAPS_OFF=value),
                  patch.object(cloud, "run_private", return_value=0) as run,
                  patch.object(cloud, "save"), patch.object(cloud, "publish")):
                cloud.update(MagicMock(), "refresh", 0)
            self.assertEqual("--no-heatmaps" in run.call_args.args[2], off)

    # without heatmaps or playing styles here, the ones online must stay and the rest is still published.
    # With heatmaps switched off, styles judged on them stay off the website too
    def test_missing_extras_do_not_stop_publishing(self):
        heatmaps, styles = "match_heatmaps", "player_archetypes"
        cases = [("", {}, False, set()), ("", {heatmaps: 0}, False, {heatmaps}), ("", {styles: 0}, True, {styles}),
                 ("true", {}, True, {heatmaps, styles}), ("true", {}, False, {heatmaps})]
        for value, rows, uses_positions, left_out in cases:
            with (self.subTest(value=value, rows=rows, uses_positions=uses_positions),
                  patch.dict("os.environ", HEATMAPS_OFF=value), patch.object(cloud.psycopg, "connect") as connect,
                  patch.object(cloud, "count", side_effect=lambda conn, schema, table: rows.get(table, 5))):
                conn = connect.return_value.__enter__.return_value
                conn.execute.return_value.fetchone.return_value = (uses_positions,)
                self.assertEqual(set(cloud.TABLES) - set(cloud.tables_to_publish()), left_out)

    def test_stopped_scrape_keeps_paid_prices(self):
        with (patch.dict("os.environ", SITE_DATABASE_URL="x"), patch.object(cloud, "run_private", return_value=1),
              patch.object(cloud, "save") as save, patch.object(cloud, "publish") as publish,
              self.assertRaises(SystemExit)):
            cloud.update(MagicMock(), "prices", 5)
        save.assert_called_once()
        publish.assert_called_once()

    def test_online_api_caching(self):
        from api.online import app
        with TestClient(app) as client:
            self.assertIn("s-maxage=300", client.get("/api/table").headers["cache-control"])
            for path in ("/api/health", "/api/player?id=999999", "/api/nonsense"):
                self.assertEqual(client.get(path).headers["cache-control"], "no-store")
