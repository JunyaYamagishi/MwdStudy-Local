from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from medstats_local import __version__
from medstats_local.config import AppPaths
from medstats_local.main import distribution_self_test
from unittest.mock import patch


class DistributionSelfTestTests(unittest.TestCase):
    def test_distribution_self_test_exercises_database_statistics_and_sample_size(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = AppPaths(
                root=root,
                database=root / "medstudy.sqlite3",
                results=root / "results",
                backups=root / "local_backups",
                logs=root / "logs",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                exit_code = distribution_self_test(paths)

            payload = json.loads(output.getvalue())
            self.assertEqual(exit_code, 0)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["app_version"], __version__)
            self.assertEqual(payload["descriptive_n"], 120)
            self.assertEqual(payload["sample_size_total"], 128)
            self.assertEqual(payload["excel_rows"], 120)
            self.assertTrue(payload["figure_created"])
            self.assertEqual(len(payload["analysis_methods"]), 10)
            self.assertTrue(payload["database_created"])
            self.assertTrue(paths.database.is_file())
            self.assertIn("PySide6", payload["libraries"])
            self.assertIn("scipy", payload["libraries"])

    def test_distribution_self_test_can_write_json_for_windowed_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = AppPaths(
                root=root,
                database=root / "medstudy.sqlite3",
                results=root / "results",
                backups=root / "local_backups",
                logs=root / "logs",
            )
            output_path = root / "self-test-output.json"
            with patch.dict(
                os.environ,
                {"MEDSTUDY_SELF_TEST_OUTPUT": str(output_path)},
            ):
                exit_code = distribution_self_test(paths)

            self.assertEqual(exit_code, 0)
            self.assertTrue(output_path.is_file())
            self.assertEqual(
                json.loads(output_path.read_text(encoding="utf-8"))["status"],
                "ok",
            )


if __name__ == "__main__":
    unittest.main()
