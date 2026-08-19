from __future__ import annotations

import csv
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from medstats_local.engines.sample_size import SampleSizeEngine
from medstats_local.ui.formatters import format_sample_size_report


class SampleSizeRCodeTests(unittest.TestCase):
    def setUp(self) -> None:
        engine = SampleSizeEngine()
        self.results = (
            engine.two_sample_means(5, 10, 0.05, 0.8, 0.10),
            engine.paired_means(5, 10, 0.05, 0.8, 0.10),
            engine.two_proportions(0.40, 0.60, 0.05, 0.8, 0.10),
        )

    def test_report_separates_conclusion_from_code(self) -> None:
        report = format_sample_size_report(self.results[0])
        self.assertIn("最終的な必要登録数：144人", report)
        self.assertIn("内訳：各群 72人", report)
        self.assertIn("解析に必要な人数：各群 64人、合計 128人", report)
        self.assertNotIn("options(stringsAsFactors", report)

    def test_every_method_returns_standalone_rstudio_code(self) -> None:
        for result in self.results:
            with self.subTest(method=result["method"]):
                code = result["code"]
                self.assertEqual(result["code_language"], "R")
                self.assertIn("RStudio用・症例数設計の完全再現コード", code)
                self.assertIn("sample_size_result.csv", code)
                self.assertIn("R_sessionInfo.txt", code)
                self.assertNotIn("from scipy", code)

    @unittest.skipUnless(shutil.which("Rscript"), "Rscriptがある場合に再現コードを実行")
    def test_every_r_code_executes_and_matches_final_total(self) -> None:
        for index, result in enumerate(self.results):
            with self.subTest(method=result["method"]), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                script = root / f"sample_size_{index}.R"
                script.write_text(result["code"], encoding="utf-8")
                completed = subprocess.run(
                    [shutil.which("Rscript") or "Rscript", "--vanilla", str(script)],
                    cwd=root,
                    text=True,
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
                self.assertEqual(completed.returncode, 0, completed.stderr)
                with (root / "sample_size_result.csv").open(encoding="utf-8") as handle:
                    row = next(csv.DictReader(handle))
                self.assertEqual(
                    int(float(row["final_registration_total"])),
                    result["final_registration_total"],
                )
                self.assertTrue((root / "R_sessionInfo.txt").is_file())


if __name__ == "__main__":
    unittest.main()
