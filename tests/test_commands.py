"""Command routing and temporary database safeguards, without network access."""
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import snapshot, train
from src.pipeline import postgres


class CommandTests(unittest.TestCase):
    def test_compare_skips_training(self):
        with patch("sys.argv", ["train", "--compare", "a", "b"]), \
                patch.object(train, "compare") as compare, patch.object(train, "train") as run:
            train.main()
            compare.assert_called_once_with(Path("a"), Path("b"))
            run.assert_not_called()

    def test_training_export_is_offline_by_default(self):
        with patch("sys.argv", ["snapshot", "training", "--output", "bundle"]), \
                patch.object(snapshot.training_snapshot, "export") as export:
            snapshot.main()
            export.assert_called_once_with(Path("bundle"), False)

    def test_remote_restore_rejected_before_connecting(self):
        with patch.object(postgres, "SOURCE", postgres.SOURCE.set(host="remote.invalid")), \
                patch.object(postgres.psycopg, "connect") as connect:
            with self.assertRaisesRegex(ValueError, "local PostgreSQL"):
                with postgres.restored_database("archive", "test_"):
                    self.fail("Unexpected restore")
            connect.assert_not_called()

    def test_failed_restore_cleans_up_only_its_own_database(self):
        with patch.object(postgres, "SOURCE", postgres.SOURCE.set(host="localhost")), \
                patch.object(postgres.psycopg, "connect") as connect, \
                patch.object(postgres, "pg", side_effect=RuntimeError("restore failed")) as pg:
            with self.assertRaisesRegex(RuntimeError, "restore failed"):
                with postgres.restored_database("archive", "test_"):
                    self.fail("Unexpected restore")
            name = pg.call_args.args[1]
            self.assertRegex(name, r"^test_[0-9a-f]{32}$")
            admin = connect.return_value.__enter__.return_value
            statements = [call.args[0].as_string() for call in admin.execute.call_args_list]
            self.assertEqual(statements, [f'CREATE DATABASE "{name}" TEMPLATE template0',
                                          f'DROP DATABASE "{name}"'])
