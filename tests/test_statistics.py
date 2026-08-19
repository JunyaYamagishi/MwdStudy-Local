from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from medstats_local.engines.charts import ChartEngine
from medstats_local.engines.reporting import ReportingEngine
from medstats_local.engines.statistics import StatisticalEngine
from medstats_local.ui.formatters import format_analysis_report, format_validation_report


class StatisticalEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rng = np.random.default_rng(42)
        n = 120
        group = np.where(np.arange(n) < 60, "A", "B")
        x = rng.normal(size=n)
        score = 10 + 2 * x + (group == "B") * 1.5 + rng.normal(scale=1.2, size=n)
        binary = rng.binomial(1, 1 / (1 + np.exp(-(-0.2 + 0.8 * x))))
        duration = rng.exponential(scale=np.exp(-0.25 * x) * 20)
        censor = rng.uniform(5, 40, n)
        event = (duration <= censor).astype(int)
        observed = np.minimum(duration, censor)
        cls.data = pd.DataFrame(
            {
                "group": group,
                "x": x,
                "score": score,
                "pre": score - rng.normal(0.8, 1, n),
                "binary": binary,
                "category": np.where(binary == 1, "yes", "no"),
                "multi": np.tile(["g1", "g2", "g3"], 40),
                "duration": observed,
                "event": event,
            }
        )
        cls.engine = StatisticalEngine()

    def test_descriptive_and_missing(self) -> None:
        result = self.engine.run("descriptive", self.data, {"variables": ["score", "category"]})
        self.assertEqual(result["n_analyzed"], 120)
        self.assertEqual(len(result["summaries"]), 2)
        missing = self.engine.run("missing", self.data, {"variables": ["score"]})
        self.assertEqual(missing["table"][0]["missing"], 0)

    def test_high_cardinality_values_are_not_listed_in_results(self) -> None:
        data = pd.DataFrame({"synthetic_id": [f"DEMO-{index:03d}" for index in range(120)]})
        result = self.engine.run("descriptive", data, {"variables": []})
        summary = result["summaries"][0]
        self.assertTrue(summary["values_suppressed"])
        self.assertEqual(summary["level_count"], 120)
        self.assertEqual(summary["levels"], [])
        report = format_analysis_report(result, "run-1")
        self.assertIn("個々の値は結果へ列挙していません", report)
        self.assertNotIn("DEMO-001", report)

    def test_beginner_friendly_validation_report_explains_next_step(self) -> None:
        report = format_validation_report(
            {
                "row_count": 120,
                "column_count": 6,
                "error_count": 1,
                "warning_count": 0,
                "can_run_as_planned": False,
                "decision": "解析計画とデータに不一致があります。",
                "issues": [
                    {"severity": "error", "field": "outcome", "message": "列が未対応です。"}
                ],
                "column_summaries": [],
            }
        )
        self.assertIn("まだ解析を実行できません", report)
        self.assertIn("列を対応づける", report)

    def test_comparisons_and_correlation(self) -> None:
        methods = (
            ("two_group_continuous", {"outcome": "score", "group": "group"}),
            ("paired_continuous", {"outcome": "pre", "second": "score"}),
            ("categorical", {"outcome": "category", "group": "group"}),
            ("multi_group", {"outcome": "score", "group": "multi"}),
            ("correlation", {"outcome": "x", "second": "score"}),
        )
        for method, params in methods:
            with self.subTest(method=method):
                result = self.engine.run(method, self.data, params)
                self.assertGreater(result["n_analyzed"], 0)
                self.assertIn("execution_check", result)

    def test_regressions_and_survival(self) -> None:
        linear = self.engine.run("linear_regression", self.data, {"outcome": "score", "predictors": ["x"]})
        self.assertGreater(linear["r_squared"], 0.4)
        logistic = self.engine.run("logistic_regression", self.data, {"outcome": "binary", "predictors": ["x"]})
        self.assertTrue(logistic["converged"])
        km = self.engine.run("kaplan_meier", self.data, {"outcome": "duration", "event": "event", "group": "group"})
        self.assertEqual(len(km["curves"]), 2)
        cox = self.engine.run("cox", self.data, {"outcome": "duration", "event": "event", "predictors": ["x"]})
        self.assertTrue(cox["converged"])

    def test_baseline_table_and_histogram(self) -> None:
        result = self.engine.run("baseline_table", self.data, {"group": "group", "variables": ["score", "category"]})
        self.assertEqual(len(result["rows"]), 2)
        overall = self.engine.run("baseline_table", self.data, {"group": None, "variables": ["score", "category"]})
        self.assertEqual(overall["group_counts"], {"全体": 120})
        self.assertEqual(overall["rows"][0]["groups"]["全体"]["n"], 120)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "histogram.png"
            graph = ChartEngine().histogram(self.data, "score", path)
            self.assertTrue(path.exists())
            self.assertEqual(graph["n"], 120)

    def test_reporting_exports_table1_excel_and_figures(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            reporting = ReportingEngine(root)
            baseline_params = {"group": "group", "variables": ["score", "category"]}
            baseline_result = self.engine.run("baseline_table", self.data, baseline_params)
            baseline_bundle = reporting.export_run(
                "project-1",
                "run-table1",
                "baseline_table",
                self.data,
                baseline_params,
                baseline_result,
                "# code\n",
                "患者背景表を作成しました。",
                r_code="# complete R code\n",
            )
            artifact_paths = [Path(item["path"]) for item in baseline_bundle["artifacts"]]
            self.assertTrue(any(path.name == "table1_characteristics.xlsx" for path in artifact_paths))
            self.assertTrue(any(path.name == "reproduce_analysis_RStudio.R" for path in artifact_paths))
            self.assertTrue(all(path.exists() for path in artifact_paths))
            r_path = next(path for path in artifact_paths if path.name == "reproduce_analysis_RStudio.R")
            self.assertEqual(r_path.read_text(encoding="utf-8"), "# complete R code\n")
            self.assertIn("標準化差(SMD)", baseline_bundle["table_preview"])

            paired_params = {"outcome": "pre", "second": "score"}
            paired_result = self.engine.run("paired_continuous", self.data, paired_params)
            paired_bundle = reporting.export_run(
                "project-1",
                "run-paired",
                "paired_continuous",
                self.data,
                paired_params,
                paired_result,
                "# code\n",
                "対応あり比較を実行しました。",
            )
            self.assertEqual(len(paired_bundle["figure_paths"]), 1)
            self.assertTrue(Path(paired_bundle["figure_paths"][0]).exists())

            logistic_params = {"outcome": "binary", "predictors": ["x"]}
            logistic_result = self.engine.run("logistic_regression", self.data, logistic_params)
            logistic_bundle = reporting.export_run(
                "project-1",
                "run-logistic",
                "logistic_regression",
                self.data,
                logistic_params,
                logistic_result,
                "# code\n",
                "ロジスティック回帰を実行しました。",
            )
            self.assertEqual(len(logistic_bundle["figure_paths"]), 1)
            self.assertIn("forest", Path(logistic_bundle["figure_paths"][0]).name)


if __name__ == "__main__":
    unittest.main()
