from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


APP_NAME = "MedStudy Local"


def local_device_name() -> str:
    """利用中OSに合わせ、初心者向け画面で使う端末名を返す。"""
    if os.name == "nt":
        return "このWindows PC"
    if sys.platform == "darwin":
        return "このMac"
    return "この端末"


def file_manager_name() -> str:
    """OS標準のファイル管理画面の名称を返す。"""
    if os.name == "nt":
        return "エクスプローラー"
    if sys.platform == "darwin":
        return "Finder"
    return "ファイル管理画面"


def bundled_resource_path(*parts: str) -> Path:
    """開発中とPyInstaller同梱版の両方で資産を解決する。"""
    frozen_root = getattr(sys, "_MEIPASS", None)
    root = Path(frozen_root) if frozen_root else Path(__file__).resolve().parent.parent
    return root.joinpath(*parts)


def is_icloud_path(path: Path) -> bool:
    """macOSのiCloud Drive配下かを保守的に判定する。"""
    normalized = str(path.expanduser().resolve()).lower()
    markers = ("/mobile documents/", "/icloud drive/", "com~apple~clouddocs")
    return any(marker in normalized for marker in markers)


@dataclass(frozen=True)
class AppPaths:
    root: Path
    database: Path
    results: Path
    backups: Path
    logs: Path

    @classmethod
    def default(cls) -> "AppPaths":
        override = os.environ.get("MEDSTATS_DATA_DIR")
        if override:
            root = Path(override).expanduser().resolve()
        elif sys.platform == "darwin":
            root = Path.home() / "Library" / "Application Support" / APP_NAME
        elif os.name == "nt":
            root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
        else:
            root = Path.home() / ".local" / "share" / "medstudy-local"
        if is_icloud_path(root) and os.environ.get("MEDSTATS_ALLOW_ICLOUD_DATA") != "1":
            raise RuntimeError(
                "使用中データの保存先にiCloud Driveは指定できません。"
                "ローカルフォルダを選択してください。"
            )
        return cls(
            root=root,
            database=root / "medstudy.sqlite3",
            results=root / "results",
            backups=root / "local_backups",
            logs=root / "logs",
        )

    def ensure(self) -> None:
        for directory in (self.root, self.results, self.backups, self.logs):
            directory.mkdir(parents=True, exist_ok=True)


def source_is_in_icloud() -> bool:
    return is_icloud_path(Path(__file__))
