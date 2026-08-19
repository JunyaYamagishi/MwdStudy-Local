from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


PYSIDE_AVAILABLE = importlib.util.find_spec("PySide6") is not None


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6ランタイムで実行するUIテスト")
class QtJapaneseInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        cls.application = QApplication.instance() or QApplication([])

    def test_japanese_text_roundtrip_in_new_project_dialog(self) -> None:
        from medstats_local.ui.qt_app import NewProjectDialog

        dialog = NewProjectDialog(None)
        dialog.name.setText("心リハ実施率向上のための新規方法の検討")
        dialog.idea.setPlainText("普段使用するGoogle日本語入力を想定した日本語文字列")
        dialog.design.setText("前向き観察研究")
        dialog.submit()
        self.assertIsNotNone(dialog.result_data)
        self.assertEqual(dialog.result_data["name"], "心リハ実施率向上のための新規方法の検討")
        self.assertIn("Google日本語入力", dialog.result_data["idea"])

    def test_google_japanese_ime_preedit_hides_example_placeholder(self) -> None:
        from PySide6.QtGui import QInputMethodEvent
        from medstats_local.ui.qt_app import IMESafePlaceholderPlainTextEdit

        editor = IMESafePlaceholderPlainTextEdit()
        editor.setPlaceholderText("例：今のAの質問の意味を教えてください")
        self.assertEqual(
            editor.placeholderText(),
            "例：今のAの質問の意味を教えてください",
        )

        # 変換未確定の日本語（preedit）は本文が空のままでも表示される。
        # この時点で例文が消え、入力中文字と重ならないことを確認する。
        editor.inputMethodEvent(QInputMethodEvent("にゅうりょく", []))
        self.assertEqual(editor.toPlainText(), "")
        self.assertEqual(editor.placeholderText(), "")

        # 変換をキャンセルして空欄へ戻った場合は、例文を再表示する。
        editor.inputMethodEvent(QInputMethodEvent("", []))
        self.application.processEvents()
        self.assertEqual(
            editor.placeholderText(),
            "例：今のAの質問の意味を教えてください",
        )

    def test_main_window_keeps_existing_database_model(self) -> None:
        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import MainWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(root, root / "db.sqlite3", root / "results", root / "backups", root / "logs")
            window = MainWindow(paths)
            window.show()
            self.application.processEvents()
            self.assertEqual(window.table.rowCount(), 2)
            window.close()

    def test_long_assessment_dialog_stays_on_screen_and_scrolls(self) -> None:
        from medstats_local.ui.qt_app import ScrollableTextDialog

        long_text = "判定：条件付きで実現可能\n" + "\n".join(
            f"・未決定事項 {number}: 確認が必要です。" for number in range(80)
        )
        dialog = ScrollableTextDialog(None, "実現可能性のルール判定", long_text)
        dialog.show()
        self.application.processEvents()
        available_height = self.application.primaryScreen().availableGeometry().height()
        self.assertLessEqual(dialog.height(), int(available_height * 0.88))
        self.assertGreater(dialog.body.verticalScrollBar().maximum(), 0)
        self.assertTrue(dialog.body.isReadOnly())
        dialog.close()

    def test_local_ai_confirmation_can_hide_future_confirmations(self) -> None:
        from medstats_local.ui.qt_app import ScrollableConfirmationDialog

        dialog = ScrollableConfirmationDialog(
            None,
            "ローカルAIへ渡す内容の確認",
            "このMac内のAIにだけ渡します。",
            "確認する内容",
            "このMac内のAIで回答を作る",
            "キャンセル",
            "今後はこの確認画面を表示しない",
        )
        self.assertIsNotNone(dialog.do_not_show_again)
        self.assertEqual(
            dialog.do_not_show_again.text(),
            "今後はこの確認画面を表示しない",
        )
        self.assertFalse(dialog.do_not_show_again.isChecked())
        dialog.do_not_show_again.setChecked(True)
        self.assertTrue(dialog.do_not_show_again.isChecked())
        self.assertIn("安全ルールは変更しません", dialog.do_not_show_again.toolTip())
        dialog.close()

    def test_conversation_cards_distinguish_user_and_local_ai(self) -> None:
        from medstats_local.ui.qt_app import format_brainstorm_conversation

        rendered = format_brainstorm_conversation(
            [
                {
                    "role": "user",
                    "question_key": "user_question",
                    "content": "相関だけでよいですか？",
                },
                {
                    "role": "assistant",
                    "question_key": "local_llm_answer",
                    "content": (
                        "回答（ローカルAI: qwen3.5:9b ＋ ルール確認）：\n"
                        "一致も確認します。\n\n"
                        "[[A_CANDIDATE|exposure]]\n"
                        "新規測定法\n"
                        "[[/A_CANDIDATE]]\n\n"
                        "【確認】これはローカルAIによる説明候補です。"
                        "研究計画・解析計画・統計結果には自動反映していません。"
                    ),
                },
                {
                    "role": "user",
                    "question_key": "exposure",
                    "content": "新規心リハ運動強度設定法",
                },
            ]
        )
        self.assertIn("あなたからの質問・返答", rendered)
        self.assertIn("ローカルAIからの回答", rendered)
        self.assertIn("#E7F0FA", rendered)
        self.assertIn("#E7F3EE", rendered)
        self.assertIn("#FCE8EE", rendered)
        self.assertIn("#9B3D5B", rendered)
        self.assertIn("あなたがAへ保存した研究計画の回答", rendered)
        self.assertIn("A欄に書く文はこの1行です", rendered)
        self.assertEqual(rendered.count('name="conversation-focus"'), 1)
        self.assertIn("<br><br><br><br>", rendered)
        self.assertIn("説明や質問文は入れません", rendered)
        self.assertIn("新規測定法", rendered)
        self.assertNotIn("A_CANDIDATE", rendered)
        self.assertNotIn("これはローカルAIによる説明候補", rendered)
        self.assertNotIn("回答（ローカルAI", rendered)

    def test_ai_candidate_can_be_moved_to_current_a_input(self) -> None:
        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import MainWindow, ProjectWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(
                root,
                root / "db.sqlite3",
                root / "results",
                root / "backups",
                root / "logs",
            )
            main = MainWindow(paths)
            project = main.projects.create_project(
                "新規心リハ運動強度設定法の開発",
                "新規方法とゴールドスタンダードを比較する",
            )
            main.projects.update_project(
                project["id"],
                structured_design={
                    "research_question": "新規方法が利用可能か調べる",
                    "population": "健常ボランティア",
                    "exclusion_criteria": "運動負荷試験を実施できない人",
                },
            )
            main.projects.add_brainstorm_entry(
                project["id"],
                "assistant",
                (
                    "回答（ローカルAI: qwen3.5:9b ＋ ルール確認）：\n説明\n\n"
                    "[[A_CANDIDATE|exposure]]\n"
                    "新規心リハ運動強度設定法\n"
                    "[[/A_CANDIDATE]]"
                ),
                "local_llm_answer",
            )
            window = ProjectWindow(main, project["id"])
            window.tabs.setCurrentIndex(1)
            window.show()
            self.application.processEvents()

            self.assertEqual(window.current_question["key"], "exposure")
            self.assertTrue(window.use_ai_candidate_button.isVisibleTo(window))
            self.assertEqual(
                window.current_ai_candidate,
                "新規心リハ運動強度設定法",
            )
            self.assertEqual(
                window.use_ai_candidate_button.text(),
                "この候補をA欄へ入力",
            )
            self.assertIn(
                "A欄に書く文はこの1行です",
                window.chat.toPlainText(),
            )
            window.use_ai_candidate()
            self.assertEqual(window.answer.text(), "新規心リハ運動強度設定法")
            self.assertNotIn(
                "exposure",
                main.projects.get_project(project["id"])["structured_design"],
            )
            window.close()
            main.close()

    def test_latest_saved_a_answer_is_preferred_over_older_ai_candidate(self) -> None:
        from PySide6.QtWidgets import QTextBrowser
        from medstats_local.ui.qt_app import (
            conversation_scroll_target,
            format_brainstorm_conversation,
        )

        entries = [
            {
                "role": "assistant",
                "question_key": "local_llm_answer",
                "content": (
                    "以前の説明\n"
                    "[[A_CANDIDATE|primary_outcome]]\n以前の候補\n[[/A_CANDIDATE]]"
                ),
            },
            {
                "role": "assistant",
                "question_key": "missingness",
                "content": "欠測しそうな項目と理由を教えてください。",
            },
            {
                "role": "user",
                "question_key": "missingness",
                "content": "ペースメーカー留置中は体組成が欠測する可能性があります。",
            },
        ]
        browser = QTextBrowser()
        browser.setHtml(format_brainstorm_conversation(entries))
        text = browser.toPlainText()
        target = conversation_scroll_target(text)
        self.assertEqual(
            target,
            text.rfind("あなたがAへ保存した研究計画の回答"),
        )
        self.assertGreater(target, text.rfind("A欄に書く文はこの1行です"))

    def test_checked_local_ai_confirmation_preference_is_saved(self) -> None:
        from PySide6.QtWidgets import QDialog
        from unittest.mock import MagicMock

        from medstats_local.config import AppPaths
        from medstats_local.engines.local_llm import LocalAISettings
        from medstats_local.ui.qt_app import MainWindow, ProjectWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(
                root,
                root / "db.sqlite3",
                root / "results",
                root / "backups",
                root / "logs",
            )
            main = MainWindow(paths)
            project = main.projects.list_projects()[0]
            window = ProjectWindow(main, project["id"])
            window.local_ai_settings.save(
                LocalAISettings(
                    enabled=True,
                    model="qwen3.5:9b",
                    confirm_each_send=True,
                )
            )
            confirmation = MagicMock()
            confirmation.exec.return_value = QDialog.Accepted
            confirmation.do_not_show_again.isChecked.return_value = True
            with (
                patch(
                    "medstats_local.ui.qt_app.ScrollableConfirmationDialog",
                    return_value=confirmation,
                ),
                patch.object(window.tasks, "run") as task_run,
            ):
                window.ask_advisor("この研究に必要なデータを教えてください")

            saved = window.local_ai_settings.load()
            self.assertTrue(saved.enabled)
            self.assertEqual(saved.model, "qwen3.5:9b")
            self.assertFalse(saved.confirm_each_send)
            task_run.assert_called_once()
            window.close()
            main.close()

    def test_project_window_answers_free_form_question_without_advancing_guide(self) -> None:
        from PySide6.QtCore import QPoint
        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import MainWindow, ProjectWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(root, root / "db.sqlite3", root / "results", root / "backups", root / "logs")
            main = MainWindow(paths)
            project = main.projects.list_projects()[0]
            window = ProjectWindow(main, project["id"])
            window.resize(1200, 900)
            window.show()
            window.tabs.setCurrentIndex(1)
            self.application.processEvents()
            before = dict(main.projects.get_project(project["id"])["structured_design"])
            self.assertEqual(window.chat.minimumHeight(), 90)
            self.assertLessEqual(window.minimumSizeHint().height(), 840)
            self.assertEqual(window.conversation_splitter.orientation().name, "Vertical")
            self.assertGreaterEqual(window.interaction_panel.height(), 330)
            self.assertEqual(
                window.guide_card.title(),
                "A. 研究計画を一問ずつ決める",
            )
            self.assertEqual(
                window.ask_card.title(),
                "B. 分からないことを自由に相談する",
            )
            self.assertIn("反映前に確認画面", window.guide_help.text())
            self.assertGreaterEqual(window.guide_help.contentsMargins().top(), 6)
            self.assertEqual(window.guide_help.sizePolicy().verticalPolicy().name, "Fixed")
            self.assertIn("今はこの項目だけ", window.question_topic.text())
            self.assertIn("/20", window.question_topic.text())
            self.assertIn(
                "研究計画・解析計画・統計結果には自動反映しません",
                window.ask_help.text(),
            )
            self.assertGreaterEqual(window.ask_help.contentsMargins().top(), 6)
            self.assertEqual(window.ask_help.sizePolicy().verticalPolicy().name, "Fixed")
            self.assertEqual(
                window.ask_advisor_button.text(),
                "質問・返答を送信する",
            )
            self.assertEqual(
                [
                    window.sample_output_tabs.tabText(index)
                    for index in range(window.sample_output_tabs.count())
                ],
                ["1. 症例数の結果", "2. RStudio用再現コード", "3. 構造化データ"],
            )
            chat_bottom = window.chat.mapTo(window, QPoint(0, 0)).y() + window.chat.height()
            guide_top = window.guide_card.mapTo(window, QPoint(0, 0)).y()
            self.assertGreaterEqual(guide_top, chat_bottom)
            self.assertGreaterEqual(
                window.ask_advisor_button.geometry().top(),
                window.advisor_question.geometry().bottom(),
            )
            self.assertIn("現在の主要評価項目候補", window.wall_summary.text())
            visible_input_lines = window.advisor_question.viewport().height() / window.advisor_question.fontMetrics().lineSpacing()
            self.assertGreaterEqual(visible_input_lines, 3)
            window.ask_advisor("機械学習モデルに必要なデータは？")
            after = main.projects.get_project(project["id"])["structured_design"]
            entries = main.projects.list_brainstorm_entries(project["id"])
            self.assertEqual(before, after)
            self.assertEqual(entries[-2]["question_key"], "user_question")
            self.assertEqual(entries[-1]["question_key"], "advisor_answer")
            self.assertIn("情報漏洩", entries[-1]["content"])
            window.close()
            main.close()

    def test_project_window_resizes_fonts_and_wrapped_labels_without_clipping(self) -> None:
        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import MainWindow, ProjectWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(
                root,
                root / "db.sqlite3",
                root / "results",
                root / "backups",
                root / "logs",
            )
            main = MainWindow(paths)
            project = main.projects.create_project(
                "鍼治療と呼吸機能の関連について",
                "鍼治療を受けた人の呼吸機能を比較したい",
            )
            window = ProjectWindow(main, project["id"])
            window.tabs.setCurrentIndex(1)
            window.resize(1320, 820)
            window.show()
            for _ in range(3):
                self.application.processEvents()
            full_size = window.question.font().pointSizeF()

            window.resize(1000, 700)
            window.local_ai_status_label.setText(
                "ローカルAI：有効（qwen3.5:9b）。"
                "実行時に端末内モデルを確認し、使えない場合は"
                "ルール支援へ戻ります。"
            )
            window._schedule_responsive_update()
            for _ in range(3):
                self.application.processEvents()
            compact_size = window.question.font().pointSizeF()

            self.assertLess(compact_size, full_size)
            self.assertGreaterEqual(compact_size, 9.0)
            for label in (
                window.guide_help,
                window.question_topic,
                window.question,
                window.why,
                window.ask_help,
                window.local_ai_status_label,
            ):
                required = label.heightForWidth(label.width())
                self.assertGreaterEqual(label.minimumHeight(), required)
                self.assertGreaterEqual(label.height(), required)

            # 低いウィンドウでA・B欄が縦に続く場合は、
            # 案内と常時表示のスクロールバーで気づけるようにする。
            bar = window.interaction_scroll.verticalScrollBar()
            self.assertGreater(bar.maximum(), 0)
            self.assertTrue(window.interaction_scroll_notice.isVisibleTo(window))
            self.assertIn("右端のスクロールバー", window.interaction_scroll_hint.text())
            self.assertEqual(
                window.interaction_scroll.verticalScrollBarPolicy().name,
                "ScrollBarAlwaysOn",
            )
            previous_value = bar.value()
            window.interaction_scroll_button.click()
            self.application.processEvents()
            self.assertGreater(bar.value(), previous_value)

            window.close()
            main.close()

    def test_responsive_layout_never_grows_after_repeated_recalculation(self) -> None:
        """表示前・タブ切替・連続リサイズで高さが自己増殖しない。"""

        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import MainWindow, ProjectWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(
                root,
                root / "db.sqlite3",
                root / "results",
                root / "backups",
                root / "logs",
            )
            main = MainWindow(paths)
            project = main.projects.create_project(
                "連続リサイズ検証",
                "小さい画面でもウィンドウ高さが増えないか確認する",
            )
            window = ProjectWindow(main, project["id"])

            # show前にタイマーが何度動いても、非表示タブを採寸しない。
            for _ in range(20):
                window._schedule_responsive_update()
                self.application.processEvents()

            window.resize(1000, 700)
            window.show()
            for _ in range(5):
                self.application.processEvents()
            self.assertLessEqual(window.minimumHeight(), 900)

            window.tabs.setCurrentIndex(1)
            for _ in range(5):
                self.application.processEvents()
            first_heights = (
                window.heading.height(),
                window.guide_help.height(),
                window.ask_help.height(),
                window.local_ai_status_label.height(),
            )
            first_minimum_height = window.minimumHeight()

            for index in range(60):
                window.resize(1000 if index % 2 == 0 else 1200, 700 if index % 2 == 0 else 760)
                window._schedule_responsive_update()
                self.application.processEvents()

            window.resize(1000, 700)
            for _ in range(4):
                self.application.processEvents()
            final_heights = (
                window.heading.height(),
                window.guide_help.height(),
                window.ask_help.height(),
                window.local_ai_status_label.height(),
            )
            self.assertEqual(final_heights, first_heights)
            self.assertEqual(window.minimumHeight(), first_minimum_height)
            self.assertLessEqual(window.height(), 900)

            window.close()
            main.close()

    def test_project_window_supports_contextual_advisor_conversation(self) -> None:
        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import MainWindow, ProjectWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(root, root / "db.sqlite3", root / "results", root / "backups", root / "logs")
            main = MainWindow(paths)
            project = main.projects.create_project(
                "新規測定法の方法比較",
                "ゴールドスタンダードと新規方法を比較する",
            )
            window = ProjectWindow(main, project["id"])
            before = dict(project["structured_design"])
            window.show()
            window.tabs.setCurrentIndex(1)
            self.application.processEvents()
            window.ask_advisor("基準関連妥当性なら相関で良いでしょうか？")
            window.ask_advisor("連続値です。")
            self.application.processEvents()
            entries = main.projects.list_brainstorm_entries(project["id"])
            self.assertEqual(
                main.projects.get_project(project["id"])["structured_design"],
                before,
            )
            self.assertIn("直前の質問への回答", entries[-1]["content"])
            self.assertIn("Bland–Altman", entries[-1]["content"])
            self.assertNotIn("質問の意図を一つに断定できません", entries[-1]["content"])
            self.assertLessEqual(window.chat.cursorRect().top(), 40)
            window.close()
            main.close()

    def test_advisor_explains_the_question_currently_shown_in_section_a(self) -> None:
        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import MainWindow, ProjectWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(root, root / "db.sqlite3", root / "results", root / "backups", root / "logs")
            main = MainWindow(paths)
            project = main.projects.create_project(
                "新規心リハ運動強度設定法の開発",
                "新規方法とゴールドスタンダードを比較する",
            )
            main.projects.update_project(
                project["id"],
                structured_design={
                    "research_question": "新しい運動強度設定法が使えるか知りたい",
                    "population": "健常ボランティア",
                    "exclusion_criteria": "運動負荷試験を受けられない人",
                },
            )
            window = ProjectWindow(main, project["id"])
            self.assertEqual(window.current_question["key"], "exposure")
            window.ask_advisor(
                "『中心に調べたい要因・治療・方法』って具体的にどんなことですか？"
            )
            entries = main.projects.list_brainstorm_entries(project["id"])
            self.assertIn("新規心リハ運動強度設定法", entries[-1]["content"])
            self.assertNotIn("質問の意図を一つに断定できません", entries[-1]["content"])
            window.close()
            main.close()

    def test_guided_answer_is_reflected_only_after_confirmation(self) -> None:
        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import MainWindow, ProjectWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(root, root / "db.sqlite3", root / "results", root / "backups", root / "logs")
            main = MainWindow(paths)
            project = main.projects.create_project("反映確認テスト", "2群を比較する")
            window = ProjectWindow(main, project["id"])
            window.current_question = {
                "key": "primary_outcome",
                "question": "主要評価項目は何ですか？",
                "why": "主解析を決めるためです。",
            }
            window.answer.setText("30日以内の再入院")
            with patch("medstats_local.ui.qt_app.confirm_with_labels", return_value=False):
                window.answer_question()
            candidate = main.projects.get_project(project["id"])
            self.assertEqual(candidate["primary_outcome"], "")
            self.assertEqual(
                candidate["structured_design"]["primary_outcome"],
                "30日以内の再入院",
            )
            self.assertIn("候補のまま", window.wall_summary.text())
            with patch("medstats_local.ui.qt_app.info"):
                window.save_overview()
            preserved = main.projects.get_project(project["id"])
            self.assertEqual(
                preserved["structured_design"]["primary_outcome"],
                "30日以内の再入院",
            )
            window.close()
            main.close()

    def test_confirmed_plan_proposal_fills_only_empty_draft_fields(self) -> None:
        from PySide6.QtWidgets import QDialog
        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import MainWindow, ProjectWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(root, root / "db.sqlite3", root / "results", root / "backups", root / "logs")
            main = MainWindow(paths)
            project = main.projects.create_project("解析計画案テスト", "治療A群と治療B群を比較する")
            design = {
                "research_question": "心不全患者で治療A群と治療B群の再入院を比較する",
                "primary_outcome": "30日以内の再入院",
                "primary_outcome_definition": "退院後30日以内の予定外入院をあり・なしで判定",
                "outcome_type": "あり/なし",
                "design": "後ろ向きコホート研究",
                "exposure": "治療A群",
                "comparator": "治療B群",
            }
            main.projects.update_project(
                project["id"],
                structured_design=design,
                plan_draft={"biases": "利用者が入力した既存内容"},
            )
            window = ProjectWindow(main, project["id"])
            with (
                patch(
                    "medstats_local.ui.qt_app.ScrollableConfirmationDialog.exec",
                    return_value=QDialog.Accepted,
                ),
                patch("medstats_local.ui.qt_app.info"),
            ):
                window.offer_plan_draft(False)
            updated = main.projects.get_project(project["id"])
            self.assertIn(
                "ロジスティック回帰",
                updated["plan_draft"]["primary_analysis"],
            )
            self.assertEqual(
                updated["plan_draft"]["biases"],
                "利用者が入力した既存内容",
            )
            self.assertTrue(updated["required_variables"])
            self.assertNotIn("Version", updated["plan_status"])
            window.close()
            main.close()

    def test_mapping_dialog_restores_previous_mapping(self) -> None:
        from medstats_local.ui.qt_app import MappingDialog

        specs = [
            {"role": "主要評価項目", "name": "outcome", "data_type": "連続"},
            {"role": "背景因子", "name": "age", "data_type": "連続"},
        ]
        dialog = MappingDialog(
            None,
            specs,
            ["score", "age_years"],
            initial_mapping={"outcome": "score", "age": "age_years"},
        )
        self.assertEqual(dialog.combos["outcome"].currentText(), "score")
        self.assertEqual(dialog.combos["age"].currentText(), "age_years")
        dialog.close()

    def test_analysis_window_separates_summary_table_figure_and_code(self) -> None:
        from medstats_local.config import AppPaths
        from medstats_local.ui.qt_app import AnalysisWindow, MainWindow

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = AppPaths(root, root / "db.sqlite3", root / "results", root / "backups", root / "logs")
            main = MainWindow(paths)
            project = main.projects.list_projects()[0]
            window = AnalysisWindow(main, project["id"])
            labels = [window.result_tabs.tabText(index) for index in range(window.result_tabs.count())]
            self.assertEqual(
                labels,
                [
                    "1. 結論・要約",
                    "2. Table",
                    "3. Figure・保存ファイル",
                    "構造化データ",
                    "RStudio用完全版コード",
                    "アプリ内再実行用Python",
                ],
            )
            self.assertIn("何をする解析", window.analysis_explanation.text())
            self.assertIn("作成予定", window.selection_summary.text())
            self.assertEqual(
                [window.main_tabs.tabText(index) for index in range(window.main_tabs.count())],
                ["1. データ読込・対応・確認", "2. 解析実行・結果", "3. 保存済み解析"],
            )
            window.resize(1000, 650)
            window.show()
            window.main_tabs.setCurrentIndex(1)
            self.application.processEvents()
            self.assertLessEqual(window.height(), 650)
            self.assertEqual(window.execute_splitter.count(), 2)
            self.assertGreaterEqual(window.result_tabs.height(), 100)
            self.assertGreater(window.analysis_controls_scroll.verticalScrollBar().maximum(), 0)
            window.result_tabs.setCurrentIndex(2)
            self.application.processEvents()
            splitter_sizes = window.execute_splitter.sizes()
            self.assertGreater(splitter_sizes[1], splitter_sizes[0])
            window.close()
            main.close()

    def test_figure_preview_keeps_entire_image_aspect_ratio_when_resized(self) -> None:
        from PySide6.QtGui import QColor, QPixmap
        from medstats_local.ui.qt_app import ScaledImageLabel

        with tempfile.TemporaryDirectory() as temporary:
            image_path = Path(temporary) / "figure.png"
            source = QPixmap(960, 650)
            source.fill(QColor("white"))
            self.assertTrue(source.save(str(image_path)))
            preview = ScaledImageLabel()
            preview.resize(600, 300)
            preview.show()
            self.assertTrue(preview.set_image(image_path))
            self.application.processEvents()
            displayed = preview.pixmap()
            self.assertIsNotNone(displayed)
            self.assertLessEqual(displayed.width(), preview.contentsRect().width())
            self.assertLessEqual(displayed.height(), preview.contentsRect().height())
            self.assertAlmostEqual(displayed.width() / displayed.height(), 960 / 650, places=2)
            preview.resize(300, 300)
            self.application.processEvents()
            resized = preview.pixmap()
            self.assertLessEqual(resized.width(), preview.contentsRect().width())
            self.assertLessEqual(resized.height(), preview.contentsRect().height())
            self.assertAlmostEqual(resized.width() / resized.height(), 960 / 650, places=2)
            preview.close()


if __name__ == "__main__":
    unittest.main()
