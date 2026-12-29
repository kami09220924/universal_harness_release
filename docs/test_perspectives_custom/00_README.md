---
title: プロジェクト固有の追加テスト観点置き場（test_perspectives_custom）
category: ルール
tags:
  - test_perspectives_custom
  - plugin
related_files:
  - docs/standards/テスト仕様書記述規約.md
  - docs/standards/テスト表現辞書.md
  - docs/test_perspectives_custom/テスト表現カスタム辞書.md
  - .cursor/skills/spec-first-tdd/SKILL.md
  - .agents/skills/spec-first-tdd/SKILL.md
summary: 汎用ハーネス本体（docs/standards/）を変更せずに、そのプロジェクト固有の単体テスト観点・テスト方針・必須テスト項目・ドメイン制約・固有テスト表現辞書（テスト表現カスタム辞書.md）を追加するためのプラグイン用ディレクトリ説明。テスト仕様書作成時およびサブエージェント精査時に、AIはGrep任せにせず本フォルダを直接一覧確認し、*README*.md（常時除外）以外の全.mdファイルを無条件でReadしてテスト項目へ反映する。
---

# プロジェクト固有の追加テスト観点置き場（`docs/test_perspectives_custom/`）

このフォルダは、汎用ハーネスの標準テスト観点（`docs/standards/テスト仕様書記述規約.md`）や標準辞書（`docs/standards/テスト表現辞書.md`）を書き換えずに、**本プロジェクト固有のテスト方針・重要観点・必須テスト項目・ドメイン制約（例：凍結ユーザーの権限、保有ポイント増減、必ず確認すべき境界値・回帰観点など）および固有のテスト表現を追加するための拡張プラグイン用フォルダ**です。

## 使い方

1. プロジェクト固有の業務単語や言い回しを統一したい場合は、標準配置されている **`テスト表現カスタム辞書.md`** へ `- 揺れ表現 ➔ 標準表現` を追記してください（標準辞書より優先して適用されます）。
2. 追加のテスト観点や必須チェック項目を設ける場合は、このフォルダ内に先頭にYAMLフロントマター（`category: テスト`）を付与した `.md` ファイルを作成してください（`README` を含むファイル名は自動除外されるため避けてください）。
3. `tags` に対象機能名やドメイン概念を記述し、`summary` にどういう機能のテスト作成時に適用すべき観点かを具体的に記述してください。
4. AI（および精査サブエージェント）は `spec-first-tdd` スキル実行時に、Grep 任せにせず本フォルダを直接一覧確認して **`*README*.md`（常時除外）以外の全 `.md` を無条件で Read** し、単体テスト仕様書（`harness_tools/test_specs/`）の項目へ組み込みます。
