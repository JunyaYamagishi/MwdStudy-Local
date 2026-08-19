from __future__ import annotations

import unittest
import tempfile
from pathlib import Path

from medstats_local.engines.advisor import LocalResearchAdvisor
from medstats_local.database import Database
from medstats_local.services.project_service import ProjectService
from scripts.add_advisor_correction import add_correction


class LocalResearchAdvisorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.advisor = LocalResearchAdvisor()
        self.project = {
            "name": "心不全患者の入院期間予測モデル",
            "idea": "入院時の血液検査、バイタルサイン、EFから入院期間を予測する",
            "structured_design": {},
        }

    def test_detects_question_without_treating_it_as_guided_answer(self) -> None:
        self.assertTrue(self.advisor.looks_like_question("機械学習モデルに必要なデータは？"))
        self.assertTrue(self.advisor.looks_like_question("どのような解析がよいですか"))
        self.assertFalse(self.advisor.looks_like_question("対象は心不全で入院した成人患者です"))

    def test_machine_learning_answer_is_project_specific(self) -> None:
        answer = self.advisor.answer("機械学習モデルの作成に必要なデータは？", self.project)
        self.assertIn("入院日と退院日", answer)
        self.assertIn("情報漏洩", answer)
        self.assertIn("患者ID", answer)
        self.assertIn("外部へ研究内容を送信していません", answer)

    def test_question_does_not_invent_sample_size(self) -> None:
        answer = self.advisor.answer("何人のデータが必要ですか？", self.project)
        self.assertIn("一律ではありません", answer)
        self.assertIn("候補因子数", answer)

    def test_criterion_validity_explains_design_and_more_than_correlation(self) -> None:
        project = {
            "name": "新規心リハ運動強度設定法の開発",
            "idea": "ゴールドスタンダードと新規方法を比較する",
            "structured_design": {},
        }
        answer = self.advisor.answer("基準関連妥当性なら相関で良いでしょうか？", project)
        self.assertIn("相関係数だけで済ませるのは不十分", answer)
        self.assertIn("前向き横断的な方法比較研究", answer)
        self.assertIn("Bland–Altman", answer)
        self.assertIn("研究デザイン", answer)

    def test_short_reply_uses_previous_advisor_question_as_context(self) -> None:
        project = {
            "name": "新規心リハ運動強度設定法の開発",
            "idea": "ゴールドスタンダードと新規方法を比較する",
            "structured_design": {},
        }
        first_question = "基準関連妥当性なら相関で良いでしょうか？"
        first_answer = self.advisor.answer(first_question, project)
        conversation = [
            {"role": "user", "question_key": "user_question", "content": first_question},
            {"role": "assistant", "question_key": "advisor_answer", "content": first_answer},
        ]
        follow_up = self.advisor.answer("連続値です。", project, conversation)
        self.assertIn("直前の質問への回答", follow_up)
        self.assertIn("平均差", follow_up)
        self.assertIn("Bland–Altman", follow_up)
        self.assertIn("同じ単位", follow_up)
        self.assertNotIn("質問の意図を一つに断定できません", follow_up)

    def test_poc_statement_is_treated_as_pilot_study_context(self) -> None:
        answer = self.advisor.answer(
            "今回はProof of Conceptなので、症例数を少なく行いたいです。",
            self.project,
        )
        self.assertIn("探索", answer)
        self.assertIn("妥当性が証明されたとは結論しない", answer)
        self.assertIn("95%信頼区間", answer)

    def test_explains_the_current_guided_question_instead_of_generic_reply(self) -> None:
        project = {
            "name": "新規心リハ運動強度設定法の開発",
            "idea": "新規方法とゴールドスタンダードを比較する",
            "structured_design": {
                "research_question": "新しい運動強度設定法が使えるか知りたい",
                "population": "健常ボランティア",
                "exclusion_criteria": "運動負荷試験を受けられない人",
            },
        }
        current_question = {
            "key": "exposure",
            "question": "対象者について、中心に調べたい要因・治療・方法は何ですか？",
            "why": "研究の中心を確認するためです。",
        }
        answer = self.advisor.answer(
            "『中心に調べたい要因・治療・方法』って具体的にどんなことを想定しているのでしょうか？",
            project,
            current_question=current_question,
        )
        self.assertIn("新規心リハ運動強度設定法", answer)
        self.assertIn("比較対象", answer)
        self.assertIn("最も重要な結果", answer)
        self.assertNotIn("質問の意図を一つに断定できません", answer)
        short_request = self.advisor.answer(
            "今のAの質問の意味と回答例を教えてください。",
            project,
            current_question=current_question,
        )
        self.assertIn("新規心リハ運動強度設定法", short_request)

    def test_correction_is_appended_once_and_keeps_original_history(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database_path = Path(temporary) / "test.sqlite3"
            service = ProjectService(Database(database_path))
            project = service.create_project("新規測定法", "基準法と比較する")
            question = "基準関連妥当性は相関で良いでしょうか?"
            service.add_brainstorm_entry(project["id"], "user", question, "user_question")
            service.add_brainstorm_entry(project["id"], "assistant", "以前の回答", "advisor_answer")
            self.assertTrue(add_correction(database_path, project["study_id"], question))
            self.assertFalse(add_correction(database_path, project["study_id"], question))
            entries = service.list_brainstorm_entries(project["id"])
            self.assertEqual(entries[-1]["question_key"], "advisor_correction")
            self.assertIn("相関係数だけで済ませるのは不十分", entries[-1]["content"])
            self.assertEqual(entries[-2]["content"], "以前の回答")


if __name__ == "__main__":
    unittest.main()
