from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from medstats_local.engines.charts import ChartEngine


def _value(value: Any, digits: int = 3) -> Any:
    if value is None:
        return ""
    if isinstance(value, (int, str)):
        return value
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return str(value)


class ReportingEngine:
    """統計エンジンの構造化結果だけから、集計表・図・再現用ファイルを作る。"""

    def __init__(self, results_root: Path):
        self.results_root = results_root
        self.charts = ChartEngine()

    def export_run(
        self,
        project_id: str,
        run_id: str,
        method: str,
        data: pd.DataFrame,
        params: dict[str, Any],
        result: dict[str, Any],
        code: str,
        summary_text: str,
        r_code: str = "",
    ) -> dict[str, Any]:
        destination = self.results_root / project_id / run_id
        destination.mkdir(parents=True, exist_ok=True)
        artifacts: list[dict[str, str]] = []

        summary_path = destination / "analysis_summary.txt"
        summary_path.write_text(summary_text + "\n", encoding="utf-8")
        artifacts.append({"kind": "report", "label": "解析結果の日本語要約", "path": str(summary_path)})

        json_path = destination / "analysis_result.json"
        json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        artifacts.append({"kind": "data", "label": "構造化された解析結果（JSON）", "path": str(json_path)})

        code_path = destination / "rerun_inside_medstudy.py"
        code_path.write_text(code, encoding="utf-8")
        artifacts.append({"kind": "code", "label": "アプリ内再実行用Pythonコード", "path": str(code_path)})

        r_code_path = destination / "reproduce_analysis_RStudio.R"
        r_code_path.write_text(r_code, encoding="utf-8")
        artifacts.append(
            {
                "kind": "code",
                "label": "RStudio用スタンドアロン完全版コード",
                "path": str(r_code_path),
            }
        )

        table = self._table_frame(method, result)
        table_preview = "この解析方法では表形式の結果は作成されませんでした。"
        if table is not None and not table.empty:
            csv_path = destination / self._table_filename(method, "csv")
            xlsx_path = destination / self._table_filename(method, "xlsx")
            table.to_csv(csv_path, index=False, encoding="utf-8-sig")
            table.to_excel(xlsx_path, index=False, engine="openpyxl", sheet_name="Results")
            label = "患者背景表（Table 1）" if method == "baseline_table" else "解析結果表"
            artifacts.extend(
                [
                    {"kind": "table", "label": f"{label}（CSV）", "path": str(csv_path)},
                    {"kind": "table", "label": f"{label}（Excel）", "path": str(xlsx_path)},
                ]
            )
            table_preview = table.to_string(index=False, max_rows=60)

        figure = self._create_figure(destination, method, data, params, result)
        if figure:
            artifacts.append({"kind": "figure", "label": figure["label"], "path": figure["path"]})

        return {
            "directory": str(destination),
            "artifacts": artifacts,
            "table_preview": table_preview,
            "figure_paths": [item["path"] for item in artifacts if item["kind"] == "figure"],
        }

    @staticmethod
    def _table_filename(method: str, suffix: str) -> str:
        stem = "table1_characteristics" if method == "baseline_table" else "table_analysis_results"
        return f"{stem}.{suffix}"

    def _table_frame(self, method: str, result: dict[str, Any]) -> pd.DataFrame | None:
        if method == "descriptive":
            rows: list[dict[str, Any]] = []
            for item in result.get("summaries") or []:
                if item.get("type") == "continuous":
                    rows.append(
                        {
                            "変数": item.get("variable"),
                            "種類": "連続値",
                            "N": item.get("n"),
                            "欠測": item.get("missing"),
                            "平均": _value(item.get("mean")),
                            "標準偏差": _value(item.get("sd")),
                            "中央値": _value(item.get("median")),
                            "第1四分位": _value(item.get("q1")),
                            "第3四分位": _value(item.get("q3")),
                            "最小": _value(item.get("min")),
                            "最大": _value(item.get("max")),
                        }
                    )
                else:
                    levels = item.get("levels") or []
                    suppress_levels = bool(item.get("values_suppressed")) or len(levels) > 30
                    if levels and not suppress_levels:
                        for level in levels:
                            rows.append(
                                {
                                    "変数": item.get("variable"),
                                    "種類": "カテゴリ",
                                    "カテゴリ": level.get("value"),
                                    "N": level.get("count"),
                                    "割合(%)": _value(level.get("percent"), 1),
                                    "欠測": item.get("missing"),
                                }
                            )
                    else:
                        rows.append(
                            {
                                "変数": item.get("variable"),
                                "種類": "識別子候補",
                                "カテゴリ数": item.get("level_count", len(levels)),
                                "N": item.get("n"),
                                "欠測": item.get("missing"),
                            }
                        )
            return pd.DataFrame(rows)

        if method == "missing":
            return pd.DataFrame(
                [
                    {
                        "変数": item.get("variable"),
                        "欠測数": item.get("missing"),
                        "欠測率(%)": _value(float(item.get("missing_rate", 0)) * 100, 1),
                    }
                    for item in result.get("table") or []
                ]
            )

        if method == "baseline_table":
            rows = []
            for item in result.get("rows") or []:
                if item.get("type") == "continuous":
                    row: dict[str, Any] = {"変数": item.get("variable"), "水準": ""}
                    for group, summary in (item.get("groups") or {}).items():
                        row[f"{group}: N"] = summary.get("n")
                        row[f"{group}: 平均 (SD)"] = (
                            f"{_value(summary.get('mean'))} ({_value(summary.get('sd'))})"
                        )
                        row[f"{group}: 中央値 [IQR]"] = (
                            f"{_value(summary.get('median'))} "
                            f"[{_value(summary.get('q1'))}, {_value(summary.get('q3'))}]"
                        )
                    row["標準化差(SMD)"] = _value(item.get("standardized_mean_difference"))
                    rows.append(row)
                else:
                    categories = sorted(
                        {category for group in (item.get("groups") or {}).values() for category in group}
                    )
                    for category in categories:
                        row = {"変数": item.get("variable"), "水準": category}
                        for group, values in (item.get("groups") or {}).items():
                            cell = values.get(category, {"count": 0, "percent": 0})
                            row[f"{group}: n (%)"] = f"{cell.get('count', 0)} ({_value(cell.get('percent'), 1)}%)"
                        rows.append(row)
            return pd.DataFrame(rows)

        if result.get("group_summaries"):
            return pd.DataFrame(
                [
                    {
                        "群": item.get("group"),
                        "N": item.get("n"),
                        "平均": _value(item.get("mean")),
                        "標準偏差": _value(item.get("sd")),
                        "中央値": _value(item.get("median")),
                    }
                    for item in result["group_summaries"]
                ]
            )

        if result.get("coefficients"):
            rows = []
            for item in result["coefficients"]:
                ci = item.get("ci95") or [None, None]
                rows.append(
                    {
                        "項": item.get("term"),
                        "推定値": _value(
                            item.get("odds_ratio", item.get("hazard_ratio", item.get("estimate")))
                        ),
                        "95%CI下限": _value(ci[0]),
                        "95%CI上限": _value(ci[1]),
                        "P値": _value(item.get("p_value")),
                    }
                )
            return pd.DataFrame(rows)

        if method == "kaplan_meier":
            rows = []
            for group, curve in (result.get("curves") or {}).items():
                for item in curve.get("curve") or []:
                    ci = item.get("ci95") or [None, None]
                    rows.append(
                        {
                            "群": group,
                            "時間": _value(item.get("time")),
                            "リスク集合": item.get("at_risk"),
                            "イベント": item.get("events"),
                            "打ち切り": item.get("censored"),
                            "生存確率": _value(item.get("survival")),
                            "95%CI下限": _value(ci[0]),
                            "95%CI上限": _value(ci[1]),
                        }
                    )
            return pd.DataFrame(rows)

        if result.get("contingency_table"):
            table = pd.DataFrame.from_dict(result["contingency_table"], orient="index")
            table.index.name = "群"
            return table.reset_index()

        effect = result.get("effect")
        if effect:
            ci = effect.get("ci95") or [None, None]
            return pd.DataFrame(
                [
                    {
                        "解析方法": result.get("method"),
                        "解析対象数": result.get("n_analyzed"),
                        "効果": effect.get("name"),
                        "推定値": _value(effect.get("estimate")),
                        "95%CI下限": _value(ci[0]),
                        "95%CI上限": _value(ci[1]),
                        "P値": _value(result.get("p_value")),
                    }
                ]
            )
        return None

    def _create_figure(
        self,
        destination: Path,
        method: str,
        data: pd.DataFrame,
        params: dict[str, Any],
        result: dict[str, Any],
    ) -> dict[str, str] | None:
        if method in {"descriptive", "normality"}:
            variable = params.get("outcome")
            if not variable:
                variables = params.get("variables") or list(data.columns)
                variable = next(
                    (
                        column
                        for column in variables
                        if column in data.columns and pd.to_numeric(data[column], errors="coerce").notna().sum() >= 2
                    ),
                    None,
                )
            if variable:
                path = destination / "figure_distribution.png"
                self.charts.histogram(data, str(variable), path)
                return {"label": f"分布図：{variable}", "path": str(path)}

        if method in {"paired_continuous", "correlation"}:
            path = destination / "figure_scatter.png"
            self.charts.scatter(
                data,
                str(params["outcome"]),
                str(params["second"]),
                path,
                identity_line=method == "paired_continuous",
            )
            label = "対応する2測定の散布図" if method == "paired_continuous" else "相関の散布図"
            return {"label": label, "path": str(path)}

        if method in {"two_group_continuous", "multi_group"}:
            path = destination / "figure_group_boxplot.png"
            self.charts.boxplot(data, str(params["outcome"]), str(params["group"]), path)
            return {"label": "群別ボックスプロット", "path": str(path)}

        if method == "kaplan_meier":
            path = destination / "figure_kaplan_meier.png"
            self.charts.kaplan_meier(result, path)
            return {"label": "Kaplan–Meier曲線", "path": str(path)}

        if method in {"logistic_regression", "cox"}:
            path = destination / "figure_model_forest.png"
            self.charts.model_forest(result, path)
            label = "オッズ比のフォレストプロット" if method == "logistic_regression" else "ハザード比のフォレストプロット"
            return {"label": label, "path": str(path)}
        return None
