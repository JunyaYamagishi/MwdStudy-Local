from __future__ import annotations

import json
import os
import platform
import sys

from medstats_local import __version__
from medstats_local.config import AppPaths, source_is_in_icloud


def emit_self_test_payload(payload: dict[str, object]) -> None:
    """GUI配布物でも自己診断結果を受け取れるよう、任意でJSONへ保存する。"""
    output_path = os.environ.get("MEDSTUDY_SELF_TEST_OUTPUT", "").strip()
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if output_path:
        from pathlib import Path

        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)


def distribution_self_test(paths: AppPaths) -> int:
    """配布物にPython・Qt・統計ライブラリが同梱されたかをGUIなしで確認する。"""

    import PIL
    import PySide6
    import numpy
    import openpyxl
    import pandas
    import scipy

    from medstats_local.database import Database
    from medstats_local.engines.charts import ChartEngine
    from medstats_local.engines.sample_size import SampleSizeEngine
    from medstats_local.engines.statistics import StatisticalEngine

    paths.ensure()
    Database(paths.database)
    rng = numpy.random.default_rng(42)
    n = 120
    group = numpy.where(numpy.arange(n) < 60, "A", "B")
    x = rng.normal(size=n)
    score = 10 + 2 * x + (group == "B") * 1.5 + rng.normal(scale=1.2, size=n)
    binary = rng.binomial(1, 1 / (1 + numpy.exp(-(-0.2 + 0.8 * x))))
    duration = rng.exponential(scale=numpy.exp(-0.25 * x) * 20)
    censor = rng.uniform(5, 40, n)
    event = (duration <= censor).astype(int)
    frame = pandas.DataFrame(
        {
            "group": group,
            "x": x,
            "score": score,
            "pre": score - rng.normal(0.8, 1, n),
            "binary": binary,
            "category": numpy.where(binary == 1, "yes", "no"),
            "multi": numpy.tile(["g1", "g2", "g3"], 40),
            "duration": numpy.minimum(duration, censor),
            "event": event,
        }
    )
    statistics = StatisticalEngine()
    descriptive = statistics.run(
        "descriptive", frame, {"variables": ["score", "category"]}
    )
    method_checks = {
        "two_group_continuous": {"outcome": "score", "group": "group"},
        "paired_continuous": {"outcome": "pre", "second": "score"},
        "categorical": {"outcome": "category", "group": "group"},
        "multi_group": {"outcome": "score", "group": "multi"},
        "correlation": {"outcome": "x", "second": "score"},
        "linear_regression": {"outcome": "score", "predictors": ["x"]},
        "logistic_regression": {"outcome": "binary", "predictors": ["x"]},
        "kaplan_meier": {"outcome": "duration", "event": "event", "group": "group"},
        "cox": {"outcome": "duration", "event": "event", "predictors": ["x"]},
        "baseline_table": {"group": "group", "variables": ["score", "category"]},
    }
    checked_methods = {
        method: statistics.run(method, frame, params)["execution_check"]
        for method, params in method_checks.items()
    }
    excel_path = paths.results / "distribution-self-test.xlsx"
    frame.to_excel(excel_path, index=False, engine="openpyxl")
    excel_rows = len(pandas.read_excel(excel_path, engine="openpyxl"))
    figure_path = paths.results / "distribution-self-test.png"
    ChartEngine().histogram(frame, "score", figure_path)
    sample_size = SampleSizeEngine().two_sample_means(5, 10, 0.05, 0.8, 0.1)
    payload = {
        "status": "ok",
        "app_version": __version__,
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "libraries": {
            "PySide6": PySide6.__version__,
            "numpy": numpy.__version__,
            "pandas": pandas.__version__,
            "scipy": scipy.__version__,
            "openpyxl": openpyxl.__version__,
            "Pillow": PIL.__version__,
        },
        "descriptive_n": descriptive["n_analyzed"],
        "analysis_methods": checked_methods,
        "excel_rows": excel_rows,
        "figure_created": figure_path.is_file(),
        "sample_size_total": sample_size["analysis_n_total"],
        "database_created": paths.database.is_file(),
    }
    emit_self_test_payload(payload)
    return 0


def distribution_ui_self_test(paths: AppPaths) -> int:
    """配布物のQt画面をオフスクリーンで生成し、主要画面が初期化できるか確認する。"""

    from PySide6.QtWidgets import QApplication

    from medstats_local.ui.qt_app import MainWindow

    paths.ensure()
    application = QApplication.instance() or QApplication([])
    window = MainWindow(paths)
    window.show()
    application.processEvents()
    payload = {
        "status": "ok",
        "app_version": __version__,
        "architecture": platform.machine(),
        "window_visible": window.isVisible(),
        "window_title": window.windowTitle(),
        "window_width": window.width(),
        "window_height": window.height(),
    }
    window.close()
    application.processEvents()
    emit_self_test_payload(payload)
    return 0


def main() -> None:
    if "--version" in sys.argv:
        print(__version__)
        return
    if "--distribution-self-test" in sys.argv:
        raise SystemExit(distribution_self_test(AppPaths.default()))
    if "--distribution-ui-self-test" in sys.argv:
        raise SystemExit(distribution_ui_self_test(AppPaths.default()))
    if source_is_in_icloud() and os.environ.get("MEDSTATS_ALLOW_ICLOUD_DEV") != "1":
        raise SystemExit(
            "安全のため、MedStudy LocalをiCloud Driveから直接実行しません。\n"
            "install_mac.commandを実行して、MacのローカルApplicationsフォルダへ設置してください。"
        )
    paths = AppPaths.default()
    try:
        from medstats_local.ui.qt_app import run
    except ImportError as exc:
        raise SystemExit(
            "Qt UIを読み込めません。install_mac.commandをもう一度実行してください。"
        ) from exc
    raise SystemExit(run(paths))


if __name__ == "__main__":
    main()
