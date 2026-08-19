from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from medstats_local.engines.statistics import METHOD_LABELS


def _r_string(value: str) -> str:
    """Rでも解釈できる、UTF-8の二重引用符文字列を作る。"""
    return json.dumps(str(value), ensure_ascii=False)


def _r_value(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "c(" + ", ".join(_r_value(item) for item in value) + ")"
    return _r_string(str(value))


COMMON_HEADER = r'''# ================================================================
# MedStudy Local: RStudio用・スタンドアロン完全版解析コード
# 解析方法: __METHOD_LABEL__
#
# このスクリプトはMedStudy Local本体を呼び出しません。
# データ読込、解析対象の作成、統計計算、Table、Figure、実行環境の
# 保存までをRコードとして明示しています。
#
# 実行方法:
#   1. data_pathを必要に応じて修正します。
#   2. RStudioでこのファイル全体を実行します。
#   3. output_dirに結果が保存されます。
#
# 注意:
#   - 患者識別情報を含むファイルを共有しないでください。
#   - RとPythonの実装差により、末尾の丸めなどがわずかに異なる場合があります。
#   - 統計手法の研究目的への妥当性は、解析計画と別に確認してください。
# ================================================================

options(stringsAsFactors = FALSE, digits = 15)

method <- __METHOD_KEY__
method_label <- __METHOD_LABEL_VALUE__
data_path <- __DATA_PATH__
expected_sha256 <- __EXPECTED_SHA256__
output_dir <- file.path(dirname(data_path), paste0("MedStudy_R_output_", method))
dir.create(output_dir, recursive = TRUE, showWarnings = FALSE)

if (!file.exists(data_path)) {
  stop(paste0("入力ファイルが見つかりません: ", data_path))
}

# digestが取得済みなら、アプリが解析したファイルと同一かSHA-256で確認します。
if (nzchar(expected_sha256)) {
  if (requireNamespace("digest", quietly = TRUE)) {
    actual_sha256 <- digest::digest(file = data_path, algo = "sha256", serialize = FALSE)
    if (!identical(tolower(actual_sha256), tolower(expected_sha256))) {
      stop("入力ファイルのSHA-256が解析時と一致しません。元データが変更されていないか確認してください。")
    }
  } else {
    warning("パッケージdigestがないためSHA-256確認を省略しました。必要なら install.packages('digest') を別途実行してください。")
  }
}

__DATA_LOADER__

n_input <- nrow(data)
params <- __PARAMS__

require_columns <- function(data, columns) {
  missing_columns <- setdiff(columns, names(data))
  if (length(missing_columns) > 0) {
    stop(paste0("列が見つかりません: ", paste(missing_columns, collapse = ", ")))
  }
}

to_numeric <- function(x) {
  suppressWarnings(as.numeric(as.character(x)))
}

safe_shapiro <- function(x) {
  x <- as.numeric(x[is.finite(x)])
  if (length(x) < 3) {
    return(data.frame(n = length(x), statistic = NA_real_, p_value = NA_real_, note = "3件未満のため実行不可"))
  }
  note <- if (length(x) > 5000) "5,000件を超えるため先頭5,000件で実施" else ""
  tested <- head(x, 5000)
  test <- shapiro.test(tested)
  data.frame(n = length(x), statistic = unname(test$statistic), p_value = test$p.value, note = note)
}

write_result_table <- function(table, stem = "table_analysis_results") {
  csv_path <- file.path(output_dir, paste0(stem, ".csv"))
  write.csv(table, csv_path, row.names = FALSE, fileEncoding = "UTF-8")
  if (requireNamespace("writexl", quietly = TRUE)) {
    writexl::write_xlsx(table, file.path(output_dir, paste0(stem, ".xlsx")))
  } else {
    message("writexlがないためExcel出力を省略しました。CSVは作成済みです。")
  }
  invisible(csv_path)
}

finish_analysis <- function(result, result_table = NULL, table_stem = "table_analysis_results") {
  if (!is.null(result_table)) {
    write_result_table(result_table, table_stem)
  }
  saveRDS(result, file.path(output_dir, "analysis_result.rds"))
  dput(result, file = file.path(output_dir, "analysis_result_dput.R"))
  capture.output(print(result), file = file.path(output_dir, "analysis_result.txt"))
  capture.output(sessionInfo(), file = file.path(output_dir, "R_sessionInfo.txt"))
  writeLines(
    c(
      paste0("解析方法: ", method_label),
      paste0("入力件数: ", n_input),
      paste0("出力先: ", normalizePath(output_dir, winslash = "/", mustWork = FALSE))
    ),
    file.path(output_dir, "README_results.txt")
  )
  message(paste0("解析が完了しました。出力先: ", normalizePath(output_dir, winslash = "/", mustWork = FALSE)))
  invisible(result)
}

__ANALYSIS_BODY__
'''


ANALYSIS_BODIES: dict[str, str] = {
    "paired_continuous": r'''# ---- 対応のある連続値比較 ----
measurement_1 <- params$outcome
measurement_2 <- params$second
require_columns(data, c(measurement_1, measurement_2))

x_all <- to_numeric(data[[measurement_1]])
y_all <- to_numeric(data[[measurement_2]])
keep <- complete.cases(x_all, y_all)
x <- x_all[keep]
y <- y_all[keep]
if (length(x) < 2) stop("対応のある完全な組が2件以上必要です。")

difference <- y - x
paired_test <- t.test(y, x, paired = TRUE, conf.level = 0.95)
sd_difference <- sd(difference)
cohens_dz <- if (is.finite(sd_difference) && sd_difference > 0) mean(difference) / sd_difference else NA_real_
normality <- safe_shapiro(difference)

result_table <- data.frame(
  解析方法 = "対応のあるt検定",
  測定1 = measurement_1,
  測定2 = measurement_2,
  解析対象数 = length(difference),
  除外数 = n_input - length(difference),
  平均変化 = mean(difference),
  CI95下限 = paired_test$conf.int[1],
  CI95上限 = paired_test$conf.int[2],
  t値 = unname(paired_test$statistic),
  自由度 = unname(paired_test$parameter),
  P値 = paired_test$p.value,
  Cohens_dz = cohens_dz,
  差のShapiro_P値 = normality$p_value
)

png(file.path(output_dir, "figure_scatter.png"), width = 1800, height = 1400, res = 200)
plot(x, y, xlab = measurement_1, ylab = measurement_2,
     main = "対応する2測定の散布図", pch = 19, col = "#315E8A")
abline(a = 0, b = 1, col = "#C35B33", lwd = 2)
grid()
dev.off()

result <- list(
  method = method_label,
  n_input = n_input,
  n_analyzed = length(difference),
  excluded_count = n_input - length(difference),
  exclusion_reason = "いずれかの測定が欠測または数値変換不可",
  mean_change = mean(difference),
  confidence_interval_95 = unname(paired_test$conf.int),
  p_value = paired_test$p.value,
  test_statistic = unname(paired_test$statistic),
  degrees_of_freedom = unname(paired_test$parameter),
  cohens_dz = cohens_dz,
  difference_normality = normality,
  assumptions = c("組の間は独立している", "差の分布が概ね正規分布である"),
  missing_handling = "2測定のいずれかが欠測した組を除く完全ケース解析"
)
finish_analysis(result, result_table)
''',
    "two_group_continuous": r'''# ---- 独立した2群の連続値比較 ----
outcome <- params$outcome
group <- params$group
require_columns(data, c(outcome, group))
y_all <- to_numeric(data[[outcome]])
g_all <- data[[group]]
keep <- complete.cases(y_all, g_all)
y <- y_all[keep]
g <- factor(g_all[keep], levels = unique(g_all[keep]))
if (nlevels(g) != 2) stop("群変数は欠測を除いてちょうど2種類必要です。")
split_y <- split(y, g)
if (min(lengths(split_y)) < 2) stop("各群に少なくとも2件の数値が必要です。")

welch <- t.test(y ~ g, var.equal = FALSE, conf.level = 0.95)
mean_difference <- mean(split_y[[1]]) - mean(split_y[[2]])
pooled_sd <- sqrt(((length(split_y[[1]]) - 1) * var(split_y[[1]]) +
                   (length(split_y[[2]]) - 1) * var(split_y[[2]])) /
                  (length(y) - 2))
cohens_d <- if (pooled_sd > 0) mean_difference / pooled_sd else NA_real_
mann_whitney <- wilcox.test(split_y[[1]], split_y[[2]], exact = FALSE)
deviation <- abs(y - ave(y, g, FUN = median))
levene_model <- anova(lm(deviation ~ g))

group_table <- do.call(rbind, lapply(seq_along(split_y), function(i) {
  values <- split_y[[i]]
  data.frame(群 = names(split_y)[i], N = length(values), 平均 = mean(values),
             標準偏差 = sd(values), 中央値 = median(values))
}))
effect_row <- data.frame(
  群 = paste0(names(split_y)[1], " - ", names(split_y)[2]), N = length(y),
  平均 = mean_difference, 標準偏差 = NA_real_, 中央値 = NA_real_
)
result_table <- rbind(group_table, effect_row)

png(file.path(output_dir, "figure_group_boxplot.png"), width = 1800, height = 1400, res = 200)
boxplot(y ~ g, xlab = group, ylab = outcome, main = "群別ボックスプロット", col = "#BFD7EA")
stripchart(y ~ g, vertical = TRUE, method = "jitter", add = TRUE, pch = 19, col = "#315E8A80")
dev.off()

result <- list(
  method = method_label, n_input = n_input, n_analyzed = length(y),
  excluded_count = n_input - length(y), group_summaries = group_table,
  mean_difference = mean_difference, confidence_interval_95 = unname(welch$conf.int),
  p_value = welch$p.value, test_statistic = unname(welch$statistic),
  degrees_of_freedom = unname(welch$parameter), cohens_d = cohens_d,
  mann_whitney_p_value = mann_whitney$p.value,
  normality_by_group = lapply(split_y, safe_shapiro),
  levene_median_p_value = levene_model$`Pr(>F)`[1],
  assumptions = c("対象者間が独立している", "各群の分布が極端に歪んでいない"),
  missing_handling = "評価項目または群が欠測した行を除く完全ケース解析"
)
finish_analysis(result, result_table)
''',
    "correlation": r'''# ---- 相関分析 ----
x_name <- params$outcome
y_name <- params$second
require_columns(data, c(x_name, y_name))
x_all <- to_numeric(data[[x_name]])
y_all <- to_numeric(data[[y_name]])
keep <- complete.cases(x_all, y_all)
x <- x_all[keep]
y <- y_all[keep]
if (length(x) < 4) stop("相関分析には完全な組が4件以上必要です。")

pearson <- cor.test(x, y, method = "pearson", conf.level = 0.95)
spearman <- suppressWarnings(cor.test(x, y, method = "spearman", exact = FALSE))
result_table <- data.frame(
  方法 = c("Pearsonの相関係数", "Spearmanの順位相関係数"),
  推定値 = c(unname(pearson$estimate), unname(spearman$estimate)),
  CI95下限 = c(pearson$conf.int[1], NA_real_),
  CI95上限 = c(pearson$conf.int[2], NA_real_),
  P値 = c(pearson$p.value, spearman$p.value),
  N = length(x)
)

png(file.path(output_dir, "figure_scatter.png"), width = 1800, height = 1400, res = 200)
plot(x, y, xlab = x_name, ylab = y_name, main = "相関の散布図", pch = 19, col = "#315E8A")
abline(lm(y ~ x), col = "#C35B33", lwd = 2)
grid()
dev.off()

result <- list(
  method = method_label, n_input = n_input, n_analyzed = length(x),
  excluded_count = n_input - length(x), pearson_r = unname(pearson$estimate),
  pearson_ci95 = unname(pearson$conf.int), pearson_p_value = pearson$p.value,
  spearman_rho = unname(spearman$estimate), spearman_p_value = spearman$p.value,
  assumptions = c("Pearson相関では関係が直線的で、強い外れ値がない"),
  caveat = "相関は因果関係を示しません。",
  missing_handling = "いずれかの変数が欠測した組を除く完全ケース解析"
)
finish_analysis(result, result_table)
''',
    "normality": r'''# ---- 正規性・分布の確認 ----
variable <- params$outcome
require_columns(data, variable)
values_all <- to_numeric(data[[variable]])
values <- values_all[is.finite(values_all)]
if (length(values) < 3) stop("正規性の確認には欠測でない数値が3件以上必要です。")
normality <- safe_shapiro(values)
n <- length(values)
centered <- values - mean(values)
m2 <- mean(centered^2)
m3 <- mean(centered^3)
m4 <- mean(centered^4)
skewness <- if (n > 2 && m2 > 0) sqrt(n * (n - 1)) / (n - 2) * m3 / (m2^(3 / 2)) else NA_real_
kurtosis_excess <- if (n > 3 && m2 > 0) {
  ((n - 1) / ((n - 2) * (n - 3))) * ((n + 1) * (m4 / m2^2 - 3) + 6)
} else NA_real_

result_table <- data.frame(
  変数 = variable, N = n, 除外数 = n_input - n,
  Shapiro_W = normality$statistic, Shapiro_P値 = normality$p_value,
  歪度 = skewness, 過剰尖度 = kurtosis_excess
)
png(file.path(output_dir, "figure_distribution.png"), width = 1800, height = 1400, res = 200)
par(mfrow = c(1, 2))
hist(values, breaks = "FD", main = paste0(variable, "の分布"), xlab = variable, col = "#BFD7EA", border = "white")
qqnorm(values, main = "Q-Qプロット", pch = 19, col = "#315E8A")
qqline(values, col = "#C35B33", lwd = 2)
dev.off()
result <- list(
  method = method_label, n_input = n_input, n_analyzed = n,
  excluded_count = n_input - n, shapiro_wilk = normality,
  skewness = skewness, kurtosis_excess = kurtosis_excess,
  caveat = "正規性はP値だけで断定せず、図と標本数を合わせて判断します。"
)
finish_analysis(result, result_table)
''',
    "missing": r'''# ---- 欠測値の集計 ----
variables <- params$variables
if (length(variables) == 0) variables <- names(data)
require_columns(data, variables)
missing_count <- vapply(data[variables], function(x) sum(is.na(x)), integer(1))
result_table <- data.frame(
  変数 = variables,
  欠測数 = unname(missing_count),
  欠測率 = if (n_input > 0) unname(missing_count) / n_input else 0
)
complete_case_count <- sum(complete.cases(data[variables]))
result <- list(
  method = method_label, n_input = n_input, n_analyzed = n_input,
  complete_case_count = complete_case_count, table = result_table,
  missing_handling = "集計のみ。欠測値の補完や除外は実施していません。",
  caveat = "欠測理由と群間差を確認し、単純除外による偏りを検討します。"
)
finish_analysis(result, result_table)
''',
    "descriptive": r'''# ---- 記述統計 ----
variables <- params$variables
if (length(variables) == 0) variables <- names(data)
require_columns(data, variables)
rows <- list()
for (variable in variables) {
  original <- data[[variable]]
  numeric_values <- to_numeric(original)
  nonmissing <- sum(!is.na(original))
  convertible_rate <- sum(!is.na(numeric_values)) / max(nonmissing, 1)
  if (is.numeric(original) || convertible_rate >= 0.95) {
    valid <- numeric_values[is.finite(numeric_values)]
    rows[[length(rows) + 1]] <- data.frame(
      変数 = variable, 種類 = "連続値", カテゴリ = NA_character_,
      N = length(valid), 欠測 = n_input - length(valid),
      平均 = if (length(valid)) mean(valid) else NA_real_,
      標準偏差 = if (length(valid) > 1) sd(valid) else NA_real_,
      中央値 = if (length(valid)) median(valid) else NA_real_,
      第1四分位 = if (length(valid)) unname(quantile(valid, 0.25)) else NA_real_,
      第3四分位 = if (length(valid)) unname(quantile(valid, 0.75)) else NA_real_,
      最小 = if (length(valid)) min(valid) else NA_real_,
      最大 = if (length(valid)) max(valid) else NA_real_, 割合 = NA_real_
    )
  } else {
    displayed <- as.character(original)
    displayed[is.na(displayed)] <- "（欠測）"
    counts <- sort(table(displayed), decreasing = TRUE)
    suppress_values <- length(counts) > 30 && length(counts) / max(nonmissing, 1) >= 0.5
    if (suppress_values) {
      rows[[length(rows) + 1]] <- data.frame(
        変数 = variable, 種類 = "カテゴリ（値の列挙を抑制）", カテゴリ = NA_character_,
        N = nonmissing, 欠測 = sum(is.na(original)), 平均 = NA_real_, 標準偏差 = NA_real_,
        中央値 = NA_real_, 第1四分位 = NA_real_, 第3四分位 = NA_real_,
        最小 = NA_real_, 最大 = NA_real_, 割合 = NA_real_
      )
    } else {
      counts <- head(counts, 30)
      for (level in names(counts)) {
        rows[[length(rows) + 1]] <- data.frame(
          変数 = variable, 種類 = "カテゴリ", カテゴリ = level,
          N = unname(counts[[level]]), 欠測 = sum(is.na(original)),
          平均 = NA_real_, 標準偏差 = NA_real_, 中央値 = NA_real_,
          第1四分位 = NA_real_, 第3四分位 = NA_real_, 最小 = NA_real_, 最大 = NA_real_,
          割合 = unname(counts[[level]]) / n_input
        )
      }
    }
  }
}
result_table <- do.call(rbind, rows)
numeric_candidate <- variables[vapply(data[variables], function(x) sum(!is.na(to_numeric(x))) >= 2, logical(1))]
if (length(numeric_candidate) > 0) {
  plot_values <- to_numeric(data[[numeric_candidate[1]]])
  plot_values <- plot_values[is.finite(plot_values)]
  png(file.path(output_dir, "figure_distribution.png"), width = 1800, height = 1400, res = 200)
  hist(plot_values, breaks = "FD", main = paste0(numeric_candidate[1], "の分布"),
       xlab = numeric_candidate[1], col = "#BFD7EA", border = "white")
  dev.off()
}
result <- list(method = method_label, n_input = n_input, n_analyzed = n_input,
               excluded_count = 0, summaries = result_table,
               caveat = "分布と外れ値をグラフでも確認して要約値を解釈します。")
finish_analysis(result, result_table)
''',
    "categorical": r'''# ---- カテゴリ変数の比較 ----
outcome <- params$outcome
group <- params$group
require_columns(data, c(outcome, group))
keep <- complete.cases(data[c(outcome, group)])
analysis_data <- data[keep, c(outcome, group), drop = FALSE]
contingency <- table(analysis_data[[group]], analysis_data[[outcome]])
if (nrow(contingency) < 2 || ncol(contingency) < 2) stop("両方の変数に2種類以上の値が必要です。")
chi <- suppressWarnings(chisq.test(contingency))
n <- sum(contingency)
cramers_v <- sqrt(unname(chi$statistic) / (n * max(1, min(dim(contingency)) - 1)))
result_table <- as.data.frame.matrix(contingency)
result_table <- cbind(群 = rownames(result_table), result_table)
rownames(result_table) <- NULL
fisher_result <- if (all(dim(contingency) == c(2, 2))) fisher.test(contingency) else NULL
result <- list(
  method = method_label, n_input = n_input, n_analyzed = nrow(analysis_data),
  excluded_count = n_input - nrow(analysis_data), contingency_table = contingency,
  chi_square = unname(chi$statistic), degrees_of_freedom = unname(chi$parameter),
  p_value = chi$p.value, cramers_v = cramers_v,
  expected_count_below_5 = sum(chi$expected < 5), minimum_expected_count = min(chi$expected),
  fisher_exact = if (is.null(fisher_result)) NULL else list(
    odds_ratio = unname(fisher_result$estimate), p_value = fisher_result$p.value
  ),
  assumptions = "各対象者は1セルだけに入り、対象者間は独立している",
  missing_handling = "いずれかの変数が欠測した行を除く完全ケース解析"
)
finish_analysis(result, result_table)
''',
    "multi_group": r'''# ---- 多群比較 ----
outcome <- params$outcome
group <- params$group
require_columns(data, c(outcome, group))
y_all <- to_numeric(data[[outcome]])
g_all <- data[[group]]
keep <- complete.cases(y_all, g_all)
y <- y_all[keep]
g <- factor(g_all[keep], levels = unique(g_all[keep]))
split_y <- split(y, g)
if (length(split_y) < 3 || min(lengths(split_y)) < 2) stop("3群以上かつ各群2件以上が必要です。")
anova_fit <- aov(y ~ g)
anova_table <- summary(anova_fit)[[1]]
kruskal <- kruskal.test(y ~ g)
ss_between <- anova_table$`Sum Sq`[1]
ss_total <- sum(anova_table$`Sum Sq`, na.rm = TRUE)
eta_squared <- if (ss_total > 0) ss_between / ss_total else NA_real_
deviation <- abs(y - ave(y, g, FUN = median))
levene_model <- anova(lm(deviation ~ g))
result_table <- do.call(rbind, lapply(seq_along(split_y), function(i) {
  values <- split_y[[i]]
  data.frame(群 = names(split_y)[i], N = length(values), 平均 = mean(values),
             標準偏差 = sd(values), 中央値 = median(values))
}))
png(file.path(output_dir, "figure_group_boxplot.png"), width = 1800, height = 1400, res = 200)
boxplot(y ~ g, xlab = group, ylab = outcome, main = "群別ボックスプロット", col = "#BFD7EA")
stripchart(y ~ g, vertical = TRUE, method = "jitter", add = TRUE, pch = 19, col = "#315E8A80")
dev.off()
result <- list(
  method = method_label, n_input = n_input, n_analyzed = length(y),
  excluded_count = n_input - length(y), group_summaries = result_table,
  anova_f = anova_table$`F value`[1], anova_p_value = anova_table$`Pr(>F)`[1],
  eta_squared = eta_squared, kruskal_statistic = unname(kruskal$statistic),
  kruskal_p_value = kruskal$p.value, normality_by_group = lapply(split_y, safe_shapiro),
  levene_median_p_value = levene_model$`Pr(>F)`[1],
  caveat = "全体差の検定です。群間の多重比較は解析計画に従い別途実施します。"
)
finish_analysis(result, result_table)
''',
    "linear_regression": r'''# ---- 線形回帰 ----
outcome <- params$outcome
predictors <- params$predictors
if (length(predictors) < 1) stop("説明変数を1つ以上指定してください。")
require_columns(data, c(outcome, predictors))
numeric_data <- data.frame(lapply(data[c(outcome, predictors)], to_numeric), check.names = FALSE)
keep <- complete.cases(numeric_data)
model_data <- numeric_data[keep, , drop = FALSE]
n <- nrow(model_data)
X <- cbind(`(Intercept)` = 1, as.matrix(model_data[predictors]))
y <- model_data[[outcome]]
if (n <= ncol(X) + 1) stop("係数と誤差を推定する解析対象数が不足しています。")
if (qr(X)$rank < ncol(X)) stop("説明変数が完全に重複しています。")
beta <- solve(crossprod(X), crossprod(X, y))
fitted <- as.vector(X %*% beta)
residuals <- y - fitted
df_residual <- n - ncol(X)
rss <- sum(residuals^2)
sigma2 <- rss / df_residual
covariance <- sigma2 * solve(crossprod(X))
se <- sqrt(diag(covariance))
t_value <- as.vector(beta) / se
p_value <- 2 * pt(abs(t_value), df = df_residual, lower.tail = FALSE)
critical <- qt(0.975, df = df_residual)
coefficient_table <- data.frame(
  項 = colnames(X), 推定値 = as.vector(beta), 標準誤差 = se,
  CI95下限 = as.vector(beta) - critical * se,
  CI95上限 = as.vector(beta) + critical * se,
  t値 = t_value, P値 = p_value
)
tss <- sum((y - mean(y))^2)
r_squared <- if (tss > 0) 1 - rss / tss else NA_real_
adjusted_r_squared <- if (is.finite(r_squared)) 1 - (1 - r_squared) * (n - 1) / df_residual else NA_real_
png(file.path(output_dir, "figure_regression_diagnostics.png"), width = 1800, height = 1400, res = 200)
par(mfrow = c(1, 2))
plot(fitted, residuals, xlab = "予測値", ylab = "残差", main = "残差 vs 予測値", pch = 19, col = "#315E8A")
abline(h = 0, col = "#C35B33", lwd = 2)
qqnorm(residuals, main = "残差のQ-Qプロット", pch = 19, col = "#315E8A")
qqline(residuals, col = "#C35B33", lwd = 2)
dev.off()
result <- list(
  method = method_label, n_input = n_input, n_analyzed = n,
  excluded_count = n_input - n, coefficients = coefficient_table,
  r_squared = r_squared, adjusted_r_squared = adjusted_r_squared,
  residual_sd = sqrt(sigma2), residual_normality = safe_shapiro(residuals),
  condition_number = kappa(X, exact = TRUE),
  assumptions = c("線形性", "残差の独立性", "残差分散の均一性", "推論では残差の正規性", "強い多重共線性がない"),
  missing_handling = "使用変数が欠測した行を除く完全ケース解析"
)
finish_analysis(result, coefficient_table)
''',
    "logistic_regression": r'''# ---- ロジスティック回帰 ----
outcome <- params$outcome
predictors <- params$predictors
if (length(predictors) < 1) stop("説明変数を1つ以上指定してください。")
require_columns(data, c(outcome, predictors))
numeric_data <- data.frame(lapply(data[c(outcome, predictors)], to_numeric), check.names = FALSE)
keep <- complete.cases(numeric_data)
model_data <- numeric_data[keep, , drop = FALSE]
y <- model_data[[outcome]]
if (!all(sort(unique(y)) %in% c(0, 1)) || length(unique(y)) != 2) stop("目的変数は0と1で入力してください。")
X <- cbind(`(Intercept)` = 1, as.matrix(model_data[predictors]))
if (nrow(X) <= ncol(X) + 2 || min(sum(y == 0), sum(y == 1)) < 2) stop("事象数または全体数が不足しています。")
if (qr(X)$rank < ncol(X)) stop("説明変数が完全に重複しています。")
fit <- glm.fit(x = X, y = y, family = binomial())
beta <- fit$coefficients
weights <- pmax(fit$fitted.values * (1 - fit$fitted.values), 1e-9)
covariance <- solve(crossprod(X, X * weights))
se <- sqrt(diag(covariance))
z_value <- beta / se
p_value <- 2 * pnorm(abs(z_value), lower.tail = FALSE)
coefficient_table <- data.frame(
  項 = colnames(X), 対数オッズ = beta, 標準誤差 = se,
  オッズ比 = exp(pmin(pmax(beta, -700), 700)),
  CI95下限 = exp(pmin(pmax(beta - 1.96 * se, -700), 700)),
  CI95上限 = exp(pmin(pmax(beta + 1.96 * se, -700), 700)),
  Z値 = z_value, P値 = p_value
)
eps <- 1e-12
probability <- pmin(pmax(fit$fitted.values, eps), 1 - eps)
log_likelihood <- sum(y * log(probability) + (1 - y) * log(1 - probability))
null_probability <- mean(y)
null_log_likelihood <- sum(
  y * log(null_probability + eps) + (1 - y) * log(1 - null_probability + eps)
)
mcfadden_r2 <- if (null_log_likelihood != 0) 1 - log_likelihood / null_log_likelihood else NA_real_
forest <- coefficient_table[coefficient_table$項 != "(Intercept)", , drop = FALSE]
if (nrow(forest) > 0) {
  png(file.path(output_dir, "figure_model_forest.png"), width = 1800, height = 1400, res = 200)
  plot(forest$オッズ比, seq_len(nrow(forest)), log = "x", xlab = "オッズ比（対数目盛）", ylab = "",
       yaxt = "n", pch = 19, xlim = range(c(forest$CI95下限, forest$CI95上限), finite = TRUE),
       main = "オッズ比のフォレストプロット", col = "#315E8A")
  segments(forest$CI95下限, seq_len(nrow(forest)), forest$CI95上限, seq_len(nrow(forest)), col = "#315E8A")
  axis(2, at = seq_len(nrow(forest)), labels = forest$項, las = 1)
  abline(v = 1, lty = 2, col = "#C35B33")
  dev.off()
}
result <- list(
  method = method_label, n_input = n_input, n_analyzed = length(y),
  event_count = sum(y == 1), excluded_count = n_input - length(y),
  coefficients = coefficient_table, converged = fit$converged, iterations = fit$iter,
  mcfadden_pseudo_r2 = mcfadden_r2, condition_number = kappa(X, exact = TRUE),
  assumptions = c("対象者間が独立", "連続説明変数と対数オッズが直線関係", "強い多重共線性・完全分離がない"),
  missing_handling = "使用変数が欠測した行を除く完全ケース解析"
)
finish_analysis(result, coefficient_table)
''',
    "kaplan_meier": r'''# ---- Kaplan-Meier解析 ----
if (!requireNamespace("survival", quietly = TRUE)) {
  stop("survivalパッケージが必要です。Rの標準推奨パッケージを確認してください。")
}
duration <- params$outcome
event <- params$event
group <- params$group
columns <- c(duration, event, if (!is.null(group) && nzchar(group)) group else character(0))
require_columns(data, columns)
analysis_data <- data.frame(
  duration = to_numeric(data[[duration]]),
  event = to_numeric(data[[event]])
)
if (!is.null(group) && nzchar(group)) analysis_data$group <- data[[group]]
keep <- complete.cases(analysis_data)
analysis_data <- analysis_data[keep, , drop = FALSE]
if (!all(unique(analysis_data$event) %in% c(0, 1))) stop("事象変数は0と1で入力してください。")
if (any(analysis_data$duration < 0) || nrow(analysis_data) < 2) stop("追跡時間は0以上で、解析対象が2件以上必要です。")
if (!is.null(group) && nzchar(group)) {
  analysis_data$group <- factor(analysis_data$group)
  fit <- survival::survfit(survival::Surv(duration, event) ~ group, data = analysis_data, conf.type = "plain")
  logrank <- if (nlevels(analysis_data$group) == 2) survival::survdiff(survival::Surv(duration, event) ~ group, data = analysis_data) else NULL
} else {
  fit <- survival::survfit(survival::Surv(duration, event) ~ 1, data = analysis_data, conf.type = "plain")
  logrank <- NULL
}
fit_summary <- summary(fit)
result_table <- data.frame(
  群 = if (is.null(fit_summary$strata)) "全体" else as.character(fit_summary$strata),
  時間 = fit_summary$time, リスク集合 = fit_summary$n.risk,
  事象数 = fit_summary$n.event, 生存確率 = fit_summary$surv,
  CI95下限 = fit_summary$lower, CI95上限 = fit_summary$upper
)
png(file.path(output_dir, "figure_kaplan_meier.png"), width = 1800, height = 1400, res = 200)
plot(fit, xlab = duration, ylab = "生存確率", main = "Kaplan-Meier曲線", col = seq_len(max(1, length(fit$strata))), lwd = 2, mark.time = TRUE)
if (!is.null(fit$strata)) legend("bottomleft", legend = names(fit$strata), col = seq_along(fit$strata), lwd = 2, bty = "n")
grid()
dev.off()
logrank_result <- if (is.null(logrank)) NULL else list(
  chi_square = unname(logrank$chisq), degrees_of_freedom = length(logrank$n) - 1,
  p_value = pchisq(logrank$chisq, df = length(logrank$n) - 1, lower.tail = FALSE)
)
result <- list(
  method = method_label, n_input = n_input, n_analyzed = nrow(analysis_data),
  event_count = sum(analysis_data$event), excluded_count = n_input - nrow(analysis_data),
  curve = result_table, logrank_test = logrank_result,
  assumptions = c("打ち切りが予後と独立", "登録時期によらず生存確率が比較可能"),
  missing_handling = "追跡時間・事象・群が欠測した行を除く完全ケース解析"
)
finish_analysis(result, result_table)
''',
    "cox": r'''# ---- Cox比例ハザードモデル ----
if (!requireNamespace("survival", quietly = TRUE)) {
  stop("survivalパッケージが必要です。Rの標準推奨パッケージを確認してください。")
}
duration <- params$outcome
event <- params$event
predictors <- params$predictors
if (length(predictors) < 1) stop("説明変数を1つ以上指定してください。")
require_columns(data, c(duration, event, predictors))
model_data <- data.frame(
  duration = to_numeric(data[[duration]]),
  event = to_numeric(data[[event]]),
  lapply(data[predictors], to_numeric), check.names = FALSE
)
names(model_data)[-(1:2)] <- predictors
keep <- complete.cases(model_data)
model_data <- model_data[keep, , drop = FALSE]
if (!all(unique(model_data$event) %in% c(0, 1)) || any(model_data$duration < 0)) stop("追跡時間は0以上、事象変数は0/1で入力してください。")
if (sum(model_data$event) <= length(predictors) + 1) stop("事象数が説明変数数に対して不足しています。")
safe_predictors <- paste0("x", seq_along(predictors))
analysis_frame <- data.frame(duration = model_data$duration, event = model_data$event, model_data[predictors], check.names = FALSE)
names(analysis_frame)[-(1:2)] <- safe_predictors
formula <- as.formula(paste("survival::Surv(duration, event) ~", paste(safe_predictors, collapse = " + ")))
fit <- survival::coxph(formula, data = analysis_frame, ties = "breslow", x = TRUE)
fit_summary <- summary(fit)
coefficient_table <- data.frame(
  項 = predictors, 対数ハザード = fit$coefficients,
  標準誤差 = fit_summary$coefficients[, "se(coef)"],
  ハザード比 = fit_summary$conf.int[, "exp(coef)"],
  CI95下限 = fit_summary$conf.int[, "lower .95"],
  CI95上限 = fit_summary$conf.int[, "upper .95"],
  Z値 = fit_summary$coefficients[, "z"], P値 = fit_summary$coefficients[, "Pr(>|z|)"]
)
ph_test <- survival::cox.zph(fit)
write.csv(as.data.frame(ph_test$table), file.path(output_dir, "cox_proportional_hazards_test.csv"), row.names = TRUE)
png(file.path(output_dir, "figure_model_forest.png"), width = 1800, height = 1400, res = 200)
plot(coefficient_table$ハザード比, seq_len(nrow(coefficient_table)), log = "x",
     xlab = "ハザード比（対数目盛）", ylab = "", yaxt = "n", pch = 19,
     xlim = range(c(coefficient_table$CI95下限, coefficient_table$CI95上限), finite = TRUE),
     main = "ハザード比のフォレストプロット", col = "#315E8A")
segments(coefficient_table$CI95下限, seq_len(nrow(coefficient_table)), coefficient_table$CI95上限, seq_len(nrow(coefficient_table)), col = "#315E8A")
axis(2, at = seq_len(nrow(coefficient_table)), labels = coefficient_table$項, las = 1)
abline(v = 1, lty = 2, col = "#C35B33")
dev.off()
result <- list(
  method = method_label, n_input = n_input, n_analyzed = nrow(model_data),
  event_count = sum(model_data$event), excluded_count = n_input - nrow(model_data),
  coefficients = coefficient_table, ties_method = "Breslow",
  log_partial_likelihood = fit$loglik[2], concordance = fit$concordance,
  proportional_hazards_test = ph_test$table,
  assumptions = c("比例ハザード性", "打ち切りが予後と独立", "連続変数と対数ハザードの関係が適切"),
  missing_handling = "使用変数が欠測した行を除く完全ケース解析"
)
finish_analysis(result, coefficient_table)
''',
    "baseline_table": r'''# ---- 患者背景表（Table 1） ----
group <- params$group
variables <- params$variables
if (length(variables) < 1) stop("背景表に含める変数を指定してください。")
require_columns(data, c(if (!is.null(group) && nzchar(group)) group else character(0), variables))
group_values <- if (!is.null(group) && nzchar(group)) data[[group]] else rep("全体", n_input)
levels_in_order <- unique(group_values[!is.na(group_values)])
rows <- list()
for (variable in variables) {
  original <- data[[variable]]
  numeric_values <- to_numeric(original)
  convertible <- sum(!is.na(numeric_values)) / max(sum(!is.na(original)), 1) >= 0.95
  if (convertible) {
    group_stats <- lapply(levels_in_order, function(level) {
      values <- numeric_values[group_values == level & is.finite(numeric_values)]
      data.frame(
        変数 = variable, 種類 = "連続値", 群 = as.character(level), カテゴリ = NA_character_,
        N = length(values), 平均 = if (length(values)) mean(values) else NA_real_,
        標準偏差 = if (length(values) > 1) sd(values) else NA_real_,
        中央値 = if (length(values)) median(values) else NA_real_,
        第1四分位 = if (length(values)) unname(quantile(values, 0.25)) else NA_real_,
        第3四分位 = if (length(values)) unname(quantile(values, 0.75)) else NA_real_,
        割合 = NA_real_, 標準化差 = NA_real_
      )
    })
    group_stats <- do.call(rbind, group_stats)
    if (!is.null(group) && nzchar(group) && length(levels_in_order) == 2) {
      a <- numeric_values[group_values == levels_in_order[1] & is.finite(numeric_values)]
      b <- numeric_values[group_values == levels_in_order[2] & is.finite(numeric_values)]
      pooled <- if (length(a) > 1 && length(b) > 1) sqrt((var(a) + var(b)) / 2) else NA_real_
      smd <- if (is.finite(pooled) && pooled > 0) (mean(a) - mean(b)) / pooled else NA_real_
      group_stats$標準化差 <- smd
    }
    rows[[length(rows) + 1]] <- group_stats
  } else {
    categories <- unique(as.character(original[!is.na(original)]))
    for (level in levels_in_order) {
      denominator <- sum(group_values == level & !is.na(group_values))
      for (category in categories) {
        count <- sum(group_values == level & as.character(original) == category, na.rm = TRUE)
        rows[[length(rows) + 1]] <- data.frame(
          変数 = variable, 種類 = "カテゴリ", 群 = as.character(level), カテゴリ = category,
          N = count, 平均 = NA_real_, 標準偏差 = NA_real_, 中央値 = NA_real_,
          第1四分位 = NA_real_, 第3四分位 = NA_real_,
          割合 = if (denominator > 0) count / denominator else NA_real_, 標準化差 = NA_real_
        )
      }
    }
  }
}
result_table <- do.call(rbind, rows)
group_counts <- table(group_values, useNA = "ifany")
result <- list(
  method = method_label, n_input = n_input,
  n_analyzed = if (!is.null(group) && nzchar(group)) sum(!is.na(group_values)) else n_input,
  group_counts = group_counts, rows = result_table,
  missing_handling = "変数ごとに欠測を除いて要約（available-case）",
  caveat = "背景差をP値だけで判断せず、差の大きさと標準化差を重視します。"
)
finish_analysis(result, result_table, "table1_characteristics")
''',
}


class RCodeGenerator:
    """MedStudy Localに依存しない、RStudio用の完全版コードを生成する。"""

    def build(
        self,
        source_path: Path,
        method: str,
        params: dict[str, Any],
        input_sha256: str = "",
    ) -> str:
        if method not in METHOD_LABELS or method not in ANALYSIS_BODIES:
            raise ValueError("この解析方法のRStudio用コードはまだ生成できません。")
        source_path = Path(source_path)
        loader = self._loader(source_path)
        r_params = "list(" + ", ".join(
            f"{key} = {_r_value(value)}" for key, value in params.items()
        ) + ")"
        return (
            COMMON_HEADER.replace("__METHOD_LABEL__", METHOD_LABELS[method])
            .replace("__METHOD_KEY__", _r_string(method))
            .replace("__METHOD_LABEL_VALUE__", _r_string(METHOD_LABELS[method]))
            .replace("__DATA_PATH__", _r_string(str(source_path)))
            .replace("__EXPECTED_SHA256__", _r_string(input_sha256))
            .replace("__DATA_LOADER__", loader)
            .replace("__PARAMS__", r_params)
            .replace("__ANALYSIS_BODY__", ANALYSIS_BODIES[method].strip())
        )

    @staticmethod
    def _loader(source_path: Path) -> str:
        suffix = source_path.suffix.lower()
        if suffix == ".csv":
            return (
                'data <- read.csv(data_path, check.names = FALSE, fileEncoding = "UTF-8-BOM",\n'
                '                 na.strings = c("", "NA", "N/A", "NaN", "null", "NULL"))'
            )
        if suffix in {".xlsx", ".xls"}:
            return (
                'if (!requireNamespace("readxl", quietly = TRUE)) {\n'
                '  stop("Excel読込にはreadxlが必要です。別途 install.packages(\'readxl\') を実行してください。")\n'
                '}\n'
                'data <- as.data.frame(readxl::read_excel(data_path), check.names = FALSE)'
            )
        raise ValueError("RStudio用コードはCSVまたはExcelの入力に対応しています。")
