from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
from scipy import stats


METHOD_LABELS = {
    "descriptive": "記述統計",
    "missing": "欠測値の集計",
    "normality": "正規性・分布の確認",
    "two_group_continuous": "2群の連続値比較",
    "paired_continuous": "対応のある連続値比較",
    "categorical": "カテゴリ変数の比較",
    "multi_group": "多群比較",
    "correlation": "相関分析",
    "linear_regression": "線形回帰",
    "logistic_regression": "ロジスティック回帰",
    "kaplan_meier": "Kaplan–Meier解析",
    "cox": "Cox比例ハザードモデル",
    "baseline_table": "患者背景表",
}


def _json_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, np.ndarray):
        return [_json_value(item) for item in value.tolist()]
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _clean_numeric(data: pd.DataFrame, columns: list[str]) -> tuple[pd.DataFrame, int]:
    subset = data[columns].copy()
    for column in columns:
        subset[column] = pd.to_numeric(subset[column], errors="coerce")
    before = len(subset)
    subset = subset.dropna()
    return subset, before - len(subset)


def _shapiro(values: np.ndarray) -> dict[str, Any]:
    values = np.asarray(values, dtype=float)
    if len(values) < 3:
        return {"n": len(values), "statistic": None, "p_value": None, "note": "3件未満のため実行不可"}
    sample = values[:5000]
    statistic, p_value = stats.shapiro(sample)
    note = "5,000件を超えるため先頭5,000件で実施" if len(values) > 5000 else ""
    return {"n": len(values), "statistic": statistic, "p_value": p_value, "note": note}


class StatisticalEngine:
    def __init__(self) -> None:
        self._methods: dict[str, Callable[[pd.DataFrame, dict[str, Any]], dict[str, Any]]] = {
            "descriptive": self._descriptive,
            "missing": self._missing,
            "normality": self._normality,
            "two_group_continuous": self._two_group_continuous,
            "paired_continuous": self._paired_continuous,
            "categorical": self._categorical,
            "multi_group": self._multi_group,
            "correlation": self._correlation,
            "linear_regression": self._linear_regression,
            "logistic_regression": self._logistic_regression,
            "kaplan_meier": self._kaplan_meier,
            "cox": self._cox,
            "baseline_table": self._baseline_table,
        }

    def run(self, method: str, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        if method not in self._methods:
            raise ValueError("対応していない解析方法です。")
        result = self._methods[method](data.copy(), params)
        result.setdefault("method", METHOD_LABELS[method])
        result.setdefault("n_input", int(len(data)))
        result.setdefault("warnings", [])
        result.setdefault("assumptions", [])
        result.setdefault("diagnostics", {})
        result.setdefault("caveats", [])
        result.setdefault("missing_handling", "解析に必要な変数が欠測した行を除く完全ケース解析")
        result.setdefault("execution_check", "統計エンジンはエラーなく実行されました。")
        result.setdefault(
            "appropriateness_check",
            "研究目的に対する妥当性は、確定済み解析計画・研究デザイン・モデルの仮定を別途確認してください。",
        )
        return _json_value(result)

    def build_reproducible_code(
        self, source_path: Path, method: str, params: dict[str, Any]
    ) -> str:
        suffix = source_path.suffix.lower()
        loader = (
            f"data = pd.read_csv(Path({str(source_path)!r}), encoding='utf-8-sig')"
            if suffix == ".csv"
            else f"data = pd.read_excel(Path({str(source_path)!r}), engine='openpyxl')"
        )
        return (
            "# MedStudy Localの統計エンジンで同じ解析を再実行するPythonコード\n"
            "# 注意: MedStudy Local本体と同じPython環境が必要です。\n"
            "import json\nfrom pathlib import Path\nimport pandas as pd\n"
            "from medstats_local.engines.statistics import StatisticalEngine\n\n"
            f"{loader}\n"
            f"params = {params!r}\n"
            f"result = StatisticalEngine().run({method!r}, data, params)\n"
            "print(json.dumps(result, ensure_ascii=False, indent=2))\n"
        )

    def _descriptive(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        columns = params.get("variables") or list(data.columns)
        missing_columns = [column for column in columns if column not in data.columns]
        if missing_columns:
            raise ValueError(f"列が見つかりません: {', '.join(missing_columns)}")
        summaries = []
        for column in columns:
            series = data[column]
            base = {
                "variable": column,
                "n": int(series.notna().sum()),
                "missing": int(series.isna().sum()),
                "missing_rate": float(series.isna().mean()),
            }
            numeric = pd.to_numeric(series, errors="coerce")
            convertible_rate = float(numeric.notna().sum() / max(series.notna().sum(), 1))
            if pd.api.types.is_numeric_dtype(series) or convertible_rate >= 0.95:
                valid = numeric.dropna()
                base.update(
                    {
                        "type": "continuous",
                        "mean": valid.mean(),
                        "sd": valid.std(ddof=1) if len(valid) > 1 else None,
                        "median": valid.median(),
                        "q1": valid.quantile(0.25),
                        "q3": valid.quantile(0.75),
                        "min": valid.min() if len(valid) else None,
                        "max": valid.max() if len(valid) else None,
                    }
                )
            else:
                counts = series.fillna("（欠測）").astype(str).value_counts(dropna=False)
                level_count = int(len(counts))
                nonmissing_count = max(int(series.notna().sum()), 1)
                values_suppressed = level_count > 30 and level_count / nonmissing_count >= 0.5
                displayed_counts = counts.iloc[:30] if not values_suppressed else counts.iloc[:0]
                base.update(
                    {
                        "type": "categorical",
                        "level_count": level_count,
                        "values_suppressed": values_suppressed,
                        "levels_truncated": not values_suppressed and level_count > len(displayed_counts),
                        "levels": [
                            {"value": key, "count": int(value), "percent": float(value / len(series) * 100)}
                            for key, value in displayed_counts.items()
                        ],
                    }
                )
                if values_suppressed:
                    base["display_note"] = (
                        "識別子の可能性があるため、個々の値は結果へ列挙していません。"
                    )
            summaries.append(base)
        return {
            "n_analyzed": int(len(data)),
            "excluded_count": 0,
            "exclusions": [],
            "summaries": summaries,
            "caveats": ["分布と外れ値をグラフでも確認してから要約値を解釈してください。"],
        }

    def _missing(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        columns = params.get("variables") or list(data.columns)
        table = []
        for column in columns:
            if column not in data.columns:
                raise ValueError(f"列「{column}」が見つかりません。")
            count = int(data[column].isna().sum())
            table.append({"variable": column, "missing": count, "missing_rate": count / len(data) if len(data) else 0})
        complete = int(data[columns].notna().all(axis=1).sum()) if columns else len(data)
        return {
            "n_analyzed": int(len(data)),
            "complete_case_count": complete,
            "table": table,
            "missing_handling": "集計のみ。欠測値の補完や除外は実施していません。",
            "caveats": ["欠測の理由と群間差を確認し、単純除外で偏りが生じないか検討してください。"],
        }

    def _normality(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        variable = params["outcome"]
        clean = pd.to_numeric(data[variable], errors="coerce").dropna().to_numpy()
        if len(clean) < 3:
            raise ValueError("正規性の確認には欠測でない数値が3件以上必要です。")
        shapiro = _shapiro(clean)
        return {
            "n_analyzed": len(clean),
            "excluded_count": int(len(data) - len(clean)),
            "exclusions": [{"reason": "欠測または数値変換不可", "count": int(len(data) - len(clean))}],
            "shapiro_wilk": shapiro,
            "skewness": stats.skew(clean, bias=False),
            "kurtosis_excess": stats.kurtosis(clean, bias=False),
            "diagnostics": {"shapiro_wilk": shapiro},
            "caveats": ["正規性はP値だけで断定せず、ヒストグラムやQ-Qプロットと標本数も合わせて判断してください。"],
        }

    def _two_group_continuous(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        outcome, group = params["outcome"], params["group"]
        subset = data[[outcome, group]].copy()
        subset[outcome] = pd.to_numeric(subset[outcome], errors="coerce")
        before = len(subset)
        subset = subset.dropna()
        levels = list(pd.unique(subset[group]))
        if len(levels) != 2:
            raise ValueError("2群比較には、群変数が欠測を除いてちょうど2種類必要です。")
        a = subset.loc[subset[group] == levels[0], outcome].to_numpy(float)
        b = subset.loc[subset[group] == levels[1], outcome].to_numpy(float)
        if min(len(a), len(b)) < 2:
            raise ValueError("各群に少なくとも2件の数値が必要です。")
        mean_diff = float(np.mean(a) - np.mean(b))
        va, vb = np.var(a, ddof=1), np.var(b, ddof=1)
        se = math.sqrt(va / len(a) + vb / len(b))
        df = (va / len(a) + vb / len(b)) ** 2 / (
            (va / len(a)) ** 2 / (len(a) - 1) + (vb / len(b)) ** 2 / (len(b) - 1)
        )
        critical = stats.t.ppf(0.975, df)
        welch = stats.ttest_ind(a, b, equal_var=False)
        pooled_sd = math.sqrt(((len(a) - 1) * va + (len(b) - 1) * vb) / (len(a) + len(b) - 2))
        cohen_d = mean_diff / pooled_sd if pooled_sd > 0 else None
        levene = stats.levene(a, b, center="median")
        mann_whitney = stats.mannwhitneyu(a, b, alternative="two-sided")
        return {
            "n_analyzed": int(len(subset)),
            "group_summaries": [
                {"group": str(levels[0]), "n": len(a), "mean": np.mean(a), "sd": np.std(a, ddof=1), "median": np.median(a)},
                {"group": str(levels[1]), "n": len(b), "mean": np.mean(b), "sd": np.std(b, ddof=1), "median": np.median(b)},
            ],
            "effect": {"name": "平均値差", "estimate": mean_diff, "ci95": [mean_diff - critical * se, mean_diff + critical * se]},
            "effect_size": {"name": "Cohen's d", "estimate": cohen_d},
            "p_value": welch.pvalue,
            "test_statistic": welch.statistic,
            "df": df,
            "sensitivity_analysis": {"method": "Mann–Whitney U検定", "statistic": mann_whitney.statistic, "p_value": mann_whitney.pvalue},
            "excluded_count": before - len(subset),
            "exclusions": [{"reason": "評価項目または群が欠測・数値変換不可", "count": before - len(subset)}],
            "assumptions": ["対象者間が独立している", "各群の分布が極端に歪んでいない"],
            "diagnostics": {
                "normality_by_group": {str(levels[0]): _shapiro(a), str(levels[1]): _shapiro(b)},
                "levene": {"statistic": levene.statistic, "p_value": levene.pvalue},
            },
            "caveats": ["Welchのt検定を使用したため、2群の分散が等しいとは仮定していません。"],
        }

    def _paired_continuous(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        pre, post = params["outcome"], params["second"]
        subset, excluded = _clean_numeric(data, [pre, post])
        if len(subset) < 2:
            raise ValueError("対応のある完全な組が2件以上必要です。")
        differences = (subset[post] - subset[pre]).to_numpy()
        test = stats.ttest_rel(subset[post], subset[pre])
        mean_diff = float(np.mean(differences))
        se = float(stats.sem(differences))
        critical = stats.t.ppf(0.975, len(differences) - 1)
        return {
            "n_analyzed": len(subset),
            "effect": {"name": f"{post} - {pre} の平均変化", "estimate": mean_diff, "ci95": [mean_diff - critical * se, mean_diff + critical * se]},
            "effect_size": {"name": "対応ありCohen's dz", "estimate": mean_diff / np.std(differences, ddof=1) if np.std(differences, ddof=1) else None},
            "p_value": test.pvalue,
            "test_statistic": test.statistic,
            "excluded_count": excluded,
            "exclusions": [{"reason": "いずれかの測定が欠測・数値変換不可", "count": excluded}],
            "assumptions": ["組の間は独立している", "差の分布が概ね正規分布である"],
            "diagnostics": {"difference_normality": _shapiro(differences)},
        }

    def _categorical(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        outcome, group = params["outcome"], params["group"]
        subset = data[[outcome, group]].dropna()
        table = pd.crosstab(subset[group], subset[outcome])
        if table.shape[0] < 2 or table.shape[1] < 2:
            raise ValueError("両方のカテゴリ変数に2種類以上の値が必要です。")
        chi2, p_value, df, expected = stats.chi2_contingency(table)
        n = int(table.to_numpy().sum())
        cramers_v = math.sqrt(chi2 / (n * max(1, min(table.shape) - 1)))
        result: dict[str, Any] = {
            "n_analyzed": len(subset),
            "contingency_table": {str(index): {str(col): int(table.loc[index, col]) for col in table.columns} for index in table.index},
            "test": "Pearsonのカイ二乗検定",
            "test_statistic": chi2,
            "df": df,
            "p_value": p_value,
            "effect_size": {"name": "Cramér's V", "estimate": cramers_v},
            "diagnostics": {"expected_count_below_5": int((expected < 5).sum()), "minimum_expected_count": float(expected.min())},
            "excluded_count": len(data) - len(subset),
            "exclusions": [{"reason": "いずれかの変数が欠測", "count": len(data) - len(subset)}],
            "assumptions": ["各対象者は1つのセルだけに入り、対象者間は独立している"],
        }
        if table.shape == (2, 2):
            odds_ratio, fisher_p = stats.fisher_exact(table.to_numpy())
            result["sensitivity_analysis"] = {"method": "Fisherの正確確率検定", "odds_ratio": odds_ratio, "p_value": fisher_p}
        if (expected < 5).any():
            result["warnings"] = ["期待度数5未満のセルがあります。小標本では正確確率検定などを検討してください。"]
        return result

    def _multi_group(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        outcome, group = params["outcome"], params["group"]
        subset = data[[outcome, group]].copy()
        subset[outcome] = pd.to_numeric(subset[outcome], errors="coerce")
        subset = subset.dropna()
        groups = [(str(level), values[outcome].to_numpy()) for level, values in subset.groupby(group, sort=False)]
        if len(groups) < 3 or min(len(values) for _, values in groups) < 2:
            raise ValueError("多群比較には3群以上かつ各群2件以上が必要です。")
        arrays = [values for _, values in groups]
        anova = stats.f_oneway(*arrays)
        kruskal = stats.kruskal(*arrays)
        grand = subset[outcome].mean()
        ss_between = sum(len(values) * (np.mean(values) - grand) ** 2 for _, values in groups)
        ss_total = float(((subset[outcome] - grand) ** 2).sum())
        return {
            "n_analyzed": len(subset),
            "group_summaries": [{"group": label, "n": len(values), "mean": np.mean(values), "sd": np.std(values, ddof=1), "median": np.median(values)} for label, values in groups],
            "test": "一元配置分散分析",
            "test_statistic": anova.statistic,
            "p_value": anova.pvalue,
            "effect_size": {"name": "η²", "estimate": ss_between / ss_total if ss_total else None},
            "sensitivity_analysis": {"method": "Kruskal–Wallis検定", "statistic": kruskal.statistic, "p_value": kruskal.pvalue},
            "diagnostics": {"normality_by_group": {label: _shapiro(values) for label, values in groups}, "levene": dict(zip(("statistic", "p_value"), stats.levene(*arrays, center="median")))},
            "excluded_count": len(data) - len(subset),
            "exclusions": [{"reason": "評価項目または群が欠測・数値変換不可", "count": len(data) - len(subset)}],
            "assumptions": ["対象者間が独立している", "各群の分布が概ね正規で、分散が大きく異ならない"],
            "caveats": ["全体差の検定です。どの群間に差があるかは、多重比較を計画して別途確認してください。"],
        }

    def _correlation(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        x, y = params["outcome"], params["second"]
        subset, excluded = _clean_numeric(data, [x, y])
        if len(subset) < 4:
            raise ValueError("相関分析には完全な組が4件以上必要です。")
        pearson = stats.pearsonr(subset[x], subset[y])
        spearman = stats.spearmanr(subset[x], subset[y])
        r = float(pearson.statistic)
        if abs(r) < 1:
            z = np.arctanh(r)
            margin = stats.norm.ppf(0.975) / math.sqrt(len(subset) - 3)
            ci = [np.tanh(z - margin), np.tanh(z + margin)]
        else:
            ci = [r, r]
        return {
            "n_analyzed": len(subset),
            "effect": {"name": "Pearsonの相関係数", "estimate": r, "ci95": ci},
            "p_value": pearson.pvalue,
            "sensitivity_analysis": {"method": "Spearmanの順位相関", "estimate": spearman.statistic, "p_value": spearman.pvalue},
            "excluded_count": excluded,
            "exclusions": [{"reason": "いずれかの変数が欠測・数値変換不可", "count": excluded}],
            "assumptions": ["Pearson相関では2変数の関係が直線的で、強い外れ値がない"],
            "caveats": ["相関は因果関係を示しません。散布図で直線性と外れ値を確認してください。"],
        }

    def _linear_regression(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        outcome = params["outcome"]
        predictors = list(params.get("predictors") or [])
        if not predictors:
            raise ValueError("説明変数を1つ以上指定してください。")
        columns = [outcome, *predictors]
        subset, excluded = _clean_numeric(data, columns)
        n, p = len(subset), len(predictors) + 1
        if n <= p + 1:
            raise ValueError("係数と誤差を推定するための解析対象数が不足しています。")
        y = subset[outcome].to_numpy(float)
        x = np.column_stack([np.ones(n), subset[predictors].to_numpy(float)])
        if np.linalg.matrix_rank(x) < p:
            raise ValueError("説明変数が完全に重複しており、回帰係数を推定できません。")
        beta = np.linalg.lstsq(x, y, rcond=None)[0]
        fitted = x @ beta
        residual = y - fitted
        df = n - p
        rss = float(residual @ residual)
        sigma2 = rss / df
        covariance = sigma2 * np.linalg.inv(x.T @ x)
        se = np.sqrt(np.diag(covariance))
        t_values = beta / se
        p_values = 2 * stats.t.sf(np.abs(t_values), df)
        critical = stats.t.ppf(0.975, df)
        names = ["切片", *predictors]
        coefficients = [
            {"term": name, "estimate": beta[i], "se": se[i], "ci95": [beta[i] - critical * se[i], beta[i] + critical * se[i]], "p_value": p_values[i]}
            for i, name in enumerate(names)
        ]
        tss = float(((y - y.mean()) ** 2).sum())
        r2 = 1 - rss / tss if tss else None
        return {
            "n_analyzed": n,
            "coefficients": coefficients,
            "r_squared": r2,
            "adjusted_r_squared": 1 - (1 - r2) * (n - 1) / df if r2 is not None else None,
            "residual_sd": math.sqrt(sigma2),
            "excluded_count": excluded,
            "exclusions": [{"reason": "使用変数の欠測または数値変換不可", "count": excluded}],
            "assumptions": ["線形性", "残差の独立性", "残差分散の均一性", "推論では残差の正規性", "強い多重共線性がない"],
            "diagnostics": {"residual_normality": _shapiro(residual), "condition_number": np.linalg.cond(x)},
            "caveats": ["カテゴリ変数は事前に適切なダミー変数へ変換してください。"],
        }

    def _logistic_regression(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        outcome = params["outcome"]
        predictors = list(params.get("predictors") or [])
        if not predictors:
            raise ValueError("説明変数を1つ以上指定してください。")
        subset, excluded = _clean_numeric(data, [outcome, *predictors])
        y = subset[outcome].to_numpy(float)
        levels = np.unique(y)
        if not np.array_equal(levels, [0, 1]) and not (len(levels) == 2 and set(levels) == {0.0, 1.0}):
            raise ValueError("ロジスティック回帰の目的変数は0と1で入力してください。")
        n = len(subset)
        x = np.column_stack([np.ones(n), subset[predictors].to_numpy(float)])
        p = x.shape[1]
        if n <= p + 2 or min(int(y.sum()), int((1 - y).sum())) < 2:
            raise ValueError("事象あり・なしの件数または全体数が不足しています。")
        if np.linalg.matrix_rank(x) < p:
            raise ValueError("説明変数が完全に重複しています。")
        beta = np.zeros(p)
        converged = False
        for iteration in range(100):
            eta = np.clip(x @ beta, -30, 30)
            probability = 1 / (1 + np.exp(-eta))
            weights = np.clip(probability * (1 - probability), 1e-9, None)
            hessian = x.T @ (x * weights[:, None])
            gradient = x.T @ (y - probability)
            try:
                step = np.linalg.solve(hessian, gradient)
            except np.linalg.LinAlgError as exc:
                raise ValueError("完全分離または強い共線性のため係数を推定できません。") from exc
            beta_new = beta + step
            if np.max(np.abs(step)) < 1e-8:
                beta = beta_new
                converged = True
                break
            beta = beta_new
        eta = np.clip(x @ beta, -30, 30)
        probability = 1 / (1 + np.exp(-eta))
        weights = np.clip(probability * (1 - probability), 1e-9, None)
        covariance = np.linalg.inv(x.T @ (x * weights[:, None]))
        se = np.sqrt(np.diag(covariance))
        z_values = beta / se
        p_values = 2 * stats.norm.sf(np.abs(z_values))
        names = ["切片", *predictors]
        coefficients = [
            {
                "term": name,
                "log_odds": beta[i],
                "odds_ratio": math.exp(float(np.clip(beta[i], -700, 700))),
                "se": se[i],
                "ci95": [math.exp(float(np.clip(beta[i] - 1.96 * se[i], -700, 700))), math.exp(float(np.clip(beta[i] + 1.96 * se[i], -700, 700)))],
                "p_value": p_values[i],
            }
            for i, name in enumerate(names)
        ]
        eps = 1e-12
        log_likelihood = float(np.sum(y * np.log(probability + eps) + (1 - y) * np.log(1 - probability + eps)))
        null_p = float(y.mean())
        null_ll = float(np.sum(y * np.log(null_p + eps) + (1 - y) * np.log(1 - null_p + eps)))
        warnings = []
        if not converged or np.max(np.abs(beta)) > 10:
            warnings.append("収束不良または完全分離の疑いがあります。係数をそのまま解釈しないでください。")
        return {
            "n_analyzed": n,
            "event_count": int(y.sum()),
            "coefficients": coefficients,
            "converged": converged,
            "iterations": iteration + 1,
            "mcfadden_pseudo_r2": 1 - log_likelihood / null_ll if null_ll else None,
            "excluded_count": excluded,
            "exclusions": [{"reason": "使用変数の欠測または数値変換不可", "count": excluded}],
            "assumptions": ["対象者間が独立している", "連続説明変数と対数オッズの関係が直線的", "強い多重共線性・完全分離がない"],
            "diagnostics": {"condition_number": np.linalg.cond(x), "converged": converged},
            "warnings": warnings,
            "caveats": ["カテゴリ説明変数は事前に適切なダミー変数へ変換してください。"],
        }

    @staticmethod
    def _km_curve(duration: np.ndarray, event: np.ndarray) -> dict[str, Any]:
        event_times = np.sort(np.unique(duration[event == 1]))
        survival = 1.0
        variance_sum = 0.0
        rows = []
        for time in event_times:
            at_risk = int(np.sum(duration >= time))
            events = int(np.sum((duration == time) & (event == 1)))
            censored = int(np.sum((duration == time) & (event == 0)))
            survival *= 1 - events / at_risk
            if at_risk > events and events > 0:
                variance_sum += events / (at_risk * (at_risk - events))
            se = survival * math.sqrt(variance_sum)
            rows.append({"time": time, "at_risk": at_risk, "events": events, "censored": censored, "survival": survival, "ci95": [max(0, survival - 1.96 * se), min(1, survival + 1.96 * se)]})
        median = next((row["time"] for row in rows if row["survival"] <= 0.5), None)
        return {"median_survival": median, "curve": rows}

    @staticmethod
    def _logrank(duration: np.ndarray, event: np.ndarray, group: np.ndarray) -> dict[str, Any]:
        levels = np.unique(group)
        if len(levels) != 2:
            return {"note": "ログランク検定は現在2群の場合のみ計算します。"}
        observed = expected = variance = 0.0
        for time in np.sort(np.unique(duration[event == 1])):
            risk = duration >= time
            at_risk = int(risk.sum())
            at_risk_1 = int((risk & (group == levels[0])).sum())
            events = int(((duration == time) & (event == 1)).sum())
            events_1 = int(((duration == time) & (event == 1) & (group == levels[0])).sum())
            if at_risk <= 1:
                continue
            observed += events_1
            expected += events * at_risk_1 / at_risk
            variance += events * (at_risk - events) * at_risk_1 * (at_risk - at_risk_1) / (at_risk**2 * (at_risk - 1))
        statistic = (observed - expected) ** 2 / variance if variance > 0 else None
        return {"groups": [str(x) for x in levels], "chi_square": statistic, "p_value": stats.chi2.sf(statistic, 1) if statistic is not None else None}

    def _kaplan_meier(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        duration, event = params["outcome"], params["event"]
        group = params.get("group")
        columns = [duration, event] + ([group] if group else [])
        subset = data[columns].copy()
        subset[duration] = pd.to_numeric(subset[duration], errors="coerce")
        subset[event] = pd.to_numeric(subset[event], errors="coerce")
        subset = subset.dropna()
        if not set(subset[event].unique()).issubset({0, 1}):
            raise ValueError("事象変数は0（打ち切り）と1（事象発生）で入力してください。")
        if (subset[duration] < 0).any() or len(subset) < 2:
            raise ValueError("追跡時間は0以上で、解析対象が2件以上必要です。")
        curves = {}
        if group:
            for level, frame in subset.groupby(group, sort=False):
                curves[str(level)] = self._km_curve(frame[duration].to_numpy(float), frame[event].to_numpy(int))
            comparison = self._logrank(subset[duration].to_numpy(float), subset[event].to_numpy(int), subset[group].to_numpy())
        else:
            curves["全体"] = self._km_curve(subset[duration].to_numpy(float), subset[event].to_numpy(int))
            comparison = None
        return {
            "n_analyzed": len(subset),
            "event_count": int(subset[event].sum()),
            "curves": curves,
            "logrank_test": comparison,
            "excluded_count": len(data) - len(subset),
            "exclusions": [{"reason": "追跡時間・事象・群の欠測または形式不一致", "count": len(data) - len(subset)}],
            "assumptions": ["打ち切りが予後と独立である", "登録時期によらず生存確率が比較可能である"],
            "caveats": ["単純な群間比較であり、背景因子による交絡は調整していません。"],
        }

    def _cox(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        duration, event = params["outcome"], params["event"]
        predictors = list(params.get("predictors") or [])
        if not predictors:
            raise ValueError("Coxモデルの説明変数を1つ以上指定してください。")
        subset, excluded = _clean_numeric(data, [duration, event, *predictors])
        times = subset[duration].to_numpy(float)
        events = subset[event].to_numpy(int)
        if not set(np.unique(events)).issubset({0, 1}) or np.any(times < 0):
            raise ValueError("追跡時間は0以上、事象変数は0/1で入力してください。")
        if events.sum() <= len(predictors) + 1:
            raise ValueError("事象数が説明変数数に対して不足しています。")
        x = subset[predictors].to_numpy(float)
        if np.linalg.matrix_rank(x) < x.shape[1]:
            raise ValueError("説明変数に完全な重複があります。")
        beta = np.zeros(x.shape[1])
        event_times = np.sort(np.unique(times[events == 1]))
        converged = False
        log_likelihood = None
        for iteration in range(100):
            eta = np.clip(x @ beta, -30, 30)
            risk_score = np.exp(eta)
            gradient = np.zeros_like(beta)
            hessian = np.zeros((len(beta), len(beta)))
            log_likelihood = 0.0
            for time in event_times:
                event_mask = (times == time) & (events == 1)
                risk_mask = times >= time
                d = int(event_mask.sum())
                risk_weights = risk_score[risk_mask]
                risk_x = x[risk_mask]
                denominator = risk_weights.sum()
                weighted_mean = (risk_weights[:, None] * risk_x).sum(axis=0) / denominator
                second = np.einsum("i,ij,ik->jk", risk_weights, risk_x, risk_x) / denominator
                log_likelihood += float((x[event_mask] @ beta).sum() - d * math.log(denominator))
                gradient += x[event_mask].sum(axis=0) - d * weighted_mean
                hessian -= d * (second - np.outer(weighted_mean, weighted_mean))
            try:
                step = np.linalg.solve(-hessian, gradient)
            except np.linalg.LinAlgError as exc:
                raise ValueError("Coxモデルの推定行列が特異です。説明変数を確認してください。") from exc
            beta_new = beta + step
            if np.max(np.abs(step)) < 1e-8:
                beta = beta_new
                converged = True
                break
            beta = beta_new
        covariance = np.linalg.inv(-hessian)
        se = np.sqrt(np.diag(covariance))
        z_values = beta / se
        p_values = 2 * stats.norm.sf(np.abs(z_values))
        coefficients = [
            {"term": name, "log_hazard": beta[i], "hazard_ratio": math.exp(float(np.clip(beta[i], -700, 700))), "se": se[i], "ci95": [math.exp(float(np.clip(beta[i] - 1.96 * se[i], -700, 700))), math.exp(float(np.clip(beta[i] + 1.96 * se[i], -700, 700)))], "p_value": p_values[i]}
            for i, name in enumerate(predictors)
        ]
        warnings = [] if converged else ["100回以内に収束しませんでした。結果を使用しないでください。"]
        return {
            "n_analyzed": len(subset),
            "event_count": int(events.sum()),
            "coefficients": coefficients,
            "ties_method": "Breslow",
            "converged": converged,
            "iterations": iteration + 1,
            "log_partial_likelihood": log_likelihood,
            "excluded_count": excluded,
            "exclusions": [{"reason": "使用変数の欠測または数値変換不可", "count": excluded}],
            "assumptions": ["比例ハザード性", "打ち切りが予後と独立", "連続変数と対数ハザードの関係が適切"],
            "diagnostics": {"converged": converged, "condition_number": np.linalg.cond(x)},
            "warnings": warnings,
            "caveats": ["MVPでは比例ハザード性の形式的検定を自動実施しません。時間依存効果を統計家と確認してください。"],
        }

    def _baseline_table(self, data: pd.DataFrame, params: dict[str, Any]) -> dict[str, Any]:
        group = params.get("group")
        variables = list(params.get("variables") or [])
        if not variables:
            raise ValueError("背景表に含める変数を指定してください。")
        if group and group not in data.columns:
            raise ValueError("群変数が見つかりません。")
        levels = [value for value in pd.unique(data[group].dropna())] if group else ["全体"]

        def group_mask(level: Any) -> pd.Series:
            if group:
                return data[group] == level
            return pd.Series(True, index=data.index)

        rows = []
        for variable in variables:
            if variable not in data.columns:
                raise ValueError(f"列「{variable}」が見つかりません。")
            series = data[variable]
            numeric = pd.to_numeric(series, errors="coerce")
            convertible = numeric.notna().sum() / max(series.notna().sum(), 1) >= 0.95
            if convertible:
                summaries = {}
                for level in levels:
                    values = numeric[group_mask(level)].dropna()
                    summaries[str(level)] = {"n": len(values), "mean": values.mean(), "sd": values.std(ddof=1), "median": values.median(), "q1": values.quantile(0.25), "q3": values.quantile(0.75)}
                smd = None
                if group and len(levels) == 2:
                    a = numeric[group_mask(levels[0])].dropna()
                    b = numeric[group_mask(levels[1])].dropna()
                    pooled = math.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2) if len(a) > 1 and len(b) > 1 else 0
                    smd = (a.mean() - b.mean()) / pooled if pooled else None
                rows.append({"variable": variable, "type": "continuous", "groups": summaries, "standardized_mean_difference": smd})
            else:
                grouping = data[group] if group else pd.Series("全体", index=data.index)
                table = pd.crosstab(grouping, series, dropna=False)
                summaries = {str(level): {str(category): {"count": int(table.loc[level, category]), "percent": float(table.loc[level, category] / table.loc[level].sum() * 100)} for category in table.columns} for level in table.index}
                rows.append({"variable": variable, "type": "categorical", "groups": summaries})
        return {
            "n_analyzed": int(data[group].notna().sum()) if group else int(len(data)),
            "group_counts": (
                {str(key): int(value) for key, value in data[group].value_counts(dropna=False).items()}
                if group
                else {"全体": int(len(data))}
            ),
            "rows": rows,
            "missing_handling": "変数ごとに欠測を除いて要約（available-case）",
            "caveats": ["患者背景表のP値による群比較は推奨せず、差の大きさと標準化差を重視してください。"],
        }
