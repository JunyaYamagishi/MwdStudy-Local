from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class WindowsDistributionDefinitionTests(unittest.TestCase):
    def test_builder_creates_windowed_x64_zip_and_runs_self_tests(self) -> None:
        builder = (ROOT / "scripts" / "build_windows_release.py").read_text(
            encoding="utf-8"
        )
        for expected in (
            '"--windowed"',
            '"MEDSTUDY_SELF_TEST_OUTPUT"',
            '"MedStudyLocal.ico"',
            '"--distribution-self-test"',
            '"--distribution-ui-self-test"',
            "Windows-x86_64.zip",
            'reconfigure(encoding="utf-8", errors="replace")',
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, builder)

    def test_github_action_uses_a_real_windows_x64_runner(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "build-windows.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("runs-on: windows-2022", workflow)
        self.assertIn('architecture: "x64"', workflow)
        self.assertIn("python scripts/build_windows_release.py", workflow)
        self.assertIn("actions/upload-artifact@v4", workflow)


if __name__ == "__main__":
    unittest.main()
