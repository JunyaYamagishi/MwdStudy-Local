from __future__ import annotations

import math
from typing import Any, Callable

from scipy import stats


class SampleSizeEngine:
    library_label = "SciPy（非心t分布・正規分布）"

    @staticmethod
    def _inflate_dropout(analysis_n: int, dropout_rate: float) -> int:
        if not 0 <= dropout_rate < 1:
            raise ValueError("脱落率は0以上1未満で入力してください。")
        return math.ceil(analysis_n / (1 - dropout_rate))

    @staticmethod
    def _first_n_with_power(power_function: Callable[[int], float], target: float) -> int:
        if not 0 < target < 1:
            raise ValueError("検出力は0より大きく1未満で入力してください。")
        for n in range(2, 100_001):
            if power_function(n) >= target:
                return n
        raise ValueError("必要症例数が100,000/群を超えました。仮定を確認してください。")

    def two_sample_means(
        self,
        difference: float,
        standard_deviation: float,
        alpha: float = 0.05,
        power: float = 0.8,
        dropout_rate: float = 0.0,
        sensitivity_differences: list[float] | None = None,
    ) -> dict[str, Any]:
        if difference <= 0 or standard_deviation <= 0:
            raise ValueError("群間差と標準偏差は0より大きい値を入力してください。")
        if not 0 < alpha < 1:
            raise ValueError("有意水準は0より大きく1未満で入力してください。")
        effect_size = difference / standard_deviation

        def achieved(n_per_group: int, d: float = effect_size) -> float:
            df = 2 * n_per_group - 2
            critical = stats.t.ppf(1 - alpha / 2, df)
            ncp = d * math.sqrt(n_per_group / 2)
            return float(stats.nct.cdf(-critical, df, ncp) + stats.nct.sf(critical, df, ncp))

        n_per_group = self._first_n_with_power(achieved, power)
        analysis_total = n_per_group * 2
        final_per_group = self._inflate_dropout(n_per_group, dropout_rate)
        final_total = final_per_group * 2
        sensitivity = []
        for candidate in sensitivity_differences or [difference * 0.8, difference, difference * 1.2]:
            if candidate <= 0:
                continue
            candidate_d = candidate / standard_deviation
            candidate_n = self._first_n_with_power(lambda n, d=candidate_d: achieved(n, d), power)
            sensitivity.append(
                {
                    "difference": round(candidate, 6),
                    "effect_size": round(candidate_d, 6),
                    "analysis_n_per_group": candidate_n,
                    "analysis_total": candidate_n * 2,
                    "final_registration_n_per_group": self._inflate_dropout(candidate_n, dropout_rate),
                    "final_registration_total": self._inflate_dropout(candidate_n, dropout_rate) * 2,
                }
            )
        code = self._two_means_r_code(
            difference, standard_deviation, alpha, power, dropout_rate
        )
        return {
            "method": "独立した2群の平均値差（両側・等割付・非心t分布）",
            "inputs": {
                "difference": difference,
                "standard_deviation": standard_deviation,
                "alpha": alpha,
                "power": power,
                "dropout_rate": dropout_rate,
                "allocation": "1:1",
            },
            "effect_size": effect_size,
            "alpha": alpha,
            "power": power,
            "analysis_n_per_group": n_per_group,
            "analysis_n_total": analysis_total,
            "dropout_rate": dropout_rate,
            "final_registration_n_per_group": final_per_group,
            "final_registration_total": final_total,
            "rounding": "解析必要数と脱落調整後の登録数を各群で切り上げ、1:1割付を保って合計",
            "library": self.library_label,
            "reproduction_library": "R base stats（非心t分布）",
            "code_language": "R",
            "achieved_power": achieved(n_per_group),
            "sensitivity_analysis": sensitivity,
            "assumptions": [
                "2群は互いに独立している",
                "連続値が各群で概ね正規分布に従う",
                "2群の標準偏差が共通である",
                "両側検定で群の割付比は1:1である",
            ],
            "code": code,
        }

    def paired_means(
        self,
        mean_difference: float,
        sd_difference: float,
        alpha: float = 0.05,
        power: float = 0.8,
        dropout_rate: float = 0.0,
    ) -> dict[str, Any]:
        if mean_difference <= 0 or sd_difference <= 0:
            raise ValueError("平均変化量と差の標準偏差は0より大きい値を入力してください。")
        d = mean_difference / sd_difference

        def achieved(n: int) -> float:
            df = n - 1
            critical = stats.t.ppf(1 - alpha / 2, df)
            ncp = d * math.sqrt(n)
            return float(stats.nct.cdf(-critical, df, ncp) + stats.nct.sf(critical, df, ncp))

        n = self._first_n_with_power(achieved, power)
        final_n = self._inflate_dropout(n, dropout_rate)
        code = self._paired_means_r_code(
            mean_difference, sd_difference, alpha, power, dropout_rate
        )
        return {
            "method": "対応のある平均値差（両側・非心t分布）",
            "inputs": {
                "mean_difference": mean_difference,
                "sd_difference": sd_difference,
                "alpha": alpha,
                "power": power,
                "dropout_rate": dropout_rate,
            },
            "effect_size": d,
            "alpha": alpha,
            "power": power,
            "analysis_n_total": n,
            "final_registration_total": final_n,
            "rounding": "必要数と脱落調整後の必要数を整数へ切り上げ",
            "library": self.library_label,
            "reproduction_library": "R base stats（非心t分布）",
            "code_language": "R",
            "achieved_power": achieved(n),
            "assumptions": [
                "同じ対象者の2つの測定値が正しく対応づけられている",
                "対象者内の差が概ね正規分布に従う",
                "両側検定である",
            ],
            "code": code,
        }

    def two_proportions(
        self,
        proportion_1: float,
        proportion_2: float,
        alpha: float = 0.05,
        power: float = 0.8,
        dropout_rate: float = 0.0,
    ) -> dict[str, Any]:
        if not (0 < proportion_1 < 1 and 0 < proportion_2 < 1):
            raise ValueError("2群の割合は0より大きく1未満で入力してください。")
        if proportion_1 == proportion_2:
            raise ValueError("2群の割合に差がない仮定では症例数を計算できません。")
        z_alpha = stats.norm.ppf(1 - alpha / 2)
        z_power = stats.norm.ppf(power)
        pooled = (proportion_1 + proportion_2) / 2
        numerator = (
            z_alpha * math.sqrt(2 * pooled * (1 - pooled))
            + z_power
            * math.sqrt(
                proportion_1 * (1 - proportion_1) + proportion_2 * (1 - proportion_2)
            )
        ) ** 2
        n_group = math.ceil(numerator / (proportion_1 - proportion_2) ** 2)
        analysis_total = 2 * n_group
        final_per_group = self._inflate_dropout(n_group, dropout_rate)
        final_total = final_per_group * 2
        code = self._two_proportions_r_code(
            proportion_1, proportion_2, alpha, power, dropout_rate
        )
        return {
            "method": "独立した2群の割合差（両側・等割付・正規近似）",
            "inputs": {
                "proportion_1": proportion_1,
                "proportion_2": proportion_2,
                "alpha": alpha,
                "power": power,
                "dropout_rate": dropout_rate,
                "allocation": "1:1",
            },
            "effect_size": abs(proportion_1 - proportion_2),
            "alpha": alpha,
            "power": power,
            "analysis_n_per_group": n_group,
            "analysis_n_total": analysis_total,
            "final_registration_n_per_group": final_per_group,
            "final_registration_total": final_total,
            "rounding": "解析必要数と脱落調整後の登録数を各群で切り上げ、1:1割付を保って合計",
            "library": self.library_label,
            "reproduction_library": "R base stats（正規近似）",
            "code_language": "R",
            "assumptions": [
                "2群は互いに独立している",
                "群の割付比は1:1である",
                "割合の差に正規近似を用いてよい標本数である",
                "両側検定である",
            ],
            "warning": "正規近似による計算です。割合が0または1に近い場合や小標本では統計家へ相談してください。",
            "code": code,
        }

    @staticmethod
    def _r_preamble(method: str) -> str:
        return (
            "# MedStudy Local: RStudio用・症例数設計の完全再現コード\n"
            f"# 計算方法: {method}\n"
            "# RStudioでこのファイル全体を実行してください。\n"
            "# 結果は画面表示に加え、sample_size_result.csvへ保存します。\n\n"
            "options(stringsAsFactors = FALSE, digits = 15)\n"
        )

    @classmethod
    def _two_means_r_code(
        cls,
        difference: float, sd: float, alpha: float, power: float, dropout_rate: float
    ) -> str:
        return cls._r_preamble("独立した2群の平均値差（両側・1:1割付）") + (
            f"difference <- {difference!r}\nstandard_deviation <- {sd!r}\n"
            f"alpha <- {alpha!r}\ntarget_power <- {power!r}\ndropout_rate <- {dropout_rate!r}\n"
            "stopifnot(difference > 0, standard_deviation > 0, alpha > 0, alpha < 1, "
            "target_power > 0, target_power < 1, dropout_rate >= 0, dropout_rate < 1)\n"
            "effect_size <- difference / standard_deviation\n"
            "achieved_power_for_n <- function(n_per_group) {\n"
            "  df <- 2 * n_per_group - 2\n"
            "  critical <- qt(1 - alpha / 2, df = df)\n"
            "  ncp <- effect_size * sqrt(n_per_group / 2)\n"
            "  pt(-critical, df = df, ncp = ncp) + "
            "(1 - pt(critical, df = df, ncp = ncp))\n}\n"
            "for (n_per_group in 2:100000) {\n"
            "  achieved_power <- achieved_power_for_n(n_per_group)\n"
            "  if (achieved_power >= target_power) break\n}\n"
            "analysis_total <- 2 * n_per_group\n"
            "final_registration_n_per_group <- ceiling(n_per_group / (1 - dropout_rate))\n"
            "final_registration_total <- 2 * final_registration_n_per_group\n"
            "sample_size_result <- data.frame(\n"
            "  effect_size = effect_size, alpha = alpha, target_power = target_power,\n"
            "  achieved_power = achieved_power, analysis_n_per_group = n_per_group,\n"
            "  analysis_n_total = analysis_total, dropout_rate = dropout_rate,\n"
            "  final_registration_n_per_group = final_registration_n_per_group,\n"
            "  final_registration_total = final_registration_total\n)\n"
            "print(sample_size_result)\n"
            "write.csv(sample_size_result, 'sample_size_result.csv', row.names = FALSE, fileEncoding = 'UTF-8')\n"
            "capture.output(sessionInfo(), file = 'R_sessionInfo.txt')\n"
        )

    @classmethod
    def _paired_means_r_code(
        cls,
        mean_difference: float,
        sd_difference: float,
        alpha: float,
        power: float,
        dropout_rate: float,
    ) -> str:
        return cls._r_preamble("対応のある平均値差（両側）") + (
            f"mean_difference <- {mean_difference!r}\nsd_difference <- {sd_difference!r}\n"
            f"alpha <- {alpha!r}\ntarget_power <- {power!r}\ndropout_rate <- {dropout_rate!r}\n"
            "stopifnot(mean_difference > 0, sd_difference > 0, alpha > 0, alpha < 1, "
            "target_power > 0, target_power < 1, dropout_rate >= 0, dropout_rate < 1)\n"
            "effect_size <- mean_difference / sd_difference\n"
            "achieved_power_for_n <- function(n) {\n"
            "  df <- n - 1\n  critical <- qt(1 - alpha / 2, df = df)\n"
            "  ncp <- effect_size * sqrt(n)\n"
            "  pt(-critical, df = df, ncp = ncp) + "
            "(1 - pt(critical, df = df, ncp = ncp))\n}\n"
            "for (analysis_n_total in 2:100000) {\n"
            "  achieved_power <- achieved_power_for_n(analysis_n_total)\n"
            "  if (achieved_power >= target_power) break\n}\n"
            "final_registration_total <- ceiling(analysis_n_total / (1 - dropout_rate))\n"
            "sample_size_result <- data.frame(\n"
            "  effect_size = effect_size, alpha = alpha, target_power = target_power,\n"
            "  achieved_power = achieved_power, analysis_n_total = analysis_n_total,\n"
            "  dropout_rate = dropout_rate, final_registration_total = final_registration_total\n)\n"
            "print(sample_size_result)\n"
            "write.csv(sample_size_result, 'sample_size_result.csv', row.names = FALSE, fileEncoding = 'UTF-8')\n"
            "capture.output(sessionInfo(), file = 'R_sessionInfo.txt')\n"
        )

    @classmethod
    def _two_proportions_r_code(
        cls,
        proportion_1: float,
        proportion_2: float,
        alpha: float,
        power: float,
        dropout_rate: float,
    ) -> str:
        return cls._r_preamble("独立した2群の割合差（両側・1:1割付・正規近似）") + (
            f"proportion_1 <- {proportion_1!r}\nproportion_2 <- {proportion_2!r}\n"
            f"alpha <- {alpha!r}\ntarget_power <- {power!r}\ndropout_rate <- {dropout_rate!r}\n"
            "stopifnot(proportion_1 > 0, proportion_1 < 1, proportion_2 > 0, proportion_2 < 1,\n"
            "  proportion_1 != proportion_2, alpha > 0, alpha < 1, target_power > 0,\n"
            "  target_power < 1, dropout_rate >= 0, dropout_rate < 1)\n"
            "pooled <- (proportion_1 + proportion_2) / 2\n"
            "z_alpha <- qnorm(1 - alpha / 2)\nz_power <- qnorm(target_power)\n"
            "numerator <- (z_alpha * sqrt(2 * pooled * (1 - pooled)) +\n"
            "  z_power * sqrt(proportion_1 * (1 - proportion_1) + "
            "proportion_2 * (1 - proportion_2)))^2\n"
            "analysis_n_per_group <- ceiling(numerator / (proportion_1 - proportion_2)^2)\n"
            "analysis_n_total <- 2 * analysis_n_per_group\n"
            "final_registration_n_per_group <- ceiling(analysis_n_per_group / (1 - dropout_rate))\n"
            "final_registration_total <- 2 * final_registration_n_per_group\n"
            "sample_size_result <- data.frame(\n"
            "  proportion_1 = proportion_1, proportion_2 = proportion_2, alpha = alpha,\n"
            "  target_power = target_power, analysis_n_per_group = analysis_n_per_group,\n"
            "  analysis_n_total = analysis_n_total, dropout_rate = dropout_rate,\n"
            "  final_registration_n_per_group = final_registration_n_per_group,\n"
            "  final_registration_total = final_registration_total\n)\n"
            "print(sample_size_result)\n"
            "write.csv(sample_size_result, 'sample_size_result.csv', row.names = FALSE, fileEncoding = 'UTF-8')\n"
            "capture.output(sessionInfo(), file = 'R_sessionInfo.txt')\n"
        )
