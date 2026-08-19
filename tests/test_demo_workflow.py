from __future__ import annotations

import tempfile
import unittest
import io
import json
from contextlib import redirect_stdout
from pathlib import Path

from medstats_local.config import AppPaths
from medstats_local.database import Database
from medstats_local.services.project_service import ProjectService
from scripts.run_method_comparison_demo import run_demo


class SyntheticDemoWorkflowTests(unittest.TestCase):
    def test_method_comparison_demo_runs_end_to_end_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(root, root / "medstudy.sqlite3", root / "results", root / "backups", root / "logs")
            dataset = root / "demo_data" / "synthetic_method_comparison.csv"
            result = run_demo(paths, dataset)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["rows"], 120)
            self.assertTrue(result["validation"]["can_run_as_planned"])
            self.assertEqual(result["validation"]["errors"], 0)
            self.assertEqual(len(result["analysis_runs"]), 6)
            self.assertEqual(result["plan_version"], "1.0")
            paired = next(run for run in result["analysis_runs"] if run["method"] == "対応のある連続値比較")
            self.assertEqual(paired["n_analyzed"], 115)
            self.assertIsNotNone(paired["effect"]["ci95"])
            self.assertIn("Bland–Altman", result["important_limit"])

            service = ProjectService(Database(paths.database))
            project = service.get_project(result["project_id"])
            self.assertEqual(project["analysis_status"], "実施済み")
            self.assertEqual(project["plan_status"], "Version 1.0 確定")
            saved_runs = service.list_analysis_runs(project["id"])
            self.assertEqual(len(saved_runs), 6)
            self.assertTrue(any(run["method"] == "患者背景表" for run in saved_runs))
            self.assertTrue(all(run["code"] for run in saved_runs))
            self.assertTrue(any(Path(path).exists() for path in (root / "results").rglob("*.png")))
            paired_saved = next(run for run in saved_runs if run["method"] == "対応のある連続値比較")
            reproduced_output = io.StringIO()
            with redirect_stdout(reproduced_output):
                exec(paired_saved["code"], {})
            reproduced = json.loads(reproduced_output.getvalue())
            self.assertEqual(reproduced["n_analyzed"], 115)
            self.assertAlmostEqual(reproduced["effect"]["estimate"], paired["effect"]["estimate"])

            second = run_demo(paths, dataset)
            self.assertEqual(second["status"], "already_completed")
            self.assertEqual(second["project_id"], result["project_id"])


if __name__ == "__main__":
    unittest.main()
