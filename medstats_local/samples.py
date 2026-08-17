from __future__ import annotations

from pathlib import Path

from medstats_local.engines.sample_size import SampleSizeEngine
from medstats_local.services.project_service import ProjectService


def ensure_sample_projects(service: ProjectService) -> None:
    """新規DBに、実在の患者・施設を含まない2つの例を一度だけ作る。"""
    if service.list_projects():
        return

    meta = service.create_project(
        "心リハ実施率のメタ解析",
        "複数の人工的な研究データを用いて、心臓リハビリテーション実施率を統合したい。",
        "メタ解析（将来拡張用サンプル）",
    )
    service.update_project(
        meta["id"],
        purpose="人工的な研究単位データで実施率の統合方法を検討する",
        hypothesis="研究間で実施率にばらつきがある",
        primary_outcome="各研究の心リハ実施割合",
        secondary_outcomes="研究間異質性",
        structured_design={
            "sample_project": True,
            "research_question": "複数研究における心リハ実施率の統合推定",
            "design": "メタ解析",
            "population": "完全な人工研究データ",
            "primary_outcome": "分子/分母で表す実施率",
            "outcome_type": "割合",
        },
    )
    meta_plan = {
        "primary_analysis": "将来実装する変量効果メタ解析（MVPでは未実装）",
        "alternative_analyses": "固定効果モデル",
        "can_answer": "研究集合における平均的な実施率と研究間のばらつき",
        "cannot_answer": "個人単位の因果関係",
        "assumptions": "研究の独立性、対象定義と実施率定義の比較可能性",
        "missing_plan": "分子・分母が不明な研究は理由を記録し主解析から除外",
        "sensitivity_analyses": "0%/100%研究の扱い、変換方法、1研究ずつ除外",
        "biases": "同一コホート重複、出版バイアス、研究定義の違い",
        "secondary_analyses": "サブグループ解析、I²、τ²",
        "statistician_questions": "割合の変換方法と異質性推定法",
    }
    meta_variables = [
        {"role": "研究ID", "name": "study_id", "data_type": "カテゴリ", "required": True, "minimum": None, "maximum": None, "allowed_values": []},
        {"role": "分子", "name": "numerator", "data_type": "整数", "required": True, "minimum": 0, "maximum": None, "allowed_values": []},
        {"role": "分母", "name": "denominator", "data_type": "整数", "required": True, "minimum": 1, "maximum": None, "allowed_values": []},
    ]
    service.save_plan_draft(meta["id"], meta_plan, meta_variables)
    service.finalize_plan(meta["id"], meta_plan, "将来拡張用の初回計画")
    service.add_brainstorm_entry(meta["id"], "system", "このサンプルはメタ解析の将来拡張用です。MVPでは統合計算を実行しません。")

    two_group = service.create_project(
        "人工データによる栄養指標の2群比較",
        "人工的に生成した2群データを使い、栄養指標の平均値を比較する。",
        "架空の並行2群観察研究",
    )
    service.update_project(
        two_group["id"],
        purpose="人工データで2群の栄養指標の平均値差を推定する",
        hypothesis="介入群の栄養指標が対照群より高い",
        primary_outcome="nutrition_score",
        secondary_outcomes="complication, outcome_days",
        structured_design={
            "sample_project": True,
            "research_question": "2群で栄養指標に差があるか",
            "hypothesis": "介入群の平均が高い",
            "design": "架空の並行2群観察研究",
            "population": "人工生成された80例",
            "exposure": "group",
            "comparator": "control vs intervention",
            "primary_outcome": "nutrition_score",
            "secondary_outcomes": "complication, outcome_days",
            "timepoint": "単一時点",
            "outcome_type": "連続値",
            "repeated_measures": "なし",
            "confounders": "age",
            "missing_values": "一部を人工的に欠測",
            "clusters": "なし",
            "feasible_n": "80",
            "biases": "架空データのため臨床的推論には使用不可",
            "estimand": "関連性",
            "purpose_type": "探索",
        },
    )
    plan = {
        "primary_analysis": "nutrition_scoreを目的変数、groupを群変数とするWelchのt検定。平均値差と95%信頼区間を示す。",
        "alternative_analyses": "分布が著しく歪む場合はMann–Whitney U検定を感度分析として示す。",
        "can_answer": "人工データにおける2群の平均栄養指標の差と不確かさ。",
        "cannot_answer": "介入の因果効果や実在患者への一般化。",
        "assumptions": "対象者間の独立性、各群で極端な分布の歪みがないこと。",
        "missing_plan": "主要評価項目または群が欠測した行を除外し、除外数を記録。",
        "sensitivity_analyses": "Mann–Whitney U検定。",
        "biases": "人工データであり実臨床の偏りを再現しない。",
        "secondary_analyses": "合併症割合の群間比較、outcome_daysの記述統計。",
        "statistician_questions": "実研究では交絡調整の要否を確認する。",
    }
    variables = [
        {"role": "識別子", "name": "pseudo_id", "data_type": "カテゴリ", "required": True, "minimum": None, "maximum": None, "allowed_values": []},
        {"role": "群", "name": "group", "data_type": "カテゴリ", "required": True, "minimum": None, "maximum": None, "allowed_values": ["control", "intervention"]},
        {"role": "主要評価項目", "name": "nutrition_score", "data_type": "連続", "required": True, "minimum": 0, "maximum": 100, "allowed_values": []},
        {"role": "副次評価項目", "name": "complication", "data_type": "二値", "required": False, "minimum": None, "maximum": None, "allowed_values": ["0", "1"]},
        {"role": "交絡候補", "name": "age", "data_type": "連続", "required": False, "minimum": 18, "maximum": 100, "allowed_values": []},
    ]
    service.save_plan_draft(two_group["id"], plan, variables)
    service.finalize_plan(two_group["id"], plan, "人工データ検証用の初回計画")
    calculation = SampleSizeEngine().two_sample_means(5, 10, 0.05, 0.8, 0.1)
    service.save_sample_size(two_group["id"], calculation["method"], calculation["inputs"], calculation, calculation["code"])
    service.add_brainstorm_entry(two_group["id"], "system", "すべて人工的に生成した検証用研究です。臨床判断や論文の結論には使用しないでください。")


def bundled_sample_path(file_name: str) -> Path:
    return Path(__file__).resolve().parent.parent / "sample_data" / file_name
