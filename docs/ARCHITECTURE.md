# アーキテクチャと段階的開発計画

## 要件の整理

中心となる安全境界は「文章整理」と「数値計算」の分離です。研究者の入力をルールとローカルAIが整理しても、その文章中の数値を解析結果には使いません。解析画面は、統計エンジンが実データから返した構造化結果だけを保存・表示します。

```mermaid
flowchart LR
    UI["日本語デスクトップUI"] --> PS["プロジェクトサービス"]
    UI --> RE["ルールエンジン"]
    UI --> LA["ローカルAIアダプタ"]
    RE --> LA
    LA --> OL["Ollama / 取得済みモデル"]
    UI --> VE["検証エンジン"]
    UI --> SE["統計エンジン"]
    UI --> OE["出力・バックアップ"]
    PS --> DB[("ローカルSQLite")]
    SE --> SR["構造化された実計算結果"]
    SR --> DB
    OE --> BF["暗号化バックアップ"]
    DF["CSV / Excel（読取専用）"] --> VE
    DF --> SE
```

## レイヤー

| レイヤー | 主なファイル | 責務 |
|---|---|---|
| UI | `medstats_local/ui/qt_app.py` | PySide6による日本語入力、確認ダイアログ、一問ずつの操作、重い処理のバックグラウンド実行 |
| サービス | `medstats_local/services/` | プロジェクト、版管理、データ参照、分析Run、移送、バックアップ |
| ルール | `medstats_local/engines/rules.py` | 研究型の暫定分類、主要評価項目を含む適応型追加質問、未入力検出、回答後フィードバック、実現可能性の説明 |
| ローカルAI | `medstats_local/engines/local_llm.py` | Ollama検出、取得済みモデル検証、A/B文脈プロンプト、出力整形、ループバック固定 |
| 検証 | `medstats_local/engines/validation.py` | 列・型・欠測・重複・範囲・矛盾の検出 |
| 統計 | `medstats_local/engines/statistics.py` | 実データだけを入力とする数値計算と構造化出力 |
| 症例数 | `medstats_local/engines/sample_size.py` | SciPyによる検出力・必要数計算と、独立して実行できるRStudio用再現コード |
| 出力 | `medstats_local/engines/charts.py` | 患者単位値を表示しない集計グラフ |
| 永続化 | `medstats_local/database.py` | SQLite、外部キー、WAL、マイグレーション、計画不変性 |

## データモデル

- `projects`：研究基本情報、現在段階、構造化設計、解析計画下書き、必要変数
- `brainstorm_entries`：役割、質問キー、本文、日時
- `analysis_plan_versions`：Version、変更区分、理由、確定日時、JSON、SHA-256
- `sample_size_runs`：方法、仮定、結果、再現コード
- `data_files`：元データの参照、SHA-256、サイズ、列、行数。データ内容は保存しない
- `column_mappings` / `validation_runs`：計画変数との対応と事前確認結果
- `analysis_runs`：計画Version、分類、入力ハッシュ、使用変数、除外、結果、警告、コード、ライブラリVersion、グラフ
- `update_history`：プロジェクト操作履歴

確定済み解析計画は追記専用です。アプリのサービス層だけでなくSQLiteトリガーでもUPDATE/DELETEを拒否します。

## 画面構成

1. ホーム：2モードへの入口、研究一覧、バックアップ、移送
2. 研究設計：現在の研究設計、一問ずつ壁打ち、解析計画、症例数、履歴
3. ローカル解析：研究・主要評価項目・確定計画の確認、データ読込、列対応、検証、解析、結果・コード

## 段階計画

### Phase 1（今回）— 安全なMVP

基盤、プロジェクト管理、壁打ち履歴、解析計画版管理、3種類の症例数、CSV/Excel、列対応、事前検証、基本統計、結果/コード保存、暗号化バックアップ、人工データを実装。

### Phase 2 — 統計機能の臨床研究向け強化

statsmodels/lifelinesとの照合、カテゴリ変数処理、回帰診断、比例ハザード診断、除外条件、解析対象集団、欠測処理、論文用表・図。

### Phase 3 — 複雑デザインと症例数

多重代入、混合モデル、GEE、クラスター、反復測定、ロジスティック/生存/非劣性の症例数、シミュレーション型設計。

### Phase 4（一部実装済み）— ローカルAIとメタ解析

localhost限定のローカルLLMアダプタ、モデル取得を伴わない明示設定、送信前確認、ルールフォールバックは実装済み。出力検証と中止操作は今後強化する。メタ解析は変量効果、τ²、I²、0/100%研究、重複コホート警告、forest/funnel plotを別エンジンとして追加。

### Phase 5 — 配布

Apple Silicon向けPyInstallerビルドでPython・Qt・統計依存を同梱し、arm64監査、中核自己診断、UI自己診断、チェックサム生成まで実装済みです。次にDeveloper ID署名・Apple公証、完全な第三者ライセンス監査、SBOM、アップデート検証を整備し、その後Windowsインストーラーへ拡張します。

## 後方互換性

- SQLiteの変更は`schema_migrations`で順番に適用します。Schema Version 2では解析RunへRStudio用完全版コードを保存する`r_code`列を追加し、既存データを保持したまま更新します。
- `.msproj`と`.msbackup`には独立したformat versionがあります。
- DBの内部JSONを変更する際は既存キーを読み取る移行層を先に追加します。
- Rや別統計パッケージは、`run(method, data, params) -> dict`という統計エンジン境界の後ろへ追加します。
