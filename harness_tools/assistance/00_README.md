# ハーネス補助ツール群（`harness_tools/assistance/`）

このフォルダは、AI開発ハーネスの運用を支援する **ローカル実行用の補助ツール群** を格納する場所です。
AIが直接触るとリスクや承認の手間が大きい処理（DB接続や外部データ取得など）を、人間が任意のタイミングで安全に実行し、`docs/` 配下のナレッジベースへ還元する用途で使います。

---

## 現在のツール一覧

| ツールフォルダ | 概要 | 実行ファイル / 使い方 | 設定箇所 |
| :--- | :--- | :--- | :--- |
| **`db_doc_gen/`** | DB（PostgreSQL / MySQL / MariaDB / SQL Server / SQLite）からテーブル定義とアソシエーションを取得し、`docs/DB/` に3段階ファネルRAG用のMarkdown（1テーブル=1ファイル ＋ `_associations.md`）を自動生成するツール。 | `db_doc_gen/db_doc_gen.exe` をダブルクリック（またはターミナル実行）。<br>ソース修正後の再ビルドは `db_doc_gen/build.bat` を実行。 | ・出力設定：`harness_tools/config/harness.ini`（`[db_doc_gen]`）<br>・DB接続情報：`harness_tools/config/app.ini`（`[database]`） |
| **`doc_sync/`** | Git / SVN の変更履歴とファイル別差分（Unified Diff）を取得し、`docs/` の `related_files` と突き合わせて陳腐化候補の同期キュー（`queue/queue.md` ＋ リビジョン別スナップショット）を自動生成するツール。処理済み（`[x]`）項目の自動物理削除・タスクスケジューラ定期実行（`--silent`）対応。 | `doc_sync/doc_sync.exe` をダブルクリック、またはタスクスケジューラから `doc_sync.exe --silent` で実行。<br>キュー消化はAIの `doc-sync` スキルで実施。<br>再ビルドは `doc_sync/build.bat` を実行。 | ・除外/出力設定：`harness_tools/config/harness.ini`（`[doc_sync]`）<br>・VCS実行パス/認証：`harness_tools/config/app.ini`（`[vcs]`） |

---

## 新しい補助ツールを追加するときのルール

1. **ツール単位でサブフォルダを分ける**:
   - `harness_tools/assistance/<ツール名>/` のようにフォルダを分けて配置してください。
2. **設定ファイルは `harness_tools/config/` に集約する**:
   - Git管理できる共通設定は **`harness_tools/config/harness.ini`** に専用セクション（例：`[<ツール名>]`）を追加します。
   - パスワードやAPIキーなどの機密情報は **`harness_tools/config/app.ini`**（`.gitignore` 対象）に記載し、`app.ini.example` に見本項目を追記してください。
3. **ビルド中間ファイルをコミットしない**:
   - `bin/` や `obj/` などのビルド生成物は、プロジェクトルートの `.gitignore` へ登録して除外してください。
