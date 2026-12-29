# 単体テスト仕様書 ＆ TestRunner.exe 使い方（`harness_tools/test_specs/`）

このフォルダは、AI（`spec-first-tdd` スキル）が作成した **日本語の単体テスト仕様書（`.md`）** を保管し、人間が **`TestRunner.exe`** を使って単体テストを実施するための専用ディレクトリです。

---

## 1. テスト仕様書（`.md`）の配置ルール

- 単体テスト仕様書は **必ずこのフォルダ（`harness_tools/test_specs/`）の直下** に配置します（例：`harness_tools/test_specs/カスタムフィード作成・編集機能.md`）。
- テストが完了したファイルは、`TestRunner.exe` 上の操作で自動的に `END/` サブフォルダへ移動します（一覧画面からいつでも `END/` 切り替えや未完了への復元が可能です）。
- このフォルダは `docs/`（AIナレッジベース）の外に分離しているため、通常の技術・業務ドキュメント検索時にテスト仕様書がノイズとして混ざることはありません。

---

## 2. `TestRunner.exe` の起動と基本的な使い方

### 起動方法
1. **`harness_tools/test_specs/tools/TestRunner.exe`** をダブルクリックして起動します。
2. 起動後のタイトル画面に、`harness_tools/test_specs/` 直下の未完了テスト仕様書（`.md`）が一覧表示されます。テストしたいファイルを開いてください。

### テスト実施の主な機能・ショートカット
- **テスト結果の入力**:
  - 各行の **`○`（OK） / `×`（NG） / `△`（保留）** ボタンを押すと、判定結果・当日日付・テスト者が自動入力され、`auto_save` が有効な場合は即座に `.md` ファイルへ保存されます。
- **爆速ショートカットキー**:
  - **`Ctrl + Q`**：選択中の行を **`○`（テストOK）** にし、設定に応じて自動で次の行へ移動します。
  - **`Ctrl + W`**：選択中の行を **`×`（テストNG）** にし、そのまま「障害内容」欄の編集へフォーカスします。
  - **`Ctrl + F`**：テスト項目内の文字列検索バーを開きます。
- **不要行の取り消し（`不要` / `解除` ボタン）**:
  - 実施不要になった項目は「不要」ボタンでグレーアウト＋打ち消し線（Noに `-` 付与）にできます。
- **再テスト枝番の追加**:
  - `×` や `△` の項目を修正後に再テストする場合は、過去ログを残したまま直下に再テスト用の枝番行（例：`10-2`）を追加できます（未解決項目への一括追加も可能）。
- **AIへの修正依頼・納品用Excel出力・完了移動**:
  - 新8列フォーマット（「テスト手順」と「確認項目」分離、省略行の `↳` ガイド表示、`※` 補足行の装飾）および旧7列フォーマットの後方互換読み込みに対応しています。
  - 画面上部のボタンから、NG内容（省略された親手順も自動補完）のAI修正依頼コピー、提出用Excel（`.xlsx`）のエクスポート、テスト完了後の `END/` フォルダ移動が行えます。

---

## 3. 設定変更（`harness_tools/config/harness.ini`）

- システム名称、デフォルトのテスト担当者名、自動保存、`Ctrl+Q` 時の自動次行移動などは、画面上部の設定ダイアログ（または [harness.ini](../config/harness.ini)）から変更できます。

---

## 4. Small test（Pure Unit Test）統一実行バッチ（`run_small_tests.bat`）

Excelの専用テスト仕様書を使う保守案件や、CIサーバーがないSVN案件でも、DB・セッションに依存しない純粋ロジックの自動テスト（Small test）を共通の入口から実行できるように、`TestRunner.exe` と同階層に **`harness_tools/test_specs/tools/run_small_tests.bat`** を配置しています。

### 設定方法（`harness_tools/config/harness.ini`）
`[small_test]` セクションに、対象プロジェクトの言語に応じたテストコマンドを設定します（未設定・空欄の場合は自動スキップして正常終了します）。

```ini
[small_test]
; 単一言語の例
command = "vendor/bin/phpunit tests/Unit"

; 複数言語（例：PHP + Vue）が混在する場合は連番で記述可能
; command_1 = "vendor/bin/phpunit tests/Unit"
; command_2 = "npx vitest run"

working_dir = "../../"
max_retry = 2
```

### 使い方
- **人間が手動で回す**: `harness_tools/test_specs/tools/run_small_tests.bat` をダブルクリックします（結果を確認できるよう最後に一時停止します）。
- **AI・CI・コマンドラインから回す**: `harness_tools/test_specs/tools/run_small_tests.bat --no-pause` を実行します（全件成功または未設定スキップで終了コード `0`、1件でも失敗すると `1` を返します）。
- **TortoiseSVN クライアントフックに登録する**: TortoiseSVN 設定 ➔ フックスクリプト（Start-Commit / Pre-Commit 等）に `run_small_tests.bat --no-pause` を登録しておくと、Small test が落ちた状態での誤コミットをローカルで防止できます。
