# MedStudy Local

医療研究者向けの、研究設計・症例数設計・統計解析を支援する完全ローカル型デスクトップアプリです。UI、保存、統計計算は端末内で完結し、外部API、テレメトリー、アクセス解析、クラッシュログ送信を行いません。

> 重要：本アプリは研究計画と統計解析の補助ツールです。統計家・倫理審査・情報セキュリティ担当者による確認を置き換えません。患者氏名、診療録番号、住所などの直接識別子は、可能な限り読込前に削除してください。

## 現在のMVPでできること

- 複数研究の作成、保存、再読込、一覧管理
- 研究目的、仮説、デザイン、主要・副次評価項目、研究段階の保存
- 研究アイデアから2群比較・関連・予測・方法比較・診断精度・介入・頻度・メタ解析を暫定分類し、対象者・対象外条件・要因・比較対象・主要評価項目を一度に一項目ずつ整理
- 主要評価項目を早期に確認し、候補、測定定義、評価時点、データ型を段階的に整理。回答の見直しと変更履歴保存に対応
- 研究計画を一問ずつ決めるA欄と、解析方法・必要データなどを自由に相談するB欄を分離。B欄は現在のAの質問、研究情報、直近の会話、ルール判定をローカルLLMの説明に組み合わせる。Aへの入力候補は説明から分離し、疑問文・長文を拒否した検証済み短文だけをボタンでA入力欄へ移せる
- 通常表示・全画面表示・画面サイズ変更に応じた文字の段階的縮小、長文の自動折り返し、折り返し後の高さ再計算に対応（可読性確保のため縮小には下限あり）。A・B欄に続きがあるときは、常時表示のスクロールバーと「続きを見る」案内を表示
- Ollamaの取得済みローカルモデルによる日本語チャット。初期無効、送信前確認、確認画面の「今後は表示しない」、外部URL・クラウドモデル拒否、自動ダウンロード禁止、利用不可時のルール型フォールバックに対応
- 実現可能性の分類、理由、条件、改善案、代替案、注意点の表示
- 構造化解析計画の下書き保存
- 解析計画Version 1.0の確定、minor/major変更による1.1/2.0への版上げ
- DBトリガーによる確定済み解析計画の上書き・削除防止
- 独立2群平均、対応あり平均、独立2群割合の症例数計算
- 非心t分布または正規近似を用いた計算、群ごとの脱落調整、感度分析、日本語結果とRStudio用スタンドアロン再現コードの分離表示・保存
- CSV（UTF-8/CP932）とExcel（.xlsx/.xlsm）の読込
- 解析計画上の変数と実データ列の対応づけ
- 必須列、型、欠測、重複、範囲、カテゴリ表記ゆれ、日付、分子・分母矛盾の事前確認
- 記述統計、欠測集計、Shapiro–Wilk正規性確認
- 2群/対応あり/多群の連続値比較、カテゴリ比較、相関分析
- 線形回帰、ロジスティック回帰、Kaplan–Meier、Cox比例ハザードモデル
- 患者背景表、ヒストグラムPNG
- 解析対象数、除外数、効果量、95%信頼区間、P値、仮定、診断、注意点の構造化保存
- 入力ファイルSHA-256、実行環境、計画Version、解析分類、完全な再現コードの保存
- パスワード付き暗号化バックアップと復元
- Windowsでも解釈できるJSON/ZIPベースの`.msproj`共通プロジェクト形式
- 人工的に生成した2群研究・メタ解析将来拡張用サンプル

## Macへのインストールと起動

### 共有用Apple Silicon版

共有用ZIPはApple Silicon（M1以降）・macOS 15以降を対象とし、Python、Qt、NumPy、pandas、SciPy等を`.app`内へ同梱します。利用者によるPythonやRの事前導入は不要です。ZIPを展開し、`MedStudy Local.app`を「アプリケーション」へ移して起動します。少人数テスト版の作成・確認方法は[Apple Silicon Mac向け配布手順](docs/MAC_DISTRIBUTION.md)、利用者へ渡す説明は[テスター向けガイド](docs/TESTER_GUIDE_MAC.txt)を参照してください。

現在の少人数テスト用ビルドはDeveloper ID未署名・未公証です。一般配布前にはDeveloper ID署名とApple公証が必要です。

### このMacでの開発用インストール

ワークスペースはiCloud Drive内にあるため、アプリはそこから直接起動しない設計です。

1. Finderでこのフォルダを開きます。
2. [`install_mac.command`](./install_mac.command) をダブルクリックします。
3. 初回だけmacOSに止められた場合は、Controlキーを押しながらクリックして「開く」を選びます。
4. Finderのユーザ用「アプリケーション」に作成された `MedStudy Local.app` を開きます。

ターミナルから設置する場合：

```bash
python3 scripts/install_mac.py
```

このMacの開発用MVPは、`~/Library/Application Support/MedStudy Local/qt-runtime/` の専用Python環境を利用します。共有用ビルドはこれとは別にPythonと依存ライブラリをアプリへ同梱します。Apple Silicon MacではRosettaは不要です。

### BのローカルAIを使う

ローカルAIを使わない場合も、Aの研究設計、ルール支援、症例数、統計解析は動作します。ローカルAIを使う場合は、[OllamaのmacOS版](https://docs.ollama.com/macos)と端末内モデルが必要です。現在の推奨は`qwen3.5:9b`です。

```bash
brew install --cask ollama
open -a Ollama
ollama pull qwen3.5:9b
python3 -m scripts.configure_local_ai --model qwen3.5:9b
```

モデル取得にだけ外部通信と約6.6GBの空き容量が必要です。取得後のBの会話は、Ollama CLIを`127.0.0.1`へ固定して実行します。アプリの「ローカルAI設定」から有効・無効と取得済みモデルを変更できます。

## Windows試用版

Windows版は、Windows 10/11の64bit x64 PC向けポータブルZIPとしてGitHub Actions上の実Windows環境で作成します。Python、Qt、NumPy、pandas、SciPy等をZIP内に同梱するため、利用者がPythonやRを事前に導入する必要はありません。現在はインストーラーとコード署名のない試用版のため、初回起動時にMicrosoft Defender SmartScreenの警告が表示される場合があります。

ZIPを展開し、`MedStudy Local/MedStudy Local.exe`を起動します。使用中データは原則として`%LOCALAPPDATA%\MedStudy Local\`に保存されます。作成・検証方法は[Windows x64向け配布手順](docs/WINDOWS_DISTRIBUTION.md)、利用者向けの説明は[Windowsテスター向けガイド](docs/TESTER_GUIDE_WINDOWS.txt)を参照してください。

WindowsでBのローカルAIを使う場合だけ、[Ollama for Windows](https://docs.ollama.com/windows)と取得済みの端末内モデルが別途必要です。Ollamaを導入しなくても、Aの研究設計、ルール支援、症例数計算、統計解析は使用できます。

## テスト

```bash
python3 -m unittest discover -s tests -v
```

または [`run_tests.command`](./run_tests.command) をダブルクリックします。テストは、計画の不変性、症例数、データ検証、各統計手法、暗号化バックアップ、共通形式、一連のMVP動作、ネットワーク非使用を確認します。

人工的な方法比較データを生成し、デモプロジェクト、解析計画Version 1.0、列対応、事前検証、患者背景表を含む6種類の解析、グラフ、再現コードをローカルDBへ保存する検証は次で実行できます。

```bash
python3 -m scripts.run_method_comparison_demo
```

同じデモが完了済みの場合は重複作成しません。実患者・実施設の情報は使用しません。

解析Runごとに、日本語要約、構造化JSON、RStudio用スタンドアロン完全版コード、アプリ内再実行用Pythonコード、集計Table（CSV/Excel）、対応するFigure（PNG）を`results/<project-id>/<run-id>/`へ保存します。RコードはMedStudy Local本体を呼び出さず、データ読込、欠測処理、統計計算、Table・Figure、Rの`sessionInfo()`保存を明示します。患者背景表はTable 1として出力します。ロジスティック回帰・Cox回帰のフォレストプロットはモデル係数の可視化であり、複数研究を統合するメタ解析フォレストプロットは今後の実装です。

CSV入力のRコードは原則として標準Rだけで計算できます。Excel読込には`readxl`、Cox・Kaplan–Meier解析には`survival`、SHA-256照合には`digest`、Excel形式のTable出力には`writexl`を使用します。コードはパッケージを自動インストールせず、不足時に必要なパッケージを明示します。Python版とR版は独立実装のため、アルゴリズムや丸めによるごく小さな数値差があり得ます。投稿前には使用したコードと実データで再実行し、解析計画との一致を確認してください。

## データの保存場所

| 種類 | macOS | Windows |
|---|---|---|
| アプリ本体 | `~/Applications/MedStudy Local.app` | ZIPの展開先にある`MedStudy Local.exe` |
| 使用中DB | `~/Library/Application Support/MedStudy Local/medstudy.sqlite3` | `%LOCALAPPDATA%\MedStudy Local\medstudy.sqlite3` |
| ローカルAI設定 | `~/Library/Application Support/MedStudy Local/local_ai_settings.json` | `%LOCALAPPDATA%\MedStudy Local\local_ai_settings.json` |
| Ollamaモデル | `~/.ollama/`（Ollama標準保存先） | Ollama for Windowsの標準保存先 |
| 集計グラフ等 | `~/Library/Application Support/MedStudy Local/results/` | `%LOCALAPPDATA%\MedStudy Local\results\` |
| 復元直前のローカル退避 | `~/Library/Application Support/MedStudy Local/local_backups/` | `%LOCALAPPDATA%\MedStudy Local\local_backups\` |
| 元データ | 利用者が選択した場所（読取のみ） | 利用者が選択した場所（読取のみ） |
| クラウド同期領域へ置けるもの | 明示的に作成した暗号化済み`.msbackup`のみ | 明示的に作成した暗号化済み`.msbackup`のみ |

使用中DBの保存先へiCloud Driveを指定すると起動を拒否します。暗号化されていない`.msproj`をiCloud Driveへ書き出すことも拒否します。

## バックアップ

ホーム画面の「暗号化バックアップ」から保存先と12文字以上のパスワードを選びます。`.msbackup`はAES-256-CBC/PBKDF2で暗号化し、別鍵のHMAC-SHA-256で改変を検出します。パスワードは保存しません。バックアップにはDB、解析結果、集計グラフが含まれ、登録したCSV/Excel本体は含まれません。

復元は現在のDBを置き換える操作です。確認画面を表示し、復元直前のDBをローカル退避してから実行します。パスワードを紛失すると復元できません。

## 技術構成と選定理由

- **UI：PySide6 / Qt 6.11** — macOSとWindowsで共通化しやすく、macOSの日本語入力システムとネイティブに連携します。Google日本語入力使用時に旧Tkinter版で発生した入力イベントの停止を避けるため移行しました。CSV読込、検証、統計計算など時間のかかる処理はワーカースレッドで実行し、入力画面を止めません。旧Tkinter画面は移行参照用にソースへ残していますが、起動には使用しません。
- **DB：SQLite＋明示的マイグレーション** — 完全ローカル、単一ファイル、トランザクション、配布容易性を優先しました。複数端末からの同時編集には向きません。
- **統計：NumPy/pandas/SciPy** — 数値をLLMに計算させず、検証可能なPythonライブラリから構造化結果を返します。将来はstatsmodels/lifelines/Rバックエンドを同じインターフェースへ追加できます。
- **ローカルAI：Ollama CLI + Qwen3.5** — アプリは`OLLAMA_HOST=http://127.0.0.1:11434`に固定し、取得済みモデルだけを使います。LLMはBの説明だけを担当し、Aの確定、症例数、統計結果を自動変更しません。Ollama未導入・停止中でもルール型支援と統計機能は使えます。
- **Excel：openpyxl経由のpandas読込** — 元ファイルを変更しません。旧`.xls`はMVP対象外です。
- **グラフ：Pillow** — 追加の描画バックエンドなしにローカルPNGを作成します。高度な論文品質図は将来matplotlibへ拡張します。
- **共通形式：UTF-8 JSON＋ZIP** — OS固有のDBパスへ依存しない移送形式です。元データ本体は意図的に含めません。
- **macOS/Windows配布：PyInstallerバンドル** — 共有用版はPythonと依存ライブラリをアプリへ同梱します。Mac版はApple Siliconの`.app`、Windows試用版はGitHub ActionsのWindows x64環境で作るポータブルZIPです。どちらも現時点は一般配布用の信頼されたコード署名はありません。

詳しい構造は [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)、操作は [docs/USER_GUIDE.md](docs/USER_GUIDE.md)、安全性と残存リスクは [docs/SECURITY.md](docs/SECURITY.md) を参照してください。

## 現時点で未実装・制約のある機能

- ローカルLLMも誤りや存在しない根拠を生成する可能性があります。文献検索・出典検証は未実装で、Bの回答は研究計画へ自動反映しません。必要な内容はAで改めて回答し、確認画面で承認してください。
- 線形回帰・ロジスティック回帰・Coxは数値列のみです。カテゴリ変数のダミー化UI、交互作用、非線形項は未実装です。
- Coxの比例ハザード性の形式的検定、影響点診断、競合リスクは未実装です。Coxとロジスティック回帰はMVP実装であり、主要研究の最終解析には統計家と検証済み標準パッケージによる再確認が必要です。
- 多重代入、混合効果モデル、GEE、傾向スコア、反復測定、クラスター頑健分散は未実装です。
- 線形/ロジスティック回帰、生存時間、非劣性の症例数設計は未実装です。
- メタ解析はデータ構造とサンプルだけを用意しており、統合推定・forest/funnel plotは未実装です。
- 自動バックアップと世代削除は未実装です。現在は手動バックアップと復元前退避です。
- PDF/Wordレポート出力、論文用表、Q-Qプロット等の高度な作図は未実装です。
- アプリ内でのデータ値編集や自動クリーニングは意図的に行いません。

## 次の実装順序

1. statsmodels/lifelinesを採用した回帰・生存解析の二重検証と診断強化
2. 解析方法ごとの専用入力画面、カテゴリ変数エンコード、除外条件ビルダー
3. 線形/ロジスティック回帰、生存時間、非劣性の症例数設計
4. 多重代入、反復測定、クラスター構造への対応
5. ローカルLLMの出力検証強化、モデル選択・性能計測、中止操作
6. メタ解析プラグインとforest/funnel plot
7. Developer ID署名・Apple公証を行ったmacOS配布物と、Windowsのコード署名付きインストーラー（OllamaはローカルAI使用者だけが別途導入）
