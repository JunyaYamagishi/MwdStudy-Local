from __future__ import annotations

from typing import Any

from medstats_local.engines.rules import (
    GUIDED_TOPIC_LABELS,
    INTERVIEW_ORDER,
    GuidedInterviewEngine,
)


class LocalResearchAdvisor:
    """外部通信や生成された数値を使わない、研究設計の説明エンジン。"""

    name = "ローカル研究設計支援（ルールベース）"

    @staticmethod
    def looks_like_question(text: str) -> bool:
        normalized = text.strip()
        if not normalized:
            return False
        if "?" in normalized or "？" in normalized:
            return True
        endings = ("ですか", "ますか", "でしょうか", "とは", "教えて", "知りたい")
        beginnings = ("何", "どの", "どう", "なぜ", "いつ", "どこ", "誰", "どれ", "どんな")
        return normalized.endswith(endings) or normalized.startswith(beginnings)

    def answer(
        self,
        question: str,
        project: dict[str, Any],
        conversation: list[dict[str, Any]] | None = None,
        current_question: dict[str, str] | None = None,
    ) -> str:
        query = question.strip()
        if not query:
            raise ValueError("質問を入力してください。")

        query_lower = query.lower()
        project_context = self._context_text("", project)
        active_question = current_question or GuidedInterviewEngine().next_question(
            project.get("structured_design") or {}, project
        )
        guided_help = self._guided_question_help_if_requested(
            query, project, active_question
        )
        contextual = self._contextual_follow_up(query, project, conversation or [])
        if guided_help:
            body = guided_help
        elif contextual:
            body = contextual
        elif any(word in query_lower for word in ("proof of concept", "proof-of-concept", "poc")) or (
            "少数" in query and any(word in query for word in ("症例", "例", "人"))
        ):
            body = self._pilot_study(project)
        elif any(word in query_lower for word in ("機械学習", "予測モデル", "予測するモデル", "aiモデル")):
            body = self._machine_learning_data(project)
        elif any(word in query for word in ("基準関連妥当性", "ゴールドスタンダード", "基準妥当性", "一致度", "方法比較")):
            body = self._criterion_validity(project)
        elif any(word in query for word in ("症例数", "サンプルサイズ", "何例", "何人")):
            body = self._sample_size(project)
        elif any(word in query for word in ("主要評価項目", "評価項目", "アウトカム", "目的変数")):
            body = self._outcome(project)
        elif any(word in query for word in ("欠測", "欠損", "未入力")):
            body = self._missing_data()
        elif any(word in query for word in ("交絡", "調整因子", "共変量")):
            body = self._confounding()
        elif any(word in query for word in ("因果", "関連性", "関連")):
            body = self._causality(project)
        elif any(word in query for word in ("研究デザイン", "後ろ向き", "前向き", "観察研究", "介入研究")):
            body = self._study_design(project)
        elif any(word in query for word in ("解析", "統計手法", "検定", "回帰")):
            body = self._analysis_method(project)
        elif any(word in query for word in ("データ", "項目", "変数")):
            if any(word in project_context for word in ("機械学習", "予測モデル", "予測するモデル", "aiモデル")):
                body = self._machine_learning_data(project)
            else:
                body = self._required_data(project)
        else:
            body = self._general_guidance(project)

        return (
            body
            + "\n\nこの回答は端末内の説明ルールから作成しており、外部へ研究内容を送信していません。"
            + "研究固有の判断や高度な予測モデルは、統計家・データサイエンティストにも確認してください。"
        )

    def _guided_question_help_if_requested(
        self,
        query: str,
        project: dict[str, Any],
        current_question: dict[str, str] | None,
    ) -> str | None:
        if not current_question:
            return None
        key = str(current_question.get("key", ""))
        cues = (
            "具体的",
            "どんなこと",
            "どういう意味",
            "とは",
            "何を入力",
            "何を書",
            "回答例",
            "例を",
            "この質問",
            "aの質問",
        )
        key_terms = {
            "research_question": ("一番知りたい", "研究目的"),
            "population": ("対象者", "対象となる人"),
            "exclusion_criteria": ("対象外", "除外"),
            "exposure": ("中心に調べたい", "要因・治療・方法", "要因", "曝露"),
            "comparator": ("比較対象", "何と比べ"),
            "primary_outcome": ("最も重要な結果", "主要評価項目"),
            "primary_outcome_definition": ("測定方法", "判定基準", "単位"),
            "timepoint": ("評価時点", "追跡期間"),
            "outcome_type": ("データの種類", "連続値", "二値"),
            "hypothesis": ("研究仮説", "予想する結果"),
            "design": ("研究デザイン", "前向き", "後ろ向き"),
        }
        normalized = query.lower()
        refers_to_current = any(term.lower() in normalized for term in key_terms.get(key, ()))
        explicit_current_reference = any(
            phrase in normalized
            for phrase in ("今のaの質問", "aの質問", "今の質問", "この質問")
        )
        asks_for_help = any(cue in normalized for cue in cues)
        if not (asks_for_help and (refers_to_current or explicit_current_reference)):
            return None
        return self._guided_question_help(key, project)

    def _guided_question_help(self, key: str, project: dict[str, Any]) -> str:
        design = project.get("structured_design") or {}
        if key == "exposure":
            study_type = GuidedInterviewEngine.infer_study_type(
                project, str(design.get("research_question", ""))
            )
            if study_type == "method_comparison":
                name = str(project.get("name") or "新しい方法").strip()
                candidate = name
                for suffix in ("の開発", "の検討"):
                    if candidate.endswith(suffix):
                        candidate = candidate[: -len(suffix)]
                return f"""この質問では、「研究の中心として性能や関係を確かめたいもの」を一つ答えます。比較相手や結果は、この後に別々に聞きます。

今回は新しい測定方法を確かめる研究に近いため、「方法」が該当します。A欄への回答候補は、例えば「{candidate}」です。

・ゴールドスタンダードや従来法：次の「比較対象」で回答
・測定値の差・一致度・許容範囲：後の「最も重要な結果」で回答

この候補が意図と違う場合は、実際に中心に評価したい方法名を入力してください。"""
            examples = {
                "association": "例：術前の栄養状態、運動習慣、血液検査値",
                "intervention": "例：新しい運動プログラム、薬剤A、早期リハビリ介入",
                "prediction": "例：入院時のバイタルサインや血液検査を用いた予測モデル",
            }
            example = examples.get(study_type, "例：研究で中心に評価したい要因・治療・方法の名前")
            return f"""この質問では、「結果に関係するか確かめたい要因」「効果を確かめたい治療」「妥当性を確かめたい方法」のうち、今回の研究の中心を一つ答えます。

{example}

比較する相手と、最も重要な結果は後で別に確認するため、ここに一度に書く必要はありません。"""

        explanations = {
            "research_question": "ここでは研究の出発点として、一番知りたいことを普段の言葉で一つだけ答えます。対象者や比較対象は後で別に確認します。",
            "population": "ここでは研究結果を当てはめたい対象者を答えます。例は「心不全で入院した18歳以上の患者」です。対象外の条件は次に別で聞きます。",
            "exclusion_criteria": "ここでは、対象者の中から事前に除く条件を答えます。例は「運動負荷試験を安全に実施できない」です。なければ「特になし」と回答できます。",
            "comparator": "ここでは、中心に調べる要因・治療・方法の比較相手を答えます。例は従来法、基準法、治療なし、曝露の少ない群です。",
            "primary_outcome": "ここでは、研究の結論を主に支える結果を一つ答えます。例は「30日以内の再入院」「新規法と基準法の測定値の差」です。",
        }
        return explanations.get(
            key,
            f"現在は「{GUIDED_TOPIC_LABELS.get(key, '研究計画')}」だけを確認しています。質問文の中で分からない用語をそのまま入力してください。",
        )

    def _contextual_follow_up(
        self,
        query: str,
        project: dict[str, Any],
        conversation: list[dict[str, Any]],
    ) -> str | None:
        if self.looks_like_question(query):
            return None
        advisor_answers = [
            str(entry.get("content", ""))
            for entry in conversation
            if entry.get("role") == "assistant"
            and str(entry.get("question_key", "")).startswith("advisor")
        ]
        if not advisor_answers:
            return None
        recent = "\n".join(advisor_answers[-4:])
        normalized = query.strip()

        criterion_context = any(
            word in recent
            for word in (
                "ゴールドスタンダード",
                "基準関連妥当性",
                "Bland–Altman",
                "陽性・陰性などの分類",
            )
        )
        if criterion_context:
            if any(word in normalized for word in ("連続値", "連続データ", "数値です", "実測値")):
                return self._continuous_method_follow_up(normalized)
            if any(word in normalized for word in ("同じ単位", "単位は同じ", "同一単位")):
                return self._same_unit_follow_up(normalized)
            if "許容" in recent and (
                any(character.isdigit() for character in normalized)
                or any(unit in normalized.lower() for unit in ("w", "kg", "ml", "mmhg", "%"))
            ):
                return self._acceptable_difference_follow_up(normalized)
            if any(word in normalized for word in ("二値", "陽性", "陰性", "あり・なし", "0/1")):
                return self._binary_method_follow_up(normalized)
            if any(word in normalized for word in ("順序", "段階", "重症度分類")):
                return self._ordinal_method_follow_up(normalized)

        if "必要症例数" in recent and any(
            word in normalized.lower() for word in ("少数", "pilot", "パイロット", "poc")
        ):
            return self._pilot_study(project)

        if any(word in recent for word in ("予測する時点", "入院後いつの時点")):
            return (
                f"「{normalized}」を直前の確認への回答として受け取りました。\n\n"
                "予測時点より後に得られる検査・治療・退院情報は予測因子へ入れないようにします。"
                "次に一つ確認します。その時点までに全対象者で取得できる候補因子は何ですか？"
            )

        return (
            f"「{normalized}」を直前の支援者からの確認への回答として受け取りました。"
            "この内容は会話履歴へ保存します。\n\n"
            "ただし、現在のローカル支援はルールベースのため、この短い返答だけから"
            "研究設計のどの欄を変更するかまでは自動決定しません。"
            "続けて、対象者・比較対象・主要評価項目・評価時点のうち、"
            "今回の返答がどれに関するものか教えてください。"
        )

    @staticmethod
    def _continuous_method_follow_up(answer: str) -> str:
        return f"""「{answer}」を直前の質問への回答として理解しました。両方法が連続値を出す場合、単なる相関だけでなく、目的を分けて評価します。

・系統的な差：新規方法－基準方法の平均差と95%信頼区間
・個々の対象者での一致：Bland–Altman解析による一致限界
・測定値の一致度：目的に合うICC
・関連の強さ：散布図と相関係数（補助的）

この段階では、主要評価項目の候補は「両方法の差」または「臨床的な許容範囲内に収まるか」です。

次に一つ確認します。新規方法とゴールドスタンダードは、どちらも同じ単位で値を出しますか？"""

    @staticmethod
    def _same_unit_follow_up(answer: str) -> str:
        return f"""「{answer}」として理解しました。同じ単位なら、差を元の臨床単位のまま示せるため、結果を解釈しやすくなります。

主解析候補は、新規方法－基準方法の平均差と95%信頼区間です。ただし、平均差が小さくても個々の対象者では差が大きい場合があるため、Bland–Altman解析の一致限界も必要です。

次に一つ確認します。臨床上、新規方法と基準方法の差がどの範囲までなら「実用上許容できる」と考えますか？分からなければ「まだ決められない」と回答できます。"""

    @staticmethod
    def _acceptable_difference_follow_up(answer: str) -> str:
        return f"""許容できる差の候補を「{answer}」として受け取りました。これは結果を見てから変更せず、臨床的根拠・測定誤差・先行研究を使って事前に決める必要があります。

解析では、平均差だけでなく、Bland–Altman解析の一致限界がこの許容範囲内に収まるかを確認します。候補値を正式採用する前に、臨床担当者と統計家にも確認してください。

次に一つ確認します。1人につき新規方法と基準方法をそれぞれ1回だけ測定しますか、それとも複数回測定しますか？"""

    @staticmethod
    def _binary_method_follow_up(answer: str) -> str:
        return f"""「{answer}」を直前の質問への回答として理解しました。結果が陽性・陰性などの2値なら、連続値の一致解析とは分けます。

基準判定に対する感度・特異度と95%信頼区間を中心に、陽性的中率・陰性的中率、必要に応じてROC曲線・AUCを検討します。対象集団の有病割合によって的中率が変わる点にも注意が必要です。

次に一つ確認します。ゴールドスタンダードの陽性・陰性は、誰がどの基準で判定しますか？"""

    @staticmethod
    def _ordinal_method_follow_up(answer: str) -> str:
        return f"""「{answer}」を順序のある段階評価として理解しました。単純な一致率だけでなく、ずれの大きさを考慮できる重み付きκ係数などが候補です。

次に一つ確認します。段階はいくつあり、それぞれの判定基準は事前に固定されていますか？"""

    @staticmethod
    def _pilot_study(project: dict[str, Any]) -> str:
        outcome = project.get("primary_outcome") or (
            project.get("structured_design") or {}
        ).get("primary_outcome")
        outcome_text = f"主要評価項目候補は「{outcome}」です。" if outcome else (
            "主要評価項目はまだ確定していません。"
        )
        return f"""Proof of Conceptとして少数例から始める方針は可能です。ただし、少数例の研究は「実施できるか」「測定できるか」「データのばらつきがどの程度か」を探索する位置づけにし、妥当性が証明されたとは結論しないことが重要です。{outcome_text}

P値だけで判断せず、対象数、欠測、測定不能例、平均差、95%信頼区間、個々の差の分布を示します。得られたばらつきは、次段階の正式研究の症例数設計に利用できます。

次に一つ確認します。現実的に測定できる対象者数は何人程度で、1人あたり各方法を何回測定できますか？"""

    @staticmethod
    def _context_text(question: str, project: dict[str, Any]) -> str:
        design = project.get("structured_design") or {}
        values = [
            question,
            str(project.get("name", "")),
            str(project.get("idea", "")),
            str(project.get("purpose", "")),
            str(design.get("research_question", "")),
        ]
        return " ".join(values).lower()

    @staticmethod
    def _machine_learning_data(project: dict[str, Any]) -> str:
        context = " ".join((str(project.get("name", "")), str(project.get("idea", ""))))
        outcome_note = (
            "この研究では入院期間が予測対象なので、入院日と退院日から算出するのか、転院・院内死亡をどう扱うのかを先に固定します。"
            if "入院期間" in context
            else "最初に、何を予測するか（予測対象）と、その定義・評価時点を一つに固定します。"
        )
        return f"""予測モデルには、単に検査値を集めるだけでなく、次のデータ設計が必要です。

1. 予測したい結果（目的変数）
{outcome_note}

2. 予測に使う候補項目（予測因子）
予測する時点ですでに分かっている年齢、性別、既往歴、バイタルサイン、血液検査、EFなどです。項目名、単位、測定時刻もそろえます。

3. 時間と対象を区別する項目
匿名化した患者ID、入院ID、入院日時、各測定日時、退院日時が必要です。同じ患者の複数回入院がある場合は、同一患者が学習用と評価用の両方に入らないようにします。

4. 欠測とデータ品質
項目ごとの欠測数、測定されなかった理由、単位違い、入力範囲外、重複を確認します。「測定されなかったこと」自体が重症度と関係する場合もあります。

5. 情報漏洩を防ぐ区分
予測時点より後に判明する治療内容、退院時検査、退院先などを入院時予測へ使うと、実運用では得られない情報を使うことになります。これは情報漏洩と呼ばれ、見かけ上だけ高性能になります。

6. モデル作成用と評価用のデータ
学習に使うデータと、性能確認に使うデータを分けます。可能なら後の時期の患者や別施設での確認も計画します。

7. 十分な対象数
必要数は一律ではありません。予測因子数、結果の分布、欠測、期待する性能、検証方法から計算・シミュレーションします。先に固定の人数を断定するのは安全ではありません。

この研究で次に決めるとよいのは、「入院後いつの時点で予測するか」と「入院期間および転院・死亡の扱い」です。"""

    @staticmethod
    def _sample_size(project: dict[str, Any]) -> str:
        outcome = project.get("primary_outcome") or (project.get("structured_design") or {}).get("primary_outcome")
        suffix = f"現在入力されている主要評価項目は「{outcome}」です。" if outcome else "主要評価項目はまだ確定していません。"
        return f"""必要症例数は研究ごとに決まり、一律ではありません。研究デザイン、主要評価項目の型、臨床的に意味のある差、ばらつきまたは発生割合、有意水準、検出力、脱落率が必要です。{suffix}

値が分からない場合は、先行研究、過去の匿名化集計、臨床的に意味のある差、複数仮定による感度分析の順で検討します。予測モデルでは通常の2群比較とは別に、候補因子数、結果の発生数、過学習、内部・外部検証を考慮する必要があります。"""

    @staticmethod
    def _criterion_validity(project: dict[str, Any]) -> str:
        return """結論から言うと、基準関連妥当性の確認を相関係数だけで済ませるのは不十分です。相関は2つの値が一緒に増減する程度を示しますが、両者が同じ値になることや、新規方法を従来法の代わりに使えることまでは示しません。

現時点の第一候補となる研究デザインは、同じ対象者に新規方法とゴールドスタンダードの両方を近い時点で実施する「前向き横断的な方法比較研究（同時的基準関連妥当性研究）」です。測定順序の無作為化、評価者の盲検化、測定間隔、同一対象者内の反復測定を事前に決めます。

解析候補は、両方法が連続値を出す場合、次のように目的を分けます。

・関連の強さ：散布図とPearsonまたはSpearmanの相関係数、95%信頼区間
・同じ値を示すか：差の平均と95%信頼区間、Bland–Altman解析
・測定値の一致度：目的に合う級内相関係数（ICC）など
・臨床的に許容できる差か：事前に決めた許容範囲を用いた評価

ゴールドスタンダードが陽性・陰性の2値なら、相関ではなく感度、特異度、ROC曲線、AUCなどが候補です。順序尺度なら重み付きκ係数などを検討します。1人を複数回測る場合は、各測定を独立として扱わず、反復測定を考慮した方法が必要です。

既存記録だけを使うなら「後ろ向き方法比較研究」、新規方法が将来の転帰を予測できるか調べるなら「前向きコホートによる予測妥当性研究」が候補になります。

次に確認したいのは、ゴールドスタンダードと新規方法が出す値は、同じ単位の連続値でしょうか。それとも陽性・陰性などの分類でしょうか。"""

    @staticmethod
    def _outcome(project: dict[str, Any]) -> str:
        current = project.get("primary_outcome") or (project.get("structured_design") or {}).get("primary_outcome")
        current_text = f"現在の候補は「{current}」です。" if current else "現在は主要評価項目が未決定です。"
        return f"""主要評価項目は、研究の結論を主に支える一つの結果です。{current_text}

名称だけでなく、測定方法、単位、起算日、評価時点、判定者、複数回測定時の採用規則、死亡・転院・欠測の扱いまで決めます。症例数と主解析は原則としてこの定義を基準にします。"""

    @staticmethod
    def _missing_data() -> str:
        return """まず項目別・群別に欠測数と欠測率を集計し、なぜ欠けたかを確認します。欠測のある対象をすべて除外する方法は簡単ですが、対象数が減り、欠測理由によっては結果が偏ります。

主解析での扱いを事前に決め、多重代入などの代替方法や、異なる仮定で結論が変わらないかを確認する感度分析を計画します。結果を見てから都合のよい方法へ変更しないことが重要です。"""

    @staticmethod
    def _confounding() -> str:
        return """交絡因子は、調べたい要因と結果の両方に関係し、見かけの関連を作る背景因子です。年齢や重症度が典型例ですが、研究ごとに異なります。

結果との関連だけで機械的に選ばず、臨床知識と時間順序を使って事前に候補を決めます。調べたい要因の後に生じる変数を安易に調整すると、逆に偏りを生むことがあります。"""

    @staticmethod
    def _causality(project: dict[str, Any]) -> str:
        design = project.get("design") or (project.get("structured_design") or {}).get("design") or "未決定"
        return f"""関連性は「一緒に変化している」こと、因果関係は「要因を変えると結果が変わる」ことを意味します。現在の研究デザインは「{design}」です。

観察研究では、時間順序、交絡、対象者選択、測定誤差を検討しても、未測定交絡が残る可能性があります。その場合は主結論を関連性として表現し、因果的解釈には追加条件と感度分析が必要です。"""

    @staticmethod
    def _study_design(project: dict[str, Any]) -> str:
        design = project.get("design") or (project.get("structured_design") or {}).get("design")
        prefix = f"現在は「{design}」と入力されています。" if design else "研究デザインはまだ確定していません。"
        return f"""{prefix}

後ろ向き観察研究は、すでにある診療記録を使うため実行しやすい一方、測定項目や欠測を後から統一しにくい特徴があります。前向き観察研究は測定方法をそろえやすい一方、時間と費用がかかります。介入研究は介入を割り付ける設計で、倫理面と実施可能性の確認が必要です。

目的、利用できるデータ期間、介入の有無、追跡方法を教えてもらえれば候補をさらに絞れます。"""

    @staticmethod
    def _analysis_method(project: dict[str, Any]) -> str:
        design = project.get("structured_design") or {}
        outcome_type = design.get("outcome_type", "未決定")
        repeated = design.get("repeated_measures", "未決定")
        return f"""解析方法は、研究目的だけでなく主要評価項目の型、群数、対応の有無、反復測定、交絡、クラスター構造で決まります。現在の評価項目の型は「{outcome_type}」、反復測定は「{repeated}」です。

まず記述統計と分布・欠測を確認し、その後に第一候補、代替候補、仮定、診断、感度分析を分けて計画します。これらが未決定の段階で一つの検定名に断定するのは適切ではありません。"""

    @staticmethod
    def _required_data(project: dict[str, Any]) -> str:
        idea = project.get("idea") or "入力された研究アイデア"
        return f"""「{idea}」に必要なデータは、対象者を識別する匿名ID、対象条件を判定する項目、曝露または介入、比較群、主要・副次評価項目、評価時点、交絡候補、欠測理由、除外理由です。

各項目について、定義、型、単位、許容範囲、取得時点、情報源をデータ辞書にします。患者名や診療録番号など直接識別情報は取り込まず、元データは読取専用で扱ってください。"""

    @staticmethod
    def _general_guidance(project: dict[str, Any]) -> str:
        next_topic = GuidedTopic.next_missing(project.get("structured_design") or {})
        return f"""入力内容だけでは質問の意図を一つに断定できませんでした。ただし、研究設計では「対象者」「調べたい要因」「比較対象」「主要評価項目」「評価時点」「予想する偏り」を順に整理すると判断しやすくなります。

現在、次に確認したい項目は「{next_topic}」です。知りたい点を「必要なデータ」「症例数」「主要評価項目」「解析方法」などの言葉を含めて、もう少し具体的に質問してください。"""


class GuidedTopic:
    @classmethod
    def next_missing(cls, design: dict[str, Any]) -> str:
        for key in INTERVIEW_ORDER:
            if design.get(key) in {None, "", "分からない"}:
                return GUIDED_TOPIC_LABELS.get(key, "未決定項目")
        return "未決定事項"
