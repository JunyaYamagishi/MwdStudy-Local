from __future__ import annotations

import html
import hashlib
import json
import re
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

import pandas as pd
from PySide6.QtCore import QLockFile, QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QInputMethodEvent, QKeyEvent, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from medstats_local import __version__
from medstats_local.config import (
    AppPaths,
    bundled_resource_path,
    file_manager_name,
    is_icloud_path,
    local_device_name,
)
from medstats_local.database import Database
from medstats_local.engines.advisor import LocalResearchAdvisor
from medstats_local.engines.charts import ChartEngine
from medstats_local.engines.local_llm import (
    LocalAISettings,
    LocalAISettingsStore,
    LocalLLMStatus,
    LocalResearchChatEngine,
    OllamaCLIProvider,
)
from medstats_local.engines.reporting import ReportingEngine
from medstats_local.engines.r_code import RCodeGenerator
from medstats_local.engines.rules import (
    GUIDED_FIELD_LABELS,
    GUIDED_QUESTIONS,
    GUIDED_TOPIC_LABELS,
    PLAN_FIELD_LABELS,
    GuidedInterviewEngine,
    PROJECT_FIELD_BY_GUIDED_KEY,
)
from medstats_local.engines.sample_size import SampleSizeEngine
from medstats_local.engines.statistics import METHOD_LABELS, StatisticalEngine
from medstats_local.engines.validation import DataValidationEngine
from medstats_local.models import ANALYSIS_CLASSIFICATIONS, STUDY_STAGES
from medstats_local.samples import ensure_sample_projects
from medstats_local.services.backup_service import BackupService
from medstats_local.services.data_service import load_tabular
from medstats_local.services.exchange_service import ProjectExchangeService
from medstats_local.services.project_service import ProjectService
from medstats_local.ui.formatters import (
    format_analysis_report,
    format_sample_size_report,
    format_validation_report,
)


INK = "#172033"
MUTED = "#526174"
BLUE = "#315E8A"
ERROR = "#A33A3A"
APP_STYLE = """
QWidget { font-family: 'Segoe UI', 'Yu Gothic UI', Meiryo, -apple-system, 'Hiragino Sans', sans-serif; color: #172033; }
QMainWindow, QDialog, QWidget#Page { background: #F4F7FA; }
QGroupBox { background: white; border: 1px solid #DCE3EA; border-radius: 10px; margin-top: 12px; padding: 16px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 5px; }
QPushButton { background: #F8FAFC; border: 1px solid #AEB8C4; border-radius: 6px; padding: 8px 13px; min-height: 24px; }
QPushButton:hover { background: #EDF3F8; }
QPushButton[primary="true"] { background: #315E8A; color: white; border-color: #315E8A; font-weight: 700; }
QPushButton[primary="true"]:hover { background: #284E73; }
QLineEdit, QPlainTextEdit, QTextBrowser, QComboBox, QTableWidget { background: white; border: 1px solid #AEB8C4; border-radius: 4px; padding: 5px; selection-background-color: #315E8A; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border: 2px solid #315E8A; }
QTabWidget::pane { border: 1px solid #DCE3EA; background: #F4F7FA; }
QTabBar::tab { padding: 9px 14px; background: #E8EDF2; border: 1px solid #D2D9E0; }
QTabBar::tab:selected { background: white; font-weight: 700; }
QHeaderView::section { background: #E8EDF2; padding: 7px; border: 1px solid #C8D0D9; font-weight: 700; }
QProgressDialog { min-width: 430px; }
"""


def pretty(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


GENERIC_LOCAL_AI_NOTICE = re.compile(
    r"(?:\n\s*)*【確認】\s*これはローカルAIによる説明候補です。\s*"
    r"研究計画・解析計画・統計結果には自動反映していません。"
)
PERSISTED_A_CANDIDATE = re.compile(
    r"\[\[A_CANDIDATE\|([a-z_]+)\]\]\s*(.*?)\s*\[\[/A_CANDIDATE\]\]",
    re.DOTALL | re.IGNORECASE,
)


def _chat_card_details(entry: dict[str, Any]) -> tuple[str, str, str, str, str | None]:
    """会話の種類を、初心者にも見分けやすい表示へ変換する。"""
    role = str(entry.get("role", "system"))
    key = str(entry.get("question_key", ""))
    content = GENERIC_LOCAL_AI_NOTICE.sub("", str(entry.get("content", ""))).strip()
    candidate_match = PERSISTED_A_CANDIDATE.search(content)
    candidate = candidate_match.group(2).strip() if candidate_match else None
    content = PERSISTED_A_CANDIDATE.sub("", content).strip()

    if key == "user_question":
        return "あなたからの質問・返答", content, "#E7F0FA", "#315E8A", None
    if role == "user":
        return (
            "あなたがAへ保存した研究計画の回答",
            content,
            "#FCE8EE",
            "#9B3D5B",
            None,
        )
    if key == "local_llm_answer":
        model = ""
        match = re.match(
            r"回答（ローカルAI:\s*(.+?)\s*＋\s*ルール確認）：\s*",
            content,
        )
        if match:
            model = match.group(1).strip()
            content = content[match.end():].lstrip()
        label = "ローカルAIからの回答"
        if model:
            label += f"（{model}・ルール確認併用）"
        return label, content, "#E7F3EE", "#287667", candidate
    if key.startswith("advisor"):
        content = re.sub(r"^回答（ルール支援）：\s*", "", content)
        return "ルール支援からの回答", content, "#FFF4D6", "#9A6814", candidate
    if key.startswith("feedback:") or key.startswith("reflection:"):
        return "研究計画の整理結果", content, "#F0ECF8", "#69528F", candidate
    if role == "assistant":
        return "研究計画についての質問・案内", content, "#F0ECF8", "#69528F", candidate
    return "アプリからの案内", content, "#EEF1F4", "#66717E", candidate


def latest_a_candidate(
    entries: list[dict[str, Any]], current_question_key: str
) -> str | None:
    """現在のA項目と一致する、最後の検証済み候補だけを返す。"""
    if not current_question_key:
        return None
    for entry in reversed(entries):
        if str(entry.get("question_key", "")) != "local_llm_answer":
            continue
        match = PERSISTED_A_CANDIDATE.search(str(entry.get("content", "")))
        if not match or match.group(1) != current_question_key:
            continue
        return LocalResearchChatEngine._normalize_a_candidate(match.group(2))
    return None


def format_brainstorm_conversation(entries: list[dict[str, Any]]) -> str:
    """保存済み会話を色分けした安全なHTMLへ整形する。"""
    if not entries:
        return (
            '<p style="color:#526174;">まだ会話履歴はありません。'
            "Aへ回答するか、Bから質問するとここへ表示されます。</p>"
        )
    # 送信直後に表示する最新の利用者入力を、カード単位で特定する。
    # 文字位置へスクロールすると、カードの枠線だけが上下に残るため、
    # 専用アンカーをカードの直前に置く。
    focus_index = -1
    for index in range(len(entries) - 1, -1, -1):
        entry = entries[index]
        if str(entry.get("role", "")) == "user":
            focus_index = index
            break
    if focus_index < 0:
        for index in range(len(entries) - 1, -1, -1):
            if PERSISTED_A_CANDIDATE.search(str(entries[index].get("content", ""))):
                focus_index = index
                break

    cards: list[str] = []
    for index, entry in enumerate(entries):
        label, content, background, accent, candidate = _chat_card_details(entry)
        safe_label = html.escape(label)
        safe_content = html.escape(content)
        safe_content = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe_content, flags=re.DOTALL)
        safe_content = safe_content.replace("\n", "<br>")
        candidate_html = ""
        if candidate:
            safe_candidate = html.escape(candidate)
            candidate_html = (
                '<div style="margin-top:10px;padding:8px 10px;'
                'background-color:#EEF5FF;border:1px solid #315E8A;">'
                '<span style="color:#315E8A;font-weight:700;">'
                "A欄に書く文はこの1行です（未確定）</span><br>"
                f'<span style="font-weight:700;color:#172033;">{safe_candidate}</span><br>'
                '<span style="color:#526174;font-size:0.86em;">'
                "説明や質問文は入れません。下の「この候補をA欄へ入力」で移した後、"
                "必要なら編集して保存してください。"
                "</span></div>"
            )
        focus_anchor = '<a name="conversation-focus"></a>' if index == focus_index else ""
        cards.append(
            f"{focus_anchor}{candidate_html}"
            f'<table width="100%" cellspacing="0" cellpadding="0" '
            f'style="margin:8px 0;background-color:{background};border:1px solid {accent};">'
            '<tr><td style="padding:10px 12px;">'
            f'<span style="color:{accent};font-weight:700;">{safe_label}</span>'
            f'<div style="margin-top:7px;color:#172033;">{safe_content}</div>'
            "</td></tr></table>"
        )
    # Aの短い回答の直後でも、最新カードの上端までスクロールできる余白。
    # これにより、一つ前のカードの枠線や切れた文字が上端に残らない。
    return "".join(cards) + '<p style="margin:0;"><br><br><br><br></p>'


def conversation_scroll_target(conversation_text: str) -> int:
    """最新の利用者入力を優先し、会話履歴で表示すべき文字位置を返す。"""
    latest_user = max(
        conversation_text.rfind("あなたからの質問・返答"),
        conversation_text.rfind("あなたがAへ保存した研究計画の回答"),
    )
    if latest_user >= 0:
        return latest_user
    latest_candidate = conversation_text.rfind("A欄に書く文はこの1行です")
    return max(0, latest_candidate)


def primary_button(text: str, callback: Callable[[], None]) -> QPushButton:
    button = QPushButton(text)
    button.setProperty("primary", True)
    button.clicked.connect(callback)
    return button


class IMESafePlaceholderPlainTextEdit(QPlainTextEdit):
    """日本語IMEの変換中に、例文と入力文字が重ならない複数行入力欄。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._example_placeholder = ""
        self._ime_composing = False
        self.textChanged.connect(self._restore_placeholder_when_empty)

    def setPlaceholderText(self, placeholder_text: str) -> None:
        self._example_placeholder = placeholder_text
        super().setPlaceholderText(placeholder_text)

    def _hide_example_placeholder(self) -> None:
        # 基底クラスを直接呼び、再表示用に保存した例文は維持する。
        super().setPlaceholderText("")

    def _restore_placeholder_when_empty(self) -> None:
        if not self._ime_composing and not self.toPlainText():
            super().setPlaceholderText(self._example_placeholder)

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:
        # Google日本語入力などでは、変換確定前の文字は文書本文にまだ入らない。
        # preedit開始時点で例文を消し、両者が重なって描画されるのを防ぐ。
        self._ime_composing = bool(event.preeditString())
        if self._ime_composing or event.commitString():
            self._hide_example_placeholder()
        super().inputMethodEvent(event)
        if not self._ime_composing:
            self._restore_placeholder_when_empty()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.text():
            self._hide_example_placeholder()
        super().keyPressEvent(event)

    def insertFromMimeData(self, source: Any) -> None:
        if source.hasText():
            self._hide_example_placeholder()
        super().insertFromMimeData(source)

    def focusOutEvent(self, event: Any) -> None:
        super().focusOutEvent(event)
        self._ime_composing = False
        self._restore_placeholder_when_empty()


class ResponsiveTypographyMixin:
    """ウィンドウ寸法に応じて文字と折り返しラベルの高さを安全に調整する。"""

    _responsive_reference_size: QSize | None = None
    _responsive_update_pending = False
    _responsive_scale = 1.0

    def _enable_responsive_typography(self, reference_width: int, reference_height: int) -> None:
        self._responsive_reference_size = QSize(reference_width, reference_height)
        # 非表示タブは幅が確定していないため、表示された瞬間に再採寸する。
        for tabs in self.findChildren(QTabWidget):
            if bool(tabs.property("responsiveTypographyConnected")):
                continue
            tabs.setProperty("responsiveTypographyConnected", True)
            tabs.currentChanged.connect(
                lambda _index, owner=self: owner._schedule_responsive_update()
            )
        self._schedule_responsive_update()

    def _schedule_responsive_update(self) -> None:
        if self._responsive_update_pending:
            return
        self._responsive_update_pending = True
        QTimer.singleShot(0, self._apply_responsive_typography)

    def _apply_responsive_typography(self) -> None:
        self._responsive_update_pending = False
        reference = self._responsive_reference_size
        # show前は非表示タブの幅が未確定で、採寸してはいけない。
        # showEventから改めて呼ばれるため、ここでは何も変更しない。
        if (
            reference is None
            or not self.isVisible()
            or self.width() <= 0
            or self.height() <= 0
        ):
            return

        # 小さい画面でも可読性を失わないよう、縮小は最大8%までに留める。
        # 収まらない縦方向は、各画面のスクロール領域で扱う。
        width_scale = self.width() / max(1, reference.width())
        height_scale = self.height() / max(1, reference.height())
        scale = max(0.92, min(1.0, width_scale, height_scale))
        self._responsive_scale = scale

        # 非表示タブ内のラベルはまだ正しい幅を持たない。
        # ここで採寸すると過大な高さになるため、現在表示中の要素だけを扱う。
        widgets = [
            self,
            *(
                widget
                for widget in self.findChildren(QWidget)
                if widget.isVisibleTo(self)
            ),
        ]
        # 親のフォントを変更してから子を採寸すると元サイズを失うため、先に全て保存する。
        for widget in widgets:
            if widget.property("responsiveBasePointSize") is None:
                point_size = widget.font().pointSizeF()
                if point_size > 0:
                    widget.setProperty("responsiveBasePointSize", float(point_size))
            if isinstance(widget, QLabel) and widget.property("responsiveOriginalMinimumHeight") is None:
                widget.setProperty("responsiveOriginalMinimumHeight", widget.minimumHeight())

        for widget in widgets:
            base_size = widget.property("responsiveBasePointSize")
            if base_size is None:
                continue
            font = widget.font()
            font.setPointSizeF(max(9.0, float(base_size) * scale))
            widget.setFont(font)

        # QLabelは幅が狭くなって2行以上になると、Qtが古い1行分の高さを残すことがある。
        # 必要高さに少し余白を加えて固定し直し、文字の上下が切れないようにする。
        for label in self.findChildren(QLabel):
            if not label.isVisibleTo(self):
                continue
            if not label.wordWrap() or label.width() < 120 or not label.text().strip():
                continue
            # 前回setFixedHeightした高さを残したままheightForWidthを呼ぶと、
            # Qtが「前回の高さ + 余白」を次の必要高さと解釈し、
            # リサイズごとに無限に背が伸びる。必ず元の制約へ戻して採寸する。
            original = int(label.property("responsiveOriginalMinimumHeight") or 0)
            label.setMinimumHeight(original)
            label.setMaximumHeight(16_777_215)
            label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            required = label.heightForWidth(label.width())
            if required < 0:
                continue
            target_height = max(original, required + 6)
            if bool(label.property("responsiveFlexibleHeight")):
                label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
                label.setMinimumHeight(target_height)
                label.setMaximumHeight(16_777_215)
            else:
                label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                label.setFixedHeight(target_height)
            label.updateGeometry()

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if self._responsive_reference_size is not None:
            self._schedule_responsive_update()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        if self._responsive_reference_size is None:
            # ダイアログは設計時の初期寸法を基準とする。
            self._responsive_reference_size = QSize(max(1, self.width()), max(1, self.height()))
        self._schedule_responsive_update()


class ResponsiveMainWindow(ResponsiveTypographyMixin, QMainWindow):
    pass


class ResponsiveDialog(ResponsiveTypographyMixin, QDialog):
    pass


def info(parent: QWidget, title: str, text: str) -> None:
    QMessageBox.information(parent, title, text)


def error(parent: QWidget, title: str, exc: Exception | str) -> None:
    QMessageBox.critical(parent, title, str(exc))


def confirm(parent: QWidget, title: str, text: str) -> bool:
    return QMessageBox.question(parent, title, text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes


def confirm_with_labels(
    parent: QWidget,
    title: str,
    text: str,
    accept_text: str,
    reject_text: str,
) -> bool:
    box = QMessageBox(QMessageBox.Question, title, text, parent=parent)
    accept = box.addButton(accept_text, QMessageBox.AcceptRole)
    reject = box.addButton(reject_text, QMessageBox.RejectRole)
    box.setDefaultButton(reject)
    box.exec()
    return box.clickedButton() is accept


class ScrollableTextDialog(ResponsiveDialog):
    def __init__(self, parent: QWidget, title: str, text: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        layout = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setWordWrap(True)
        heading.setFont(QFont("", 19, QFont.Bold))
        layout.addWidget(heading)
        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        self.body.setPlainText(text)
        self.body.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.body.setStyleSheet("background:white; padding:10px;")
        layout.addWidget(self.body, 1)
        button_row = QHBoxLayout()
        copy_button = QPushButton("内容をコピー")
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(text))
        close_button = primary_button("閉じる", self.accept)
        button_row.addWidget(copy_button)
        button_row.addStretch()
        button_row.addWidget(close_button)
        layout.addLayout(button_row)

        screen = parent.screen() if parent is not None else QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        if available is not None:
            maximum_width = max(560, int(available.width() * 0.90))
            maximum_height = max(440, int(available.height() * 0.88))
            self.setMaximumSize(maximum_width, maximum_height)
            self.resize(
                min(860, max(560, int(available.width() * 0.72))),
                min(720, max(440, int(available.height() * 0.78))),
            )
        else:
            self.resize(820, 680)
        self.body.verticalScrollBar().setValue(0)


class ScrollableConfirmationDialog(ResponsiveDialog):
    def __init__(
        self,
        parent: QWidget,
        title: str,
        introduction: str,
        text: str,
        accept_text: str,
        reject_text: str = "今回は反映しない",
        do_not_show_again_text: str | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        layout = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setWordWrap(True)
        heading.setFont(QFont("", 19, QFont.Bold))
        layout.addWidget(heading)
        intro = QLabel(introduction)
        intro.setWordWrap(True)
        intro.setStyleSheet("background:#FFF4D6;color:#6B4710;padding:10px;font-weight:700;")
        layout.addWidget(intro)
        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        self.body.setPlainText(text)
        self.body.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.body.setStyleSheet("background:white;padding:10px;")
        layout.addWidget(self.body, 1)
        buttons = QHBoxLayout()
        reject = QPushButton(reject_text)
        reject.clicked.connect(self.reject)
        accept = primary_button(accept_text, self.accept)
        buttons.addWidget(reject)
        buttons.addStretch()
        self.do_not_show_again: QCheckBox | None = None
        if do_not_show_again_text:
            self.do_not_show_again = QCheckBox(do_not_show_again_text)
            self.do_not_show_again.setToolTip(
                "確認画面だけを省略します。ローカルAIの利用や安全ルールは変更しません。"
            )
            buttons.addWidget(self.do_not_show_again)
        buttons.addWidget(accept)
        layout.addLayout(buttons)
        screen = parent.screen() if parent is not None else QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        if available is not None:
            self.resize(
                min(900, max(620, int(available.width() * 0.72))),
                min(760, max(480, int(available.height() * 0.80))),
            )
        else:
            self.resize(850, 680)
        self.body.verticalScrollBar().setValue(0)


class TaskSignals(QObject):
    result = Signal(object)
    failed = Signal(str)


class BackgroundTask(QRunnable):
    def __init__(self, function: Callable[[], Any]):
        super().__init__()
        self.function = function
        self.signals = TaskSignals()

    def run(self) -> None:
        try:
            self.signals.result.emit(self.function())
        except Exception as exc:
            self.signals.failed.emit(f"{exc}\n\n{traceback.format_exc(limit=4)}")


class TaskRunner:
    def __init__(self) -> None:
        self.pool = QThreadPool.globalInstance()
        self._active: set[BackgroundTask] = set()

    def run(
        self,
        parent: QWidget,
        title: str,
        function: Callable[[], Any],
        on_success: Callable[[Any], None],
    ) -> None:
        progress = QProgressDialog(title, "", 0, 0, parent)
        progress.setWindowTitle("処理中")
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        task = BackgroundTask(function)
        self._active.add(task)

        def cleanup() -> None:
            progress.close()
            self._active.discard(task)

        def succeeded(value: Any) -> None:
            cleanup()
            on_success(value)

        def failed(message: str) -> None:
            cleanup()
            error(parent, "処理できませんでした", message)

        task.signals.result.connect(succeeded)
        task.signals.failed.connect(failed)
        progress.show()
        self.pool.start(task)


class PasswordDialog(ResponsiveDialog):
    def __init__(self, parent: QWidget, confirmation: bool):
        super().__init__(parent)
        self.setWindowTitle("バックアップ用パスワード")
        layout = QFormLayout(self)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        layout.addRow("12文字以上のパスワード", self.password)
        self.confirmation = QLineEdit()
        self.confirmation.setEchoMode(QLineEdit.Password)
        if confirmation:
            layout.addRow("確認入力", self.confirmation)
        else:
            self.confirmation.hide()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def accept(self) -> None:
        value = self.password.text()
        if len(value) < 12:
            error(self, "パスワードが短すぎます", "12文字以上にしてください。")
            return
        if self.confirmation.isVisible() and value != self.confirmation.text():
            error(self, "入力が一致しません", "同じパスワードを入力してください。")
            return
        super().accept()


class LocalAISettingsDialog(ResponsiveDialog):
    """ローカルAIのみを選べる、状態確認付きの設定画面。"""

    def __init__(
        self,
        parent: QWidget,
        settings: LocalAISettings,
        status: LocalLLMStatus,
    ):
        super().__init__(parent)
        self.setWindowTitle("ローカルAI設定")
        self.setModal(True)
        self.resize(690, 460)
        self.result_settings: LocalAISettings | None = None
        layout = QVBoxLayout(self)

        heading = QLabel(f"Bの会話に{local_device_name()}内のAIを使う")
        heading.setWordWrap(True)
        heading.setFont(QFont("", 20, QFont.Bold))
        layout.addWidget(heading)
        explanation = QLabel(
            "研究設計の数値計算は引き続き統計エンジンが行い、"
            "ローカルAIは質問の理解・説明・Aへの回答候補だけを担当します。"
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)

        status_label = QLabel(status.message)
        status_label.setWordWrap(True)
        status_label.setStyleSheet(
            ("background:#E7F2EF;color:#174B45;" if status.available else "background:#FFF4D6;color:#6B4710;")
            + "padding:10px;border-radius:6px;font-weight:700;"
        )
        layout.addWidget(status_label)

        form = QFormLayout()
        self.enabled = QCheckBox("有効にする")
        self.enabled.setChecked(settings.enabled)
        self.model = QComboBox()
        self.model.setEditable(True)
        models = list(status.installed_models)
        if settings.model not in models:
            models.insert(0, settings.model)
        self.model.addItems(models)
        self.model.setCurrentText(settings.model)
        self.confirm_each_send = QCheckBox("毎回、AIへ渡す内容を表示して確認する")
        self.confirm_each_send.setChecked(settings.confirm_each_send)
        form.addRow("ローカルAI", self.enabled)
        form.addRow("端末内モデル", self.model)
        form.addRow("送信前確認", self.confirm_each_send)
        layout.addLayout(form)

        warning = QLabel(
            "・クラウドモデル・URLは選べません。実行時の自動ダウンロードも行いません。\n"
            "・患者名、診療録番号などの識別情報は会話に入力しないでください。\n"
            "・ローカルAIも誤った説明を作ることがあります。数値や研究計画は自動確定しません。"
        )
        warning.setWordWrap(True)
        warning.setStyleSheet("color:#6B4710;padding:8px;")
        layout.addWidget(warning)
        layout.addStretch()

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("設定を保存")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._installed_models = status.installed_models
        if not status.available and settings.enabled:
            self.enabled.setChecked(False)

    def accept(self) -> None:
        model = self.model.currentText().strip()
        if self.enabled.isChecked() and model not in self._installed_models:
            error(
                self,
                "ローカルモデルを確認できません",
                "有効にするには、Ollamaに取得済みと表示された端末内モデルを選んでください。",
            )
            return
        try:
            normalized = OllamaCLIProvider.validate_model_name(model)
        except Exception as exc:
            error(self, "モデル名を確認してください", exc)
            return
        self.result_settings = LocalAISettings(
            enabled=self.enabled.isChecked(),
            model=normalized,
            confirm_each_send=self.confirm_each_send.isChecked(),
        )
        super().accept()


class NewProjectDialog(ResponsiveDialog):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle("新しい研究プロジェクト")
        self.resize(720, 540)
        self.result_data: dict[str, str] | None = None
        layout = QVBoxLayout(self)
        heading = QLabel("新しい研究")
        heading.setWordWrap(True)
        heading.setFont(QFont("", 24, QFont.Bold))
        layout.addWidget(heading)
        warning = QLabel("患者名・診療録番号などの識別情報は入力しないでください。")
        warning.setWordWrap(True)
        warning.setStyleSheet(f"color: {ERROR}; font-weight: 700;")
        layout.addWidget(warning)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("例：心リハ実施率向上のための新規方法の検討")
        self.idea = QPlainTextEdit()
        self.idea.setPlaceholderText("普段の言葉で入力できます")
        self.design = QLineEdit()
        self.design.setPlaceholderText("未定なら空欄で構いません")
        form.addRow("研究名（必須）", self.name)
        form.addRow("研究アイデア", self.idea)
        form.addRow("研究デザイン（任意）", self.design)
        layout.addLayout(form)
        help_text = QLabel(
            "この最小限の情報で開始できます。作成後、研究の型に合わせて主要評価項目の候補・定義・評価時点を一問ずつ確認します。"
        )
        help_text.setWordWrap(True)
        help_text.setStyleSheet(f"color:{BLUE};")
        layout.addWidget(help_text)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("作成")
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.name.setFocus()

    def submit(self) -> None:
        if not self.name.text().strip():
            error(self, "研究名が必要です", "研究名を入力してください。")
            return
        self.result_data = {
            "name": self.name.text().strip(),
            "idea": self.idea.toPlainText().strip(),
            "design": self.design.text().strip(),
        }
        self.accept()


class GuidedRevisionDialog(ResponsiveDialog):
    def __init__(self, parent: QWidget, answered_items: list[dict[str, str]]):
        super().__init__(parent)
        self.setWindowTitle("これまでの回答を見直す")
        self.resize(720, 390)
        self.result_data: dict[str, str] | None = None
        self.items = answered_items
        layout = QFormLayout(self)
        notice = QLabel("変更前の内容は壁打ち履歴へ残り、現在の研究設計には変更後の内容が反映されます。")
        notice.setWordWrap(True)
        notice.setStyleSheet(f"color:{BLUE};")
        layout.addRow(notice)
        self.field = QComboBox()
        for item in answered_items:
            self.field.addItem(item["question"], item["key"])
        self.value = QPlainTextEdit()
        self.value.setMinimumHeight(110)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("例：臨床的に最も重要な結果を再検討したため（任意）")
        layout.addRow("見直す項目", self.field)
        layout.addRow("変更後の内容", self.value)
        layout.addRow("変更理由（任意）", self.reason)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("変更を保存")
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        self.field.currentIndexChanged.connect(self.load_current)
        self.load_current()

    def load_current(self, *_args: Any) -> None:
        if self.field.currentIndex() >= 0:
            self.value.setPlainText(self.items[self.field.currentIndex()]["answer"])

    def submit(self) -> None:
        value = self.value.toPlainText().strip()
        if not value:
            error(self, "変更内容が必要です", "変更後の内容を入力してください。")
            return
        item = self.items[self.field.currentIndex()]
        self.result_data = {
            "key": item["key"],
            "label": item["question"],
            "answer": value,
            "reason": self.reason.text().strip(),
        }
        self.accept()


class MainWindow(ResponsiveMainWindow):
    def __init__(self, paths: AppPaths):
        super().__init__()
        self.paths = paths
        self.paths.ensure()
        self.database = Database(paths.database)
        self.projects = ProjectService(self.database)
        ensure_sample_projects(self.projects)
        self.backups = BackupService(self.database, paths)
        self.exchange = ProjectExchangeService(self.database, self.projects, paths)
        self.tasks = TaskRunner()
        self.child_windows: set[QWidget] = set()
        self.setWindowTitle("MedStudy Local — 研究設計・症例数・統計解析")
        self.resize(1280, 820)
        self.setMinimumSize(1020, 680)
        self._build()
        self._enable_responsive_typography(1280, 820)
        self.refresh_projects()

    def _build(self) -> None:
        page = QWidget(objectName="Page")
        self.setCentralWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        title = QLabel("MedStudy Local")
        title.setFont(QFont("", 26, QFont.Bold))
        layout.addWidget(title)
        introduction = QLabel("研究の計画から解析まで、患者データを外部へ送らずに支援します。")
        introduction.setWordWrap(True)
        layout.addWidget(introduction)
        security = QLabel("🔒 完全ローカル動作：外部API・テレメトリーなし　｜　Google日本語入力対応Qt UI")
        security.setWordWrap(True)
        security.setStyleSheet("background:#E7F2EF;color:#174B45;padding:11px;border-radius:6px;font-weight:700;")
        layout.addWidget(security)

        modes = QHBoxLayout()
        design_box = QGroupBox("A　研究設計・症例数設計")
        design_layout = QVBoxLayout(design_box)
        design_description = QLabel("一問ずつ研究を整理し、解析計画を版管理します。")
        design_description.setWordWrap(True)
        design_layout.addWidget(design_description)
        design_layout.addWidget(primary_button("選択中の研究を設計する", self.open_selected_project))
        analysis_box = QGroupBox("B　ローカル統計解析")
        analysis_layout = QVBoxLayout(analysis_box)
        analysis_description = QLabel("研究と確定計画を確認してからCSV・Excelを解析します。")
        analysis_description.setWordWrap(True)
        analysis_layout.addWidget(analysis_description)
        analysis_layout.addWidget(primary_button("選択中の研究で解析する", self.open_analysis))
        modes.addWidget(design_box)
        modes.addWidget(analysis_box)
        layout.addLayout(modes)

        project_box = QGroupBox("研究プロジェクト")
        project_layout = QVBoxLayout(project_box)
        header = QHBoxLayout()
        header.addStretch()
        header.addWidget(primary_button("＋ 新しい研究", self.new_project))
        project_layout.addLayout(header)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(("研究ID", "研究名", "研究デザイン", "現在の段階", "最終更新", "解析計画", "解析"))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for column in (0, 2, 3, 4, 5, 6):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.table.doubleClicked.connect(self.open_selected_project)
        project_layout.addWidget(self.table)
        layout.addWidget(project_box, 1)

        buttons = QHBoxLayout()
        for text, callback in (
            ("研究を開く", self.open_selected_project),
            ("更新", self.refresh_projects),
            ("プロジェクト書出し", self.export_project),
            ("プロジェクト取込", self.import_project),
            ("暗号化バックアップ", self.create_backup),
            ("バックアップから復元", self.restore_backup),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)

    def selected_project_id(self) -> str | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    def refresh_projects(self) -> None:
        selected = self.selected_project_id()
        projects = self.projects.list_projects()
        self.table.setRowCount(len(projects))
        for row, project in enumerate(projects):
            values = (
                project["study_id"],
                project["name"],
                project["design"] or "未設定",
                project["stage"],
                project["updated_at"].replace("T", " ")[:16],
                project["plan_status"],
                project["analysis_status"],
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0:
                    item.setData(Qt.UserRole, project["id"])
                self.table.setItem(row, column, item)
            if project["id"] == selected:
                self.table.selectRow(row)

    def _track(self, window: QWidget) -> None:
        self.child_windows.add(window)
        window.destroyed.connect(lambda: self.child_windows.discard(window))
        window.show()
        window.raise_()
        window.activateWindow()

    def new_project(self) -> None:
        dialog = NewProjectDialog(self)
        if dialog.exec() != QDialog.Accepted or not dialog.result_data:
            return
        try:
            project = self.projects.create_project(**dialog.result_data)
            if project["idea"]:
                self.projects.add_brainstorm_entry(project["id"], "user", project["idea"], "initial_idea")
            self.refresh_projects()
            self._select_project(project["id"])
            self._track(ProjectWindow(self, project["id"]))
        except Exception as exc:
            error(self, "作成できませんでした", exc)

    def _select_project(self, project_id: str) -> None:
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0).data(Qt.UserRole) == project_id:
                self.table.selectRow(row)
                return

    def open_selected_project(self, *_args: Any) -> None:
        project_id = self.selected_project_id()
        if not project_id:
            info(self, "研究を選択してください", "一覧から研究を1件選ぶか、新しい研究を作成してください。")
            return
        self._track(ProjectWindow(self, project_id))

    def open_analysis(self) -> None:
        project_id = self.selected_project_id()
        if not project_id:
            error(self, "研究の選択が必要です", "統計解析を開始する前に対象研究を選択してください。")
            return
        self._track(AnalysisWindow(self, project_id))

    def export_project(self) -> None:
        project_id = self.selected_project_id()
        if not project_id:
            info(self, "研究を選択してください", "書き出す研究を選択してください。")
            return
        path, _ = QFileDialog.getSaveFileName(self, "プロジェクト書出し", "", "MedStudyプロジェクト (*.msproj)")
        if path:
            self.tasks.run(self, "プロジェクトを書き出しています…", lambda: self.exchange.export_project(project_id, Path(path)), lambda result: info(self, "書き出しました", f"{result}\n\n元データ本体は含まれません。"))

    def import_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "プロジェクト取込", "", "MedStudyプロジェクト (*.msproj)")
        if path:
            def done(project: dict[str, Any]) -> None:
                self.refresh_projects()
                self._select_project(project["id"])
                info(self, "取り込みました", "新しい研究IDを付けて取り込みました。元データ参照は別途確認してください。")
            self.tasks.run(self, "プロジェクトを取り込んでいます…", lambda: self.exchange.import_project(Path(path)), done)

    def create_backup(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "暗号化バックアップ", "", "暗号化バックアップ (*.msbackup)")
        if not path:
            return
        dialog = PasswordDialog(self, True)
        if dialog.exec() == QDialog.Accepted:
            password = dialog.password.text()
            self.tasks.run(self, "暗号化バックアップを作成しています…", lambda: self.backups.create_encrypted_backup(Path(path), password), lambda result: info(self, "バックアップ完了", f"{result}\n\n元データ本体は含まれません。"))

    def restore_backup(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "バックアップから復元", "", "暗号化バックアップ (*.msbackup)")
        if not path or not confirm(self, "復元の確認", "現在のプロジェクト情報を置き換えます。復元前DBは退避します。続けますか？"):
            return
        dialog = PasswordDialog(self, False)
        if dialog.exec() == QDialog.Accepted:
            password = dialog.password.text()
            def done(recovery: Path) -> None:
                self.refresh_projects()
                info(self, "復元完了", f"復元しました。復元前DB:\n{recovery}")
            self.tasks.run(self, "バックアップを復元しています…", lambda: self.backups.restore_encrypted_backup(Path(path), password), done)


class ProjectWindow(ResponsiveMainWindow):
    def __init__(self, app: MainWindow, project_id: str):
        super().__init__(app)
        self.app_window = app
        self.service = app.projects
        self.project_id = project_id
        self.interview = GuidedInterviewEngine()
        self.advisor = LocalResearchAdvisor()
        self.local_ai_settings = LocalAISettingsStore(
            app.paths.root / "local_ai_settings.json"
        )
        self.local_chat = LocalResearchChatEngine()
        self.sample_engine = SampleSizeEngine()
        self.tasks = app.tasks
        self.current_question: dict[str, str] | None = None
        self.current_ai_candidate: str | None = None
        self.setWindowTitle("研究設計 — MedStudy Local")
        screen = QApplication.primaryScreen()
        if screen:
            available = screen.availableGeometry()
            self.resize(
                min(1320, max(1000, int(available.width() * 0.90))),
                min(820, max(700, int(available.height() * 0.82))),
            )
        else:
            self.resize(1200, 820)
        self._build()
        self._enable_responsive_typography(1320, 820)
        self.load_project()

    def _apply_responsive_typography(self) -> None:
        super()._apply_responsive_typography()
        if not hasattr(self, "guide_card"):
            return
        # カード高さはQtのレイアウトに任せる。現在のminimumHeightを元に
        # 再計算すると、リサイズ時の循環になるためここでは変更しない。
        self.guide_card.updateGeometry()
        self.ask_card.updateGeometry()
        self.interaction_panel.updateGeometry()
        if hasattr(self, "interaction_scroll_notice"):
            QTimer.singleShot(0, self.update_interaction_scroll_notice)

    def scroll_interaction_content(self) -> None:
        """A・B欄を一画面分ずつ移動し、続きの所在を明確にする。"""

        bar = self.interaction_scroll.verticalScrollBar()
        if bar.maximum() <= bar.minimum():
            return
        if bar.value() >= bar.maximum() - 2:
            bar.setValue(bar.minimum())
            return
        step = max(80, int(bar.pageStep() * 0.82))
        bar.setValue(min(bar.maximum(), bar.value() + step))

    def update_interaction_scroll_notice(self, *_args: Any) -> None:
        """A・B欄が縦に続くときだけ、見落とし防止の案内を表示する。"""

        if not hasattr(self, "interaction_scroll_notice"):
            return
        bar = self.interaction_scroll.verticalScrollBar()
        has_overflow = bar.maximum() > bar.minimum()
        was_visible = self.interaction_scroll_notice.isVisible()
        self.interaction_scroll_notice.setVisible(has_overflow)
        if not has_overflow:
            return

        at_bottom = bar.value() >= bar.maximum() - 2
        if at_bottom:
            self.interaction_scroll_hint.setText(
                "↕ A・B欄の上にも内容があります。"
                "右端のスクロールバー、または「上へ戻る」で移動できます。"
            )
            self.interaction_scroll_button.setText("上へ戻る ↑")
        else:
            self.interaction_scroll_hint.setText(
                "↕ A・B欄は下に続いています。"
                "右端のスクロールバー、または「続きを見る」で移動できます。"
            )
            self.interaction_scroll_button.setText("続きを見る ↓")

        if not was_visible:
            # 表示後の実際の幅でメッセージ高さを測り直す。
            self._schedule_responsive_update()

    def _build(self) -> None:
        page = QWidget(objectName="Page")
        self.setCentralWidget(page)
        outer = QVBoxLayout(page)
        self.heading = QLabel()
        self.heading.setWordWrap(True)
        self.heading.setFont(QFont("", 24, QFont.Bold))
        self.subheading = QLabel()
        self.subheading.setWordWrap(True)
        outer.addWidget(self.heading)
        outer.addWidget(self.subheading)
        tabs = QTabWidget()
        self.tabs = tabs
        outer.addWidget(tabs, 1)

        overview = QWidget(objectName="Page")
        form = QFormLayout(overview)
        self.overview: dict[str, QLineEdit | QComboBox] = {}
        for key, label in (
            ("name", "研究名"),
            ("purpose", "研究目的"),
            ("hypothesis", "研究仮説"),
            ("design", "研究デザイン"),
            ("primary_outcome", "主要評価項目"),
            ("secondary_outcomes", "副次評価項目"),
        ):
            field = QLineEdit()
            self.overview[key] = field
            form.addRow(label, field)
        stage = QComboBox()
        stage.addItems(STUDY_STAGES)
        self.overview["stage"] = stage
        form.insertRow(1, "現在の段階", stage)
        save_overview = primary_button("研究設計を保存", self.save_overview)
        form.addRow("", save_overview)
        tabs.addTab(overview, "現在の研究設計")

        brainstorm = QWidget(objectName="Page")
        brainstorm_layout = QVBoxLayout(brainstorm)
        self.chat = QTextBrowser()
        # 下のA/B入力欄を保ったまま、一般的なMac画面の高さへ収める。
        # 会話履歴はスクロールでき、境界線を下へ動かせば任意に拡大できる。
        # 低いウィンドウではA/B欄を隠さないよう下限だけを小さくし、
        # 通常時の高さはsplitterの比率で十分に確保する。利用者は境界線を動かせる。
        self.chat.setMinimumHeight(90)
        guidance = QLabel(
            "入力先の選び方：研究目的・対象者・主要評価項目などを順番に決めるときは左の「A」、"
            "解析方法や必要データを自由に相談したり、支援者の確認に返答したりするときは右の「B」を使います。"
            "下の境界線はドラッグして高さを変えられます。"
        )
        guidance.setWordWrap(True)
        guidance.setStyleSheet(f"color:{BLUE};")
        brainstorm_layout.addWidget(guidance)
        self.wall_summary = QLabel()
        self.wall_summary.setWordWrap(True)
        self.wall_summary.setStyleSheet("background:#EAF2F8; border:1px solid #C9DCEB; border-radius:6px; padding:7px; font-weight:700;")
        brainstorm_layout.addWidget(self.wall_summary)
        self.chat_legend = QLabel(
            "会話履歴の見方：青＝あなたの自由質問・返答　／　"
            "桃＝Aへ保存した研究計画の回答　／　緑＝ローカルAIの回答　／　"
            "紫＝研究計画の質問・整理　／　黄＝ルール支援の回答"
        )
        self.chat_legend.setWordWrap(True)
        self.chat_legend.setStyleSheet(f"color:{MUTED};padding:2px 4px;")
        brainstorm_layout.addWidget(self.chat_legend)
        card = QGroupBox("A. 研究計画を一問ずつ決める")
        self.guide_card = card
        card.setMinimumHeight(340)
        card_layout = QVBoxLayout(card)
        guide_help = QLabel(
            "使う場面：アプリが下に表示する質問に、あなたの研究内容を答えます。"
            "回答は研究計画の候補として保存され、反映前に確認画面が出ます。"
        )
        self.guide_help = guide_help
        guide_help.setWordWrap(True)
        guide_help.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        guide_help.setContentsMargins(0, 6, 0, 6)
        guide_help.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        guide_help.setStyleSheet(f"color:{MUTED};")
        self.question_topic = QLabel()
        self.question_topic.setWordWrap(True)
        self.question_topic.setStyleSheet(
            "background:#EAF2F8; border:1px solid #C9DCEB; "
            "border-radius:5px; padding:6px; font-weight:700;"
        )
        self.question = QLabel()
        self.question.setWordWrap(True)
        self.question.setFont(QFont("", 15, QFont.Bold))
        self.why = QLabel()
        self.why.setWordWrap(True)
        self.why.setStyleSheet(f"color:{MUTED};")
        self.answer = QLineEdit()
        self.answer.setPlaceholderText("上の研究計画の質問へ回答（不明なら下のボタン）")
        answer_buttons = QHBoxLayout()
        unknown = QPushButton("分からない")
        unknown.clicked.connect(lambda: self.answer_question("分からない"))
        self.use_ai_candidate_button = QPushButton("この候補をA欄へ入力")
        self.use_ai_candidate_button.setToolTip(
            "上の会話に表示された短い候補だけをAの入力欄へ移します。"
            "自動保存・自動確定はしません。"
        )
        self.use_ai_candidate_button.clicked.connect(self.use_ai_candidate)
        self.use_ai_candidate_button.hide()
        next_button = primary_button("研究計画の回答を保存して次へ", self.answer_question)
        answer_buttons.addStretch()
        answer_buttons.addWidget(self.use_ai_candidate_button)
        answer_buttons.addWidget(unknown)
        answer_buttons.addWidget(next_button)
        card_layout.addWidget(guide_help)
        card_layout.addWidget(self.question_topic)
        card_layout.addWidget(self.question)
        card_layout.addWidget(self.why)
        card_layout.addWidget(self.answer)
        card_layout.addLayout(answer_buttons)
        ask_card = QGroupBox("B. 分からないことを自由に相談する")
        self.ask_card = ask_card
        ask_card.setMinimumHeight(315)
        ask_layout = QVBoxLayout(ask_card)
        ask_help = QLabel(
            "使う場面：Aの質問の意味・回答例、「この解析で良い？」「必要なデータは？」などを"
            "普通のチャットのように相談します。ローカルAIとルールが併用されます。"
            "ローカルAIの回答は説明候補です。会話は保存されますが、"
            "研究計画・解析計画・統計結果には自動反映しません。"
        )
        self.ask_help = ask_help
        ask_help.setWordWrap(True)
        ask_help.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        ask_help.setContentsMargins(0, 6, 0, 6)
        ask_help.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        ask_help.setStyleSheet(f"color:{MUTED};")
        ai_status_row = QHBoxLayout()
        self.local_ai_status_label = QLabel()
        self.local_ai_status_label.setWordWrap(True)
        # 右の設定ボタンとの横並びで幅が変わっても、必要な行数まで伸ばす。
        self.local_ai_status_label.setProperty("responsiveFlexibleHeight", True)
        configure_ai = QPushButton("ローカルAI設定")
        configure_ai.clicked.connect(self.configure_local_ai)
        ai_status_row.addWidget(self.local_ai_status_label, 1)
        ai_status_row.addWidget(configure_ai)
        self.advisor_question = IMESafePlaceholderPlainTextEdit()
        self.advisor_question.setMinimumHeight(110)
        self.advisor_question.setMaximumHeight(150)
        self.advisor_question.document().setDocumentMargin(7)
        self.advisor_question.setPlaceholderText(
            "例：今のAの質問の意味と回答例を教えてください／連続値です／必要なデータは？"
        )
        self.ask_advisor_button = primary_button("質問・返答を送信する", self.ask_advisor)
        ask_buttons = QHBoxLayout()
        ask_buttons.addStretch()
        ask_buttons.addWidget(self.ask_advisor_button)
        ask_layout.addWidget(ask_help)
        ask_layout.addLayout(ai_status_row)
        ask_layout.addWidget(self.advisor_question)
        ask_layout.addLayout(ask_buttons)
        interaction_panel = QWidget(objectName="Page")
        self.interaction_panel = interaction_panel
        interaction_panel.setMinimumHeight(365)
        interaction_layout = QHBoxLayout(interaction_panel)
        interaction_layout.setContentsMargins(0, 16, 0, 0)
        interaction_layout.setSpacing(16)
        interaction_layout.addWidget(card, 1)
        interaction_layout.addWidget(ask_card, 1)
        interaction_scroll = QScrollArea()
        self.interaction_scroll = interaction_scroll
        interaction_scroll.setWidgetResizable(True)
        interaction_scroll.setFrameShape(QFrame.NoFrame)
        interaction_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        interaction_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        interaction_scroll.setStyleSheet(
            "QScrollBar:vertical { background:#EDF2F7; width:14px; "
            "border:1px solid #CBD5E0; border-radius:6px; margin:0; }"
            "QScrollBar::handle:vertical { background:#718096; min-height:34px; "
            "border-radius:5px; margin:2px; }"
            "QScrollBar::handle:vertical:hover { background:#4A5568; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { "
            "background:transparent; }"
        )
        interaction_scroll.setWidget(interaction_panel)
        interaction_container = QWidget(objectName="Page")
        self.interaction_container = interaction_container
        interaction_container_layout = QVBoxLayout(interaction_container)
        interaction_container_layout.setContentsMargins(0, 0, 0, 0)
        interaction_container_layout.setSpacing(5)
        scroll_notice = QFrame()
        self.interaction_scroll_notice = scroll_notice
        scroll_notice.setStyleSheet(
            "QFrame { background:#FFF4D6; border:1px solid #E2C46C; "
            "border-radius:5px; }"
        )
        scroll_notice_layout = QHBoxLayout(scroll_notice)
        scroll_notice_layout.setContentsMargins(9, 5, 7, 5)
        self.interaction_scroll_hint = QLabel(
            "↕ A・B欄は下に続いています。"
            "右端のスクロールバー、または「続きを見る」で移動できます。"
        )
        self.interaction_scroll_hint.setWordWrap(True)
        self.interaction_scroll_hint.setStyleSheet(
            "color:#6B4710;border:none;font-weight:700;"
        )
        self.interaction_scroll_button = QPushButton("続きを見る ↓")
        self.interaction_scroll_button.clicked.connect(
            self.scroll_interaction_content
        )
        scroll_notice_layout.addWidget(self.interaction_scroll_hint, 1)
        scroll_notice_layout.addWidget(self.interaction_scroll_button)
        interaction_container_layout.addWidget(scroll_notice)
        interaction_container_layout.addWidget(interaction_scroll, 1)
        scroll_notice.hide()
        interaction_scroll.verticalScrollBar().rangeChanged.connect(
            self.update_interaction_scroll_notice
        )
        interaction_scroll.verticalScrollBar().valueChanged.connect(
            self.update_interaction_scroll_notice
        )
        QTimer.singleShot(0, self.update_interaction_scroll_notice)
        self.conversation_splitter = QSplitter(Qt.Vertical)
        self.conversation_splitter.setChildrenCollapsible(False)
        self.conversation_splitter.addWidget(self.chat)
        self.conversation_splitter.addWidget(interaction_container)
        self.conversation_splitter.setStretchFactor(0, 2)
        self.conversation_splitter.setStretchFactor(1, 3)
        self.conversation_splitter.setSizes([240, 420])
        brainstorm_layout.addWidget(self.conversation_splitter, 1)
        self.refresh_local_ai_status_label()
        brainstorm_actions = QHBoxLayout()
        revise = QPushButton("これまでの回答を見直す")
        revise.clicked.connect(self.revise_guided_answer)
        assessment = QPushButton("現在の実現可能性を確認")
        assessment.clicked.connect(self.show_assessment)
        propose_plan = QPushButton("壁打ち内容から解析計画の下書き案を作る")
        propose_plan.clicked.connect(lambda: self.offer_plan_draft(False))
        brainstorm_actions.addWidget(revise)
        brainstorm_actions.addWidget(assessment)
        brainstorm_actions.addWidget(propose_plan)
        brainstorm_actions.addStretch()
        brainstorm_layout.addLayout(brainstorm_actions)
        tabs.addTab(brainstorm, "研究計画の整理・相談")

        plan_page = QWidget(objectName="Page")
        plan_outer = QVBoxLayout(plan_page)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        plan_form_widget = QWidget(objectName="Page")
        plan_form = QFormLayout(plan_form_widget)
        self.plan_fields: dict[str, QPlainTextEdit] = {}
        for key, label in (
            ("primary_analysis", "第一候補（主解析）"),
            ("alternative_analyses", "代替候補"),
            ("can_answer", "この方法で分かること"),
            ("cannot_answer", "この方法では分からないこと"),
            ("assumptions", "必要な仮定・モデル診断"),
            ("missing_plan", "欠測値への対応"),
            ("sensitivity_analyses", "感度分析"),
            ("biases", "注意すべき偏り"),
            ("secondary_analyses", "副次解析"),
            ("statistician_questions", "統計家に確認すべき事項"),
        ):
            field = QPlainTextEdit()
            field.setMaximumHeight(90)
            self.plan_fields[key] = field
            plan_form.addRow(label, field)
        variable_box = QWidget()
        variable_layout = QVBoxLayout(variable_box)
        variable_layout.setContentsMargins(0, 0, 0, 0)
        variable_help = QLabel("1行：役割 | 変数名 | 型 | 必須(はい/いいえ) | 下限 | 上限 | 許容値(;区切り)")
        variable_help.setWordWrap(True)
        variable_help.setStyleSheet(f"color:{MUTED};")
        self.variables = QPlainTextEdit()
        self.variables.setMaximumHeight(145)
        variable_layout.addWidget(variable_help)
        variable_layout.addWidget(self.variables)
        plan_form.addRow("必要なデータ項目", variable_box)
        self.plan_versions = QLabel()
        self.plan_versions.setWordWrap(True)
        self.plan_versions.setStyleSheet(f"color:{BLUE};")
        plan_form.addRow("", self.plan_versions)
        plan_buttons = QHBoxLayout()
        save_plan = QPushButton("下書きを保存")
        save_plan.clicked.connect(self.save_plan)
        finalize = primary_button("解析計画を確定", self.finalize_plan)
        plan_buttons.addStretch()
        plan_buttons.addWidget(save_plan)
        plan_buttons.addWidget(finalize)
        plan_form.addRow("", plan_buttons)
        scroll.setWidget(plan_form_widget)
        plan_outer.addWidget(scroll)
        tabs.addTab(plan_page, "解析計画・版管理")

        sample_page = QWidget(objectName="Page")
        sample_layout = QVBoxLayout(sample_page)
        sample_input = QWidget(objectName="Page")
        sample_input.setMaximumWidth(620)
        sample_form = QFormLayout(sample_input)
        self.sample_method = QComboBox()
        self.sample_method.addItems(("独立2群の平均値", "対応のある平均値", "独立2群の割合"))
        self.sample_method.currentTextChanged.connect(self.update_sample_labels)
        self.sample_a = QLineEdit("5")
        self.sample_b = QLineEdit("10")
        self.sample_a_label = QLabel()
        self.sample_b_label = QLabel()
        self.alpha = QLineEdit("0.05")
        self.power = QLineEdit("0.80")
        self.dropout = QLineEdit("0.10")
        sample_form.addRow("計算方法", self.sample_method)
        sample_form.addRow(self.sample_a_label, self.sample_a)
        sample_form.addRow(self.sample_b_label, self.sample_b)
        sample_form.addRow("有意水準", self.alpha)
        sample_form.addRow("検出力", self.power)
        sample_form.addRow("脱落率", self.dropout)
        calculate = primary_button("症例数を計算して保存", self.calculate_sample_size)
        sample_form.addRow("", calculate)
        sample_layout.addWidget(sample_input, alignment=Qt.AlignHCenter)
        result_heading = QLabel("計算結果")
        result_heading.setFont(QFont("", 16, QFont.Bold))
        sample_layout.addWidget(result_heading)
        self.sample_output_tabs = QTabWidget()
        self.sample_result = QPlainTextEdit()
        self.sample_result.setReadOnly(True)
        self.sample_result.setFont(QFont("", 15))
        self.sample_r_code = QPlainTextEdit()
        self.sample_r_code.setReadOnly(True)
        self.sample_raw_result = QPlainTextEdit()
        self.sample_raw_result.setReadOnly(True)
        self.sample_output_tabs.addTab(self.sample_result, "1. 症例数の結果")
        self.sample_output_tabs.addTab(self.sample_r_code, "2. RStudio用再現コード")
        self.sample_output_tabs.addTab(self.sample_raw_result, "3. 構造化データ")
        sample_layout.addWidget(self.sample_output_tabs, 1)
        tabs.addTab(sample_page, "症例数設計")
        self.update_sample_labels()

        history_page = QWidget(objectName="Page")
        history_layout = QVBoxLayout(history_page)
        self.history = QTextBrowser()
        history_layout.addWidget(self.history)
        tabs.addTab(history_page, "更新履歴")

    def closeEvent(self, event: Any) -> None:
        self.app_window.refresh_projects()
        super().closeEvent(event)

    def load_project(self) -> None:
        project = self.service.get_project(self.project_id)
        self.heading.setText(project["name"])
        self.subheading.setText(f"研究ID: {project['study_id']}　｜　段階: {project['stage']}　｜　解析計画: {project['plan_status']}")
        for key, widget in self.overview.items():
            value = str(project.get(key, ""))
            if isinstance(widget, QComboBox):
                widget.setCurrentText(value)
            else:
                widget.setText(value)
        draft = project["plan_draft"]
        for key, field in self.plan_fields.items():
            field.setPlainText(str(draft.get(key, "")))
        lines = []
        for spec in project["required_variables"]:
            lines.append(" | ".join((
                str(spec.get("role", "")), str(spec.get("name", "")), str(spec.get("data_type", "")),
                "はい" if spec.get("required", True) else "いいえ",
                "" if spec.get("minimum") is None else str(spec["minimum"]),
                "" if spec.get("maximum") is None else str(spec["maximum"]),
                ";".join(str(x) for x in spec.get("allowed_values", [])),
            )))
        self.variables.setPlainText("\n".join(lines))
        plans = self.service.list_plan_versions(self.project_id)
        self.plan_versions.setText("確定済み: " + ("、".join(f"Version {p['version']}（{p['finalized_at'][:16]}）" for p in plans) if plans else "なし"))
        self.refresh_chat()
        self.history.setPlainText("\n".join(f"{row['created_at'][:19]}　{row['action']}　{row['details']}" for row in self.service.project_history(self.project_id)))

    def save_overview(self) -> None:
        try:
            changes = {key: (widget.currentText() if isinstance(widget, QComboBox) else widget.text().strip()) for key, widget in self.overview.items()}
            project = self.service.get_project(self.project_id)
            structured = dict(project["structured_design"])
            for guided_key, project_field in PROJECT_FIELD_BY_GUIDED_KEY.items():
                value = str(changes.get(project_field, "")).strip()
                if value:
                    structured[guided_key] = value
                elif str(project.get(project_field, "")).strip():
                    structured.pop(guided_key, None)
            changes["structured_design"] = structured
            self.service.update_project(self.project_id, **changes)
            self.load_project()
            info(self, "保存しました", "研究設計をローカルDBへ保存しました。")
        except Exception as exc:
            error(self, "保存できませんでした", exc)

    def _scroll_chat_to_latest_user_card(self) -> None:
        """最新の利用者入力カードの上端を、履歴表示の上端に合わせる。"""
        self.chat.scrollToAnchor("conversation-focus")
        conversation_text = self.chat.toPlainText()
        cursor = self.chat.textCursor()
        cursor.setPosition(conversation_scroll_target(conversation_text))
        label_top = self.chat.cursorRect(cursor).top()
        # scrollToAnchorは「見える範囲へ入れる」動作のため、アンカーが
        # すでに見えていると前のカードの下半分が残る。ラベル位置を
        # 表示上端から18pxに固定し、カード全体をきれいに表示する。
        scrollbar = self.chat.verticalScrollBar()
        scrollbar.setValue(
            max(0, min(scrollbar.maximum(), scrollbar.value() + label_top - 18))
        )

    def refresh_chat(self) -> None:
        entries = self.service.list_brainstorm_entries(self.project_id)
        self.chat.setHtml(format_brainstorm_conversation(entries))
        # HTMLレイアウト完了後に、最新の利用者カードの上端へ合わせる。
        # 文字の途中ではなくカード直前のアンカーなので、上下の文字切れを防げる。
        self._scroll_chat_to_latest_user_card()
        QTimer.singleShot(0, self._scroll_chat_to_latest_user_card)
        project = self.service.get_project(self.project_id)
        answered_count, total_count = self.interview.progress(project["structured_design"], project)
        structured = project["structured_design"]
        primary_value = str(
            structured.get("primary_outcome") or project["primary_outcome"] or ""
        )
        design_value = str(structured.get("design") or project["design"] or "")
        primary_candidate = primary_value or "未決定（壁打ちで確認中）"
        design_candidate = design_value or "未決定（壁打ちで確認中）"
        primary_status = (
            "未決定"
            if not primary_value
            else (
                "研究設計へ反映済み"
                if primary_value == str(project["primary_outcome"])
                else "候補のまま（研究設計へ未反映）"
            )
        )
        design_status = (
            "未決定"
            if not design_value
            else (
                "研究設計へ反映済み"
                if design_value == str(project["design"])
                else "候補のまま（研究設計へ未反映）"
            )
        )
        self.wall_summary.setText(
            f"現在の主要評価項目候補：{primary_candidate}（{primary_status}）　｜　"
            f"研究デザイン：{design_candidate}（{design_status}）　｜　"
            f"整理済み：{answered_count}/{total_count}項目"
        )
        self.current_question = self.interview.next_question(project["structured_design"], project)
        if self.current_question:
            topic = GUIDED_TOPIC_LABELS.get(self.current_question["key"], "研究計画")
            self.question_topic.setText(
                f"今回確認する項目：{topic}（{answered_count + 1}/{total_count}）"
                "　※今はこの項目だけに答えてください。"
            )
            self.question.setText(self.current_question["question"])
            self.why.setText("なぜ聞くのか：" + self.current_question["why"])
            self.answer.setEnabled(True)
        else:
            self.question_topic.setText("研究計画の基本項目を一通り確認しました。")
            self.question.setText("基本質問への回答が一通りそろいました。")
            self.why.setText("実現可能性の判定を確認してください。")
            self.answer.setEnabled(False)
        current_key = str(self.current_question.get("key", "")) if self.current_question else ""
        self.current_ai_candidate = latest_a_candidate(entries, current_key)
        self.use_ai_candidate_button.setVisible(bool(self.current_ai_candidate))
        # 動的に入れ替えた質問文を、現在のウィンドウ幅でもう一度採寸する。
        self._schedule_responsive_update()
        # 高さが足りない場合は、Aの現在の質問とBのAI状態が
        # どちらも途中で切れにくい高さへ移動する。
        QTimer.singleShot(
            0,
            lambda: self.interaction_scroll.ensureWidgetVisible(
                self.local_ai_status_label, 12, 12
            ),
        )

    def use_ai_candidate(self) -> None:
        if not self.current_ai_candidate or not self.current_question:
            return
        self.answer.setText(self.current_ai_candidate)
        self.answer.setFocus()
        self.answer.selectAll()

    def answer_question(self, preset: Any = None) -> None:
        if not self.current_question:
            return
        answer_text = preset if isinstance(preset, str) else self.answer.text().strip()
        if not answer_text:
            info(self, "回答を入力してください", "分からない場合は「分からない」を選べます。")
            return
        if self.advisor.looks_like_question(answer_text):
            self.answer.clear()
            self.ask_advisor(answer_text)
            return
        try:
            question = self.current_question
            entries = self.service.list_brainstorm_entries(self.project_id)
            if not entries or entries[-1].get("question_key") != question["key"] or entries[-1]["role"] != "assistant":
                self.service.add_brainstorm_entry(self.project_id, "assistant", question["question"] + "\n" + question["why"], question["key"])
            sync_project_field = self.confirm_guided_field_reflection(
                question["key"], answer_text
            )
            updated = self.service.answer_guided_question(
                self.project_id,
                question["key"],
                answer_text,
                sync_project_field=sync_project_field,
            )
            feedback = self.interview.feedback(question["key"], answer_text, updated)
            project_field = PROJECT_FIELD_BY_GUIDED_KEY.get(question["key"])
            if project_field and answer_text != "分からない":
                label = GUIDED_FIELD_LABELS[question["key"]]
                reflection = (
                    f"確認後、「現在の研究設計」の［{label}］へ反映しました。"
                    if sync_project_field
                    else f"［{label}］へはまだ反映せず、壁打ち候補として保存しました。"
                )
                feedback = f"{feedback}\n{reflection}" if feedback else reflection
            if feedback:
                self.service.add_brainstorm_entry(
                    self.project_id, "assistant", "整理結果：\n" + feedback, f"feedback:{question['key']}"
                )
            self.answer.clear()
            self.load_project()
            if question["key"] in {"comparator", "purpose_type"}:
                self.offer_plan_draft(True)
        except Exception as exc:
            error(self, "保存できませんでした", exc)

    def revise_guided_answer(self) -> None:
        project = self.service.get_project(self.project_id)
        answered = self.interview.answered_items(project["structured_design"])
        if not answered:
            info(self, "見直す回答がありません", "まずガイド質問へ一つ以上回答してください。")
            return
        dialog = GuidedRevisionDialog(self, answered)
        if dialog.exec() != QDialog.Accepted or not dialog.result_data:
            return
        try:
            result = dialog.result_data
            original = next(item["answer"] for item in answered if item["key"] == result["key"])
            if result["answer"] == original:
                project_field = PROJECT_FIELD_BY_GUIDED_KEY.get(result["key"])
                already_reflected = bool(
                    project_field
                    and str(project.get(project_field, "")).strip() == result["answer"]
                )
                if not project_field or already_reflected:
                    info(self, "変更はありません", "内容が変更されていないため、履歴は追加しませんでした。")
                    return
                if not self.confirm_guided_field_reflection(
                    result["key"], result["answer"]
                ):
                    info(
                        self,
                        "候補のまま保持しました",
                        "研究設計へは反映せず、壁打ち候補として保持しています。",
                    )
                    return
                self.service.reflect_guided_candidate(
                    self.project_id, result["key"]
                )
                self.service.add_brainstorm_entry(
                    self.project_id,
                    "assistant",
                    f"確認後、壁打ち候補を「現在の研究設計」の［{result['label']}］へ反映しました。",
                    f"reflection:{result['key']}",
                )
                self.load_project()
                return
            sync_project_field = self.confirm_guided_field_reflection(
                result["key"], result["answer"]
            )
            updated = self.service.revise_guided_answer(
                self.project_id,
                result["key"],
                result["answer"],
                result["label"],
                result["reason"],
                sync_project_field=sync_project_field,
            )
            feedback = self.interview.feedback(result["key"], result["answer"], updated)
            project_field = PROJECT_FIELD_BY_GUIDED_KEY.get(result["key"])
            if project_field and result["answer"] != "分からない":
                reflection = (
                    f"確認後、「現在の研究設計」の［{result['label']}］へ反映しました。"
                    if sync_project_field
                    else f"［{result['label']}］へは反映せず、壁打ち候補として更新しました。"
                )
                feedback = f"{feedback}\n{reflection}" if feedback else reflection
            if feedback:
                self.service.add_brainstorm_entry(
                    self.project_id, "assistant", "見直し後の整理：\n" + feedback, f"feedback:{result['key']}"
                )
            self.load_project()
        except Exception as exc:
            error(self, "変更できませんでした", exc)

    def ask_advisor(self, preset: Any = None) -> None:
        question_text = preset if isinstance(preset, str) else self.advisor_question.toPlainText().strip()
        if not question_text:
            info(self, "質問を入力してください", "研究設計について知りたいことを普段の言葉で入力できます。")
            return
        try:
            project = self.service.get_project(self.project_id)
            entries = self.service.list_brainstorm_entries(self.project_id)
            rule_response = self.advisor.answer(
                question_text,
                project,
                entries,
                current_question=self.current_question,
            )
            settings = self.local_ai_settings.load()
            if not settings.enabled:
                self._save_advisor_exchange(question_text, "回答（ルール支援）：\n" + rule_response, "advisor_answer")
                return

            prompt = self.local_chat.build_prompt(
                question_text,
                project,
                entries,
                self.current_question,
                rule_guidance=rule_response,
            )
            if settings.confirm_each_send:
                dialog = ScrollableConfirmationDialog(
                    self,
                    "ローカルAIへ渡す内容の確認",
                    f"この内容は{local_device_name()}内の取得済みモデルにだけ渡します。"
                    "患者識別情報が含まれていないか確認してください。",
                    self.local_chat.preview(prompt),
                    f"{local_device_name()}内のAIで回答を作る",
                    "キャンセル",
                    "今後はこの確認画面を表示しない",
                )
                if dialog.exec() != QDialog.Accepted:
                    return
                if (
                    dialog.do_not_show_again is not None
                    and dialog.do_not_show_again.isChecked()
                ):
                    settings = LocalAISettings(
                        version=settings.version,
                        enabled=settings.enabled,
                        provider=settings.provider,
                        model=settings.model,
                        confirm_each_send=False,
                    )
                    self.local_ai_settings.save(settings)
                    self.refresh_local_ai_status_label()

            current_question = dict(self.current_question) if self.current_question else None

            def work() -> dict[str, Any]:
                try:
                    result = self.local_chat.chat(
                        settings,
                        question_text,
                        project,
                        entries,
                        current_question,
                        rule_guidance=rule_response,
                    )
                    return {
                        "mode": "local_llm",
                        "model": result.model,
                        "answer": result.answer,
                        "a_candidate": result.a_candidate or "",
                        "a_candidate_key": result.a_candidate_key or "",
                    }
                except Exception as exc:
                    return {
                        "mode": "fallback",
                        "model": settings.model,
                        "answer": rule_response,
                        "error": str(exc)[:300],
                    }

            def done(result: dict[str, Any]) -> None:
                if result["mode"] == "local_llm":
                    response = (
                        f"回答（ローカルAI: {result['model']} ＋ ルール確認）：\n"
                        + result["answer"]
                    )
                    if result.get("a_candidate") and result.get("a_candidate_key"):
                        response += (
                            f"\n\n[[A_CANDIDATE|{result['a_candidate_key']}]]\n"
                            f"{result['a_candidate']}\n"
                            "[[/A_CANDIDATE]]"
                        )
                    key = "local_llm_answer"
                else:
                    response = (
                        "【ローカルAIを使用できなかったため、ルール支援で回答しました】\n"
                        f"理由: {result.get('error', '不明')}\n\n回答：\n{result['answer']}"
                    )
                    key = "advisor_answer"
                self._save_advisor_exchange(question_text, response, key)

            self.tasks.run(self, f"{local_device_name()}内のAIが回答を作成しています…", work, done)
        except Exception as exc:
            error(self, "回答を作成できませんでした", exc)

    def _save_advisor_exchange(self, question: str, response: str, response_key: str) -> None:
        self.service.add_brainstorm_entry(self.project_id, "user", question, "user_question")
        self.service.add_brainstorm_entry(self.project_id, "assistant", response, response_key)
        self.advisor_question.clear()
        self.refresh_chat()

    def refresh_local_ai_status_label(self) -> None:
        settings = self.local_ai_settings.load()
        if settings.enabled:
            text = (
                f"ローカルAI：有効（{settings.model}）。"
                "実行時に端末内モデルを確認し、使えない場合はルール支援へ戻ります。"
            )
            style = "background:#E7F2EF;color:#174B45;padding:7px;border-radius:5px;"
        else:
            text = "ローカルAI：無効。現在はルール支援で回答します。"
            style = "background:#FFF4D6;color:#6B4710;padding:7px;border-radius:5px;"
        self.local_ai_status_label.setText(text)
        self.local_ai_status_label.setStyleSheet(style)

    def configure_local_ai(self) -> None:
        settings = self.local_ai_settings.load()

        def done(status: LocalLLMStatus) -> None:
            dialog = LocalAISettingsDialog(self, settings, status)
            if dialog.exec() != QDialog.Accepted or dialog.result_settings is None:
                return
            try:
                self.local_ai_settings.save(dialog.result_settings)
                self.refresh_local_ai_status_label()
                info(
                    self,
                    "ローカルAI設定を保存しました",
                    "Bの次の会話から設定が反映されます。"
                    "Aの研究計画には自動反映しません。",
                )
            except Exception as exc:
                error(self, "設定を保存できませんでした", exc)

        provider = self.local_chat.provider
        self.tasks.run(self, "Ollamaと端末内モデルを確認しています…", provider.status, done)

    def confirm_guided_field_reflection(self, question_key: str, answer: str) -> bool:
        project_field = PROJECT_FIELD_BY_GUIDED_KEY.get(question_key)
        if not project_field or answer.strip() == "分からない":
            return False
        project = self.service.get_project(self.project_id)
        label = GUIDED_FIELD_LABELS[question_key]
        current = str(project.get(project_field, "")).strip() or "未設定"
        return confirm_with_labels(
            self,
            "研究設計への反映確認",
            f"次の壁打ち回答を「現在の研究設計」の［{label}］へ反映してよいですか？\n\n"
            f"【現在】\n{current}\n\n"
            f"【今回の候補】\n{answer.strip()}\n\n"
            "「候補としてだけ保存」を選んだ場合も回答は失われません。"
            "壁打ち候補として保存し、後から「これまでの回答を見直す」で変更できます。",
            "この内容を研究設計へ反映",
            "候補としてだけ保存",
        )

    @staticmethod
    def format_plan_proposal(
        proposal: dict[str, Any], current_plan: dict[str, Any], has_variables: bool
    ) -> str:
        lines = [
            f"研究の型（暫定）：{proposal['study_type']}",
            "",
            "【この候補を作る根拠】",
        ]
        lines.extend(f"・{label}：{value}" for label, value in proposal["basis"].items())
        lines.extend(["", "【解析計画の下書き候補】"])
        for key, value in proposal["plan"].items():
            current = str(current_plan.get(key, "")).strip()
            action = "空欄へ反映" if not current else "既存内容を保持（上書きしません）"
            lines.extend([f"\n■ {PLAN_FIELD_LABELS[key]}　［{action}］", str(value)])
        variable_action = "既存内容を保持（上書きしません）" if has_variables else "空欄へ反映"
        lines.extend(["", f"【必要なデータ項目】［{variable_action}］"])
        for item in proposal["required_variables"]:
            lines.append(
                f"・{item['role']} | {item['name']} | {item['data_type']} | "
                f"{'必須' if item.get('required', True) else '任意'}"
            )
        lines.extend(["", "【重要】", proposal["note"]])
        return "\n".join(lines)

    def offer_plan_draft(self, automatic: bool = False) -> None:
        project = self.service.get_project(self.project_id)
        proposal = self.interview.plan_draft_proposal(project)
        if not proposal["ready"]:
            if not automatic:
                info(
                    self,
                    "下書き案を作るための情報が不足しています",
                    "次の項目を壁打ちで確認してください。\n\n"
                    + "\n".join(f"・{item}" for item in proposal["missing"]),
                )
            return
        current_plan = dict(project["plan_draft"])
        if automatic and current_plan.get("primary_analysis", "").strip():
            return
        preview = self.format_plan_proposal(
            proposal, current_plan, bool(project["required_variables"])
        )
        dialog = ScrollableConfirmationDialog(
            self,
            "壁打ち内容から作成した解析計画案",
            "内容を確認してください。反映しても「下書き」であり、解析計画は確定されません。"
            "既に入力済みの欄は上書きしません。",
            preview,
            "空欄へ反映して解析計画を確認",
        )
        if dialog.exec() != QDialog.Accepted:
            return
        merged = dict(current_plan)
        applied_labels: list[str] = []
        for key, candidate in proposal["plan"].items():
            if not str(merged.get(key, "")).strip():
                merged[key] = candidate
                applied_labels.append(PLAN_FIELD_LABELS[key])
        variables = (
            list(project["required_variables"])
            if project["required_variables"]
            else list(proposal["required_variables"])
        )
        self.service.update_project(
            self.project_id,
            plan_draft=merged,
            required_variables=variables,
        )
        summary = (
            "確認後、壁打ち内容から作成した解析計画候補を下書きへ反映しました。\n"
            "反映した欄：" + ("、".join(applied_labels) if applied_labels else "なし（既存内容を保持）")
            + "\n解析計画はまだ確定されていません。"
        )
        self.service.add_brainstorm_entry(
            self.project_id, "assistant", summary, "plan_draft_reflection"
        )
        self.load_project()
        self.tabs.setCurrentIndex(2)
        info(
            self,
            "解析計画の下書きへ反映しました",
            "「解析計画・版管理」へ移動しました。内容を確認・修正してください。\n"
            "この操作だけではVersion 1.0として確定されません。",
        )

    def show_assessment(self) -> None:
        assessment = self.interview.assess(self.service.get_project(self.project_id)["structured_design"])
        lines = [f"判定：{assessment['classification']}", f"理由：{assessment['reason']}"]
        for key, title in (("conditions", "必要な条件"), ("improvements", "改善案"), ("alternatives", "代替案"), ("warnings", "注意点"), ("missing_questions", "未決定事項")):
            if assessment[key]:
                lines.append(f"\n{title}:\n" + "\n".join(f"・{item}" for item in assessment[key]))
        lines.append("\n" + assessment["important_note"])
        ScrollableTextDialog(self, "実現可能性のルール判定", "\n".join(lines)).exec()

    def _collect_plan(self) -> dict[str, Any]:
        return {key: field.toPlainText().strip() for key, field in self.plan_fields.items()}

    def _parse_variables(self) -> list[dict[str, Any]]:
        specs = []
        for number, line in enumerate(self.variables.toPlainText().splitlines(), 1):
            if not line.strip():
                continue
            parts = [part.strip() for part in line.split("|")]
            if len(parts) < 3:
                raise ValueError(f"必要データ項目の{number}行目は「役割 | 変数名 | 型」で入力してください。")
            parts += [""] * (7 - len(parts))
            try:
                minimum = float(parts[4]) if parts[4] else None
                maximum = float(parts[5]) if parts[5] else None
            except ValueError as exc:
                raise ValueError(f"{number}行目の下限・上限は数値で入力してください。") from exc
            specs.append({
                "role": parts[0], "name": parts[1], "data_type": parts[2],
                "required": parts[3].lower() not in {"いいえ", "no", "false", "0"},
                "minimum": minimum, "maximum": maximum,
                "allowed_values": [value.strip() for value in parts[6].split(";") if value.strip()],
            })
        return specs

    def save_plan(self, *_args: Any, silent: bool = False) -> None:
        try:
            self.service.save_plan_draft(self.project_id, self._collect_plan(), self._parse_variables())
            self.load_project()
            if not silent:
                info(self, "下書きを保存しました", "確定前の解析計画として保存しました。")
        except Exception as exc:
            error(self, "保存できませんでした", exc)

    def finalize_plan(self) -> None:
        try:
            plan, variables = self._collect_plan(), self._parse_variables()
            latest = self.service.latest_plan(self.project_id)
            if latest:
                box = QMessageBox(self)
                box.setWindowTitle("変更区分")
                box.setText(f"現在の確定版はVersion {latest['version']}です。変更区分を選んでください。")
                minor = box.addButton("定義・説明の修正（minor）", QMessageBox.AcceptRole)
                major = box.addButton("主解析など重要な変更（major）", QMessageBox.DestructiveRole)
                box.addButton(QMessageBox.Cancel)
                box.exec()
                if box.clickedButton() not in {minor, major}:
                    return
                change_type = "major" if box.clickedButton() == major else "minor"
                summary_dialog = QDialog(self)
                summary_dialog.setWindowTitle("変更理由")
                summary_layout = QVBoxLayout(summary_dialog)
                summary_field = QLineEdit()
                summary_layout.addWidget(QLabel("何を変更したか入力してください。"))
                summary_layout.addWidget(summary_field)
                buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
                buttons.accepted.connect(summary_dialog.accept)
                buttons.rejected.connect(summary_dialog.reject)
                summary_layout.addWidget(buttons)
                if summary_dialog.exec() != QDialog.Accepted:
                    return
                summary = summary_field.text().strip()
            else:
                change_type, summary = "initial", "初回確定"
            if not confirm(self, "解析計画を確定しますか？", "確定内容は上書きできません。次の変更は新しいVersionになります。"):
                return
            self.service.save_plan_draft(self.project_id, plan, variables)
            finalized = self.service.finalize_plan(self.project_id, plan, summary, change_type)
            self.load_project()
            info(self, "確定しました", f"解析計画 Version {finalized['version']} として確定しました。")
        except Exception as exc:
            error(self, "確定できませんでした", exc)

    def update_sample_labels(self) -> None:
        labels = {
            "独立2群の平均値": ("検出したい群間差", "共通標準偏差"),
            "対応のある平均値": ("検出したい平均変化量", "差の標準偏差"),
            "独立2群の割合": ("群1の予想割合", "群2の予想割合"),
        }[self.sample_method.currentText()]
        self.sample_a_label.setText(labels[0])
        self.sample_b_label.setText(labels[1])

    def calculate_sample_size(self) -> None:
        try:
            a, b = float(self.sample_a.text()), float(self.sample_b.text())
            alpha, power, dropout = float(self.alpha.text()), float(self.power.text()), float(self.dropout.text())
            method = self.sample_method.currentText()
        except ValueError:
            error(self, "入力を確認してください", "症例数の仮定は半角数字で入力してください。")
            return

        def work() -> dict[str, Any]:
            if method == "独立2群の平均値":
                result = self.sample_engine.two_sample_means(a, b, alpha, power, dropout)
            elif method == "対応のある平均値":
                result = self.sample_engine.paired_means(a, b, alpha, power, dropout)
            else:
                result = self.sample_engine.two_proportions(a, b, alpha, power, dropout)
            stored_result = {key: value for key, value in result.items() if key != "code"}
            self.service.save_sample_size(
                self.project_id,
                result["method"],
                result["inputs"],
                stored_result,
                result["code"],
            )
            return result

        def done(result: dict[str, Any]) -> None:
            self.sample_result.setPlainText(format_sample_size_report(result))
            self.sample_r_code.setPlainText(str(result.get("code", "")))
            self.sample_raw_result.setPlainText(
                pretty({key: value for key, value in result.items() if key != "code"})
            )
            self.sample_output_tabs.setCurrentIndex(0)
            self.load_project()

        self.tasks.run(self, "症例数を計算しています…", work, done)


class MappingDialog(ResponsiveDialog):
    def __init__(
        self,
        parent: QWidget,
        specs: list[dict[str, Any]],
        columns: list[str],
        initial_mapping: dict[str, str] | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("解析計画の変数とデータ列の対応")
        self.resize(850, 620)
        self.result_mapping: dict[str, str] | None = None
        layout = QVBoxLayout(self)
        guidance = QLabel("解析計画上の変数ごとに、実際のデータ列を選択してください。")
        guidance.setWordWrap(True)
        layout.addWidget(guidance)
        self.table = QTableWidget(len(specs), 4)
        self.table.setHorizontalHeaderLabels(("役割", "計画上の変数", "型", "実データの列"))
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.combos: dict[str, QComboBox] = {}
        initial_mapping = initial_mapping or {}
        for row, spec in enumerate(specs):
            name = str(spec.get("name", ""))
            for column, value in enumerate((spec.get("role", ""), name, spec.get("data_type", ""))):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
            combo = QComboBox()
            combo.addItems(["", *columns])
            if initial_mapping.get(name) in columns:
                combo.setCurrentText(initial_mapping[name])
            elif name in columns:
                combo.setCurrentText(name)
            self.combos[name] = combo
            self.table.setCellWidget(row, 3, combo)
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("対応を保存")
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def submit(self) -> None:
        self.result_mapping = {name: combo.currentText() for name, combo in self.combos.items() if combo.currentText()}
        self.accept()


class VariableSelectionDialog(ResponsiveDialog):
    def __init__(self, parent: QWidget, columns: list[str], selected: list[str]):
        super().__init__(parent)
        self.setWindowTitle("解析に含める変数を選択")
        self.resize(520, 600)
        self.selected_columns: list[str] | None = None
        layout = QVBoxLayout(self)
        guidance = QLabel(
            "患者背景表、回帰分析などに含める列を選択してください。"
            "患者名・診療録番号などの直接識別子は選択しないでください。"
        )
        guidance.setWordWrap(True)
        layout.addWidget(guidance)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        page_layout = QVBoxLayout(page)
        self.checkboxes: dict[str, QCheckBox] = {}
        selected_set = set(selected)
        for column in columns:
            checkbox = QCheckBox(column)
            checkbox.setChecked(column in selected_set)
            self.checkboxes[column] = checkbox
            page_layout.addWidget(checkbox)
        page_layout.addStretch()
        scroll.setWidget(page)
        layout.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("選択を反映")
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def submit(self) -> None:
        self.selected_columns = [name for name, checkbox in self.checkboxes.items() if checkbox.isChecked()]
        self.accept()


class AnalysisRunDialog(ResponsiveDialog):
    def __init__(self, parent: QWidget, run: dict[str, Any]):
        super().__init__(parent)
        self.setWindowTitle(f"保存済み解析：{run.get('method', '解析結果')}")
        self.resize(1050, 760)
        layout = QVBoxLayout(self)
        result = json.loads(str(run.get("result_json", "{}")))
        paths = json.loads(str(run.get("graph_paths_json", "[]")))
        heading = QLabel(
            f"{run.get('method', '解析')}　｜　{run.get('classification', '')}　｜　"
            f"解析計画 Version {run.get('plan_version') or '未設定'}\n"
            f"実行日時：{run.get('executed_at', '')}　｜　Run ID：{run.get('id', '')}"
        )
        heading.setWordWrap(True)
        heading.setStyleSheet("background:#EAF3F9;padding:10px;font-weight:700;")
        layout.addWidget(heading)
        tabs = QTabWidget()
        summary = QPlainTextEdit()
        summary.setReadOnly(True)
        summary.setPlainText(format_analysis_report(result, str(run.get("id", ""))))
        files = QPlainTextEdit()
        files.setReadOnly(True)
        files.setPlainText(
            "保存ファイル\n" + ("\n".join(f"・{path}" for path in paths) if paths else "このRunには個別ファイルが登録されていません。結果とコードはDBに保存されています。")
        )
        code = QPlainTextEdit()
        code.setReadOnly(True)
        code.setPlainText(str(run.get("code", "")))
        r_code_text = str(run.get("r_code", "")).strip()
        if not r_code_text:
            try:
                method_key = next(
                    key for key, label in METHOD_LABELS.items() if label == run.get("method")
                )
                r_code_text = RCodeGenerator().build(
                    Path(str(run.get("input_path", ""))),
                    method_key,
                    json.loads(str(run.get("variables_json", "{}"))),
                    str(run.get("input_hash", "")),
                )
            except Exception:
                r_code_text = (
                    "この過去RunにはRStudio用コードが保存されていません。"
                    "同じ解析を再実行すると完全版Rコードを保存できます。"
                )
        r_code = QPlainTextEdit()
        r_code.setReadOnly(True)
        r_code.setPlainText(r_code_text)
        tabs.addTab(summary, "結論・要約")
        tabs.addTab(files, "保存ファイル")
        tabs.addTab(r_code, "RStudio用完全版コード")
        tabs.addTab(code, "アプリ内再実行用Python")
        layout.addWidget(tabs, 1)
        buttons = QHBoxLayout()
        existing_paths = [Path(path) for path in paths if Path(path).exists()]
        open_folder = QPushButton(f"保存フォルダを{file_manager_name()}で開く")
        open_folder.setEnabled(bool(existing_paths))
        if existing_paths:
            open_folder.clicked.connect(
                lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(existing_paths[0].parent)))
            )
        close = primary_button("閉じる", self.accept)
        buttons.addWidget(open_folder)
        buttons.addStretch()
        buttons.addWidget(close)
        layout.addLayout(buttons)


class ScaledImageLabel(QLabel):
    """元画像を保持し、表示枠の変更時に縦横比を保って全体を再描画する。"""

    def __init__(self, placeholder: str = "Figureは解析実行後にここへ表示されます。"):
        super().__init__(placeholder)
        self._source_pixmap = QPixmap()
        self.setAlignment(Qt.AlignCenter)

    def set_image(self, path: Path) -> bool:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self._source_pixmap = QPixmap()
            self.setPixmap(QPixmap())
            self.setText("Figureファイルを読み込めませんでした。保存ファイル一覧を確認してください。")
            return False
        self._source_pixmap = pixmap
        self.setText("")
        self._render_scaled()
        return True

    def clear_image(self, message: str) -> None:
        self._source_pixmap = QPixmap()
        self.setPixmap(QPixmap())
        self.setText(message)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._render_scaled()

    def _render_scaled(self) -> None:
        if self._source_pixmap.isNull() or self.width() < 2 or self.height() < 2:
            return
        target = self.contentsRect().size()
        self.setPixmap(
            self._source_pixmap.scaled(target, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )


class FigureViewerDialog(ResponsiveDialog):
    def __init__(self, parent: QWidget, path: Path):
        super().__init__(parent)
        self.path = path
        self.setWindowTitle(f"Figureを大きく表示 — {path.name}")
        screen = QApplication.primaryScreen()
        if screen:
            available = screen.availableGeometry()
            self.resize(int(available.width() * 0.9), int(available.height() * 0.88))
        else:
            self.resize(1100, 760)
        layout = QVBoxLayout(self)
        self.image = ScaledImageLabel()
        self.image.setStyleSheet("background:white;border:1px solid #DCE3EA;padding:8px;")
        self.image.setMinimumSize(500, 320)
        self.image.set_image(path)
        layout.addWidget(self.image, 1)
        path_label = QLabel(str(path))
        path_label.setWordWrap(True)
        path_label.setStyleSheet(f"color:{MUTED};")
        layout.addWidget(path_label)
        buttons = QHBoxLayout()
        open_file = QPushButton("PNGを標準アプリで開く")
        open_file.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
        open_folder = QPushButton(f"保存フォルダを{file_manager_name()}で開く")
        open_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))))
        close = primary_button("閉じる", self.accept)
        buttons.addWidget(open_file)
        buttons.addWidget(open_folder)
        buttons.addStretch()
        buttons.addWidget(close)
        layout.addLayout(buttons)


class AnalysisWindow(ResponsiveMainWindow):
    def __init__(self, app: MainWindow, project_id: str):
        super().__init__(app)
        self.app_window = app
        self.service = app.projects
        self.paths = app.paths
        self.tasks = app.tasks
        self.project_id = project_id
        self.project = self.service.get_project(project_id)
        self.latest_plan = self.service.latest_plan(project_id)
        self.data: pd.DataFrame | None = None
        self.data_file: dict[str, Any] | None = None
        self.mapping: dict[str, str] = {}
        self.validation: dict[str, Any] | None = None
        self.stats = StatisticalEngine()
        self.validator = DataValidationEngine()
        self.charts = ChartEngine()
        self.reporting = ReportingEngine(self.paths.results)
        self.r_code_generator = RCodeGenerator()
        self.last_output_directory: Path | None = None
        self.current_figure_path: Path | None = None
        self.setWindowTitle("ローカル統計解析 — MedStudy Local")
        screen = QApplication.primaryScreen()
        if screen:
            available = screen.availableGeometry()
            self.resize(
                min(1400, max(900, int(available.width() * 0.92))),
                min(900, max(650, int(available.height() * 0.86))),
            )
        else:
            self.resize(1200, 780)
        self._build()
        self._enable_responsive_typography(1400, 900)

    def _build(self) -> None:
        page = QWidget(objectName="Page")
        self.setCentralWidget(page)
        layout = QVBoxLayout(page)
        title_row = QHBoxLayout()
        title = QLabel(self.project["name"])
        title.setWordWrap(True)
        title.setFont(QFont("", 24, QFont.Bold))
        title_row.addWidget(title)
        title_row.addStretch()
        version = QLabel(f"MedStudy Local v{__version__}")
        version.setStyleSheet(f"color:{MUTED};")
        title_row.addWidget(version)
        layout.addLayout(title_row)
        outcome = QLabel(f"主要評価項目：{self.project['primary_outcome'] or '未設定'}")
        outcome.setWordWrap(True)
        outcome.setFont(QFont("", 17, QFont.Bold))
        outcome.setStyleSheet("background:#FFF4D6;color:#6B4710;padding:10px;font-weight:700;")
        layout.addWidget(outcome)
        plan = self.latest_plan
        plan_info = (
            f"研究ID: {self.project['study_id']}　｜　研究デザイン: {self.project['design'] or '未設定'}\n"
            f"研究目的: {self.project['purpose'] or '未設定'}\n"
            f"確定済み主解析: {(plan['plan'].get('primary_analysis') if plan else '') or '確定計画なし'}\n"
            f"解析計画: {('Version ' + plan['version'] + ' / ' + plan['finalized_at'][:10]) if plan else '未確定'}"
        )
        label = QLabel(plan_info)
        label.setWordWrap(True)
        label.setStyleSheet("background:white;padding:10px;border:1px solid #DCE3EA;")
        layout.addWidget(label)
        tabs = QTabWidget()
        self.main_tabs = tabs
        tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        tabs.setMinimumHeight(300)
        layout.addWidget(tabs, 1)

        intake = QWidget(objectName="Page")
        intake_layout = QVBoxLayout(intake)
        intake_buttons = QHBoxLayout()
        choose = primary_button("CSV / Excelを選択", self.choose_data)
        self.map_button = QPushButton("列を対応づける")
        self.map_button.clicked.connect(self.map_columns)
        self.map_button.setEnabled(False)
        self.validate_button = QPushButton("解析前チェック")
        self.validate_button.clicked.connect(self.validate_data)
        self.validate_button.setEnabled(False)
        intake_buttons.addWidget(choose)
        intake_buttons.addWidget(self.map_button)
        intake_buttons.addWidget(self.validate_button)
        intake_buttons.addStretch()
        intake_layout.addLayout(intake_buttons)
        self.data_label = QLabel("データ未選択")
        self.data_label.setWordWrap(True)
        self.data_label.setStyleSheet(f"color:{MUTED};")
        intake_layout.addWidget(self.data_label)
        self.mapping_status = QLabel("列対応：未実施")
        self.mapping_status.setWordWrap(True)
        self.mapping_status.setStyleSheet("background:#FFF4D6;color:#6B4710;padding:8px;font-weight:700;")
        intake_layout.addWidget(self.mapping_status)
        self.validation_result = QPlainTextEdit()
        self.validation_result.setReadOnly(True)
        intake_layout.addWidget(self.validation_result, 1)
        tabs.addTab(intake, "1. データ読込・対応・確認")

        execute = QWidget(objectName="Page")
        execute_layout = QVBoxLayout(execute)
        resize_hint = QLabel(
            "解析条件と結果の境界線は上下にドラッグできます。画面が小さい場合、解析条件欄の中をスクロールできます。"
        )
        resize_hint.setWordWrap(True)
        resize_hint.setStyleSheet(f"color:{MUTED};")
        execute_layout.addWidget(resize_hint)
        self.execute_splitter = QSplitter(Qt.Vertical)
        self.execute_splitter.setChildrenCollapsible(False)
        execute_layout.addWidget(self.execute_splitter, 1)

        controls_scroll = QScrollArea()
        self.analysis_controls_scroll = controls_scroll
        controls_scroll.setWidgetResizable(True)
        controls_scroll.setFrameShape(QFrame.NoFrame)
        controls = QWidget(objectName="Page")
        controls_layout = QVBoxLayout(controls)
        self.analysis_explanation = QLabel()
        self.analysis_explanation.setWordWrap(True)
        self.analysis_explanation.setStyleSheet(
            "background:#EAF3F9;color:#183B56;padding:12px;border:1px solid #BCD2E2;font-weight:600;"
        )
        controls_layout.addWidget(self.analysis_explanation)
        form = QFormLayout()
        self.method_label_to_key = {label: key for key, label in METHOD_LABELS.items()}
        self.method = QComboBox()
        self.method.addItems(METHOD_LABELS.values())
        self.method.currentTextChanged.connect(self.update_analysis_labels)
        self.classification = QComboBox()
        self.classification.addItems(ANALYSIS_CLASSIFICATIONS)
        self.classification.setCurrentText("計画済み解析" if plan else "探索的解析")
        self.outcome = QComboBox()
        self.second = QComboBox()
        self.extra = QLineEdit()
        self.extra_select = QPushButton("複数の列から選ぶ")
        self.extra_select.clicked.connect(self.select_extra_columns)
        self.outcome_label = QLabel()
        self.second_label = QLabel()
        self.extra_label = QLabel()
        form.addRow("解析方法", self.method)
        form.addRow("計画上の分類", self.classification)
        form.addRow(self.outcome_label, self.outcome)
        form.addRow(self.second_label, self.second)
        extra_row = QWidget()
        extra_layout = QHBoxLayout(extra_row)
        extra_layout.setContentsMargins(0, 0, 0, 0)
        extra_layout.addWidget(self.extra, 1)
        extra_layout.addWidget(self.extra_select)
        form.addRow(self.extra_label, extra_row)
        controls_layout.addLayout(form)
        self.selection_summary = QLabel()
        self.selection_summary.setWordWrap(True)
        self.selection_summary.setStyleSheet("background:white;padding:10px;border:1px solid #DCE3EA;")
        controls_layout.addWidget(self.selection_summary)
        self.execute_button = primary_button("解析を実行して保存", self.run_analysis)
        self.execute_button.setEnabled(False)
        controls_layout.addWidget(self.execute_button, alignment=Qt.AlignRight)
        controls_scroll.setWidget(controls)

        results = QWidget(objectName="Page")
        results_layout = QVBoxLayout(results)
        results_heading = QLabel(
            "解析結果（結果・Table・Figure・RStudio用完全版コードを分けて表示します）"
        )
        results_heading.setWordWrap(True)
        results_layout.addWidget(results_heading)
        self.result_tabs = QTabWidget()
        self.result_tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.result_tabs.setMinimumHeight(120)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.raw_result = QPlainTextEdit()
        self.raw_result.setReadOnly(True)
        self.code_result = QPlainTextEdit()
        self.code_result.setReadOnly(True)
        self.r_code_result = QPlainTextEdit()
        self.r_code_result.setReadOnly(True)
        self.table_result = QPlainTextEdit()
        self.table_result.setReadOnly(True)
        figure_page = QWidget()
        figure_layout = QHBoxLayout(figure_page)
        self.figure_preview = ScaledImageLabel("Figureは解析実行後にここへ表示されます。")
        self.figure_preview.setMinimumSize(240, 100)
        self.figure_preview.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.figure_preview.setStyleSheet("background:white;border:1px solid #DCE3EA;padding:8px;")
        figure_layout.addWidget(self.figure_preview, 3)

        figure_side = QWidget()
        figure_side.setMinimumWidth(280)
        figure_side.setMaximumWidth(430)
        figure_side_layout = QVBoxLayout(figure_side)
        figure_side_layout.setContentsMargins(0, 0, 0, 0)
        figure_note = QLabel(
            "Figure全体を縦横比を保って表示します。"
            "細部は『Figureを大きく表示』で確認できます。"
        )
        figure_note.setWordWrap(True)
        figure_note.setStyleSheet(f"color:{MUTED};")
        figure_side_layout.addWidget(figure_note)
        self.artifact_result = QPlainTextEdit()
        self.artifact_result.setReadOnly(True)
        self.artifact_result.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        figure_side_layout.addWidget(self.artifact_result, 1)
        self.enlarge_figure_button = primary_button("Figureを大きく表示", self.show_figure_large)
        self.enlarge_figure_button.setEnabled(False)
        figure_side_layout.addWidget(self.enlarge_figure_button)
        self.open_figure_button = QPushButton("PNGを標準アプリで開く")
        self.open_figure_button.clicked.connect(self.open_current_figure)
        self.open_figure_button.setEnabled(False)
        figure_side_layout.addWidget(self.open_figure_button)
        self.open_results_button = QPushButton(
            f"Table・Figureの保存フォルダを{file_manager_name()}で開く"
        )
        self.open_results_button.clicked.connect(self.open_results_folder)
        self.open_results_button.setEnabled(False)
        figure_side_layout.addWidget(self.open_results_button)
        figure_layout.addWidget(figure_side, 1)
        self.result_tabs.addTab(self.result, "1. 結論・要約")
        self.result_tabs.addTab(self.table_result, "2. Table")
        self.result_tabs.addTab(figure_page, "3. Figure・保存ファイル")
        self.result_tabs.addTab(self.raw_result, "構造化データ")
        self.result_tabs.addTab(self.r_code_result, "RStudio用完全版コード")
        self.result_tabs.addTab(self.code_result, "アプリ内再実行用Python")
        self.result_tabs.currentChanged.connect(self.on_result_tab_changed)
        results_layout.addWidget(self.result_tabs, 1)
        results.setMinimumHeight(140)
        results.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.execute_splitter.addWidget(controls_scroll)
        self.execute_splitter.addWidget(results)
        self.execute_splitter.setStretchFactor(0, 0)
        self.execute_splitter.setStretchFactor(1, 1)
        self.execute_splitter.setSizes([340, 500])
        tabs.addTab(execute, "2. 解析実行・結果")

        history = QWidget(objectName="Page")
        history_layout = QVBoxLayout(history)
        history_intro = QLabel(
            "この研究で過去に実行・保存した解析です。解析画面を閉じても、結果・コード・Table/Figureの保存先をここから確認できます。"
        )
        history_intro.setWordWrap(True)
        history_layout.addWidget(history_intro)
        self.analysis_history_table = QTableWidget(0, 6)
        self.analysis_history_table.setHorizontalHeaderLabels(
            ("実行日時", "解析方法", "分類", "計画Version", "解析対象数", "Run ID")
        )
        self.analysis_history_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.analysis_history_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.analysis_history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.analysis_history_table.doubleClicked.connect(self.open_selected_analysis)
        history_layout.addWidget(self.analysis_history_table, 1)
        history_buttons = QHBoxLayout()
        refresh_history = QPushButton("一覧を更新")
        refresh_history.clicked.connect(self.load_analysis_history)
        open_history = primary_button("選択した解析結果を開く", self.open_selected_analysis)
        history_buttons.addWidget(refresh_history)
        history_buttons.addStretch()
        history_buttons.addWidget(open_history)
        history_layout.addLayout(history_buttons)
        tabs.addTab(history, "3. 保存済み解析")
        if plan:
            planned = str(plan["plan"].get("primary_analysis", ""))
            for method_label in METHOD_LABELS.values():
                if method_label in planned:
                    self.method.setCurrentText(method_label)
                    break
        self.outcome.currentTextChanged.connect(self.update_selection_summary)
        self.second.currentTextChanged.connect(self.update_selection_summary)
        self.extra.textChanged.connect(self.update_selection_summary)
        self.classification.currentTextChanged.connect(self.update_selection_summary)
        self.update_analysis_labels()
        self.load_analysis_history()

    def load_analysis_history(self) -> None:
        self.analysis_runs = self.service.list_analysis_runs(self.project_id)
        self.analysis_history_table.setRowCount(len(self.analysis_runs))
        for row, run in enumerate(self.analysis_runs):
            try:
                result = json.loads(str(run.get("result_json", "{}")))
            except json.JSONDecodeError:
                result = {}
            values = (
                str(run.get("executed_at", "")).replace("T", " ")[:19],
                run.get("method", ""),
                run.get("classification", ""),
                run.get("plan_version") or "－",
                result.get("n_analyzed", "－"),
                run.get("id", ""),
            )
            for column, value in enumerate(values):
                self.analysis_history_table.setItem(row, column, QTableWidgetItem(str(value)))
        if self.analysis_runs:
            self.analysis_history_table.selectRow(0)

    def open_selected_analysis(self, *_: Any) -> None:
        row = self.analysis_history_table.currentRow()
        if row < 0 or row >= len(getattr(self, "analysis_runs", [])):
            error(self, "解析を選択してください", "一覧から確認する解析を1件選択してください。")
            return
        AnalysisRunDialog(self, self.analysis_runs[row]).exec()

    def choose_data(self) -> None:
        path_text, _ = QFileDialog.getOpenFileName(self, "CSV / Excelを選択", "", "CSV / Excel (*.csv *.xlsx *.xlsm)")
        if not path_text:
            return
        path = Path(path_text)
        if is_icloud_path(path) and not confirm(self, "iCloud上の元データ", "iCloud自体が同期します。患者情報を含む場合はローカル専用フォルダを推奨します。続けますか？"):
            return

        def work() -> tuple[pd.DataFrame, dict[str, Any]]:
            data = load_tabular(path)
            if data.empty:
                raise ValueError("データに行がありません。")
            registered = self.service.register_data_file(self.project_id, path, [str(column) for column in data.columns], len(data))
            return data, registered

        def done(payload: tuple[pd.DataFrame, dict[str, Any]]) -> None:
            self.data, self.data_file = payload
            columns = [str(column) for column in self.data.columns]
            self.mapping = self.service.latest_compatible_mapping(self.project_id, columns)
            self.validation = None
            self.outcome.clear(); self.outcome.addItems(["", *columns])
            self.second.clear(); self.second.addItems(["", *columns])
            self.data_label.setText(f"{path.name}　｜　{len(self.data):,}行 × {len(self.data.columns):,}列　｜　SHA-256: {self.data_file['sha256'][:12]}…")
            self.map_button.setEnabled(True)
            self.validate_button.setEnabled(True)
            self.execute_button.setEnabled(False)
            if self.mapping:
                self.service.save_mapping(self.project_id, self.data_file["id"], self.mapping)
                self.mapping_status.setText(
                    f"列対応：以前この研究で確認した対応を{len(self.mapping)}項目復元しました。"
                    "必要なら『列を対応づける』で確認・変更してください。"
                )
                message = (
                    "データを読み込み、以前の列対応を復元しました。\n"
                    "次に『解析前チェック』を押してください。元ファイルは変更しません。"
                )
            else:
                self.mapping_status.setText("列対応：未実施。『列を対応づける』で必要な列を選択してください。")
                message = (
                    "データを読み込みました。\n"
                    "次に『列を対応づける』で計画上の変数とCSV列を対応させ、その後『解析前チェック』を押してください。\n"
                    "元ファイルは変更しません。"
                )
            self.validation_result.setPlainText(message)
            self.validation_result.verticalScrollBar().setValue(0)
            self._prefill_analysis_variables()
            self.update_selection_summary()
        self.tasks.run(self, "データを読み込んでハッシュを計算しています…", work, done)

    def map_columns(self) -> None:
        if self.data is None or self.data_file is None:
            return
        specs = self.project["required_variables"]
        if not specs:
            error(self, "必要変数が未設定です", "研究設計モードで必要なデータ項目を登録してください。")
            return
        dialog = MappingDialog(
            self,
            specs,
            [str(column) for column in self.data.columns],
            initial_mapping=self.mapping,
        )
        if dialog.exec() == QDialog.Accepted and dialog.result_mapping is not None:
            self.mapping = dialog.result_mapping
            self.service.save_mapping(self.project_id, self.data_file["id"], self.mapping)
            self.validation = None
            self.execute_button.setEnabled(False)
            self.mapping_status.setText(
                f"列対応：{len(self.mapping)}/{len(specs)}項目を保存しました。次に解析前チェックを実行してください。"
            )
            self.validation_result.setPlainText(
                "列対応を保存しました。まだ解析は開始できません。\n次に『解析前チェック』を押してください。"
            )
            self._prefill_analysis_variables()
            self.update_selection_summary()
            info(self, "保存しました", f"{len(self.mapping)}項目の対応を保存しました。次に解析前チェックを行ってください。")

    def validate_data(self) -> None:
        if self.data is None or self.data_file is None:
            return
        data, specs, mapping, file_id = self.data, self.project["required_variables"], dict(self.mapping), self.data_file["id"]
        def work() -> dict[str, Any]:
            result = self.validator.validate(data, specs, mapping)
            self.service.save_validation(self.project_id, file_id, result)
            return result
        def done(result: dict[str, Any]) -> None:
            self.validation = result
            self.validation_result.setPlainText(format_validation_report(result))
            self.validation_result.verticalScrollBar().setValue(0)
            self.execute_button.setEnabled(result["error_count"] == 0)
            if result["error_count"]:
                error(self, "解析計画との不一致", result["decision"])
            else:
                self.mapping_status.setText(
                    f"解析前チェック：完了（注意 {result['warning_count']}件）。解析を実行できます。"
                )
        self.tasks.run(self, "データ構造を確認しています…", work, done)

    def update_analysis_labels(self) -> None:
        method = self.method_label_to_key[self.method.currentText()]
        labels = {
            "descriptive": ("要約する変数（空欄なら全列）", "（使用しません）", "追加変数（カンマ区切り）"),
            "missing": ("集計する変数（空欄なら全列）", "（使用しません）", "追加変数（カンマ区切り）"),
            "normality": ("確認する連続変数", "（使用しません）", "（使用しません）"),
            "two_group_continuous": ("連続評価項目", "2値の群変数", "（使用しません）"),
            "paired_continuous": ("測定1", "測定2", "（使用しません）"),
            "categorical": ("カテゴリ評価項目", "群変数", "（使用しません）"),
            "multi_group": ("連続評価項目", "3値以上の群変数", "（使用しません）"),
            "correlation": ("変数X", "変数Y", "（使用しません）"),
            "linear_regression": ("連続目的変数", "（使用しません）", "説明変数（カンマ区切り）"),
            "logistic_regression": ("0/1の目的変数", "（使用しません）", "説明変数（カンマ区切り）"),
            "kaplan_meier": ("追跡時間", "事象0/1", "群変数（任意）"),
            "cox": ("追跡時間", "事象0/1", "説明変数（カンマ区切り）"),
            "baseline_table": ("群変数（全体集計なら空欄）", "（使用しません）", "背景変数（複数選択できます）"),
        }[method]
        self.outcome_label.setText(labels[0]); self.second_label.setText(labels[1]); self.extra_label.setText(labels[2])
        guidance = {
            "descriptive": "何をする解析：各変数の人数、欠測、平均・標準偏差、中央値・四分位範囲、カテゴリ割合を整理します。群間差のP値を調べる解析ではありません。作成物：記述統計Table（CSV/Excel）と数値変数の分布図。",
            "missing": "何をする解析：変数ごとの欠測数と欠測率を確認します。作成物：欠測一覧Table（CSV/Excel）。欠測の理由や偏りは別途判断が必要です。",
            "normality": "何をする解析：連続値の分布と正規性を確認します。作成物：正規性の指標とヒストグラム。P値だけで正規分布かどうかを断定しません。",
            "two_group_continuous": "何をする解析：独立した2群の平均値をWelchのt検定で比較し、平均値差・95%信頼区間・効果量を示します。作成物：群別要約Tableとボックスプロット。",
            "paired_continuous": "何をする解析：同じ対象者で得た2つの連続値を比較し、平均変化・95%信頼区間・効果量を示します。作成物：結果Tableと散布図。方法の置き換え可能性にはBland–Altman解析等も必要です。",
            "categorical": "何をする解析：2つのカテゴリ変数の関連をカイ二乗検定で確認します。作成物：クロス集計Table。小標本ではFisher検定も確認します。",
            "multi_group": "何をする解析：3群以上の連続値を一元配置分散分析で比較します。作成物：群別要約Tableとボックスプロット。どの群間に差があるかは別途多重比較が必要です。",
            "correlation": "何をする解析：2つの連続値が直線的に一緒に変化する程度を確認します。作成物：相関係数Tableと散布図。相関は一致や因果関係を意味しません。",
            "linear_regression": "何をする解析：連続値の結果と複数の説明変数との関連を調整して推定します。作成物：回帰係数Table。カテゴリ変数は適切な符号化が必要です。",
            "logistic_regression": "何をする解析：0/1の結果と説明変数との関連をオッズ比で示します。作成物：オッズ比Tableとモデル係数フォレストプロット。",
            "kaplan_meier": "何をする解析：時間経過に伴うイベント未発生確率を推定します。作成物：生存時間TableとKaplan–Meier曲線。",
            "cox": "何をする解析：時間イベントに関係する説明変数をハザード比で示します。作成物：ハザード比Tableとモデル係数フォレストプロット。比例ハザード性の確認が必要です。",
            "baseline_table": "何をする解析：群別の患者背景・キャラクタリスティクスをTable 1として整理します。連続値は平均(SD)・中央値[IQR]、カテゴリはn(%)、2群では標準化差(SMD)を示します。背景差をP値だけで判断しません。",
        }[method]
        self.analysis_explanation.setText(guidance)
        self.extra_select.setEnabled(method in {"descriptive", "missing", "linear_regression", "logistic_regression", "kaplan_meier", "cox", "baseline_table"})
        self._prefill_analysis_variables()
        self.update_selection_summary()

    def select_extra_columns(self) -> None:
        if self.data is None:
            error(self, "データが必要です", "先にCSVまたはExcelを読み込んでください。")
            return
        selected = [value.strip() for value in self.extra.text().split(",") if value.strip()]
        dialog = VariableSelectionDialog(self, [str(column) for column in self.data.columns], selected)
        if dialog.exec() == QDialog.Accepted and dialog.selected_columns is not None:
            self.extra.setText(", ".join(dialog.selected_columns))

    def _prefill_analysis_variables(self) -> None:
        if self.data is None or not self.mapping:
            return
        method = self.method_label_to_key.get(self.method.currentText(), "")
        specs = self.project.get("required_variables") or []

        def actual_for_role(*needles: str) -> str:
            for spec in specs:
                role = str(spec.get("role", ""))
                if any(needle in role for needle in needles):
                    actual = self.mapping.get(str(spec.get("name", "")), "")
                    if actual in self.data.columns:
                        return actual
            return ""

        primary = actual_for_role("主要評価項目")
        group = actual_for_role("群", "比較")
        reference = actual_for_role("基準方法", "測定1")
        if method == "paired_continuous":
            if not self.outcome.currentText() and reference:
                self.outcome.setCurrentText(reference)
            if not self.second.currentText() and primary:
                self.second.setCurrentText(primary)
        elif method in {"two_group_continuous", "categorical", "multi_group"}:
            if not self.outcome.currentText() and primary:
                self.outcome.setCurrentText(primary)
            if not self.second.currentText() and group:
                self.second.setCurrentText(group)
        elif method in {"normality", "linear_regression", "logistic_regression"}:
            if not self.outcome.currentText() and primary:
                self.outcome.setCurrentText(primary)
        elif method == "baseline_table" and not self.outcome.currentText() and group:
            self.outcome.setCurrentText(group)

    def update_selection_summary(self, *_: Any) -> None:
        if not hasattr(self, "selection_summary"):
            return
        method = self.method.currentText()
        outcome = self.outcome.currentText() or "未選択"
        second = self.second.currentText() or "未選択"
        extra = self.extra.text().strip() or "なし"
        artifact = {
            "記述統計": "記述統計Table＋分布図",
            "欠測値の集計": "欠測一覧Table",
            "正規性・分布の確認": "分布指標＋ヒストグラム",
            "2群の連続値比較": "群別要約Table＋ボックスプロット",
            "対応のある連続値比較": "平均変化のTable＋散布図",
            "カテゴリ変数の比較": "クロス集計Table",
            "多群比較": "群別要約Table＋ボックスプロット",
            "相関分析": "相関係数Table＋散布図",
            "線形回帰": "回帰係数Table",
            "ロジスティック回帰": "オッズ比Table＋モデル係数フォレストプロット",
            "Kaplan–Meier解析": "生存曲線データ＋Kaplan–Meier曲線",
            "Cox比例ハザードモデル": "ハザード比Table＋モデル係数フォレストプロット",
            "患者背景表": "患者背景表（Table 1、CSV/Excel）",
        }.get(method, "解析結果Table")
        self.selection_summary.setText(
            f"今回実行する解析：{method}（{self.classification.currentText()}）\n"
            f"選択1：{outcome}　｜　選択2：{second}　｜　追加変数：{extra}\n"
            f"作成予定：{artifact}\n"
            "※『解析を実行して保存』を押すまでは統計計算は行われません。"
        )

    def open_results_folder(self) -> None:
        if self.last_output_directory and self.last_output_directory.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_output_directory)))
        else:
            error(self, "保存フォルダがありません", "先に解析を実行してTable・Figureを作成してください。")

    def on_result_tab_changed(self, index: int) -> None:
        if index != 2 or not hasattr(self, "execute_splitter"):
            return
        sizes = self.execute_splitter.sizes()
        total = sum(sizes)
        if total > 0:
            controls_height = max(110, int(total * 0.30))
            self.execute_splitter.setSizes([controls_height, max(220, total - controls_height)])
        self.figure_preview._render_scaled()

    def show_figure_large(self) -> None:
        if self.current_figure_path and self.current_figure_path.is_file():
            FigureViewerDialog(self, self.current_figure_path).exec()
        else:
            error(self, "Figureがありません", "Figureが作成される解析を先に実行してください。")

    def open_current_figure(self) -> None:
        if self.current_figure_path and self.current_figure_path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.current_figure_path)))
        else:
            error(self, "Figureがありません", "Figureファイルが見つかりません。")

    def _params(self, method: str) -> dict[str, Any]:
        outcome, second = self.outcome.currentText(), self.second.currentText()
        extra = [value.strip() for value in self.extra.text().split(",") if value.strip()]
        if method in {"descriptive", "missing"}:
            return {"variables": ([outcome] if outcome else []) + extra}
        if method == "baseline_table":
            return {"group": outcome or None, "variables": extra}
        if not outcome:
            raise ValueError("最初の変数を選択してください。")
        if method == "normality": return {"outcome": outcome}
        if method in {"two_group_continuous", "categorical", "multi_group"}:
            if not second: raise ValueError("群変数を選択してください。")
            return {"outcome": outcome, "group": second}
        if method in {"paired_continuous", "correlation"}:
            if not second: raise ValueError("2つ目の変数を選択してください。")
            return {"outcome": outcome, "second": second}
        if method in {"linear_regression", "logistic_regression"}: return {"outcome": outcome, "predictors": extra}
        if method == "kaplan_meier":
            if not second: raise ValueError("事象0/1列を選択してください。")
            return {"outcome": outcome, "event": second, "group": extra[0] if extra else None}
        if method == "cox":
            if not second: raise ValueError("事象0/1列を選択してください。")
            return {"outcome": outcome, "event": second, "predictors": extra}
        raise ValueError("解析条件を作成できません。")

    def _method_is_in_plan(self, label: str) -> bool:
        if not self.latest_plan: return False
        text = " ".join(str(value) for value in self.latest_plan["plan"].values())
        normalized = label.replace("解析", "").replace("比較", "")
        return label in text or (len(normalized) >= 3 and normalized in text)

    def run_analysis(self) -> None:
        if self.data is None or self.data_file is None:
            error(self, "データが必要です", "先にデータを読み込んでください。")
            return
        if self.validation is None:
            error(self, "解析前チェックが必要です", "列対応を確認し、『解析前チェック』を完了してから実行してください。")
            return
        if self.validation["error_count"]:
            error(
                self,
                "解析を開始できません",
                "必要な列の未対応など、修正が必要な項目があります。列対応を修正して解析前チェックをやり直してください。",
            )
            return
        method_label = self.method.currentText()
        method = self.method_label_to_key[method_label]
        classification = self.classification.currentText()
        if classification == "計画済み解析" and not self._method_is_in_plan(method_label):
            if confirm(self, "確定計画に含まれていません", f"この解析は確定済み計画{(' Version '+self.latest_plan['version']) if self.latest_plan else ''}に含まれていません。探索的解析として実行しますか？"):
                classification = "探索的解析"
                self.classification.setCurrentText(classification)
            else:
                return
        try:
            params = self._params(method)
        except Exception as exc:
            error(self, "解析条件を確認してください", exc)
            return
        data, data_file = self.data, dict(self.data_file)
        source = Path(data_file["original_path"])
        def work() -> tuple[str, dict[str, Any], str, str, dict[str, Any]]:
            digest = hashlib.sha256()
            with source.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != data_file["sha256"]:
                raise ValueError("読込後に元ファイルが変更されました。選び直してください。")
            result = self.stats.run(method, data, params)
            code = self.stats.build_reproducible_code(source, method, params)
            r_code = self.r_code_generator.build(
                source,
                method,
                params,
                str(data_file["sha256"]),
            )
            run_id = self.service.save_analysis_run(
                self.project_id,
                data_file,
                method_label,
                classification,
                params,
                result,
                code,
                [],
                r_code=r_code,
            )
            summary = format_analysis_report(result, run_id)
            try:
                bundle = self.reporting.export_run(
                    self.project_id,
                    run_id,
                    method,
                    data,
                    params,
                    result,
                    code,
                    summary,
                    r_code=r_code,
                )
                self.service.update_analysis_artifacts(
                    run_id, [item["path"] for item in bundle["artifacts"]]
                )
            except Exception as artifact_exc:
                bundle = {
                    "directory": "",
                    "artifacts": [],
                    "table_preview": "Tableを作成できませんでした。",
                    "figure_paths": [],
                    "artifact_error": str(artifact_exc),
                }
            return run_id, result, code, r_code, bundle

        def done(payload: tuple[str, dict[str, Any], str, str, dict[str, Any]]) -> None:
            run_id, result, code, r_code, bundle = payload
            self.result.setPlainText(format_analysis_report(result, run_id))
            self.raw_result.setPlainText(pretty(result))
            self.code_result.setPlainText(code + f"\n\n# 解析Run ID: {run_id}")
            self.r_code_result.setPlainText(
                r_code + f"\n\n# 解析Run ID: {run_id}\n"
            )
            self.table_result.setPlainText(str(bundle.get("table_preview", "")))
            artifacts = bundle.get("artifacts") or []
            artifact_lines = ["作成・保存したファイル"]
            artifact_lines.extend(f"・{item['label']}\n  {item['path']}" for item in artifacts)
            if bundle.get("artifact_error"):
                artifact_lines.extend(["", f"【Table/Figure作成時のエラー】{bundle['artifact_error']}"])
            self.artifact_result.setPlainText("\n".join(artifact_lines))
            directory = str(bundle.get("directory", ""))
            self.last_output_directory = Path(directory) if directory else None
            self.open_results_button.setEnabled(bool(self.last_output_directory and self.last_output_directory.is_dir()))
            figure_paths = bundle.get("figure_paths") or []
            if figure_paths:
                self.current_figure_path = Path(str(figure_paths[0]))
                figure_available = self.figure_preview.set_image(self.current_figure_path)
                self.enlarge_figure_button.setEnabled(figure_available)
                self.open_figure_button.setEnabled(figure_available)
            else:
                self.current_figure_path = None
                self.figure_preview.clear_image(
                    "この解析ではFigureは作成されません。Tableと保存ファイルを確認してください。"
                )
                self.enlarge_figure_button.setEnabled(False)
                self.open_figure_button.setEnabled(False)
            for editor in (
                self.result,
                self.table_result,
                self.artifact_result,
                self.raw_result,
                self.r_code_result,
                self.code_result,
            ):
                editor.verticalScrollBar().setValue(0)
            self.result_tabs.setCurrentIndex(0)
            self.load_analysis_history()
            message = (
                "統計計算、結果、RStudio用完全版コードを保存しました。"
                f"\nRun ID: {run_id}"
            )
            if artifacts:
                message += f"\nTable/Figure等：{len(artifacts)}ファイル"
            if bundle.get("artifact_error"):
                message += "\n統計計算は成功しましたが、Table/Figureの一部を作成できませんでした。"
            info(self, "解析を保存しました", message)
        self.tasks.run(self, "統計解析を実行しています…", work, done)


def run(paths: AppPaths) -> int:
    qt_app = QApplication.instance() or QApplication(sys.argv)
    qt_app.setApplicationName("MedStudy Local")
    qt_app.setApplicationDisplayName("MedStudy Local")
    qt_app.setApplicationVersion(__version__)
    icon_path = bundled_resource_path("assets", "icon", "medstudy_icon_1024.png")
    if icon_path.is_file():
        qt_app.setWindowIcon(QIcon(str(icon_path)))
    base_font = qt_app.font()
    base_font.setPointSizeF(11.0)
    qt_app.setFont(base_font)
    qt_app.setStyleSheet(APP_STYLE)
    paths.ensure()
    lock = QLockFile(str(paths.root / "medstudy.lock"))
    lock.setStaleLockTime(30_000)
    if not lock.tryLock(200):
        QMessageBox.warning(None, "すでに起動しています", "MedStudy Localはすでに起動しています。開いているウィンドウを確認してください。")
        return 1
    window = MainWindow(paths)
    window._instance_lock = lock  # type: ignore[attr-defined]
    window.show()
    window.raise_()
    window.activateWindow()
    return qt_app.exec()
