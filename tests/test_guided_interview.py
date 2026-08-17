from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from medstats_local.database import Database
from medstats_local.engines.rules import GuidedInterviewEngine
from medstats_local.services.project_service import ProjectService


class AdaptiveGuidedInterviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = GuidedInterviewEngine()

    def test_first_question_asks_only_one_plain_language_item(self) -> None:
        project = {"name": "2群の治療成績比較", "idea": "治療A群と治療B群を比較する"}
        question = self.engine.next_question({}, project)
        self.assertEqual(question["key"], "research_question")
        self.assertIn("一番知りたいこと", question["question"])
        self.assertIn("後で別々に確認", question["question"])
        self.assertNotIn("誰について、何と何", question["question"])

    def test_research_components_are_asked_one_at_a_time(self) -> None:
        project = {"name": "治療A群と治療B群の比較", "idea": "既存記録を使って両群を比較したい"}
        design = {"research_question": "治療方法による違いを知りたい"}
        population = self.engine.next_question(design, project)
        self.assertEqual(population["key"], "population")
        self.assertIn("どのような人", population["question"])
        self.assertNotIn("対象外", population["question"])

        design["population"] = "心不全患者"
        exclusion = self.engine.next_question(design, project)
        self.assertEqual(exclusion["key"], "exclusion_criteria")

        design["exclusion_criteria"] = "特になし"
        exposure = self.engine.next_question(design, project)
        self.assertEqual(exposure["key"], "exposure")

        design["exposure"] = "治療A"
        comparator = self.engine.next_question(design, project)
        self.assertEqual(comparator["key"], "comparator")

        design["comparator"] = "治療B"
        outcome = self.engine.next_question(design, project)
        self.assertEqual(outcome["key"], "primary_outcome")
        self.assertIn("群間差", outcome["question"])

    def test_primary_outcome_is_discussed_early_and_then_defined(self) -> None:
        project = {"name": "栄養と合併症", "idea": "栄養状態と合併症の関連を調べる"}
        design = {
            "research_question": "術前栄養状態と術後合併症の関連",
            "population": "手術を受ける成人",
            "exclusion_criteria": "特になし",
            "exposure": "術前栄養状態",
            "comparator": "栄養状態の違い",
        }
        outcome_question = self.engine.next_question(design, project)
        self.assertEqual(outcome_question["key"], "primary_outcome")
        self.assertIn("結果側", outcome_question["question"])
        design["primary_outcome"] = "術後30日以内の合併症発生"
        definition_question = self.engine.next_question(design, project)
        self.assertEqual(definition_question["key"], "primary_outcome_definition")
        self.assertIn("術後30日以内の合併症発生", definition_question["question"])

    def test_unknown_primary_outcome_prompts_without_deciding_for_user(self) -> None:
        project = {"name": "2群研究", "idea": "既存記録で薬剤A群と薬剤B群を比較する", "structured_design": {}}
        feedback = self.engine.feedback("primary_outcome", "分からない", project)
        self.assertIn("勝手に決定せず", feedback)
        self.assertIn("群間差", feedback)
        next_question = self.engine.next_question(
            {
                "research_question": "薬剤A群と薬剤B群の最重要な差",
                "population": "対象患者",
                "exclusion_criteria": "特になし",
                "exposure": "薬剤A",
                "comparator": "薬剤B",
                "primary_outcome": "分からない",
            },
            project,
        )
        self.assertEqual(next_question["key"], "hypothesis")

    def test_guided_answers_sync_and_can_be_revised_with_history(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            service = ProjectService(Database(Path(temporary) / "test.sqlite3"))
            project = service.create_project("人工研究", "2群を比較", "前向き観察研究")
            self.assertEqual(project["structured_design"]["design"], "前向き観察研究")
            updated = service.answer_guided_question(project["id"], "primary_outcome", "30日以内の再入院")
            self.assertEqual(updated["primary_outcome"], "30日以内の再入院")
            self.assertEqual(updated["structured_design"]["primary_outcome"], "30日以内の再入院")
            revised = service.revise_guided_answer(
                project["id"], "primary_outcome", "90日以内の再入院", "主要評価項目", "追跡可能なため"
            )
            self.assertEqual(revised["primary_outcome"], "90日以内の再入院")
            history = service.list_brainstorm_entries(project["id"])
            self.assertIn("変更前：30日以内の再入院", history[-1]["content"])
            self.assertIn("変更後：90日以内の再入院", history[-1]["content"])

    def test_guided_answer_can_remain_candidate_without_overwriting_overview(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            service = ProjectService(Database(Path(temporary) / "test.sqlite3"))
            project = service.create_project("人工研究", "2群を比較")
            updated = service.answer_guided_question(
                project["id"],
                "primary_outcome",
                "30日以内の再入院",
                sync_project_field=False,
            )
            self.assertEqual(updated["primary_outcome"], "")
            self.assertEqual(
                updated["structured_design"]["primary_outcome"],
                "30日以内の再入院",
            )
            reflected = service.reflect_guided_candidate(
                project["id"], "primary_outcome"
            )
            self.assertEqual(reflected["primary_outcome"], "30日以内の再入院")

    def test_plan_proposal_requires_core_answers_and_creates_unconfirmed_draft_candidate(self) -> None:
        project = {
            "name": "人工2群比較",
            "idea": "治療A群と治療B群を比較する",
            "purpose": "",
            "design": "",
            "primary_outcome": "",
            "structured_design": {
                "research_question": "心不全患者で治療A群と治療B群の再入院を比較する",
                "primary_outcome": "30日以内の再入院",
                "primary_outcome_definition": "退院後30日以内の予定外入院をあり・なしで判定",
                "outcome_type": "あり/なし",
                "design": "後ろ向きコホート研究",
                "exposure": "治療A群",
                "comparator": "治療B群",
            },
        }
        proposal = self.engine.plan_draft_proposal(project)
        self.assertTrue(proposal["ready"])
        self.assertIn("ロジスティック回帰", proposal["plan"]["primary_analysis"])
        self.assertIn("確定", proposal["note"])
        self.assertEqual(
            proposal["required_variables"][0]["data_type"],
            "二値",
        )

        incomplete = dict(project)
        incomplete["structured_design"] = {"research_question": "2群を比較する"}
        missing = self.engine.plan_draft_proposal(incomplete)
        self.assertFalse(missing["ready"])
        self.assertIn("主要評価項目", missing["missing"])


if __name__ == "__main__":
    unittest.main()
