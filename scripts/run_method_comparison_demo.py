from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from medstats_local.config import AppPaths
from medstats_local.database import Database
from medstats_local.engines.charts import ChartEngine
from medstats_local.engines.reporting import ReportingEngine
from medstats_local.engines.r_code import RCodeGenerator
from medstats_local.engines.statistics import METHOD_LABELS, StatisticalEngine
from medstats_local.engines.validation import DataValidationEngine
from medstats_local.services.data_service import load_tabular
from medstats_local.services.project_service import ProjectService
from medstats_local.ui.formatters import format_analysis_report


DEMO_NAME = "【デモ】新規心リハ運動強度設定法と基準法の比較"
DEMO_MARKER = "synthetic-method-comparison-v1"


def _ensure_demo_artifacts(
    paths: AppPaths,
    service: ProjectService,
    project_id: str,
    runs: list[dict[str, Any]],
) -> int:
    label_to_key = {label: key for key, label in METHOD_LABELS.items()}
    reporting = ReportingEngine(paths.results)
    r_generator = RCodeGenerator()
    completed = 0
    for run in runs:
        method = label_to_key.get(str(run.get("method", "")))
        if not method:
            continue
        data_file = service.get_data_file(str(run["input_file_id"]))
        source = Path(str(data_file["original_path"]))
        if not source.is_file():
            continue
        data = load_tabular(source)
        params = json.loads(str(run.get("variables_json", "{}")))
        result = json.loads(str(run.get("result_json", "{}")))
        r_code = str(run.get("r_code", "")).strip() or r_generator.build(
            source,
            method,
            params,
            str(data_file.get("sha256", "")),
        )
        service.update_analysis_r_code(str(run["id"]), r_code)
        bundle = reporting.export_run(
            project_id,
            str(run["id"]),
            method,
            data,
            params,
            result,
            str(run.get("code", "")),
            format_analysis_report(result, str(run["id"])),
            r_code=r_code,
        )
        service.update_analysis_artifacts(
            str(run["id"]), [item["path"] for item in bundle["artifacts"]]
        )
        completed += 1
    return completed


def generate_synthetic_dataset(destination: Path, n: int = 120, seed: int = 20260727) -> pd.DataFrame:
    """実在の患者・施設を一切使わない人工データを再現可能に生成する。"""
    if n < 20:
        raise ValueError("デモデータは20行以上にしてください。")
    rng = np.random.default_rng(seed)
    latent_intensity = np.clip(rng.normal(70, 14, n), 30, 120)
    gold_standard = np.round(latent_intensity + rng.normal(0, 3.5, n), 1)
    new_method = np.round(2.5 + 1.03 * latent_intensity + rng.normal(0, 5.0, n), 1)
    age = np.clip(np.rint(rng.normal(69, 9, n)), 40, 89).astype(int)
    sex = rng.choice(["female", "male"], size=n, p=[0.42, 0.58])
    data = pd.DataFrame(
        {
            "synthetic_id": [f"DEMO-{index:03d}" for index in range(1, n + 1)],
            "gold_standard_watt": gold_standard,
            "new_method_watt": new_method,
            "age_years": age,
            "sex": sex,
        }
    )
    data.loc[[7, 53], "gold_standard_watt"] = np.nan
    data.loc[[19, 88, 107], "new_method_watt"] = np.nan
    data["difference_watt"] = data["new_method_watt"] - data["gold_standard_watt"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(destination, index=False, encoding="utf-8-sig")
    return data


def _variable_specs() -> list[dict[str, Any]]:
    return [
        {"role": "識別子", "name": "subject_id", "data_type": "カテゴリ", "required": True},
        {
            "role": "基準方法", "name": "gold_standard", "data_type": "連続", "required": True,
            "minimum": 0, "maximum": 300,
        },
        {
            "role": "主要評価項目", "name": "new_method", "data_type": "連続", "required": True,
            "minimum": 0, "maximum": 300,
        },
        {
            "role": "派生変数", "name": "method_difference", "data_type": "連続", "required": True,
            "minimum": -100, "maximum": 100,
        },
        {"role": "背景因子", "name": "age", "data_type": "整数", "required": True, "minimum": 18, "maximum": 110},
        {
            "role": "背景因子", "name": "sex", "data_type": "カテゴリ", "required": True,
            "allowed_values": ["female", "male"],
        },
    ]


def run_demo(paths: AppPaths, dataset_path: Path) -> dict[str, Any]:
    paths.ensure()
    database = Database(paths.database)
    service = ProjectService(database)
    for existing in service.list_projects():
        if existing["name"] == DEMO_NAME and DEMO_MARKER in existing["idea"]:
            runs = service.list_analysis_runs(existing["id"])
            if len(runs) >= 5:
                if not any(run.get("method") == METHOD_LABELS["baseline_table"] for run in runs):
                    source_run = runs[0]
                    data_file = service.get_data_file(str(source_run["input_file_id"]))
                    source = Path(str(data_file["original_path"]))
                    loaded = load_tabular(source)
                    params = {
                        "group": None,
                        "variables": ["age_years", "sex", "gold_standard_watt", "new_method_watt"],
                    }
                    result = StatisticalEngine().run("baseline_table", loaded, params)
                    code = StatisticalEngine().build_reproducible_code(source, "baseline_table", params)
                    r_code = RCodeGenerator().build(
                        source, "baseline_table", params, str(data_file["sha256"])
                    )
                    run_id = service.save_analysis_run(
                        existing["id"],
                        data_file,
                        METHOD_LABELS["baseline_table"],
                        "追加解析",
                        params,
                        result,
                        code,
                        r_code=r_code,
                    )
                    bundle = ReportingEngine(paths.results).export_run(
                        existing["id"],
                        run_id,
                        "baseline_table",
                        loaded,
                        params,
                        result,
                        code,
                        format_analysis_report(result, run_id),
                        r_code=r_code,
                    )
                    service.update_analysis_artifacts(
                        run_id, [item["path"] for item in bundle["artifacts"]]
                    )
                    runs = service.list_analysis_runs(existing["id"])
                artifact_run_count = _ensure_demo_artifacts(paths, service, existing["id"], runs)
                return {
                    "status": "already_completed",
                    "project_id": existing["id"],
                    "study_id": existing["study_id"],
                    "analysis_run_count": len(runs),
                    "artifact_run_count": artifact_run_count,
                    "dataset": str(dataset_path),
                }

    data = generate_synthetic_dataset(dataset_path)
    project = service.create_project(
        DEMO_NAME,
        f"{DEMO_MARKER}: 人工データだけを使用し、新規方法と基準方法の解析動作を検証する。",
        "人工データによる前向き横断的方法比較デモ（実研究ではない）",
    )
    structured_design = {
        "research_question": "新規方法と基準方法が同じ対象者でどの程度関連し、平均差があるかを人工データで確認する",
        "primary_outcome": "新規方法と基準方法の測定値の差（W）",
        "primary_outcome_definition": "new_method_watt - gold_standard_watt（単位W）",
        "timepoint": "同一対象者で同一時点に測定した想定",
        "outcome_type": "連続値",
        "hypothesis": "人工データ上で正の相関があり、系統的な平均差が観察される",
        "design": "人工データによる前向き横断的方法比較デモ（実研究ではない）",
        "population": "実在しない120件の人工レコード",
        "repeated_measures": "各人工対象につき2方法を1回ずつ測定",
        "purpose_type": "探索・解析動作検証",
    }
    service.update_project(
        project["id"],
        purpose=structured_design["research_question"],
        hypothesis=structured_design["hypothesis"],
        primary_outcome=structured_design["primary_outcome"],
        structured_design=structured_design,
    )
    service.add_brainstorm_entry(
        project["id"], "system",
        "このプロジェクトとデータは解析機能検証専用です。実患者・実施設の情報は含まれません。",
        "demo_notice",
    )

    plan = {
        "primary_analysis": "基準方法と新規方法の対応のある連続値比較。平均差、95%信頼区間、対応ありCohen's dzを算出する。",
        "alternative_analyses": "Pearson相関を記述し、Spearman相関を感度分析として確認する。",
        "can_answer": "人工データをCSVから読み込み、対応あり比較・相関・欠測集計を実行して保存できるか。",
        "cannot_answer": "相関と平均差だけでは方法の一致や置き換え可能性を結論づけられない。",
        "assumptions": "対応する組が正しいこと、差の分布が極端に歪んでいないこと、強い外れ値がないこと。",
        "missing_plan": "主要2変数のいずれかが欠測した組を解析ごとに除外し、除外数を表示する。",
        "sensitivity_analyses": "Spearman順位相関と差のShapiro–Wilk検定。",
        "biases": "人工生成規則を知ったデモであり、臨床的妥当性や外的妥当性は評価できない。",
        "secondary_analyses": "記述統計、欠測値集計、差の分布確認。",
        "statistician_questions": "本番実装前にBland–Altman解析、ICCの型、臨床的許容差、必要症例数を確認する。",
    }
    specs = _variable_specs()
    service.save_plan_draft(project["id"], plan, specs)
    finalized = service.finalize_plan(project["id"], plan, "人工データによる解析動作検証用の初回計画")

    loaded = load_tabular(dataset_path)
    data_file = service.register_data_file(project["id"], dataset_path, loaded.columns, len(loaded))
    mapping = {
        "subject_id": "synthetic_id",
        "gold_standard": "gold_standard_watt",
        "new_method": "new_method_watt",
        "method_difference": "difference_watt",
        "age": "age_years",
        "sex": "sex",
    }
    service.save_mapping(project["id"], data_file["id"], mapping)
    validation = DataValidationEngine().validate(loaded, specs, mapping)
    service.save_validation(project["id"], data_file["id"], validation)
    if not validation["can_run_as_planned"]:
        raise RuntimeError("デモデータが解析前検証を通過しませんでした。")

    analyses: list[tuple[str, dict[str, Any], str]] = [
        (
            "descriptive",
            {"variables": ["gold_standard_watt", "new_method_watt", "difference_watt", "age_years", "sex"]},
            "計画済み解析",
        ),
        ("missing", {"variables": list(loaded.columns)}, "計画済み解析"),
        ("normality", {"outcome": "difference_watt"}, "感度分析"),
        ("paired_continuous", {"outcome": "gold_standard_watt", "second": "new_method_watt"}, "計画済み解析"),
        ("correlation", {"outcome": "gold_standard_watt", "second": "new_method_watt"}, "追加解析"),
        (
            "baseline_table",
            {"group": None, "variables": ["age_years", "sex", "gold_standard_watt", "new_method_watt"]},
            "追加解析",
        ),
    ]
    statistics = StatisticalEngine()
    charts = ChartEngine()
    reporting = ReportingEngine(paths.results)
    r_generator = RCodeGenerator()
    run_summaries: list[dict[str, Any]] = []
    for method, params, classification in analyses:
        result = statistics.run(method, loaded, params)
        if method == "correlation":
            result.setdefault("caveats", []).append(
                "相関が高くても一致を意味しません。本番の方法比較にはBland–Altman解析や適切なICCが別途必要です。"
            )
        code = statistics.build_reproducible_code(dataset_path, method, params)
        r_code = r_generator.build(dataset_path, method, params, str(data_file["sha256"]))
        graph_paths: list[str] = []
        if method == "normality":
            graph = paths.results / project["id"] / "difference_histogram.png"
            charts.histogram(loaded, "difference_watt", graph)
            graph_paths.append(str(graph))
        run_id = service.save_analysis_run(
            project["id"],
            data_file,
            METHOD_LABELS[method],
            classification,
            params,
            result,
            code,
            graph_paths,
            r_code=r_code,
        )
        bundle = reporting.export_run(
            project["id"],
            run_id,
            method,
            loaded,
            params,
            result,
            code,
            format_analysis_report(result, run_id),
            r_code=r_code,
        )
        service.update_analysis_artifacts(run_id, [item["path"] for item in bundle["artifacts"]])
        run_summaries.append(
            {
                "run_id": run_id,
                "method": METHOD_LABELS[method],
                "classification": classification,
                "n_analyzed": result.get("n_analyzed"),
                "excluded_count": result.get("excluded_count", 0),
                "p_value": result.get("p_value"),
                "effect": result.get("effect"),
            }
        )

    return {
        "status": "completed",
        "project_id": project["id"],
        "study_id": project["study_id"],
        "plan_version": finalized["version"],
        "dataset": str(dataset_path),
        "rows": len(data),
        "validation": {
            "can_run_as_planned": validation["can_run_as_planned"],
            "errors": validation["error_count"],
            "warnings": validation["warning_count"],
        },
        "analysis_runs": run_summaries,
        "important_limit": "Bland–Altman解析とICCは未実装のため、このデモだけで方法の一致・置き換え可能性は判断できません。",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="完全人工データで方法比較の解析ワークフローを検証します。")
    parser.add_argument("--data-root", type=Path, help="アプリDB・結果の保存ルート")
    parser.add_argument("--dataset", type=Path, help="生成する人工CSVのパス")
    arguments = parser.parse_args()
    if arguments.data_root:
        root = arguments.data_root.expanduser().resolve()
        paths = AppPaths(root, root / "medstudy.sqlite3", root / "results", root / "local_backups", root / "logs")
    else:
        paths = AppPaths.default()
    dataset = (
        arguments.dataset.expanduser().resolve()
        if arguments.dataset
        else paths.root / "demo_data" / "synthetic_method_comparison.csv"
    )
    print(json.dumps(run_demo(paths, dataset), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
