from __future__ import annotations

from typing import Any


def _number(value: Any, digits: int = 3) -> str:
    if value is None:
        return "算出不可"
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return str(value)
    if numeric != numeric:
        return "算出不可"
    if numeric != 0 and abs(numeric) < 0.001:
        return f"{numeric:.3e}"
    return f"{numeric:.{digits}f}".rstrip("0").rstrip(".")


def format_validation_report(result: dict[str, Any]) -> str:
    can_run = bool(result.get("can_run_as_planned"))
    lines = [
        "解析前チェック結果",
        "====================",
        f"判定：{'解析を実行できます' if can_run else 'まだ解析を実行できません'}",
        str(result.get("decision", "")),
        "",
        f"データ：{int(result.get('row_count', 0)):,}行 × {int(result.get('column_count', 0)):,}列",
        f"エラー：{int(result.get('error_count', 0))}件　／　注意：{int(result.get('warning_count', 0))}件",
    ]
    issues = result.get("issues") or []
    if issues:
        lines.extend(["", "確認事項"])
        for issue in issues:
            mark = "【修正が必要】" if issue.get("severity") == "error" else "【注意】"
            lines.append(f"・{mark} {issue.get('field', 'データ')}：{issue.get('message', '')}")
    else:
        lines.extend(["", "必要な列、データ型、欠測、重複について明確な問題は検出されませんでした。"])

    summaries = result.get("column_summaries") or []
    if summaries:
        lines.extend(["", "列の対応と欠測"])
        for item in summaries:
            lines.append(
                f"・{item.get('planned_variable')} → {item.get('actual_column')}："
                f"欠測 {int(item.get('missing_count', 0))}件（{float(item.get('missing_rate', 0)):.1%}）"
            )
    if not can_run:
        lines.extend(["", "次に行うこと：『列を対応づける』で必要な列を選び、もう一度『解析前チェック』を押してください。"])
    return "\n".join(lines)


def format_sample_size_report(result: dict[str, Any]) -> str:
    """症例数設計の構造化結果を、初心者向けの日本語表示へ変換する。"""
    final_total = int(result.get("final_registration_total", 0))
    analysis_total = int(result.get("analysis_n_total", 0))
    analysis_per_group = result.get("analysis_n_per_group")
    final_per_group = result.get("final_registration_n_per_group")
    dropout = float(result.get("dropout_rate", 0))

    lines = [
        "【結論】",
        f"最終的な必要登録数：{final_total:,}人",
    ]
    if final_per_group is not None:
        lines.append(f"内訳：各群 {int(final_per_group):,}人（1:1割付）")
    if analysis_per_group is not None:
        lines.append(
            f"解析に必要な人数：各群 {int(analysis_per_group):,}人、合計 {analysis_total:,}人"
        )
    else:
        lines.append(f"解析に必要な人数：合計 {analysis_total:,}人")
    lines.extend(
        [
            f"想定脱落率：{dropout:.1%}",
            "",
            "【計算条件】",
            f"計算方法：{result.get('method', '不明')}",
            f"効果量：{_number(result.get('effect_size'))}",
            f"有意水準：{_number(result.get('alpha'))}",
            f"目標検出力：{float(result.get('power', 0)):.1%}",
        ]
    )
    if result.get("achieved_power") is not None:
        lines.append(f"達成検出力：{float(result['achieved_power']):.1%}")

    input_labels = {
        "difference": "検出したい群間差",
        "standard_deviation": "共通標準偏差",
        "mean_difference": "検出したい平均変化量",
        "sd_difference": "差の標準偏差",
        "proportion_1": "群1の予想割合",
        "proportion_2": "群2の予想割合",
        "allocation": "割付比",
    }
    inputs = result.get("inputs") or {}
    for key, label in input_labels.items():
        if key not in inputs:
            continue
        value = inputs[key]
        if key.startswith("proportion_"):
            lines.append(f"{label}：{float(value):.1%}")
        else:
            lines.append(f"{label}：{value}")

    lines.extend(
        [
            "",
            "【丸め方・使用ライブラリ】",
            f"丸め方：{result.get('rounding', '')}",
            f"アプリ内の数値計算：{result.get('library', '')}",
            f"RStudio再現コード：{result.get('reproduction_library', 'R')}",
        ]
    )

    sensitivity = result.get("sensitivity_analysis") or []
    if sensitivity:
        lines.extend(["", "【仮定を変えた感度分析】"])
        for item in sensitivity:
            detail = f"差 {item.get('difference')} → 解析合計 {int(item.get('analysis_total', 0)):,}人"
            if item.get("final_registration_total") is not None:
                detail += f"、最終登録合計 {int(item['final_registration_total']):,}人"
            lines.append(f"・{detail}")

    assumptions = result.get("assumptions") or []
    if assumptions:
        lines.extend(["", "【この計算の主な前提】"])
        lines.extend(f"・{item}" for item in assumptions)
    if result.get("warning"):
        lines.extend(["", "【注意】", str(result["warning"])])

    lines.extend(
        [
            "",
            "RStudioで確認するコードは、上の「RStudio用再現コード」タブに分けて表示しています。",
        ]
    )
    return "\n".join(lines)


def format_analysis_report(result: dict[str, Any], run_id: str) -> str:
    lines = [
        "解析は正常に完了し、プロジェクトへ保存されました。",
        "============================================",
        f"使用した統計手法：{result.get('method', '不明')}",
        f"入力件数：{int(result.get('n_input', 0)):,}件",
        f"解析対象数：{int(result.get('n_analyzed', 0)):,}件",
        f"除外件数：{int(result.get('excluded_count', 0)):,}件",
        f"解析Run ID：{run_id}",
    ]

    effect = result.get("effect")
    if effect:
        lines.extend(["", "主な結果", f"・{effect.get('name', '効果量')}：{_number(effect.get('estimate'))}"])
        ci = effect.get("ci95")
        if isinstance(ci, list) and len(ci) == 2:
            lines.append(f"・95%信頼区間：{_number(ci[0])} ～ {_number(ci[1])}")
            if ci[0] is not None and ci[1] is not None:
                includes_zero = float(ci[0]) <= 0 <= float(ci[1])
                lines.append(
                    "・統計的な読み方：95%信頼区間は差なし（0）を含みます。"
                    if includes_zero
                    else "・統計的な読み方：95%信頼区間は差なし（0）を含みません。臨床的に意味のある差かは別に判断します。"
                )
    effect_size = result.get("effect_size")
    if effect_size:
        lines.append(f"・{effect_size.get('name', '効果量')}：{_number(effect_size.get('estimate'))}")
    if result.get("p_value") is not None:
        lines.append(f"・P値：{_number(result.get('p_value'))}")

    group_summaries = result.get("group_summaries") or []
    if group_summaries:
        lines.extend(["", "群別の要約"])
        for item in group_summaries:
            lines.append(
                f"・{item.get('group')}：N={int(item.get('n', 0))}、平均={_number(item.get('mean'))}、"
                f"標準偏差={_number(item.get('sd'))}、中央値={_number(item.get('median'))}"
            )

    coefficients = result.get("coefficients") or []
    if coefficients:
        lines.extend(["", "モデルの推定結果"])
        for item in coefficients:
            ci = item.get("ci95") or [None, None]
            if item.get("odds_ratio") is not None:
                label, estimate = "オッズ比", item.get("odds_ratio")
            elif item.get("hazard_ratio") is not None:
                label, estimate = "ハザード比", item.get("hazard_ratio")
            else:
                label, estimate = "回帰係数", item.get("estimate")
            lines.append(
                f"・{item.get('term')}：{label}={_number(estimate)}、95%CI "
                f"{_number(ci[0])}～{_number(ci[1])}、P={_number(item.get('p_value'))}"
            )

    if result.get("method") == "正規性・分布の確認":
        shapiro = result.get("shapiro_wilk") or {}
        lines.extend(
            [
                "",
                "分布の確認",
                f"・Shapiro–Wilk検定：W={_number(shapiro.get('statistic'))}、P={_number(shapiro.get('p_value'))}",
                f"・歪度={_number(result.get('skewness'))}、尖度={_number(result.get('kurtosis_excess'))}",
                "・正規性はこのP値だけで断定せず、Figureの形と標本数も確認してください。",
            ]
        )

    if result.get("method") == "患者背景表":
        counts = result.get("group_counts") or {}
        lines.extend(["", "患者背景表（Table 1）"])
        lines.append("・群別対象数：" + "、".join(f"{group}={count}件" for group, count in counts.items()))
        lines.append(f"・背景項目：{len(result.get('rows') or [])}変数を集計しました。詳細は『Table』で確認してください。")

    if result.get("method") == "Kaplan–Meier解析":
        lines.extend(["", "生存時間解析"])
        lines.append(f"・イベント数：{int(result.get('event_count', 0))}件")
        for group, curve in (result.get("curves") or {}).items():
            lines.append(f"・{group}の生存期間中央値：{_number(curve.get('median_survival'))}")
        logrank = result.get("logrank_test") or {}
        if logrank.get("p_value") is not None:
            lines.append(f"・ログランク検定 P値：{_number(logrank.get('p_value'))}")

    summaries = result.get("summaries") or []
    if summaries:
        lines.extend(["", "変数ごとの記述統計"])
        for summary in summaries:
            variable = summary.get("variable", "不明")
            lines.append(
                f"\n【{variable}】 有効 {int(summary.get('n', 0))}件／欠測 {int(summary.get('missing', 0))}件"
            )
            if summary.get("type") == "continuous":
                lines.append(
                    f"平均 {_number(summary.get('mean'))}、標準偏差 {_number(summary.get('sd'))}、"
                    f"中央値 {_number(summary.get('median'))}、四分位範囲 "
                    f"{_number(summary.get('q1'))}～{_number(summary.get('q3'))}、"
                    f"最小～最大 {_number(summary.get('min'))}～{_number(summary.get('max'))}"
                )
            else:
                lines.append(f"カテゴリ数：{int(summary.get('level_count', len(summary.get('levels') or [])))}")
                if summary.get("values_suppressed"):
                    lines.append(str(summary.get("display_note", "個々のカテゴリ値は表示していません。")))
                else:
                    for level in summary.get("levels") or []:
                        lines.append(
                            f"・{level.get('value')}：{int(level.get('count', 0))}件（{_number(level.get('percent'), 1)}%）"
                        )

    missing_table = result.get("table") if result.get("method") == "欠測値の集計" else None
    if missing_table:
        lines.extend(["", "欠測値"])
        for item in missing_table:
            lines.append(
                f"・{item.get('variable')}：{int(item.get('missing', 0))}件（{float(item.get('missing_rate', 0)):.1%}）"
            )

    exclusions = result.get("exclusions") or []
    if exclusions:
        lines.extend(["", "除外理由"])
        for item in exclusions:
            lines.append(f"・{item.get('reason', '不明')}：{int(item.get('count', 0))}件")
    assumptions = result.get("assumptions") or []
    if assumptions:
        lines.extend(["", "解析の前提"] + [f"・{item}" for item in assumptions])
    warnings = result.get("warnings") or []
    caveats = result.get("caveats") or []
    if warnings or caveats:
        lines.extend(["", "解釈上の注意"] + [f"・{item}" for item in [*warnings, *caveats]])
    lines.extend(
        [
            "",
            "実行確認：" + str(result.get("execution_check", "統計エンジンの返却結果を表示しています。")),
            "妥当性確認：" + str(result.get("appropriateness_check", "研究目的との整合性は別途確認してください。")),
            "",
            "作成された集計表は『Table』、図と保存先は『Figure・保存ファイル』、完全な数値は『構造化データ』、独立して実行するコードは『RStudio用完全版コード』で確認できます。",
        ]
    )
    return "\n".join(lines)
