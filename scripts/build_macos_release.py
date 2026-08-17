from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "MedStudy Local"
BUNDLE_ID = "local.medstudy.desktop"
MINIMUM_MACOS = "15.0"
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
    "Jinja2",
    "MarkupSafe",
    "lxml",
    "PyYAML",
    "charset-normalizer",
]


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


def verify_arm64_bundle(app_bundle: Path) -> int:
    completed = subprocess.run(
        ["find", str(app_bundle), "-type", "f", "-print0"],
        check=True,
        stdout=subprocess.PIPE,
    )
    file_output = subprocess.run(
        ["xargs", "-0", "file"],
        input=completed.stdout,
        check=True,
        stdout=subprocess.PIPE,
    ).stdout.decode("utf-8", errors="replace")
    macho_lines = [line for line in file_output.splitlines() if "Mach-O" in line]
    incompatible = [
        line for line in macho_lines if "arm64" not in line and "universal binary" not in line
    ]
    if incompatible:
        preview = "\n".join(incompatible[:20])
        raise RuntimeError(f"arm64を含まないMach-Oファイルがあります:\n{preview}")
    if not macho_lines:
        raise RuntimeError("Mach-Oファイルを検出できませんでした。")
    return len(macho_lines)


def update_info_plist(app_bundle: Path, version: str) -> None:
    info_path = app_bundle / "Contents" / "Info.plist"
    with info_path.open("rb") as handle:
        info = plistlib.load(handle)
    info.update(
        {
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleIdentifier": BUNDLE_ID,
            "CFBundleVersion": version,
            "CFBundleShortVersionString": version,
            "LSMinimumSystemVersion": MINIMUM_MACOS,
            "LSArchitecturePriority": ["arm64"],
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "Copyright © MedStudy Local contributors",
        }
    )
    with info_path.open("wb") as handle:
        plistlib.dump(info, handle, sort_keys=True)


def sign_bundle(app_bundle: Path) -> tuple[str, bool]:
    requested_identity = os.environ.get("MEDSTUDY_SIGN_IDENTITY", "").strip()
    identity = requested_identity or "-"
    command = ["codesign", "--force", "--deep"]
    if requested_identity:
        command.extend(["--options", "runtime", "--timestamp"])
    command.extend(["--sign", identity, str(app_bundle)])
    run(command)
    run(["codesign", "--verify", "--deep", "--strict", str(app_bundle)])
    return (requested_identity or "ad-hoc", bool(requested_identity))


def main() -> None:
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise SystemExit("Apple Silicon Mac上で実行してください。")
    if shutil.which("codesign") is None or shutil.which("ditto") is None:
        raise SystemExit("macOSのcodesignまたはdittoが見つかりません。")
    try:
        import PyInstaller  # noqa: F401
    except ImportError as exc:
        raise SystemExit(
            "PyInstallerが必要です。開発用Pythonにpyinstallerを追加してください。"
        ) from exc

    version = read_version()
    work_root = Path(tempfile.gettempdir()) / "medstudy-local-macos-arm64-build"
    dist_root = work_root / "dist"
    build_root = work_root / "build"
    spec_root = work_root / "spec"
    release_root = ROOT / "release" / f"v{version}"
    if work_root.exists():
        shutil.rmtree(work_root)
    work_root.mkdir(parents=True)
    release_root.mkdir(parents=True, exist_ok=True)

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
        str(ROOT / "assets" / "icon" / "MedStudyLocal.icns"),
        "--osx-bundle-identifier",
        BUNDLE_ID,
        "--target-architecture",
        "arm64",
        "--distpath",
        str(dist_root),
        "--workpath",
        str(build_root),
        "--specpath",
        str(spec_root),
        "--add-data",
        f"{ROOT / 'sample_data'}:sample_data",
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

    app_bundle = dist_root / f"{APP_NAME}.app"
    if not app_bundle.is_dir():
        raise RuntimeError(f"アプリバンドルが作成されませんでした: {app_bundle}")
    update_info_plist(app_bundle, version)
    signing_identity, developer_signed = sign_bundle(app_bundle)
    macho_count = verify_arm64_bundle(app_bundle)

    self_test_root = work_root / "self-test-data"
    environment = os.environ.copy()
    environment.update(
        {
            "MEDSTATS_DATA_DIR": str(self_test_root),
            "MEDSTATS_ALLOW_ICLOUD_DEV": "1",
            "QT_QPA_PLATFORM": "offscreen",
        }
    )
    executable = app_bundle / "Contents" / "MacOS" / APP_NAME
    self_test = subprocess.run(
        [str(executable), "--distribution-self-test"],
        check=False,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=180,
    )
    if self_test.returncode != 0:
        raise RuntimeError(
            "同梱版の中核自己診断に失敗しました。\n"
            + (self_test.stderr or self_test.stdout)
        )
    self_test_payload = json.loads(self_test.stdout)
    ui_self_test = subprocess.run(
        [str(executable), "--distribution-ui-self-test"],
        check=False,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=180,
    )
    if ui_self_test.returncode != 0:
        raise RuntimeError(
            "同梱版のUI自己診断に失敗しました。\n"
            + (ui_self_test.stderr or ui_self_test.stdout)
        )
    ui_self_test_payload = json.loads(ui_self_test.stdout)

    bundled_versions = runtime_versions()
    package_root = work_root / f"{APP_NAME} {version} - macOS Apple Silicon"
    package_root.mkdir(parents=True)
    run(["ditto", str(app_bundle), str(package_root / f"{APP_NAME}.app")])
    guide_source = ROOT / "docs" / "TESTER_GUIDE_MAC.txt"
    guide_text = guide_source.read_text(encoding="utf-8").replace(
        "MedStudy Local 0.6.9", f"MedStudy Local {version}"
    )
    (package_root / "はじめにお読みください.txt").write_text(
        guide_text, encoding="utf-8"
    )
    shutil.copy2(
        ROOT / "docs" / "THIRD_PARTY_NOTICES.txt",
        package_root / "THIRD_PARTY_NOTICES.txt",
    )
    package_build_info = {
        "app": APP_NAME,
        "version": version,
        "architecture": "arm64",
        "minimum_macos": MINIMUM_MACOS,
        "developer_id_signed": developer_signed,
        "signing_identity": signing_identity,
        "notarized": False,
        "runtime_versions": bundled_versions,
        "self_test": self_test_payload,
        "ui_self_test": ui_self_test_payload,
    }
    (package_root / "ビルド情報.json").write_text(
        json.dumps(package_build_info, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    zip_name = f"MedStudy-Local-{version}-macOS-arm64.zip"
    zip_path = release_root / zip_name
    if zip_path.exists():
        zip_path.unlink()
    run(
        [
            "ditto",
            "-c",
            "-k",
            "--sequesterRsrc",
            "--keepParent",
            str(package_root),
            str(zip_path),
        ]
    )
    zip_hash = sha256(zip_path)
    manifest = {
        "app": APP_NAME,
        "version": version,
        "artifact": zip_name,
        "sha256": zip_hash,
        "architecture": "arm64",
        "minimum_macos": MINIMUM_MACOS,
        "developer_id_signed": developer_signed,
        "signing_identity": signing_identity,
        "notarized": False,
        "macho_file_count": macho_count,
        "self_test": self_test_payload,
        "ui_self_test": ui_self_test_payload,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "builder_python": platform.python_version(),
        "runtime_versions": bundled_versions,
    }
    manifest_path = release_root / "build-manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (release_root / "SHA256SUMS.txt").write_text(
        f"{zip_hash}  {zip_name}\n", encoding="utf-8"
    )
    print("\n自己完結型Macベータ版を作成しました。")
    print(f"配布ZIP: {zip_path}")
    print(f"SHA-256: {zip_hash}")
    if not developer_signed:
        print("注意: 現在はDeveloper ID未署名・未公証のベータ版です。")


if __name__ == "__main__":
    main()
