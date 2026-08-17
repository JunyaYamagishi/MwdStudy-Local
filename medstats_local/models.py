from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


STUDY_STAGES = (
    "アイデア",
    "壁打ち中",
    "解析方法検討中",
    "症例数設計中",
    "解析計画確定",
    "データ収集中",
    "解析準備中",
    "解析実施中",
    "解析完了",
    "報告書作成中",
)

FEASIBILITY_CLASSES = (
    "実現可能",
    "条件付きで実現可能",
    "探索的研究として実現可能",
    "現在の計画では難しい",
    "統計解析だけでは解決できない",
    "統計家への相談を強く推奨",
)

ANALYSIS_CLASSIFICATIONS = ("計画済み解析", "追加解析", "探索的解析", "感度分析")


@dataclass
class VariableSpec:
    role: str
    name: str
    data_type: str
    required: bool = True
    minimum: float | None = None
    maximum: float | None = None
    allowed_values: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
