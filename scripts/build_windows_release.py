from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "MedStudy Local"
ARCHITECTURE = "x86_64"
MINIMUM_WINDOWS = "Windows 10 64-bit"
RUNTIME_PACKAGES = [
    "PySide6",
    "PySide6_Essentials",
    "PySide6_Addons",
    "shiboken6",
    "numpy",
    "pandas",
    "scipy",
    "openpyxl",
    "Pillow",
    "python-dateutil",
    "et-xmlfile",
]


def configure_console_encoding() -> None:
    """Windowsの英語ロケールでも日本語の進捗表示を安全に出力する。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def run(command: list[str], *, env: dict[str, str] | None = None) -> None:
    print("+ " + " ".join(command), flush=True)
    subprocess.run(command, check=True, cwd=ROOT, env=env)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_version() -> str:
    namespace: dict[str, str] = {}
    exec((ROOT / "medstats_local" / "__init__.py").read_text(encoding="utf-8"), namespace)
    return str(namespace["__version__"])


def runtime_versions() -> dict[str, str]:
    versions: dict[str, str] = {"Python": platform.python_version()}
    for package in RUNTIME_PACKAGES:
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "not-installed"
    return versions


def run_bundled_self_test(
    executable: Path,
    argument: str,
    output_path: Path,
    data_root: Path,
) -> dict[str, object]:
    environment = os.environ.copy()
    environment.update(
        {
            "MEDSTATS_DATA_DIR": str(data_root),
            "MEDSTUDY_SELF_TEST_OUTPUT": str(output_path),
            "QT_QPA_PLATFORM": "offscreen",
        }
    )
    completed = subprocess.run(
        [str(executable), argument],
        check=False,
        cwd=ROOT,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=240,
    )
    if completed.returncode != 0 or not output_path.is_file():
        detail = completed.stderr or completed.stdout or "自己診断JSONが作成されませんでした。"
        raise RuntimeError(f"同梱版の自己診断に失敗しました ({argument})。\n{detail}")
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    if payload.get("status") != "ok":
        raise RuntimeError(f"自己診断がokを返しませんでした: {payload}")
    return payload


def main() -> None:
    if os.name != "nt" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise SystemExit("64-bit Windows上で実行してください。")
    try:
        import PyInstaller  # noqa: F401
    except ImportError as exc:
        raise SystemExit("PyInstallerが必要です。") from exc

    version = read_version()
    work_root = Path(tempfile.gettempdir()) / "medstudy-local-windows-x64-build"
    dist_root = work_root / "dist"
    build_root = work_root / "build"
    spec_root = work_root / "spec"
    release_root = ROOT / "release" / f"v{version}"
    if work_root.exists():
        shutil.rmtree(work_root)
    work_root.mkdir(parents=True)
    release_root.mkdir(parents=True, exist_ok=True)

    icon_path = ROOT / "assets" / "icon" / "MedStudyLocal.ico"
    if not icon_path.is_file():
        raise RuntimeError("Windows用アイコンがありません: assets/icon/MedStudyLocal.ico")

    pyinstaller = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        APP_NAME,
        "--icon",
        str(icon_path),
        "--distpath",
        str(dist_root),
        "--workpath",
        str(build_root),
        "--specpath",
        str(spec_root),
        "--add-data",
        f"{ROOT / 'sample_data'}{os.pathsep}sample_data",
        "--add-data",
        f"{ROOT / 'assets' / 'icon' / 'medstudy_icon_1024.png'}{os.pathsep}assets/icon",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "torch",
        "--exclude-module",
        "numba",
        "--exclude-module",
        "llvmlite",
        "--exclude-module",
        "onnxruntime",
        "--exclude-module",
        "tensorflow",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "seaborn",
        "--exclude-module",
        "sklearn",
        "--exclude-module",
        "IPython",
        "--exclude-module",
        "jupyter",
        "--exclude-module",
        "fsspec",
        "--exclude-module",
        "urllib3",
        "--exclude-module",
        "requests",
        str(ROOT / "main.py"),
    ]
    build_environment = os.environ.copy()
    build_environment["PYINSTALLER_CONFIG_DIR"] = str(work_root / "pyinstaller-cache")
    run(pyinstaller, env=build_environment)

    app_directory = dist_root / APP_NAME
    executable = app_directory / f"{APP_NAME}.exe"
    if not executable.is_file():
        raise RuntimeError(f"Windows実行ファイルが作成されませんでした: {executable}")
    if not any(app_directory.rglob("*.dll")) or not any(app_directory.rglob("*.pyd")):
        raise RuntimeError("Qt/PythonのWindowsランタイムを確認できませんでした。")

    self_test_root = work_root / "self-test-data"
    self_test = run_bundled_self_test(
        executable,
        "--distribution-self-test",
        work_root / "self-test.json",
        self_test_root,
    )
    ui_self_test = run_bundled_self_test(
        executable,
        "--distribution-ui-self-test",
        work_root / "ui-self-test.json",
        self_test_root,
    )

    package_root = work_root / f"{APP_NAME} {version} - Windows x64"
    package_root.mkdir(parents=True)
    shutil.copytree(app_directory, package_root / APP_NAME)
    guide_source = ROOT / "docs" / "TESTER_GUIDE_WINDOWS.txt"
    guide_text = guide_source.read_text(encoding="utf-8").replace(
        "MedStudy Local 0.7.0", f"MedStudy Local {version}"
    )
    (package_root / "はじめにお読みください.txt").write_text(
        guide_text, encoding="utf-8-sig"
    )
    shutil.copy2(
        ROOT / "docs" / "THIRD_PARTY_NOTICES.txt",
        package_root / "THIRD_PARTY_NOTICES.txt",
    )
    bundled_versions = runtime_versions()
    package_build_info = {
        "app": APP_NAME,
        "version": version,
        "operating_system": "Windows",
        "architecture": ARCHITECTURE,
        "minimum_windows": MINIMUM_WINDOWS,
        "code_signed": False,
        "installer": False,
        "runtime_versions": bundled_versions,
        "self_test": self_test,
        "ui_self_test": ui_self_test,
    }
    (package_root / "ビルド情報.json").write_text(
        json.dumps(package_build_info, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    zip_name = f"MedStudy-Local-{version}-Windows-x86_64.zip"
    zip_path = release_root / zip_name
    if zip_path.exists():
        zip_path.unlink()
    temporary_base = work_root / "MedStudy-Local-Windows-package"
    archive = Path(
        shutil.make_archive(
            str(temporary_base),
            "zip",
            root_dir=package_root.parent,
            base_dir=package_root.name,
        )
    )
    shutil.move(str(archive), zip_path)
    zip_hash = sha256(zip_path)
    manifest = {
        "app": APP_NAME,
        "version": version,
        "artifact": zip_name,
        "sha256": zip_hash,
        "operating_system": "Windows",
        "architecture": ARCHITECTURE,
        "minimum_windows": MINIMUM_WINDOWS,
        "code_signed": False,
        "installer": False,
        "self_test": self_test,
        "ui_self_test": ui_self_test,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "builder_python": platform.python_version(),
        "runtime_versions": bundled_versions,
    }
    (release_root / "build-manifest-windows.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (release_root / "SHA256SUMS-windows.txt").write_text(
        f"{zip_hash}  {zip_name}\n", encoding="utf-8"
    )
    print("\nWindows x64向けポータブルベータ版を作成しました。")
    print(f"配布ZIP: {zip_path}")
    print(f"SHA-256: {zip_hash}")
    print("注意: 現在はコード未署名・インストーラーなしのテスト版です。")


if __name__ == "__main__":
    configure_console_encoding()
    main()
