---
trigger: always_on
description: opencodeアダプタ（ツール名方言の読み替え・サブエージェント運用・/plan・検索規約）。.agents/rules を正本のまま使うための差分吸収レイヤー。
---

# opencode アダプタ（10-opencode-adapter）

本ファイルは `.agents/rules/00〜02` を**正本のまま**使うための、opencode専用の方言吸収レイヤーである。
ルール本文の指示・禁止事項は `.agents/rules/` と `docs/` の正本が優先で、ここでは「opencodeでの実名・実現手段」だけを定義する。

---

## 1. ツール名の読み替え表（必須）

| 正本の記述 | opencodeの実ツール |
| :--- | :--- |
| `read_file`（`StartLine` / `EndLine`） | `read`（`offset` / `limit`） |
| `write_file` / `edit_file` | `write` / `edit` |
| `run_command`（`rg` / `fd` 等） | `shell` |
| `ask_question` / `AskUserQuestion` | `question` |
| `invoke_subagent` / `Task` | `subagent` |
| `define_subagent` / `EnableWriteTools` | `.opencode/agents/*.md` のエージェント定義（`mode: subagent` と `permissions`） |
| `Model: "inherit"` | `model` を指定しない（現在のモデルを継承） |
| `Ctrl+L`（ファイル添付） | `@パス` メンション、または `read` で直接読む |

- 上表に無い方言が出てきた場合は、意味が最も近い実ツールへ読み替えて実行する。
- Code Mode（`execute`）経由でツールを呼んでもよいが、通常は直接ツールを使ってよい。

---

## 2. サブエージェント（spec-first-tdd Step 5）の運用

- テスト仕様書の独立QAレビューは **`test-spec-reviewer`**（`.opencode/agents/test-spec-reviewer.md`、書き込み可）を `subagent` ツールで起動する。
- `explore` は読み取り専用のため、テストMDの編集が必要な Step 5 では使わない。汎用の調査は `explore`、実作業は `general` を使い分ける。
- サブエージェント内では `subagent` と `question` は使えない（入れ子禁止）。サブエージェントは与えられた作業を完遂して結果を返すことに徹し、人間への確認が必要ならメインエージェントへ差し戻す。
- 起動後はポーリングせず、完了メッセージ（変更サマリ）を待つ（正本 Step 5-3 と同じ）。

---

## 3. 計画・コマンド

- `/plan` は opencode の **plan エージェント**（読み取り専用）で実行する。計画策定時の `question` が正本 Step 3 の事前質問を兼ね、承認後の実行フェーズでは再質問しない（二重質問の絶対禁止）。
- `/doc-sync` は `.opencode/commands/` のスラッシュコマンドから該当スキルを読み込んで実行する。
- スキルは `skill` ツールでID指定して読み込む（`spec-first-tdd` / `docs-authoring` / `doc-sync`）。

---

## 4. 検索・ファイル操作

| やりたいこと | 第一選択（環境非依存） | 常用禁止 |
| :--- | :--- | :--- |
| 内容検索 | `grep` ツール（opencode内蔵のripgrep相当） | `Select-String` / shell の `rg` |
| ファイル名探索 | `glob` ツール（隠しは `hidden: true` 必須） | `Get-ChildItem` / shell の `fd` |
| ファイル閲覧・一覧 | `read` ツール（ディレクトリ一覧も可） | `Get-Content` / `cat` / `type` |

- **組み込みツールを第一選択にする理由**: opencode が必ず提供するため、`rg` / `fd` のインストール有無に依存せず、どの環境でも同じ精度で動く。
- **shell の `rg` / `fd` は「組み込みツールで表現できない条件」だけ**に使う（例：`--no-ignore`、サイズ・更新日時フィルタ、`.gitignore` 対象込み）。その場合も未導入エラーが出たら、その会話内では OS 標準コマンドへフォールバックする（`.agents/rules/01` の規定どおり）。
- `glob` は既定で隠しファイルを除外する。`.opencode` 等のドット始まりを探すときは `hidden: true` を必ず付ける。
- shell は「実行」が目的のときだけ使う（テスト・ビルド・git・バージョン確認等）。閲覧・検索目的で shell に逃げない（許可プロンプトの原因にもなる）。
- リポジトリ直下の `.ignore` が `vendor/`・`node_modules/`・`tmp/`・`logs/` 等を検索対象から除外する。除外は検索ノイズ防止のためのもので、明示パスの `read` は妨げない。
- `.agents/rules/01` に定める「プロジェクト直下への無差別検索禁止」および「`docs/` での生 Grep 禁止（YAMLフロントマター狙い撃ち正規表現の必須化）」は組み込み `grep` ツール使用時も同様に適用し、`pattern` へ正本と同じ正規表現を、`path` へ対象サブディレクトリを指定すること。
- 他クライアントへ移植する場合の対応: Claude Code は `Grep` / `Glob` / `Read`、Cursor は `grep_search` / `file_search` / `read_file` が同じ役割を担う。
