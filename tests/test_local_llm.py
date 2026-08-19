from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from medstats_local.engines.local_llm import (
    LocalAISettings,
    LocalAISettingsStore,
    LocalLLMError,
    LocalResearchChatEngine,
    OllamaCLIProvider,
)


class LocalLLMSecurityAndConversationTests(unittest.TestCase):
    @patch("medstats_local.engines.local_llm.os.access", return_value=True)
    @patch("medstats_local.engines.local_llm.shutil.which", return_value=None)
    def test_windows_default_ollama_location_is_detected(
        self,
        which: unittest.mock.Mock,
        access: unittest.mock.Mock,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            local_app_data = Path(temporary)
            executable = local_app_data / "Programs" / "Ollama" / "ollama.exe"
            executable.parent.mkdir(parents=True)
            executable.touch()
            with patch.dict(os.environ, {"LOCALAPPDATA": str(local_app_data)}):
                self.assertEqual(
                    OllamaCLIProvider.find_executable(), executable.resolve()
                )
        self.assertEqual(which.call_count, 1)
        access.assert_called()

    def test_settings_are_private_and_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "local_ai_settings.json"
            store = LocalAISettingsStore(path)
            settings = LocalAISettings(
                enabled=True,
                model="qwen3.5:9b",
                confirm_each_send=True,
            )
            store.save(settings)

            self.assertEqual(store.load(), settings)
            # WindowsはPOSIXの600を表現せず、ユーザープロファイルのACLを使う。
            # POSIX環境では従来どおり所有者だけが読書きできることを確認する。
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("password", saved)
            self.assertNotIn("token", saved)

    def test_cloud_models_urls_and_unsafe_names_are_rejected(self) -> None:
        for value in (
            "qwen3.5:cloud",
            "https://example.invalid/model",
            "http://127.0.0.1/model",
            "model;open-external-program",
            "",
        ):
            with self.subTest(value=value), self.assertRaises(LocalLLMError):
                OllamaCLIProvider.validate_model_name(value)

    @patch("medstats_local.engines.local_llm.subprocess.run")
    def test_provider_uses_only_loopback_and_an_already_installed_model(
        self, run: unittest.mock.Mock
    ) -> None:
        run.side_effect = [
            subprocess.CompletedProcess(
                ["ollama", "ls"],
                0,
                stdout="NAME ID SIZE MODIFIED\nqwen3.5:9b abc 6.6 GB now\n",
                stderr="",
            ),
            subprocess.CompletedProcess(
                ["ollama", "run", "qwen3.5:9b"],
                0,
                stdout="これは端末内の回答です。\n",
                stderr="",
            ),
        ]
        fake_executable = Path("/private/tmp/fake-ollama")
        provider = OllamaCLIProvider(fake_executable)

        answer = provider.generate("qwen3.5:9b", "研究設計を説明して")

        self.assertIn("端末内", answer)
        self.assertEqual(run.call_count, 2)
        generation = run.call_args_list[1]
        self.assertEqual(
            generation.args[0],
            [
                str(fake_executable),
                "run",
                "qwen3.5:9b",
                "--think=false",
                "--hidethinking",
                "--nowordwrap",
            ],
        )
        self.assertEqual(generation.kwargs["input"], "研究設計を説明して")
        self.assertEqual(
            generation.kwargs["env"]["OLLAMA_HOST"],
            "http://127.0.0.1:11434",
        )
        self.assertEqual(generation.kwargs["env"]["OLLAMA_NOHISTORY"], "1")
        self.assertNotIn("shell", generation.kwargs)
        self.assertNotIn("pull", [part for call in run.call_args_list for part in call.args[0]])

    @patch("medstats_local.engines.local_llm.subprocess.run")
    def test_provider_does_not_download_a_missing_model(
        self, run: unittest.mock.Mock
    ) -> None:
        run.return_value = subprocess.CompletedProcess(
            ["ollama", "ls"],
            0,
            stdout="NAME ID SIZE MODIFIED\nqwen3.5:4b abc 3.4 GB now\n",
            stderr="",
        )
        provider = OllamaCLIProvider(Path("/private/tmp/fake-ollama"))

        with self.assertRaisesRegex(LocalLLMError, "取得されていません"):
            provider.generate("qwen3.5:9b", "prompt")

        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][1], "ls")

    def test_prompt_separates_a_and_b_and_omits_data_file_metadata(self) -> None:
        engine = LocalResearchChatEngine(
            OllamaCLIProvider(Path("/private/tmp/fake-ollama"))
        )
        project = {
            "name": "新しい測定法の検証",
            "idea": "新方法と標準法を比較する",
            "purpose": "一致度を調べる",
            "structured_design": {"population": "成人ボランティア"},
            "data_path": "/secret/patient-level-data.csv",
            "data_file": {"sha256": "secret-hash"},
        }
        prompt = engine.build_prompt(
            "Aにはどう答えればいいですか？",
            project,
            [
                {
                    "role": "user",
                    "question_key": "user_question",
                    "content": "相関だけで良いですか？",
                },
                {
                    "role": "assistant",
                    "question_key": "local_llm_answer",
                    "content": "一致度も確認します。",
                },
            ],
            {
                "key": "primary_outcome",
                "question": "最も重要な結果は何ですか？",
                "why": "主解析を決めるため",
            },
            rule_guidance="Bland–Altman解析も候補です。",
        )

        self.assertIn("最も重要な結果", prompt)
        self.assertIn("Bland–Altman", prompt)
        self.assertIn("相関だけで良い", prompt)
        self.assertNotIn("「Aへの回答候補（未確定）」", prompt)
        self.assertIn("[A_INPUT_CANDIDATE]", prompt)
        self.assertIn("そのまま入力できる回答だけ", prompt)
        self.assertNotIn("patient-level-data.csv", prompt)
        self.assertNotIn("secret-hash", prompt)

    def test_method_comparison_terms_are_normalized_without_overclaiming(self) -> None:
        cleaned = LocalResearchChatEngine._clean_response(
            "**Bland–Altman 解析（平均差と95%一致限界）**が必須です。"
            "Spearmanの等級相関係数を示します。"
            "何ミリ秒または何％までかを決めることが必須となります。"
            "強く相関します（例：60Wと900Wで相関係数1.0）。"
            "組内相関係数を使います。（例えば Watt または何％）"
        )
        self.assertIn("第一候補として検討", cleaned)
        self.assertNotIn("必須", cleaned)
        self.assertIn("順位相関係数", cleaned)
        self.assertNotIn("ミリ秒", cleaned)
        self.assertIn("研究で用いる単位", cleaned)
        self.assertNotIn("60W", cleaned)
        self.assertNotIn("900W", cleaned)
        self.assertNotIn("Watt", cleaned)
        self.assertIn("級内相関係数", cleaned)

    @patch.object(OllamaCLIProvider, "generate", return_value="<think>internal</think>\n直接の回答")
    def test_chat_removes_hidden_reasoning_and_never_auto_reflects(
        self, generate: unittest.mock.Mock
    ) -> None:
        engine = LocalResearchChatEngine(
            OllamaCLIProvider(Path("/private/tmp/fake-ollama"))
        )
        result = engine.chat(
            LocalAISettings(enabled=True, model="qwen3.5:9b"),
            "症例数を20人に決めてよいですか？",
            {"name": "試験研究"},
            [],
            None,
            "効果量などが必要です。",
        )

        self.assertNotIn("internal", result.answer)
        self.assertIn("直接の回答", result.answer)
        self.assertNotIn("これはローカルAIによる説明候補", result.answer)
        self.assertNotIn("自動反映していません", result.answer)
        self.assertIn("統計エンジン", result.answer)
        self.assertEqual(generate.call_count, 1)

    @patch.object(
        OllamaCLIProvider,
        "generate",
        return_value=(
            "この質問では、研究の中心となる方法名だけを回答します。\n\n"
            "[A_INPUT_CANDIDATE]\n"
            "新規心リハ運動強度設定法\n"
            "[/A_INPUT_CANDIDATE]"
        ),
    )
    def test_structured_a_candidate_is_separated_and_validated(
        self, generate: unittest.mock.Mock
    ) -> None:
        engine = LocalResearchChatEngine(
            OllamaCLIProvider(Path("/private/tmp/fake-ollama"))
        )
        result = engine.chat(
            LocalAISettings(enabled=True, model="qwen3.5:9b"),
            "Aには何を書けばよいですか？",
            {
                "name": "新規心リハ運動強度設定法の開発",
                "idea": "新規方法と基準法を比較する",
            },
            [],
            {
                "key": "exposure",
                "question": "中心に調べたい要因・治療・方法は何ですか？",
            },
            "方法名を一つ答えます。",
        )

        self.assertEqual(result.a_candidate, "新規心リハ運動強度設定法")
        self.assertEqual(result.a_candidate_key, "exposure")
        self.assertNotIn("A_INPUT_CANDIDATE", result.answer)
        self.assertNotIn("新規心リハ運動強度設定法", result.answer)
        self.assertEqual(generate.call_count, 1)

    def test_question_shaped_legacy_candidate_is_rejected_and_replaced(self) -> None:
        answer, candidate, key = LocalResearchChatEngine._separate_a_candidate(
            (
                "同じ単位の項目同士を別々に評価します。\n\n"
                "Aへの回答候補（未確定）\n"
                "『心拍数とWattsを別々に解析する計画ですね？これ以外にありますか？』"
            ),
            {
                "name": "新規心リハ運動強度設定法の開発",
                "idea": "新規方法とゴールドスタンダードを比較する",
            },
            {
                "key": "exposure",
                "question": "中心に調べたい要因・治療・方法は何ですか？",
            },
            "",
        )

        self.assertEqual(answer, "同じ単位の項目同士を別々に評価します。")
        self.assertEqual(candidate, "新規心リハ運動強度設定法")
        self.assertEqual(key, "exposure")
        self.assertNotIn("？", candidate)

    def test_invalid_candidate_is_not_offered_without_safe_fallback(self) -> None:
        answer, candidate, key = LocalResearchChatEngine._separate_a_candidate(
            "説明です。\n\nAへの回答候補（未確定）\n何を主要評価項目にしますか？",
            {"name": "研究"},
            {"key": "primary_outcome", "question": "主要評価項目は何ですか？"},
            "",
        )
        self.assertEqual(answer, "説明です。")
        self.assertIsNone(candidate)
        self.assertIsNone(key)

    def test_old_generic_notice_is_removed_from_recent_context(self) -> None:
        engine = LocalResearchChatEngine(
            OllamaCLIProvider(Path("/private/tmp/fake-ollama"))
        )
        recent = engine._recent_chat(
            [
                {
                    "role": "assistant",
                    "question_key": "local_llm_answer",
                    "content": (
                        "実際の回答です。\n\n"
                        "【確認】これはローカルAIによる説明候補です。"
                        "研究計画・解析計画・統計結果には自動反映していません。"
                    ),
                }
            ]
        )
        self.assertEqual(recent[0]["content"], "実際の回答です。")

    def test_ollama_override_is_not_required_for_disabled_fallback(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            settings = LocalAISettings()
            self.assertFalse(settings.enabled)
            self.assertTrue(settings.confirm_each_send)


if __name__ == "__main__":
    unittest.main()
