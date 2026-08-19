from __future__ import annotations

from typing import Any


GUIDED_QUESTIONS: tuple[dict[str, str], ...] = (
    {
        "key": "research_question",
        "question": "この研究で、最も明らかにしたいことは何ですか？",
        "why": "研究の中心を一つに絞ると、対象者・評価項目・解析方法を一貫して決められるためです。",
    },
    {
        "key": "hypothesis",
        "question": "どのような結果になると予想していますか？（研究仮説）",
        "why": "予想する方向や差を先に言葉にすると、後から結果に合わせて仮説を変える危険を減らせます。",
    },
    {
        "key": "design",
        "question": "前向き・後ろ向き・介入研究など、予定している研究デザインはありますか？",
        "why": "同じデータでも研究デザインにより、言えることと偏りの種類が変わるためです。",
    },
    {
        "key": "population",
        "question": "この研究の対象にしたいのは、どのような人ですか？",
        "why": "まず、研究結果をどのような人に当てはめたいかを一つだけ確認するためです。対象外の条件は次に別で聞きます。",
    },
    {
        "key": "exclusion_criteria",
        "question": "その中で、研究の対象外にしたい条件はありますか？",
        "why": "どのような人を解析から除くかを事前に決め、結果に合わせて対象者を変える危険を減らすためです。なければ「特になし」と回答できます。",
    },
    {
        "key": "exposure",
        "question": "対象者について、中心に調べたい要因・治療・方法は何ですか？",
        "why": "原因候補、治療、新しい方法などの中から、研究の中心となるものを一つ確認するためです。",
    },
    {
        "key": "comparator",
        "question": "その要因・治療・方法を、何と比べたいですか？",
        "why": "差や関連を評価する基準を明確にするためです。",
    },
    {
        "key": "primary_outcome",
        "question": "最も重要な評価項目（主要評価項目）は何ですか？",
        "why": "症例数設計と主解析は、原則として一つの主要評価項目を基準に決めるためです。",
    },
    {
        "key": "primary_outcome_definition",
        "question": "主要評価項目を、どのような方法・単位・判定基準で測定しますか？",
        "why": "同じ名称でも測定方法や判定基準が違うと、必要なデータと解析結果の意味が変わるためです。",
    },
    {
        "key": "secondary_outcomes",
        "question": "副次的に確認したい評価項目はありますか？",
        "why": "主要な結論と、補助的・探索的な結果を区別するためです。",
    },
    {
        "key": "timepoint",
        "question": "評価する時点や追跡期間はいつですか？",
        "why": "退院時、30日後、1年後などで対象数や解釈が変わるためです。",
    },
    {
        "key": "outcome_type",
        "question": "主要評価項目は、数値・あり/なし・発生までの時間・順序のある段階のどれですか？",
        "why": "データの種類により利用できる統計手法が異なるためです。",
    },
    {
        "key": "repeated_measures",
        "question": "同じ対象者を複数回測定しますか？",
        "why": "同じ人の測定値は互いに似るため、通常の独立したデータとは別の扱いが必要です。",
    },
    {
        "key": "confounders",
        "question": "結果と曝露の両方に関係しそうな背景因子（交絡因子）は何ですか？",
        "why": "年齢や重症度などの違いで、見かけの関連が生じていないか検討するためです。",
    },
    {
        "key": "missing_values",
        "question": "欠測しそうな項目と、その理由について分かることはありますか？",
        "why": "欠測の量と理由により、除外だけでよいか追加対応が必要かが変わるためです。",
    },
    {
        "key": "clusters",
        "question": "複数施設・病棟・担当医など、データがまとまりを持つ構造はありますか？",
        "why": "同じ施設などの対象者は似やすく、通常の解析では不確かさを小さく見積もることがあるためです。",
    },
    {
        "key": "feasible_n",
        "question": "現実的に集められそうな対象者数は何人程度ですか？",
        "why": "理想的な解析が実際の対象数で安定して行えるか確認するためです。",
    },
    {
        "key": "biases",
        "question": "対象者の選ばれ方や測定方法で、結果が偏りそうな点はありますか？",
        "why": "統計解析では完全には直せない偏りを、研究計画の段階で減らすためです。",
    },
    {
        "key": "estimand",
        "question": "知りたいのは因果関係ですか、それとも関連性ですか？",
        "why": "観察された関連だけを示すのか、原因としての効果を目指すのかで必要条件が大きく異なるためです。",
    },
    {
        "key": "purpose_type",
        "question": "目的は、優越性・非劣性・同等性・探索・予測のどれに近いですか？",
        "why": "仮説、許容する差、症例数計算、結果の表現を目的に合わせるためです。",
    },
)


INTERVIEW_ORDER: tuple[str, ...] = (
    "research_question",
    "population",
    "exclusion_criteria",
    "exposure",
    "comparator",
    "primary_outcome",
    "primary_outcome_definition",
    "timepoint",
    "outcome_type",
    "hypothesis",
    "design",
    "secondary_outcomes",
    "repeated_measures",
    "confounders",
    "missing_values",
    "clusters",
    "feasible_n",
    "biases",
    "estimand",
    "purpose_type",
)

QUESTION_BY_KEY = {item["key"]: item for item in GUIDED_QUESTIONS}

PROJECT_FIELD_BY_GUIDED_KEY = {
    "research_question": "purpose",
    "hypothesis": "hypothesis",
    "design": "design",
    "primary_outcome": "primary_outcome",
    "secondary_outcomes": "secondary_outcomes",
}

GUIDED_FIELD_LABELS = {
    "research_question": "研究目的",
    "hypothesis": "研究仮説",
    "design": "研究デザイン",
    "primary_outcome": "主要評価項目",
    "secondary_outcomes": "副次評価項目",
}

GUIDED_TOPIC_LABELS = {
    "research_question": "研究で一番知りたいこと",
    "population": "対象となる人",
    "exclusion_criteria": "対象外にする条件",
    "exposure": "中心に調べる要因・治療・方法",
    "comparator": "比較対象",
    "primary_outcome": "最も重要な結果",
    "primary_outcome_definition": "主要評価項目の測定方法",
    "timepoint": "評価する時点",
    "outcome_type": "主要評価項目のデータの種類",
    "hypothesis": "研究仮説",
    "design": "研究デザイン",
    "secondary_outcomes": "副次評価項目",
    "repeated_measures": "反復測定",
    "confounders": "交絡因子",
    "missing_values": "欠測値",
    "clusters": "クラスター構造",
    "feasible_n": "現実的な対象者数",
    "biases": "予想される偏り",
    "estimand": "因果関係または関連性",
    "purpose_type": "研究目的の種類",
}

PLAN_FIELD_LABELS = {
    "primary_analysis": "第一候補（主解析）",
    "alternative_analyses": "代替候補",
    "can_answer": "この方法で分かること",
    "cannot_answer": "この方法では分からないこと",
    "assumptions": "必要な仮定・モデル診断",
    "missing_plan": "欠測値への対応",
    "sensitivity_analyses": "感度分析",
    "biases": "注意すべき偏り",
    "secondary_analyses": "副次解析",
    "statistician_questions": "統計家に確認すべき事項",
}


class GuidedInterviewEngine:
    def next_question(
        self, structured_design: dict[str, Any], project: dict[str, Any] | None = None
    ) -> dict[str, str] | None:
        project = project or {}
        primary_unknown = structured_design.get("primary_outcome") in {"分からない", "", None} and "primary_outcome" in structured_design
        for key in INTERVIEW_ORDER:
            if primary_unknown and key in {"primary_outcome_definition", "timepoint", "outcome_type"}:
                continue
            if key in structured_design:
                continue
            project_field = PROJECT_FIELD_BY_GUIDED_KEY.get(key)
            if project_field and str(project.get(project_field, "")).strip():
                continue
            return self._adaptive_question(key, structured_design, project)
        return None

    def progress(
        self, structured_design: dict[str, Any], project: dict[str, Any] | None = None
    ) -> tuple[int, int]:
        project = project or {}
        answered = sum(
            1
            for key in INTERVIEW_ORDER
            if key in structured_design
            or (
                PROJECT_FIELD_BY_GUIDED_KEY.get(key)
                and str(project.get(PROJECT_FIELD_BY_GUIDED_KEY[key], "")).strip()
            )
        )
        return answered, len(INTERVIEW_ORDER)

    def answered_items(self, structured_design: dict[str, Any]) -> list[dict[str, str]]:
        return [
            {**QUESTION_BY_KEY[key], "answer": str(structured_design[key])}
            for key in INTERVIEW_ORDER
            if key in structured_design
        ]

    def feedback(
        self, question_key: str, answer: str, project: dict[str, Any]
    ) -> str | None:
        value = answer.strip()
        if not value or value == "分からない":
            if question_key == "primary_outcome":
                return self._unknown_primary_outcome_prompt(project)
            return "現時点では未決定として保存しました。後から「これまでの回答を見直す」で修正できます。"

        if question_key == "research_question":
            study_type = self.infer_study_type(project, value)
            return (
                f"研究の型は暫定的に「{self._study_type_label(study_type)}」として整理します。"
                "これは確定ではありません。次は、対象となる人だけを確認します。"
            )
        if question_key == "primary_outcome":
            multiple_words = ("、", "および", "ならびに", "と同時に", "/")
            vague_words = ("効果", "予後", "改善", "安全性", "有効性", "状態")
            notes = [f"主要評価項目の候補を「{value}」として保存しました。まだ確定ではなく、後から変更できます。"]
            if any(word in value for word in multiple_words):
                notes.append("複数の結果が含まれている可能性があります。症例数と主解析の基準にする一つを優先してください。")
            if any(word == value or value.endswith(word) for word in vague_words):
                notes.append("名称が広いため、具体的な測定尺度・イベント・単位へ置き換える必要があります。")
            notes.append("次に、測定方法・単位・判定基準を確認します。")
            return "\n".join(notes)
        if question_key == "primary_outcome_definition":
            return (
                "主要評価項目の測定定義を保存しました。次に、いつ評価するかを確認します。"
                "測定者やデータ取得元が決まっていない場合は、解析計画確定前に追加してください。"
            )
        if question_key == "timepoint":
            return "評価時点を保存しました。主要評価項目は『何を・どう測り・いつ評価するか』を一組として見直せます。"
        return None

    def plan_draft_proposal(self, project: dict[str, Any]) -> dict[str, Any]:
        """壁打ちの構造化回答から、数値を創作せず保守的な解析計画候補を作る。"""
        design = dict(project.get("structured_design") or {})

        def value(key: str) -> str:
            candidate = str(design.get(key, "")).strip()
            if candidate and candidate != "分からない":
                return candidate
            project_field = PROJECT_FIELD_BY_GUIDED_KEY.get(key)
            fallback = str(project.get(project_field, "")).strip() if project_field else ""
            return fallback if fallback != "分からない" else ""

        required = {
            "research_question": "研究目的",
            "primary_outcome": "主要評価項目",
            "primary_outcome_definition": "主要評価項目の測定定義",
            "outcome_type": "主要評価項目のデータ型",
            "design": "研究デザイン",
        }
        missing = [label for key, label in required.items() if not value(key)]
        study_type = self.infer_study_type(project, value("research_question"))
        if study_type in {
            "two_group", "intervention", "method_comparison", "diagnostic", "association"
        }:
            for key, label in (
                ("exposure", "曝露・治療・介入"),
                ("comparator", "比較対象"),
            ):
                if not value(key):
                    missing.append(label)
        if missing:
            return {"ready": False, "missing": list(dict.fromkeys(missing))}

        outcome_type = value("outcome_type").lower()
        if any(word in outcome_type for word in ("発生まで", "生存時間", "time-to-event")):
            family, data_type = "survival", "連続"
        elif any(word in outcome_type for word in ("あり/なし", "あり・なし", "0/1", "二値")):
            family, data_type = "binary", "二値"
        elif any(word in outcome_type for word in ("順序", "段階")):
            family, data_type = "ordinal", "カテゴリ"
        else:
            family, data_type = "continuous", "連続"

        outcome = value("primary_outcome")
        exposure = value("exposure")
        comparator = value("comparator")
        repeated = value("repeated_measures")
        clusters = value("clusters")
        has_repeated = bool(repeated and repeated not in {"なし", "ない", "無し"})
        has_clusters = bool(clusters and clusters not in {"なし", "ない", "無し"})

        if study_type == "meta_analysis":
            primary = (
                "事前に定めた効果量を研究ごとに算出し、異質性を確認したうえで"
                "変量効果モデルにより統合する。"
            )
            alternative = (
                "固定効果モデル、研究除外による感度分析、事前指定のサブグループ解析。"
                "MVPではメタ解析の実行は未対応のため、統計家への確認が必要。"
            )
        elif study_type in {"method_comparison", "diagnostic"}:
            if family == "binary" or study_type == "diagnostic":
                primary = "基準判定に対する新規方法の感度・特異度と95%信頼区間を推定する。"
                alternative = "ROC曲線・AUC、陽性的中率・陰性的中率、一致度の評価。"
            else:
                primary = (
                    "同一対象者の新規方法と基準方法の平均差・95%信頼区間を推定する。"
                    "置き換え可能性の検討にはBland–Altman解析も併用する。"
                )
                alternative = "ICC、事前に定めた許容範囲による同等性・一致性の評価。"
        elif study_type == "prediction":
            model = {
                "binary": "ロジスティック回帰",
                "survival": "Cox回帰",
                "ordinal": "順序回帰",
            }.get(family, "線形回帰")
            primary = (
                f"{model}で予測モデル候補を作り、交差検証またはブートストラップで"
                "内部検証する。"
            )
            alternative = "別時期・別施設データでの外部検証、較正と識別能の両方の評価。"
        elif study_type == "frequency":
            primary = f"「{outcome}」の割合または発生率と95%信頼区間を推定する。"
            alternative = "対象者層別の割合、期間別推移、背景因子で調整した推定。"
        elif family == "survival":
            primary = (
                "Kaplan–Meier法で群別のイベント未発生率を示し、"
                "Cox比例ハザードモデルで95%信頼区間付きハザード比を推定する。"
            )
            alternative = "比例ハザード性が成り立たない場合の時点別推定や制限平均生存時間。"
        elif family == "binary":
            primary = (
                f"「{exposure}」と「{comparator}」における「{outcome}」の割合を比較し、"
                "効果量と95%信頼区間を示す。調整解析はロジスティック回帰を候補とする。"
            )
            alternative = "小標本でのFisherの正確確率検定、リスク差・リスク比の併記。"
        elif family == "ordinal":
            primary = (
                "順序性を保った回帰モデルを第一候補とし、"
                "効果量と95%信頼区間を示す。"
            )
            alternative = "二値化または順位に基づく比較。区切り方は結果を見る前に定める。"
        elif has_repeated:
            primary = (
                f"「{outcome}」の時間変化を線形混合モデルで解析し、"
                "群と時間の交互作用と95%信頼区間を推定する。"
            )
            alternative = "主要評価時点を一つに定めた群間比較、基準値調整ANCOVA。"
        elif study_type == "association":
            primary = (
                f"「{outcome}」を目的変数とする線形回帰で「{exposure}」との"
                "調整後の関連と95%信頼区間を推定する。"
            )
            alternative = "単変量の相関分析、非線形性を考慮したモデル。"
        else:
            primary = (
                f"「{exposure}」と「{comparator}」の「{outcome}」をWelchのt検定で比較し、"
                "平均値差・95%信頼区間・効果量を示す。"
            )
            alternative = "順位に基づく比較、背景因子を調整した線形回帰。"

        assumptions = [
            f"主要評価項目の定義：{value('primary_outcome_definition')}",
            f"評価時点：{value('timepoint') or '未決定'}",
            f"反復測定：{repeated or '未決定'}",
            f"クラスター構造：{clusters or '未決定'}",
        ]
        if has_clusters:
            assumptions.append("施設・病棟等のクラスター内相関を考慮する。")

        variables: list[dict[str, Any]]
        if family == "survival":
            variables = [
                {"role": "追跡時間", "name": "followup_time", "data_type": "連続", "required": True},
                {"role": "主要評価項目", "name": "event", "data_type": "二値", "required": True},
            ]
        else:
            variables = [
                {"role": "主要評価項目", "name": "primary_outcome", "data_type": data_type, "required": True}
            ]
        if study_type not in {"frequency", "meta_analysis"}:
            variables.append(
                {"role": "曝露・群", "name": "exposure_or_group", "data_type": "カテゴリ", "required": True}
            )
        if has_repeated:
            variables.append(
                {"role": "識別子", "name": "subject_id", "data_type": "カテゴリ", "required": True}
            )

        plan = {
            "primary_analysis": primary,
            "alternative_analyses": alternative,
            "can_answer": (
                f"設定した対象者における「{outcome}」について、"
                "上記の主解析が直接推定する差・関連・予測性能。"
            ),
            "cannot_answer": (
                "未測定の交絡、選択バイアス、測定バイアスを統計解析だけで完全には除けない。"
                "観察研究では関連が得られても因果関係を自動的に証明しない。"
            ),
            "assumptions": "\n".join(f"・{item}" for item in assumptions),
            "missing_plan": value("missing_values") or (
                "解析前に項目別・群別の欠測数と理由を確認し、"
                "完全ケース解析以外の感度分析を検討する。"
            ),
            "sensitivity_analyses": (
                "欠測値処理を変えた解析、外れ値または定義境界を変えた解析、"
                "主解析の仮定が成り立たない場合の代替手法を事前に指定する。"
            ),
            "biases": value("biases") or (
                "対象者の選ばれ方、曝露・評価項目の測定方法、欠測による偏りを確認する。"
            ),
            "secondary_analyses": value("secondary_outcomes") or (
                "副次評価項目は未決定。主要評価項目と分けて事前に定義する。"
            ),
            "statistician_questions": (
                "主解析候補が研究デザインとデータ構造に合うか、調整因子の選び方、"
                "欠測値処理、実現可能な対象者数でモデルが安定するかを確認する。"
            ),
        }
        return {
            "ready": True,
            "missing": [],
            "study_type": self._study_type_label(study_type),
            "basis": {
                "研究目的": value("research_question"),
                "研究デザイン": value("design"),
                "主要評価項目": outcome,
                "データ型": value("outcome_type"),
            },
            "plan": plan,
            "required_variables": variables,
            "note": (
                "これは壁打ち回答に基づくルールベースの下書き候補です。"
                "研究設計へまだ反映していない壁打ち候補を根拠に含む場合があります。"
                "解析計画の確定や数値計算は行っていません。"
            ),
        }

    def _adaptive_question(
        self, key: str, design: dict[str, Any], project: dict[str, Any]
    ) -> dict[str, str]:
        item = dict(QUESTION_BY_KEY[key])
        study_type = self.infer_study_type(project, str(design.get("research_question", "")))
        if key == "research_question":
            item["question"] = self._research_question_prompt(study_type)
        elif key == "primary_outcome":
            item["question"] = self._primary_outcome_prompt(study_type, project, design)
        elif key == "primary_outcome_definition":
            candidate = str(design.get("primary_outcome") or project.get("primary_outcome") or "主要評価項目の候補")
            item["question"] = f"「{candidate}」は、具体的にどの尺度・単位・判定基準で測定しますか？"
        elif key == "design":
            item["question"] = self._design_prompt(study_type)
        return item

    @staticmethod
    def infer_study_type(project: dict[str, Any], additional_text: str = "") -> str:
        text = " ".join(
            str(value)
            for value in (
                project.get("name", ""), project.get("idea", ""), project.get("purpose", ""),
                project.get("design", ""), additional_text,
            )
        ).lower()
        if any(word in text for word in ("メタ解析", "meta-analysis", "システマティックレビュー")):
            return "meta_analysis"
        if any(word in text for word in ("機械学習", "予測モデル", "予測する", "リスク予測")):
            return "prediction"
        if any(word in text for word in ("ゴールドスタンダード", "基準関連妥当性", "一致度", "測定法", "方法比較")):
            return "method_comparison"
        if any(word in text for word in ("診断精度", "感度", "特異度", "診断法")):
            return "diagnostic"
        if any(word in text for word in ("介入", "無作為", "ランダム化", "治療効果")):
            return "intervention"
        if (
            any(word in text for word in ("2群", "二群", "群間", "対照群", "比較群", " vs ", "比較する"))
            or (text.count("群") >= 2 and "比較" in text)
        ):
            return "two_group"
        if any(word in text for word in ("関連", "相関", "影響", "要因")):
            return "association"
        if any(word in text for word in ("発生率", "有病率", "実施率", "割合")):
            return "frequency"
        return "unspecified"

    @staticmethod
    def _study_type_label(study_type: str) -> str:
        return {
            "meta_analysis": "メタ解析",
            "prediction": "予測モデル研究",
            "method_comparison": "方法比較・妥当性研究",
            "diagnostic": "診断精度研究",
            "intervention": "介入効果研究",
            "two_group": "2群比較研究",
            "association": "関連性を調べる研究",
            "frequency": "割合・頻度を推定する研究",
            "unspecified": "研究の型がまだ未決定",
        }[study_type]

    @staticmethod
    def _research_question_prompt(study_type: str) -> str:
        del study_type
        return (
            "まず、この研究で一番知りたいことを、"
            "普段の言葉で一つだけ教えてください。"
            "対象者・比較対象・評価する結果は、後で別々に確認します。"
        )

    def _primary_outcome_prompt(
        self, study_type: str, project: dict[str, Any], design: dict[str, Any]
    ) -> str:
        context = str(design.get("research_question") or project.get("idea") or "この研究")
        prompts = {
            "two_group": f"「{context}」について、群間差を最も重視する結果を一つ挙げると何ですか？まだ選べない場合は候補を挙げてください。",
            "association": f"「{context}」について、関連の結果側として最も重要な指標・イベントは何ですか？",
            "prediction": f"「{context}」について、モデルが予測する結果を一つに定めると何ですか？予測する期間も後で確認します。",
            "method_comparison": f"「{context}」について、新規方法の妥当性を主に判断する指標は何ですか？例は値の差・一致度・正しく分類できた割合です。",
            "diagnostic": f"「{context}」について、診断精度の基準となる病態・イベントは何ですか？",
            "intervention": f"「{context}」について、介入の効果を最も重視する患者中心の結果は何ですか？",
            "meta_analysis": f"「{context}」について、研究間で統合する主要な結果は何ですか？",
            "frequency": f"「{context}」について、分子となる出来事と分母となる対象をどう定義しますか？",
            "unspecified": "今の情報から主要評価項目を安全に特定できません。最も重要な変化・差・発生イベントとして、何を確認したいですか？",
        }
        return prompts[study_type]

    @staticmethod
    def _design_prompt(study_type: str) -> str:
        suggestions = {
            "two_group": "2群は研究者が割り付けますか、それとも診療上すでに分かれていますか？前者なら介入研究、後者なら観察研究が候補です。",
            "association": "要因と結果は既存記録から調べますか、今後追跡しますか？時間関係により横断研究・後ろ向き/前向きコホートが変わります。",
            "prediction": "モデル作成には既存データを使いますか、今後集めますか？また、別時期または別施設で性能を確認できますか？",
            "method_comparison": "同じ対象者へ新規方法と基準方法を近い時点で実施できますか？できる場合は前向き方法比較研究が第一候補です。",
            "diagnostic": "対象者全員に候補検査と基準診断を行えますか？前向き診断精度研究が可能か確認します。",
            "intervention": "介入を無作為に割り付けられますか？難しい場合は非無作為介入または観察研究として偏りを検討します。",
            "meta_analysis": "事前に検索・選定・抽出方法を定める系統的レビューとメタ解析として進めますか？",
            "frequency": "一時点の割合を調べますか、一定期間の新規発生を追跡しますか？横断研究とコホート研究で分けます。",
            "unspecified": "既存データを使うのか、今後データを集めるのか、研究者が介入を割り付けるのかを教えてください。",
        }
        return suggestions[study_type]

    def _unknown_primary_outcome_prompt(self, project: dict[str, Any]) -> str:
        study_type = self.infer_study_type(project)
        return (
            "主要評価項目はアプリ側で勝手に決定せず、未決定として保存しました。\n"
            + self._primary_outcome_prompt(study_type, project, project.get("structured_design") or {})
        )

    def assess(self, structured_design: dict[str, Any]) -> dict[str, Any]:
        missing = [
            item["question"]
            for item in GUIDED_QUESTIONS
            if item["key"] not in structured_design
            or structured_design.get(item["key"]) in {"", "分からない"}
        ]
        core = ("research_question", "design", "population", "primary_outcome", "outcome_type")
        missing_core = [key for key in core if structured_design.get(key) in {None, "", "分からない"}]
        design_text = str(structured_design.get("design", ""))
        estimand = str(structured_design.get("estimand", ""))
        warnings: list[str] = []
        conditions: list[str] = []
        improvements: list[str] = []
        alternatives: list[str] = []

        if missing_core:
            classification = "現在の計画では難しい"
            reason = "研究の中心となる情報がまだ決まっておらず、解析方法を安全に選べません。"
            conditions.append("主要評価項目、対象者、研究デザイン、評価項目のデータ型を決める")
        elif missing:
            classification = "条件付きで実現可能"
            reason = "研究の骨格はありますが、未決定事項が解析の妥当性や必要症例数に影響します。"
            conditions.append("未決定事項を確認し、解析計画へ明記する")
        else:
            classification = "実現可能"
            reason = "解析計画を具体化するための主要情報が入力されています。"

        observational = any(word in design_text for word in ("後ろ向き", "観察", "コホート", "横断"))
        causal = "因果" in estimand
        if observational and causal:
            classification = "条件付きで実現可能"
            warnings.append(
                "観察研究では、測定していない交絡や対象者選択の偏りが残るため、統計調整だけで因果関係を証明できません。"
            )
            conditions.append("因果の時間順序、交絡因子、対象者選択の仕組みを事前に整理する")
            improvements.append("因果ダイアグラムを用いて調整因子を選び、感度分析を計画する")
            alternatives.append("主結論を『関連性』として表現し、因果的解釈を控える")

        if structured_design.get("clusters") not in {None, "", "分からない", "なし", "ない", "無し"}:
            warnings.append("クラスター構造を無視しない解析（混合モデルや頑健標準誤差など）の検討が必要です。")
        if structured_design.get("repeated_measures") not in {None, "", "分からない", "なし", "ない", "無し"}:
            warnings.append("反復測定を独立データとして扱わない解析方法が必要です。")
        if structured_design.get("missing_values") in {None, "", "分からない"}:
            improvements.append("欠測率を項目別・群別に確認し、完全ケース解析以外の感度分析を検討する")

        return {
            "classification": classification,
            "reason": reason,
            "missing_questions": missing,
            "conditions": list(dict.fromkeys(conditions)),
            "improvements": list(dict.fromkeys(improvements)),
            "alternatives": list(dict.fromkeys(alternatives)),
            "warnings": list(dict.fromkeys(warnings)),
            "important_note": "この判定は入力内容に対するルールベースの支援であり、統計家の確認を置き換えるものではありません。",
        }
