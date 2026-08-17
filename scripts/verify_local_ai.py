from __future__ import annotations

import time

from medstats_local.engines.advisor import LocalResearchAdvisor
from medstats_local.engines.local_llm import LocalAISettings, LocalResearchChatEngine


def main() -> None:
    project = {
        "name": "【人工デモ】新規心リハ運動強度設定法の開発",
        "idea": "新しい設定法とゴールドスタンダードの測定値を同じボランティアで比較する",
        "purpose": "新しい設定法の基準関連妥当性と一致度を確認する",
        "design": "方法比較研究",
        "primary_outcome": "",
        "structured_design": {
            "population": "運動負荷試験が可能な成人ボランティア",
            "exposure": "新規運動強度設定法",
            "comparator": "ゴールドスタンダード",
        },
    }
    current_question = {
        "key": "primary_outcome",
        "question": "この研究で最も重要な結果（主要評価項目）は何ですか？",
        "why": "何を成功と判定するかを事前に決めるためです。",
    }
    settings = LocalAISettings(
        enabled=True,
        model="qwen3.5:9b",
        confirm_each_send=True,
    )
    rules = LocalResearchAdvisor()
    chat = LocalResearchChatEngine()
    conversation: list[dict[str, str]] = []

    first_question = "基準関連妥当性を検討するなら、相関分析だけでよいでしょうか？"
    first_rule = rules.answer(
        first_question, project, conversation, current_question=current_question
    )
    started = time.monotonic()
    first = chat.chat(
        settings,
        first_question,
        project,
        conversation,
        current_question,
        first_rule,
    )
    first_seconds = time.monotonic() - started
    print("【1往復目】")
    print(first.answer)
    print(f"\nA入力候補: {first.a_candidate or 'なし'}")
    print(f"\n所要時間: {first_seconds:.1f}秒")

    conversation.extend(
        [
            {
                "role": "user",
                "question_key": "user_question",
                "content": first_question,
            },
            {
                "role": "assistant",
                "question_key": "local_llm_answer",
                "content": first.answer,
            },
        ]
    )
    second_question = "両方とも同じ単位の連続値です。"
    second_rule = rules.answer(
        second_question, project, conversation, current_question=current_question
    )
    started = time.monotonic()
    second = chat.chat(
        settings,
        second_question,
        project,
        conversation,
        current_question,
        second_rule,
    )
    second_seconds = time.monotonic() - started
    print("\n\n【2往復目（短い続きの返答）】")
    print(second.answer)
    print(f"\nA入力候補: {second.a_candidate or 'なし'}")
    print(f"\n所要時間: {second_seconds:.1f}秒")


if __name__ == "__main__":
    main()
