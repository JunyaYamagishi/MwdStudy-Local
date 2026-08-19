from __future__ import annotations

from pathlib import Path

import pandas as pd


SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xlsm"}


def load_tabular(path: Path) -> pd.DataFrame:
    """元ファイルを変更せず、メモリへ読み込む。"""
    path = path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError("選択したデータファイルが見つかりません。")
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError("CSVまたはExcel（.xlsx/.xlsm）を選択してください。")
    if suffix == ".csv":
        last_error: Exception | None = None
        for encoding in ("utf-8-sig", "utf-8", "cp932"):
            try:
                return pd.read_csv(path, encoding=encoding)
            except UnicodeDecodeError as exc:
                last_error = exc
        raise ValueError("CSVの文字コードを判定できませんでした。UTF-8またはCP932で保存してください。") from last_error
    return pd.read_excel(path, engine="openpyxl")
