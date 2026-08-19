from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "C:/Windows/Fonts/meiryo.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


class ChartEngine:
    """患者単位の値を画像内に書かず、集計グラフだけを保存する。"""

    def histogram(self, data: pd.DataFrame, variable: str, destination: Path) -> dict[str, Any]:
        values = pd.to_numeric(data[variable], errors="coerce").dropna().to_numpy(float)
        if len(values) < 2:
            raise ValueError("ヒストグラムには数値が2件以上必要です。")
        bins = min(20, max(5, int(math.sqrt(len(values)))))
        counts, edges = np.histogram(values, bins=bins)
        width, height = 960, 600
        margin_left, margin_right, margin_top, margin_bottom = 90, 40, 70, 90
        image = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(image)
        axis_color = "#334155"
        bar_color = "#4F7CAC"
        grid_color = "#E2E8F0"
        draw.text((margin_left, 20), f"{variable} の分布 (n={len(values)})", fill="#0F172A", font=_font(24))
        plot_width = width - margin_left - margin_right
        plot_height = height - margin_top - margin_bottom
        max_count = max(int(counts.max()), 1)
        for index in range(6):
            y = margin_top + plot_height - index * plot_height / 5
            draw.line((margin_left, y, width - margin_right, y), fill=grid_color, width=1)
            draw.text((20, y - 8), str(round(max_count * index / 5)), fill=axis_color, font=_font(15))
        bar_width = plot_width / len(counts)
        for index, count in enumerate(counts):
            x0 = margin_left + index * bar_width + 1
            x1 = margin_left + (index + 1) * bar_width - 1
            y0 = margin_top + plot_height - (count / max_count) * plot_height
            draw.rectangle((x0, y0, x1, margin_top + plot_height), fill=bar_color)
        draw.line((margin_left, margin_top, margin_left, margin_top + plot_height), fill=axis_color, width=2)
        draw.line((margin_left, margin_top + plot_height, width - margin_right, margin_top + plot_height), fill=axis_color, width=2)
        draw.text((margin_left, height - 65), f"最小 {edges[0]:.3g}", fill=axis_color, font=_font(15))
        right_label = f"最大 {edges[-1]:.3g}"
        draw.text((width - margin_right - 110, height - 65), right_label, fill=axis_color, font=_font(15))
        destination.parent.mkdir(parents=True, exist_ok=True)
        image.save(destination, format="PNG")
        return {
            "graph_type": "histogram",
            "variable": variable,
            "n": len(values),
            "missing": int(len(data) - len(values)),
            "bin_edges": edges.tolist(),
            "counts": counts.tolist(),
            "path": str(destination),
        }

    def scatter(
        self,
        data: pd.DataFrame,
        x: str,
        y: str,
        destination: Path,
        *,
        identity_line: bool = False,
    ) -> dict[str, Any]:
        subset = data[[x, y]].copy()
        subset[x] = pd.to_numeric(subset[x], errors="coerce")
        subset[y] = pd.to_numeric(subset[y], errors="coerce")
        subset = subset.dropna()
        if len(subset) < 2:
            raise ValueError("散布図には欠測でない組が2件以上必要です。")
        x_values = subset[x].to_numpy(float)
        y_values = subset[y].to_numpy(float)
        if identity_line:
            common_min = float(min(x_values.min(), y_values.min()))
            common_max = float(max(x_values.max(), y_values.max()))
            padding = max((common_max - common_min) * 0.06, 1e-9)
            x_min = y_min = common_min - padding
            x_max = y_max = common_max + padding
        else:
            x_padding = max(float(np.ptp(x_values)) * 0.06, 1e-9)
            y_padding = max(float(np.ptp(y_values)) * 0.06, 1e-9)
            x_min, x_max = float(x_values.min() - x_padding), float(x_values.max() + x_padding)
            y_min, y_max = float(y_values.min() - y_padding), float(y_values.max() + y_padding)

        width, height = 960, 650
        left, right, top, bottom = 105, 45, 125, 95
        image = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(image)
        plot_width, plot_height = width - left - right, height - top - bottom

        def point(x_value: float, y_value: float) -> tuple[float, float]:
            px = left + (x_value - x_min) / (x_max - x_min) * plot_width
            py = top + plot_height - (y_value - y_min) / (y_max - y_min) * plot_height
            return px, py

        for index in range(6):
            px = left + index * plot_width / 5
            py = top + index * plot_height / 5
            draw.line((px, top, px, top + plot_height), fill="#E2E8F0", width=1)
            draw.line((left, py, left + plot_width, py), fill="#E2E8F0", width=1)
            draw.text((px - 22, top + plot_height + 10), f"{x_min + index * (x_max - x_min) / 5:.3g}", fill="#334155", font=_font(14))
            draw.text((20, py - 8), f"{y_max - index * (y_max - y_min) / 5:.3g}", fill="#334155", font=_font(14))
        draw.line((left, top, left, top + plot_height), fill="#334155", width=2)
        draw.line((left, top + plot_height, left + plot_width, top + plot_height), fill="#334155", width=2)
        if identity_line:
            draw.line((*point(x_min, x_min), *point(x_max, x_max)), fill="#B45309", width=3)
        else:
            slope, intercept = np.polyfit(x_values, y_values, 1)
            draw.line((*point(x_min, slope * x_min + intercept), *point(x_max, slope * x_max + intercept)), fill="#B45309", width=3)
        for x_value, y_value in zip(x_values, y_values):
            px, py = point(float(x_value), float(y_value))
            draw.ellipse((px - 4, py - 4, px + 4, py + 4), fill="#315E8A", outline="white")
        title = f"{x} と {y} の散布図 (n={len(subset)})"
        draw.text((left, 18), title, fill="#0F172A", font=_font(23))
        draw.text((left, 53), f"X：{x}　　Y：{y}", fill="#334155", font=_font(15))
        draw.text((left + plot_width / 2 - 40, height - 55), x, fill="#334155", font=_font(17))
        if identity_line:
            draw.text((left, 79), "橙線：完全一致 (y=x)", fill="#B45309", font=_font(15))
        destination.parent.mkdir(parents=True, exist_ok=True)
        image.save(destination, format="PNG")
        return {"graph_type": "scatter", "x": x, "y": y, "n": len(subset), "path": str(destination)}

    def boxplot(self, data: pd.DataFrame, outcome: str, group: str, destination: Path) -> dict[str, Any]:
        subset = data[[outcome, group]].copy()
        subset[outcome] = pd.to_numeric(subset[outcome], errors="coerce")
        subset = subset.dropna()
        groups = [(str(level), frame[outcome].to_numpy(float)) for level, frame in subset.groupby(group, sort=False)]
        if len(groups) < 2 or any(len(values) < 2 for _, values in groups):
            raise ValueError("ボックスプロットには2群以上、各群2件以上必要です。")
        if len(groups) > 10:
            raise ValueError("見やすさのためボックスプロットは10群以下にしてください。")
        all_values = np.concatenate([values for _, values in groups])
        value_min, value_max = float(all_values.min()), float(all_values.max())
        padding = max((value_max - value_min) * 0.08, 1e-9)
        value_min, value_max = value_min - padding, value_max + padding
        width, height = 960, 650
        left, right, top, bottom = 100, 45, 75, 110
        image = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(image)
        plot_width, plot_height = width - left - right, height - top - bottom

        def y_position(value: float) -> float:
            return top + plot_height - (value - value_min) / (value_max - value_min) * plot_height

        for index in range(6):
            y = top + index * plot_height / 5
            draw.line((left, y, left + plot_width, y), fill="#E2E8F0", width=1)
            draw.text((18, y - 8), f"{value_max - index * (value_max - value_min) / 5:.3g}", fill="#334155", font=_font(14))
        draw.line((left, top, left, top + plot_height), fill="#334155", width=2)
        draw.line((left, top + plot_height, left + plot_width, top + plot_height), fill="#334155", width=2)
        slot = plot_width / len(groups)
        for index, (label, values) in enumerate(groups):
            x_center = left + (index + 0.5) * slot
            q1, median, q3 = np.quantile(values, [0.25, 0.5, 0.75])
            low, high = float(values.min()), float(values.max())
            box_half = min(45, slot * 0.28)
            draw.line((x_center, y_position(low), x_center, y_position(high)), fill="#315E8A", width=3)
            draw.rectangle((x_center - box_half, y_position(q3), x_center + box_half, y_position(q1)), fill="#D6E5F2", outline="#315E8A", width=3)
            draw.line((x_center - box_half, y_position(median), x_center + box_half, y_position(median)), fill="#B45309", width=4)
            draw.text((x_center - box_half, top + plot_height + 15), label[:18], fill="#334155", font=_font(15))
            draw.text((x_center - 22, top + plot_height + 40), f"n={len(values)}", fill="#64748B", font=_font(14))
        draw.text((left, 22), f"{outcome} の群別分布", fill="#0F172A", font=_font(23))
        destination.parent.mkdir(parents=True, exist_ok=True)
        image.save(destination, format="PNG")
        return {"graph_type": "boxplot", "outcome": outcome, "group": group, "n": len(subset), "path": str(destination)}

    def kaplan_meier(self, result: dict[str, Any], destination: Path) -> dict[str, Any]:
        curves = result.get("curves") or {}
        if not curves:
            raise ValueError("Kaplan–Meier曲線のデータがありません。")
        times = [float(row["time"]) for curve in curves.values() for row in curve.get("curve", [])]
        max_time = max(times, default=1.0)
        width, height = 960, 650
        left, right, top, bottom = 100, 190, 75, 90
        image = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(image)
        plot_width, plot_height = width - left - right, height - top - bottom
        colors = ["#315E8A", "#B45309", "#0F766E", "#7C3AED", "#BE123C"]
        for index in range(6):
            y = top + index * plot_height / 5
            draw.line((left, y, left + plot_width, y), fill="#E2E8F0", width=1)
            draw.text((35, y - 8), f"{1 - index / 5:.1f}", fill="#334155", font=_font(14))
        draw.line((left, top, left, top + plot_height), fill="#334155", width=2)
        draw.line((left, top + plot_height, left + plot_width, top + plot_height), fill="#334155", width=2)
        for index, (label, curve) in enumerate(curves.items()):
            color = colors[index % len(colors)]
            previous_x, previous_y = left, top
            for row in curve.get("curve", []):
                current_x = left + float(row["time"]) / max_time * plot_width
                current_y = top + (1 - float(row["survival"])) * plot_height
                draw.line((previous_x, previous_y, current_x, previous_y), fill=color, width=3)
                draw.line((current_x, previous_y, current_x, current_y), fill=color, width=3)
                previous_x, previous_y = current_x, current_y
            draw.line((previous_x, previous_y, left + plot_width, previous_y), fill=color, width=3)
            draw.rectangle((width - 165, 92 + index * 30, width - 145, 106 + index * 30), fill=color)
            draw.text((width - 137, 88 + index * 30), str(label)[:18], fill="#334155", font=_font(15))
        draw.text((left, 22), f"Kaplan–Meier曲線 (n={result.get('n_analyzed', 0)})", fill="#0F172A", font=_font(23))
        draw.text((left + plot_width / 2 - 35, height - 50), "追跡時間", fill="#334155", font=_font(17))
        destination.parent.mkdir(parents=True, exist_ok=True)
        image.save(destination, format="PNG")
        return {"graph_type": "kaplan_meier", "path": str(destination)}

    def model_forest(self, result: dict[str, Any], destination: Path) -> dict[str, Any]:
        rows = []
        for item in result.get("coefficients") or []:
            estimate = item.get("odds_ratio", item.get("hazard_ratio"))
            ci = item.get("ci95") or []
            if item.get("term") == "切片" or estimate is None or len(ci) != 2:
                continue
            values = [float(estimate), float(ci[0]), float(ci[1])]
            if all(np.isfinite(values)) and min(values) > 0:
                rows.append((str(item.get("term")), *values))
        if not rows:
            raise ValueError("フォレストプロットに表示できる比と95%信頼区間がありません。")
        rows = rows[:20]
        log_min = min(math.log(row[2]) for row in rows)
        log_max = max(math.log(row[3]) for row in rows)
        log_min = min(log_min, 0.0)
        log_max = max(log_max, 0.0)
        padding = max((log_max - log_min) * 0.12, 0.2)
        log_min, log_max = log_min - padding, log_max + padding
        width = 1050
        height = max(420, 150 + len(rows) * 55)
        left, right, top, bottom = 300, 70, 80, 75
        image = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(image)
        plot_width = width - left - right

        def x_position(value: float) -> float:
            return left + (math.log(value) - log_min) / (log_max - log_min) * plot_width

        reference = x_position(1.0)
        draw.line((reference, top, reference, height - bottom), fill="#94A3B8", width=2)
        for index, (term, estimate, lower, upper) in enumerate(rows):
            y = top + 35 + index * 55
            draw.line((left, y + 25, width - right, y + 25), fill="#F1F5F9", width=1)
            draw.text((22, y - 10), term[:28], fill="#0F172A", font=_font(16))
            draw.line((x_position(lower), y, x_position(upper), y), fill="#315E8A", width=4)
            x_estimate = x_position(estimate)
            draw.rectangle((x_estimate - 6, y - 6, x_estimate + 6, y + 6), fill="#315E8A")
            draw.text((width - right - 175, y - 12), f"{estimate:.2f} [{lower:.2f}, {upper:.2f}]", fill="#334155", font=_font(14))
        draw.text((left, 22), "モデル推定値のフォレストプロット", fill="#0F172A", font=_font(23))
        draw.text((reference - 18, height - 55), "1.0", fill="#334155", font=_font(14))
        destination.parent.mkdir(parents=True, exist_ok=True)
        image.save(destination, format="PNG")
        return {"graph_type": "model_forest", "terms": len(rows), "path": str(destination)}
