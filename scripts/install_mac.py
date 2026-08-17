from __future__ import annotations

import importlib.util
import os
import plistlib
import shutil
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path


REQUIRED_MODULES = ("numpy", "pandas", "scipy", "openpyxl", "PIL")


def main() -> None:
    missing = [name for name in REQUIRED_MODULES if importlib.util.find_spec(name) is None]
    if missing:
        print("必要なPythonモジュールがありません: " + ", ".join(missing))
        print("このソースフォルダで python3 -m pip install -r requirements.txt を実行してください。")
        raise SystemExit(1)

    source_root = Path(__file__).resolve().parent.parent
    applications = Path.home() / "Applications"
    bundle = applications / "MedStudy Local.app"
    contents = bundle / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    app_source = resources / "app"
    applications.mkdir(parents=True, exist_ok=True)
    if bundle.exists():
        backup_directory = Path.home() / "Library" / "Application Support" / "MedStudy Local" / "install_backups"
        backup_directory.mkdir(parents=True, exist_ok=True)
        backup = backup_directory / f"MedStudy Local.previous.{datetime.now():%Y%m%d_%H%M%S}.app"
        bundle.rename(backup)
        print(f"以前のアプリを退避しました: {backup}")
    macos.mkdir(parents=True)
    app_source.mkdir(parents=True)
    for name in ("medstats_local", "sample_data", "main.py", "requirements.txt", "README.md"):
        source = source_root / name
        if not source.exists():
            continue
        destination = app_source / name
        if source.is_dir():
            shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(source, destination)

    icon_source = source_root / "assets" / "icon" / "MedStudyLocal.icns"
    if not icon_source.is_file():
        raise RuntimeError("Mac用アプリアイコンが見つかりません: assets/icon/MedStudyLocal.icns")
    shutil.copy2(icon_source, resources / "MedStudyLocal.icns")

    launcher = macos / "MedStudyLocal"
    qt_python = Path.home() / "Library" / "Application Support" / "MedStudy Local" / "qt-runtime" / "bin" / "python"
    if qt_python.is_file():
        qt_check = subprocess.run(
            [str(qt_python), "-c", "import PySide6, numpy, pandas, scipy, openpyxl, PIL"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if qt_check.returncode != 0:
            raise RuntimeError("Qt隔離環境が不完全です。PySide6と統計ライブラリを確認してください。")
        python_path = qt_python
    elif importlib.util.find_spec("PySide6") is not None:
        python_path = Path(sys.executable)
    else:
        raise RuntimeError(
            "PySide6がありません。Google日本語入力対応Qt版のランタイムを先に用意してください。"
        )
    prebuilt_launcher = source_root / "scripts" / "macos_launcher"
    if prebuilt_launcher.is_file():
        shutil.copy2(prebuilt_launcher, launcher)
    else:
        compiler = shutil.which("xcrun")
        if not compiler:
            raise RuntimeError("Mac用ネイティブランチャーがなく、Xcode Command Line Toolsも見つかりません。")
        subprocess.run(
            [
                compiler,
                "clang",
                "-O2",
                "-arch",
                "arm64",
                "-arch",
                "x86_64",
                str(source_root / "scripts" / "macos_launcher.c"),
                "-o",
                str(launcher),
            ],
            check=True,
        )
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    (resources / "python-path.txt").write_text(str(python_path) + "\n", encoding="utf-8")
    info = {
        "CFBundleName": "MedStudy Local",
        "CFBundleDisplayName": "MedStudy Local",
        "CFBundleIdentifier": "local.medstudy.desktop",
        "CFBundleVersion": "0.6.9",
        "CFBundleShortVersionString": "0.6.9",
        "CFBundleIconFile": "MedStudyLocal.icns",
        "CFBundlePackageType": "APPL",
        "CFBundleExecutable": "MedStudyLocal",
        "CFBundleSupportedPlatforms": ["MacOSX"],
        "LSArchitecturePriority": ["arm64", "x86_64"],
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
    }
    with (contents / "Info.plist").open("wb") as handle:
        plistlib.dump(info, handle)
    codesign = shutil.which("codesign")
    if codesign:
        subprocess.run(
            [codesign, "--force", "--deep", "--sign", "-", str(bundle)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    print(f"インストール完了: {bundle}")
    print("Finderの「アプリケーション」内にある MedStudy Local をダブルクリックしてください。")


if __name__ == "__main__":
    main()
