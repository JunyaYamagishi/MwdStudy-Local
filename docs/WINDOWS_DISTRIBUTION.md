# Windows x64向け配布手順

## 対象

- Windows 10/11 64-bit（x86_64）
- Python、R、Qtの事前インストールは不要
- OllamaはB欄でローカルAIを使う場合だけ別途必要
- 初期版はインストーラーではなく、フォルダ一式を含むポータブルZIP

## Windows上でビルドする

PyInstallerは別OS向けの実行ファイルをクロスビルドできないため、Windows上で次を実行します。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt "pyinstaller>=6.15,<7"
.\.venv\Scripts\python.exe scripts\build_windows_release.py
```

成果物は`release/v<version>/`へ作成されます。

- `MedStudy-Local-<version>-Windows-x86_64.zip`
- `SHA256SUMS-windows.txt`
- `build-manifest-windows.json`

ビルド中に、同梱した実行ファイルを使ってDB、統計解析10種類、Excel、Figure、症例数設計、Qt画面の初期化を自動確認します。

## GitHub Actions

`.github/workflows/build-windows.yml`を使用すると、GitHubのWindows環境で同じテストとビルドを実行し、成果物をActions artifactとして保存できます。依存ライブラリ取得のため、ビルド時のみ外部通信が発生します。完成したアプリは外部APIやテレメトリーを使用しません。

## 署名とインストーラー

初期版はコード未署名です。このためSmartScreen警告が出る可能性があります。一般配布前にはWindows用コード署名証明書による署名と、MSIXまたはInno Setup等を用いたインストーラーの追加が必要です。

Windows on ARM、32-bit Windows、組織ポリシーで未署名アプリを禁止したPCは今回の対象外です。
