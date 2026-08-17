from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd


class DataValidationEngine:
    def validate(
        self,
        data: pd.DataFrame,
        variable_specs: list[dict[str, Any]],
        mapping: dict[str, str],
    ) -> dict[str, Any]:
        issues: list[dict[str, Any]] = []
        column_summaries: list[dict[str, Any]] = []

        for spec in variable_specs:
            logical_name = str(spec.get("name", "")).strip()
            actual = mapping.get(logical_name, "")
            required = bool(spec.get("required", True))
            if not actual:
                if required:
                    issues.append(
                        self._issue("error", logical_name, "必要な変数にデータ列が対応づけられていません。")
                    )
                continue
            if actual not in data.columns:
                issues.append(self._issue("error", logical_name, f"列「{actual}」がファイルにありません。"))
                continue

            series = data[actual]
            missing = int(series.isna().sum())
            summary = {
                "planned_variable": logical_name,
                "actual_column": actual,
                "planned_type": spec.get("data_type", "不明"),
                "row_count": int(len(series)),
                "missing_count": missing,
                "missing_rate": float(missing / len(series)) if len(series) else 0.0,
                "unique_count": int(series.nunique(dropna=True)),
            }
            column_summaries.append(summary)
            if missing:
                severity = "warning" if missing < len(series) else "error"
                issues.append(
                    self._issue(
                        severity,
                        logical_name,
                        f"欠測が{missing}件（{summary['missing_rate']:.1%}）あります。",
                    )
                )

            planned_type = str(spec.get("data_type", "")).lower()
            if planned_type in {"連続", "数値", "continuous", "numeric", "整数"}:
                numeric = pd.to_numeric(series, errors="coerce")
                invalid = int((series.notna() & numeric.isna()).sum())
                if invalid:
                    issues.append(
                        self._issue("error", logical_name, f"数値へ変換できない値が{invalid}件あります。")
                    )
                valid = numeric.dropna()
                if not valid.empty:
                    if spec.get("minimum") is not None:
                        count = int((valid < float(spec["minimum"])).sum())
                        if count:
                            issues.append(
                                self._issue("error", logical_name, f"下限未満の値が{count}件あります。")
                            )
                    if spec.get("maximum") is not None:
                        count = int((valid > float(spec["maximum"])).sum())
                        if count:
                            issues.append(
                                self._issue("error", logical_name, f"上限を超える値が{count}件あります。")
                            )
            elif planned_type in {"日付", "date", "datetime"}:
                parsed = pd.to_datetime(series, errors="coerce")
                invalid = int((series.notna() & parsed.isna()).sum())
                if invalid:
                    issues.append(
                        self._issue("error", logical_name, f"日付として解釈できない値が{invalid}件あります。")
                    )
            elif planned_type in {"カテゴリ", "二値", "category", "binary"}:
                allowed = {str(value) for value in spec.get("allowed_values", [])}
                actual_values = {str(value) for value in series.dropna().unique()}
                if allowed:
                    unexpected = sorted(actual_values - allowed)
                    if unexpected:
                        issues.append(
                            self._issue(
                                "error",
                                logical_name,
                                f"定義外のカテゴリが{len(unexpected)}種類あります: {', '.join(unexpected[:8])}",
                            )
                        )
                normalized: dict[str, set[str]] = {}
                for value in actual_values:
                    key = re.sub(r"\s+", "", value).casefold()
                    normalized.setdefault(key, set()).add(value)
                variants = [values for values in normalized.values() if len(values) > 1]
                if variants:
                    examples = "; ".join(" / ".join(sorted(v)) for v in variants[:3])
                    issues.append(
                        self._issue("warning", logical_name, f"表記ゆれの可能性があります: {examples}")
                    )

        duplicate_rows = int(data.duplicated().sum())
        if duplicate_rows:
            issues.append(self._issue("warning", "データ全体", f"完全に同じ行が{duplicate_rows}件あります。"))

        id_specs = [s for s in variable_specs if str(s.get("role", "")).lower() in {"id", "識別子"}]
        for spec in id_specs:
            actual = mapping.get(str(spec.get("name", "")), "")
            if actual in data.columns:
                duplicated_ids = int(data[actual].dropna().duplicated().sum())
                if duplicated_ids:
                    issues.append(
                        self._issue("warning", str(spec.get("name")), f"重複した識別子が{duplicated_ids}件あります。")
                    )

        numerator_specs = [s for s in variable_specs if str(s.get("role", "")).lower() in {"分子", "numerator"}]
        denominator_specs = [s for s in variable_specs if str(s.get("role", "")).lower() in {"分母", "denominator"}]
        if numerator_specs and denominator_specs:
            num_col = mapping.get(str(numerator_specs[0].get("name", "")), "")
            den_col = mapping.get(str(denominator_specs[0].get("name", "")), "")
            if num_col in data.columns and den_col in data.columns:
                num = pd.to_numeric(data[num_col], errors="coerce")
                den = pd.to_numeric(data[den_col], errors="coerce")
                contradiction = int(((num > den) | (num < 0) | (den <= 0)).fillna(False).sum())
                if contradiction:
                    issues.append(
                        self._issue(
                            "error", "分子・分母", f"分子>分母、負数、分母0以下の矛盾が{contradiction}件あります。"
                        )
                    )

        errors = sum(1 for issue in issues if issue["severity"] == "error")
        warnings = sum(1 for issue in issues if issue["severity"] == "warning")
        return {
            "row_count": int(len(data)),
            "column_count": int(len(data.columns)),
            "duplicate_row_count": duplicate_rows,
            "issues": issues,
            "column_summaries": column_summaries,
            "error_count": errors,
            "warning_count": warnings,
            "can_run_as_planned": errors == 0,
            "decision": (
                "解析計画との明確な不一致は検出されませんでした。"
                if errors == 0
                else "解析計画とデータに不一致があります。解析方法を自動変更せず、対応を確認してください。"
            ),
        }

    @staticmethod
    def _issue(severity: str, field: str, message: str) -> dict[str, str]:
        return {"severity": severity, "field": field, "message": message}
