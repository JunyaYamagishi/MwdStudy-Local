# Apple Silicon Mac向け配布手順

## 対象

- Apple Silicon（arm64）
- macOS 15以降
- Python、R、Qtの事前インストールは不要
- OllamaはB欄でローカルAIを使う場合だけ別途必要

## ローカルでベータ版を作る

現在の専用Python環境でPyInstallerを実行します。

```bash
"$HOME/Library/Application Support/MedStudy Local/qt-runtime/bin/python" scripts/build_macos_release.py
```

成果物は`release/v<version>/`へ作成されます。

- `MedStudy-Local-<version>-macOS-arm64.zip`
- `SHA256SUMS.txt`
- `build-manifest.json`

ビルド中に次を自動確認します。

- Python・Qt・NumPy・pandas・SciPy・openpyxl・Pillowが同梱されている
- 一時DBの作成、記述統計、症例数計算が成功する
- オフスクリーンでメイン画面を生成できる
- 同梱されたMach-Oファイルがarm64を含む
- コード署名の構造検証が通る

## 署名と公証

環境変数`MEDSTUDY_SIGN_IDENTITY`へDeveloper ID Application証明書名を指定すると、実署名を使用します。

```bash
MEDSTUDY_SIGN_IDENTITY="Developer ID Application: ..." \
  "$HOME/Library/Application Support/MedStudy Local/qt-runtime/bin/python" \
  scripts/build_macos_release.py
```

現時点のビルドスクリプトはAppleの公証提出までは自動化していません。一般配布前には、Developer ID署名、公証、ステープル、Gatekeeper検証を追加してください。証明書がない場合はアドホック署名となり、少人数の確認用に限定します。

## GitHubで限定共有するとき

GitHub Releaseに「URLを知る人だけ閲覧できる」という公開範囲はありません。推奨は非公開リポジトリへテスターを招待し、ReleaseへZIPと`SHA256SUMS.txt`を添付する方法です。組織の非公開リポジトリならテスターへRead権限を割り当てられます。

患者データ、使用中DB、バックアップ、ローカルAI設定、解析結果はリポジトリやReleaseへ含めません。
