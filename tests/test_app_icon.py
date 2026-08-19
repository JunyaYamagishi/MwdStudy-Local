from __future__ import annotations

import unittest
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parent.parent


class AppIconTests(unittest.TestCase):
    def test_icns_contains_large_transparent_icon(self) -> None:
        icon_path = ROOT / "assets" / "icon" / "MedStudyLocal.icns"
        self.assertTrue(icon_path.is_file())
        with Image.open(icon_path) as icon:
            self.assertEqual(icon.format, "ICNS")
            self.assertEqual(icon.size, (1024, 1024))
            self.assertIn("A", icon.convert("RGBA").getbands())

    def test_installer_registers_and_copies_icon(self) -> None:
        installer = (ROOT / "scripts" / "install_mac.py").read_text(encoding="utf-8")
        self.assertIn('"CFBundleIconFile": "MedStudyLocal.icns"', installer)
        self.assertIn('resources / "MedStudyLocal.icns"', installer)

    def test_windows_ico_contains_multiple_transparent_sizes(self) -> None:
        icon_path = ROOT / "assets" / "icon" / "MedStudyLocal.ico"
        self.assertTrue(icon_path.is_file())
        with Image.open(icon_path) as icon:
            self.assertEqual(icon.format, "ICO")
            sizes = set(icon.info.get("sizes", set()))
            self.assertIn((16, 16), sizes)
            self.assertIn((256, 256), sizes)
            self.assertIn("A", icon.convert("RGBA").getbands())


if __name__ == "__main__":
    unittest.main()
