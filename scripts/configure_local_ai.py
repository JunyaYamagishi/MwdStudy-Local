from __future__ import annotations

import argparse

from medstats_local.config import AppPaths
from medstats_local.engines.local_llm import (
    DEFAULT_MODEL,
    LocalAISettings,
    LocalAISettingsStore,
    OllamaCLIProvider,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="取得済みOllamaモデルをMedStudy LocalのB欄で有効にします。"
    )
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument(
        "--disable-confirmation",
        action="store_true",
        help="毎回の送信前確認を無効にします（非推奨）。",
    )
    args = parser.parse_args()

    model = OllamaCLIProvider.validate_model_name(args.model)
    provider = OllamaCLIProvider()
    status = provider.status()
    if model not in status.installed_models:
        raise SystemExit(
            f"端末内モデル「{model}」を確認できません。\n{status.message}"
        )

    paths = AppPaths.default()
    paths.ensure()
    store = LocalAISettingsStore(paths.root / "local_ai_settings.json")
    store.save(
        LocalAISettings(
            enabled=True,
            model=model,
            confirm_each_send=not args.disable_confirmation,
        )
    )
    print(f"ローカルAIを有効にしました: {model}")
    print(f"設定ファイル: {store.path}")


if __name__ == "__main__":
    main()
