from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
import math
from pathlib import Path

import pandas as pd

from medstats_local.engines.r_code import RCodeGenerator
from medstats_local.engines.statistics import METHOD_LABELS


PARAMS_BY_METHOD = {
    "descriptive": {"variables": ["x", "group"]},
    "missing": {"variables": ["x", "group"]},
    "normality": {"outcome": "x"},
    "two_group_continuous": {"outcome": "x", "group": "group"},
    "paired_continuous": {"outcome": "pre", "second": "x"},
    "categorical": {"outcome": "binary", "group": "group"},
    "multi_group": {"outcome": "x", "group": "three_groups"},
    "correlation": {"outcome": "pre", "second": "x"},
    "linear_regression": {"outcome": "x", "predictors": ["pre"]},
    "logistic_regression": {"outcome": "binary", "predictors": ["x"]},
    "kaplan_meier": {"outcome": "time", "event": "event", "group": "group"},
    "cox": {"outcome": "time", "event": "event", "predictors": ["x"]},
    "baseline_table": {"group": "group", "variables": ["x", "binary"]},
}


class RCodeGeneratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.generator = RCodeGenerator()

    def test_all_supported_methods_generate_standalone_r_code(self) -> None:
        self.assertEqual(set(PARAMS_BY_METHOD), set(METHOD_LABELS))
        for method, params in PARAMS_BY_METHOD.items():
            with self.subTest(method=method):
                code = self.generator.build(
                    Path("/tmp/artificial.csv"), method, params, "abc123"
                )
                self.assertIn("RStudio用・スタンドアロン完全版解析コード", code)
                self.assertIn("finish_analysis", code)
                self.assertIn("R_sessionInfo.txt", code)
                self.assertIn("table_analysis_results", code)
                self.assertNotIn("medstats_local", code.lower())
                self.assertNotIn("__ANALYSIS_BODY__", code)
                self.assertNotIn("__PARAMS__", code)

    @unittest.skipUnless(shutil.which("Rscript"), "Rscriptがある場合に構文を検証")
    def test_every_generated_script_parses_in_r(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for method, params in PARAMS_BY_METHOD.items():
                with self.subTest(method=method):
                    script = root / f"{method}.R"
                    script.write_text(
                        self.generator.build(root / "artificial.csv", method, params),
                        encoding="utf-8",
                    )
                    completed = subprocess.run(
                        ["Rscript", "--vanilla", "-e", f"parse(file={str(script)!r})"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=30,
                        check=False,
                    )
                    self.assertEqual(
                        completed.returncode,
                        0,
                        msg=f"{method}: {completed.stderr}",
                    )

    @unittest.skipUnless(shutil.which("Rscript"), "Rscriptがある場合に実解析を検証")
    def test_paired_script_runs_and_creates_table_figure_and_session_info(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "artificial.csv"
            pd.DataFrame(
                {
                    "pre": [10.0, 12.0, 14.0, 16.0, None],
                    "post": [11.0, 14.0, 17.0, 20.0, 22.0],
                }
            ).to_csv(source, index=False, encoding="utf-8-sig")
            script = root / "paired.R"
            script.write_text(
                self.generator.build(
                    source,
                    "paired_continuous",
                    {"outcome": "pre", "second": "post"},
                ),
                encoding="utf-8",
            )
            completed = subprocess.run(
                ["Rscript", "--vanilla", str(script)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, msg=completed.stderr)
            output = root / "MedStudy_R_output_paired_continuous"
            table = pd.read_csv(output / "table_analysis_results.csv")
            self.assertAlmostEqual(float(table.loc[0, "平均変化"]), 2.5)
            self.assertEqual(int(table.loc[0, "解析対象数"]), 4)
            self.assertEqual(int(table.loc[0, "除外数"]), 1)
            self.assertTrue((output / "figure_scatter.png").is_file())
            self.assertTrue((output / "analysis_result.rds").is_file())
            self.assertTrue((output / "R_sessionInfo.txt").is_file())

    @unittest.skipUnless(shutil.which("Rscript"), "Rscriptがある場合に全解析を検証")
    def test_all_generated_scripts_run_on_artificial_data(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "artificial_all_methods.csv"
            rows = list(range(1, 61))
            pd.DataFrame(
                {
                    "pre": [20 + index * 0.5 for index in rows],
                    "x": [22 + index * 0.55 + math.sin(index) for index in rows],
                    "group": ["A" if index % 2 else "B" for index in rows],
                    "three_groups": [f"G{index % 3 + 1}" for index in rows],
                    "binary": [1 if index % 4 in {0, 1} else 0 for index in rows],
                    "time": [5 + index for index in rows],
                    "event": [0 if index % 3 == 0 else 1 for index in rows],
                }
            ).to_csv(source, index=False, encoding="utf-8-sig")

            for method, params in PARAMS_BY_METHOD.items():
                with self.subTest(method=method):
                    script = root / f"run_{method}.R"
                    script.write_text(
                        self.generator.build(source, method, params),
                        encoding="utf-8",
                    )
                    completed = subprocess.run(
                        ["Rscript", "--vanilla", str(script)],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=60,
                        check=False,
                    )
                    self.assertEqual(
                        completed.returncode,
                        0,
                        msg=f"{method}: {completed.stderr}\n{completed.stdout}",
                    )
                    output = root / f"MedStudy_R_output_{method}"
                    self.assertTrue((output / "analysis_result.rds").is_file())
                    self.assertTrue((output / "R_sessionInfo.txt").is_file())


if __name__ == "__main__":
    unittest.main()
