"""
TestRunner（8列フォーマット対応・3段階省略継承・旧7列後方互換・バグ修正・GUI操作）を検証する単体テストモジュール
"""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import openpyxl

# テスト対象モジュール（tools/）へパスを通す
TOOLS_DIR = Path(__file__).resolve().parent.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

# GUIテストがヘッドレス環境でも動作するようオフスクリーン描画を指定する
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QAbstractItemView, QApplication, QStyleOptionViewItem

from app.core.config_manager import ConfigManager
from app.core.excel_exporter import ExcelExporter
from app.core.md_models import TestItemRow, TestSpecDocument
from app.core.md_parser_writer import MarkdownParserWriter, split_legacy_test_content
from app.ui.styles import RichTextFormatter
from app.ui.tabs.test_items_tab import TestItemsTab
from app.ui.title_view import TitleView
from app.ui.workspace_view import WorkspaceView


def _get_or_create_qapp() -> QApplication:
    """
    テスト間で共有する QApplication インスタンスを取得または生成する

    @return QApplication アプリケーションインスタンス
    """
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestRunnerCoreTests(unittest.TestCase):
    """
    Markdownパース・省略継承・枝番再採番・Excel出力・GUI連携を検証するテストケース群
    """

    def setUp(self) -> None:
        """
        各テスト実行前の一時ディレクトリ準備
        """
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp_dir.name)

    def tearDown(self) -> None:
        """
        一時ディレクトリの後片付け
        """
        self._tmp_dir.cleanup()

    def test_v2_8col_roundtrip_with_special_chars_and_notes(self) -> None:
        """
        No.1〜2: 新8列MDの改行・パイプ・バッククォート・空行＋※補足行が欠損なく往復変換されること
        """
        md_content = """---
title: サンプル機能 単体テスト仕様書
category: テスト
---

# サンプル機能 単体テスト仕様書

## 1. 情報

| 項目 | 内容 |
| :--- | :--- |
| **システム名称** | サンプル |

---

## 2. 改訂履歴

| 改訂日 | 改訂者 | 改訂内容 |
| :--- | :--- | :--- |
| 2026-12-05 | テスト者 | 初版作成 |

---

## 3. 開発内容・情報

### 1. 開発背景・目的
- テスト目的の記述

---

## 4. テスト項目

| No | 大項目（テスト大内容） | テスト手順（前提・操作） | 確認項目 | 判定 | テスト日 | テスト者 | 障害内容 |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :--- |
| 1 | 表示確認 | - **前提**：値に `a|b` と通常パイプ \\| を含む状態である<br>- **操作**：画面を開く | 「数値」が1になっていること<br><br>※統合表示の確認テストです | ○ | 2026-12-05 | テスト者 | |
| 2 | | | 2つ目の確認項目が表示されていること | | | | |
"""
        md_file = self.tmp_path / "sample_v2.md"
        md_file.write_text(md_content, encoding="utf-8")

        doc = MarkdownParserWriter.parse_file(md_file)
        self.assertEqual(doc.source_format, "v2_8col")
        self.assertEqual(len(doc.test_rows), 2)
        self.assertIn("a|b", doc.test_rows[0].test_procedure)
        self.assertIn("通常パイプ |", doc.test_rows[0].test_procedure)
        self.assertIn("\n\n※統合表示の確認テストです", doc.test_rows[0].check_item)
        self.assertEqual(doc.test_rows[0].result, "○")
        self.assertEqual(doc.test_rows[1].test_procedure, "")

        MarkdownParserWriter.save_document(doc)
        reloaded = MarkdownParserWriter.parse_file(md_file)
        self.assertEqual(reloaded.test_rows[0].test_procedure, doc.test_rows[0].test_procedure)
        self.assertEqual(reloaded.test_rows[0].check_item, doc.test_rows[0].check_item)
        self.assertEqual(reloaded.test_rows[1].check_item, doc.test_rows[1].check_item)

    def test_v1_7col_legacy_compatibility_and_split(self) -> None:
        """
        No.3〜4: 旧7列MDの「結果」あり／なしを自動判別し、データ欠損なく読み込めること
        """
        legacy_md = """# 旧フォーマット 単体テスト仕様書

## 1. 情報

| 項目 | 内容 |
| :--- | :--- |
| **システム名称** | 旧システム |

## 2. 改訂履歴

| 改訂日 | 改訂者 | 改訂内容 |
| :--- | :--- | :--- |
| 2026-12-01 | 旧作成者 | 初版 |

## 3. 開発内容・情報

### 1. 概要
- 旧形式テスト

## 4. テスト項目

| No | 大項目（テスト大内容） | テスト項目 | 結果 | テスト日 | テスト者 | 障害内容 |
| :-: | :--- | :--- | :-: | :--- | :--- | :--- |
| 1 | 認証 | - **前提**：未ログイン状態である<br>- **操作**：一覧を開く<br>- **結果**：<br>  ・メッセージAが表示される<br>  ・ボタンBが非表示になる | × | 2026-12-01 | 担当A | ボタンを押せてしまう |
| 2 | | ログイン後の自由記述テスト項目 | ○ | 2026-12-01 | 担当A | |
"""
        md_file = self.tmp_path / "legacy_v1.md"
        md_file.write_text(legacy_md, encoding="utf-8")

        doc = MarkdownParserWriter.parse_file(md_file)
        self.assertEqual(doc.source_format, "v1_7col")
        self.assertEqual(len(doc.test_rows), 2)

        row1 = doc.test_rows[0]
        self.assertEqual(row1.test_procedure, "- **前提**：未ログイン状態である\n- **操作**：一覧を開く")
        self.assertEqual(row1.check_item, "・メッセージAが表示される\n・ボタンBが非表示になる")
        self.assertEqual(row1.result, "×")
        self.assertEqual(row1.bug_detail, "ボタンを押せてしまう")

        row2 = doc.test_rows[1]
        self.assertEqual(row2.test_procedure, "ログイン後の自由記述テスト項目")
        self.assertEqual(row2.check_item, "")
        self.assertEqual(row2.result, "○")

    def test_split_legacy_inline_result(self) -> None:
        """
        旧7列で結果が同行（- **結果**：〇〇）に書かれている場合も綺麗に分割されること
        """
        proc, chk = split_legacy_test_content("- **前提**：状態A\n- **操作**：操作B\n- **結果**：画面Cが表示される")
        self.assertEqual(proc, "- **前提**：状態A\n- **操作**：操作B")
        self.assertEqual(chk, "画面Cが表示される")

    def test_three_stage_inheritance_and_excluded_skip(self) -> None:
        """
        No.7, 8, 11, 12: 3段階の省略継承（完全省略・前提のみ省略・連続合成・不要行スキップ）が正しく解決されること
        """
        doc = TestSpecDocument(file_path=self.tmp_path / "inherit.md")
        doc.test_rows = [
            TestItemRow(
                no_str="1",
                major_category="大項目A",
                test_procedure="- **前提**：前提Aである\n- **操作**：操作1を行う",
                check_item="確認1",
            ),
            TestItemRow(
                no_str="-2",
                major_category="",
                test_procedure="- **前提**：不要前提Bである\n- **操作**：不要操作Xを行う",
                check_item="不要確認",
            ),
            TestItemRow(
                no_str="3",
                major_category="",
                test_procedure="",
                check_item="確認3（不要行を飛ばして前提A+操作1を継承）",
            ),
            TestItemRow(
                no_str="4",
                major_category="",
                test_procedure="- **操作**：操作2を行う",
                check_item="確認4（前提のみ省略）",
            ),
            TestItemRow(
                no_str="5",
                major_category="",
                test_procedure="",
                check_item="確認5（前提A+操作2を合成継承）",
            ),
        ]

        majors = doc.resolve_effective_major_categories()
        self.assertEqual(majors[2], ("大項目A", True))
        self.assertEqual(majors[4], ("大項目A", True))

        procs = doc.resolve_effective_procedures()
        # No.3: 不要行(-2)をスキップしてNo.1の前提A・操作1を継承する
        self.assertTrue(procs[2].is_full_inherited)
        self.assertIn("前提Aである", procs[2].premise)
        self.assertIn("操作1を行う", procs[2].action)

        # No.4: 前提のみ省略で操作2を持つ
        self.assertTrue(procs[3].is_premise_inherited)
        self.assertIn("前提Aである", procs[3].premise)
        self.assertIn("操作2を行う", procs[3].action)

        # No.5: No.4の直後の完全省略行は「前提A + 操作2」を合成して引き継ぐ
        self.assertTrue(procs[4].is_full_inherited)
        self.assertIn("前提Aである", procs[4].premise)
        self.assertIn("操作2を行う", procs[4].action)

    def test_promote_inherited_fields_before_delete(self) -> None:
        """
        No.15〜16: 親行削除時に後続の完全省略行／前提のみ省略行へ親の大項目・前提が引き継がれること
        """
        # ケース1: 完全省略行への引き継ぎ
        doc1 = TestSpecDocument(file_path=self.tmp_path / "del1.md")
        doc1.test_rows = [
            TestItemRow(
                no_str="1",
                major_category="大項目X",
                test_procedure="- **前提**：前提Xである\n- **操作**：操作Xを行う",
                check_item="確認1",
            ),
            TestItemRow(no_str="2", major_category="", test_procedure="", check_item="確認2"),
        ]
        doc1.promote_inherited_fields_before_delete(0)
        del doc1.test_rows[0]
        doc1.renumber_rows()
        self.assertEqual(doc1.test_rows[0].no_str, "1")
        self.assertEqual(doc1.test_rows[0].major_category, "大項目X")
        self.assertEqual(doc1.test_rows[0].test_procedure, "- **前提**：前提Xである\n- **操作**：操作Xを行う")

        # ケース2: 前提のみ省略行への引き継ぎと合成
        doc2 = TestSpecDocument(file_path=self.tmp_path / "del2.md")
        doc2.test_rows = [
            TestItemRow(
                no_str="1",
                major_category="大項目Y",
                test_procedure="- **前提**：前提Yである\n- **操作**：操作1を行う",
                check_item="確認1",
            ),
            TestItemRow(
                no_str="2",
                major_category="",
                test_procedure="- **操作**：操作2を行う",
                check_item="確認2",
            ),
        ]
        doc2.promote_inherited_fields_before_delete(0)
        del doc2.test_rows[0]
        doc2.renumber_rows()
        self.assertEqual(doc2.test_rows[0].major_category, "大項目Y")
        self.assertEqual(doc2.test_rows[0].test_procedure, "- **前提**：前提Yである\n- **操作**：操作2を行う")

    def test_renumber_rows_prevents_branch_misabsorption(self) -> None:
        """
        No.17〜18: 親行削除・中間枝番削除時に後続の枝番が別親へ誤吸収されず正しく維持されること
        """
        # No.17: 親1, 2, 3, 3-2, 3-3 から 2 を削除 -> 1, 2, 2-2, 2-3
        doc = TestSpecDocument(file_path=self.tmp_path / "renum.md")
        doc.test_rows = [
            TestItemRow(no_str="1"),
            TestItemRow(no_str="2"),
            TestItemRow(no_str="3", result="×"),
            TestItemRow(no_str="3-2", result="×"),
            TestItemRow(no_str="3-3"),
        ]
        del doc.test_rows[1]
        doc.renumber_rows()
        self.assertEqual([r.no_str for r in doc.test_rows], ["1", "2", "2-2", "2-3"])

        # No.18: 親1, 1-2, 1-3 から 1-2 を削除 -> 1, 1-2（親1は過去ログのまま）
        doc2 = TestSpecDocument(file_path=self.tmp_path / "renum2.md")
        doc2.test_rows = [
            TestItemRow(no_str="1", result="×"),
            TestItemRow(no_str="1-2", result="×"),
            TestItemRow(no_str="1-3", result="○"),
        ]
        del doc2.test_rows[1]
        doc2.renumber_rows()
        self.assertEqual([r.no_str for r in doc2.test_rows], ["1", "1-2"])
        self.assertEqual(doc2.get_parent_row_indices_with_branches(), {0})
        self.assertEqual(doc2.get_summary_counts()["ok"], 1)

    def test_excel_export_8_columns(self) -> None:
        """
        No.25: Excel出力が新8列ヘッダ・5列目判定書式・不要行取消線で出力されること
        """
        doc = TestSpecDocument(file_path=self.tmp_path / "excel.md", title="Excel検証テスト")
        doc.test_rows = [
            TestItemRow(
                no_str="1",
                major_category="大項目1",
                test_procedure="- **前提**：前提1\n- **操作**：操作1",
                check_item="確認1",
                result="○",
                test_date="2026-12-05",
                tester="担当A",
            ),
            TestItemRow(
                no_str="-2",
                major_category="",
                test_procedure="",
                check_item="不要確認",
            ),
        ]
        out_xlsx = self.tmp_path / "out.xlsx"
        ExcelExporter.export_to_xlsx(doc, out_xlsx)

        wb = openpyxl.load_workbook(out_xlsx)
        ws = wb["単体テスト項目"]
        headers = [ws.cell(row=4, column=c).value for c in range(1, 9)]
        self.assertEqual(
            headers,
            ["No", "大項目（テスト大内容）", "テスト手順（前提・操作）", "確認項目", "判定", "テスト日", "テスト者", "障害内容"],
        )
        self.assertEqual(ws.cell(row=5, column=3).value, "- **前提**：前提1\n- **操作**：操作1")
        self.assertEqual(ws.cell(row=5, column=4).value, "確認1")
        self.assertEqual(ws.cell(row=5, column=5).value, "○")
        self.assertEqual(ws.cell(row=5, column=5).font.color.rgb[-6:], "15803D")
        self.assertTrue(ws.cell(row=6, column=4).font.strike)

    def test_rich_text_note_styling(self) -> None:
        """
        No.14: ※で始まる意図補足行がサブカラー・小さめフォントで装飾され、[📋]コピー片も抽出されること
        """
        html_str, snippets = RichTextFormatter.render_test_item_html(
            "ボタンに `save_btn` が表示されていること\n\n※表示制御の意図補足です"
        )
        self.assertEqual(snippets, ["save_btn"])
        self.assertIn("font-size:12px", html_str)
        self.assertIn("※表示制御の意図補足です", html_str)

    def test_gui_workspace_dirty_guard_ai_copy_and_tab_operations(self) -> None:
        """
        No.5, 6, 9, 10, 13, 19, 20, 21, 22, 23, 24: GUIオフスクリーン検証
        """
        _get_or_create_qapp()

        legacy_md = """# 旧互換GUIテスト

## 4. テスト項目

| No | 大項目（テスト大内容） | テスト項目 | 結果 | テスト日 | テスト者 | 障害内容 |
| :-: | :--- | :--- | :-: | :--- | :--- | :--- |
| 1 | 大項目A | - **前提**：前提A<br>- **操作**：操作1<br>- **結果**：確認1 | | | | |
| 2 | | - **前提**：前提A<br>- **操作**：操作2<br>- **結果**：確認2 | | | | |
"""
        legacy_path = self.tmp_path / "legacy_gui.md"
        legacy_path.write_text(legacy_md, encoding="utf-8")

        cfg = ConfigManager()
        ws = WorkspaceView(cfg)
        self.assertTrue(ws.open_markdown_file(legacy_path))

        # No.5: 未編集で一覧へ戻っても旧7列ファイルが勝手に新8列へ書き換わらないこと
        ws._on_back_clicked()
        self.assertIn("| テスト項目 | 結果 |", legacy_path.read_text(encoding="utf-8"))

        # No.6: 旧7列ファイルを開いたあと判定を付けた場合のみ新8列形式で保存されること
        self.assertTrue(ws.open_markdown_file(legacy_path))
        ws.test_items_tab._on_judge_clicked(0, "○")
        saved_legacy = legacy_path.read_text(encoding="utf-8")
        self.assertIn("| テスト手順（前提・操作） | 確認項目 | 判定 |", saved_legacy)

        # 新8列ファイルのGUI操作検証
        v2_md = """# 新8列GUIテスト

## 4. テスト項目

| No | 大項目（テスト大内容） | テスト手順（前提・操作） | 確認項目 | 判定 | テスト日 | テスト者 | 障害内容 |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :--- |
| 1 | 大項目A | - **前提**：前提Aである<br>- **操作**：操作1を行う | 確認Aが行われること | | | | |
| 2 | | | 確認Bが行われること<br><br>※補足テキスト | | | | |
| 3 | | - **操作**：操作2を行う | 確認Cが行われること | | | | |
"""
        v2_path = self.tmp_path / "v2_gui.md"
        v2_path.write_text(v2_md, encoding="utf-8")

        self.assertTrue(ws.open_markdown_file(v2_path))
        tab: TestItemsTab = ws.test_items_tab

        # No.9〜10: 省略セルのダブルクリック編集時は生テキスト（空欄 / 操作のみ）が入ること
        proc_w2 = tab.table.cellWidget(1, tab.COL_PROCEDURE)
        proc_w2.start_edit()
        self.assertEqual(proc_w2.editor.toPlainText(), "")
        proc_w2.cancel_edit()

        proc_w3 = tab.table.cellWidget(2, tab.COL_PROCEDURE)
        proc_w3.start_edit()
        self.assertEqual(proc_w3.editor.toPlainText(), "- **操作**：操作2を行う")
        proc_w3.editor.setPlainText("書き換え")
        proc_w3.cancel_edit()
        self.assertEqual(tab.doc.test_rows[2].test_procedure, "- **操作**：操作2を行う")

        # No.13: 「未実施のみ」フィルタで親行が隠れても、子行の全文ガイド表示が維持されツールチップは出ないこと
        tab._on_judge_clicked(0, "○")
        tab.set_filter("untested")
        self.assertTrue(tab.table.isRowHidden(0))
        self.assertFalse(tab.table.isRowHidden(1))
        proc_w_child = tab.table.cellWidget(1, tab.COL_PROCEDURE)
        self.assertIn("前提Aである", proc_w_child.label.text())
        self.assertEqual(proc_w_child.toolTip(), "")
        self.assertEqual(tab.table.item(1, tab.COL_MAJOR).toolTip(), "")
        tab.set_filter("all")

        # No.21: 省略行を×判定して障害内容記入後、AI修正依頼文に親手順が補完されること
        tab._on_judge_clicked(1, "×")
        tab.doc.test_rows[1].bug_detail = "画面に表示されない"
        report = ws.build_ng_report_text()
        self.assertIn("大項目A", report)
        self.assertIn("前提Aである", report)
        self.assertIn("確認Bが行われること", report)
        self.assertIn("画面に表示されない", report)

        # No.22: 再テスト枝番行（2-2）はテスト手順空欄・確認項目複製で追加されること
        tab._insert_retest_branch_row(1)
        self.assertEqual(tab.doc.test_rows[2].no_str, "2-2")
        self.assertEqual(tab.doc.test_rows[2].major_category, "")
        self.assertEqual(tab.doc.test_rows[2].test_procedure, "")
        self.assertIn("確認Bが行われること", tab.doc.test_rows[2].check_item)

        # No.23: Ctrl+F 検索がテスト手順・確認項目の両方にヒットすること
        tab._on_search_text_changed("操作2")
        self.assertTrue(len(tab._search_hits) >= 1)
        tab._on_search_text_changed("確認B")
        self.assertTrue(len(tab._search_hits) >= 1)
        tab._close_search()

        # No.20: 行追加で位置がずれても、元の行モデルに正しく反映されること
        row2_model = tab.doc.test_rows[1]
        tab._insert_new_row(0)
        tab._on_judge_clicked_model(row2_model, "○")
        self.assertEqual(row2_model.result, "○")

        # No.19: 全行削除して0行になっても保存と再読み込みが成功すること
        while tab.doc.test_rows:
            tab._on_delete_row(0)
        self.assertEqual(len(tab.doc.test_rows), 0)
        reloaded = MarkdownParserWriter.parse_file(v2_path)
        self.assertEqual(len(reloaded.test_rows), 0)

    def test_ui_polish_bugs_fixed_and_high_speed_differential_update(self) -> None:
        """
        実機指摘7項目の修正（ツールチップ全廃＆全文ガイド・見出し改行・大項目インデント背景・
        ×/△障害背景色＆自動編集・コピー済ボタン・80行差分高速更新）を検証する
        """
        app = _get_or_create_qapp()

        # 80行のベンチマーク用ドキュメントを生成する（50文字超の長文手順を含む）
        long_prem = "ログイン済みユーザーであり、同じ相手から複数の「ネトストリスト」へ重複登録されている長い前提条件テストである"
        long_act = "自分のユーザーページを開いて下部の人数ボタンをクリックしダイアログ内のカード一覧を確認する操作である"
        rows_md = [
            f"| 1 | 長い大項目グループ名 | - **前提**：{long_prem}<br>- **操作**：{long_act} | 確認項目1 | | | | |",
            "| 2 | | | 確認項目2（完全省略） | | | | |",
            "| 3 | | - **操作**：別ボタンをクリックする | 確認項目3（前提のみ省略） | | | | |",
        ]
        for idx in range(4, 81):
            rows_md.append(f"| {idx} | | | 確認項目{idx} | | | | |")

        md_text = (
            "# 実機改善テスト\n\n## 4. テスト項目\n\n"
            "| No | 大項目（テスト大内容） | テスト手順（前提・操作） | 確認項目 | 判定 | テスト日 | テスト者 | 障害内容 |\n"
            "| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :--- |\n"
            + "\n".join(rows_md)
            + "\n"
        )
        md_path = self.tmp_path / "perf_80.md"
        md_path.write_text(md_text, encoding="utf-8")

        ws = WorkspaceView(ConfigManager())
        ws.show()
        self.assertTrue(ws.open_markdown_file(md_path))
        tab: TestItemsTab = ws.test_items_tab

        # 1. 「追加/\n再テスト」ヘッダ改行とツールチップ廃止・全文省略なしガイド表示
        self.assertEqual(tab.table.horizontalHeaderItem(tab.COL_ADD).text(), "追加/\n再テスト")
        proc_w2 = tab.table.cellWidget(1, tab.COL_PROCEDURE)
        proc_w3 = tab.table.cellWidget(2, tab.COL_PROCEDURE)
        self.assertEqual(proc_w2.toolTip(), "")
        self.assertEqual(proc_w3.toolTip(), "")
        self.assertIn(long_prem, proc_w2.label.text())
        self.assertIn(long_act, proc_w2.label.text())
        self.assertIn(long_prem, proc_w3.label.text())
        self.assertNotIn("…", proc_w2.label.text())

        # 2. ×/△ クリック時の障害内容背景色・自動編集起動・解除時復帰・内容維持
        row2_model = tab.doc.test_rows[1]
        tab._on_judge_clicked_model(row2_model, "×")
        self.assertEqual(tab.table.item(1, tab.COL_BUG).background().color().name().upper(), "#FFE4E6")
        self.assertEqual(tab.table.state(), QAbstractItemView.State.EditingState)
        self.assertEqual(tab.table.currentColumn(), tab.COL_BUG)

        # 編集中の障害内容を確定したあと △ へ切り替えても内容が消えず薄黄になること
        tab.doc.test_rows[1].bug_detail = "不具合メモ"
        tab._on_judge_clicked_model(row2_model, "△")
        self.assertEqual(tab.table.item(1, tab.COL_BUG).background().color().name().upper(), "#FEF9C3")
        self.assertEqual(tab.doc.test_rows[1].bug_detail, "不具合メモ")
        self.assertEqual(tab.table.state(), QAbstractItemView.State.EditingState)

        # △ をもう一度押して解除すると背景色が白に戻り自動編集が立たないこと
        tab._on_judge_clicked_model(row2_model, "△")
        self.assertEqual(tab.table.item(1, tab.COL_BUG).background().color().name().upper(), "#FFFFFF")
        self.assertNotEqual(tab.table.state(), QAbstractItemView.State.EditingState)

        # 3. テスト手順・確認項目・削除/不要・追加/再テストの全セル実描画背景色と選択枠のピクセル検証
        tab._on_judge_clicked_model(row2_model, "×")
        tab.table.clearSelection()
        app.processEvents()
        for col_check in (tab.COL_ACTION, tab.COL_PROCEDURE, tab.COL_CHECK, tab.COL_JUDGE, tab.COL_ADD):
            cell_w = tab.table.cellWidget(1, col_check)
            cell_w.resize(160, 92)
            pix = cell_w.grab()
            img_cell = pix.toImage()
            # 角付近の背景色が白（#FFFFFF）のまま残らず、×の薄赤（#FEE2E2）で塗られていること
            self.assertEqual(img_cell.pixelColor(8, 8).name().upper(), "#FEE2E2")

        # 未判定行（行0）を選択状態にしたとき、ごく薄い選択色（#FDF6F0）と上下オレンジ選択枠（#D96B43）が描かれること
        tab.table.selectRow(0)
        app.processEvents()
        proc_w0 = tab.table.cellWidget(0, tab.COL_PROCEDURE)
        proc_w0.resize(160, 92)
        img_sel = proc_w0.grab().toImage()
        self.assertEqual(img_sel.pixelColor(10, 0).name().upper(), "#D96B43")
        self.assertEqual(img_sel.pixelColor(5, 10).name().upper(), "#FDF6F0")

        # トップページ（TitleView）の一覧テーブルも薄い背景色＆選択枠で描画されること
        tv = TitleView(ConfigManager())
        tv.show()
        if tv.file_table.rowCount() > 0:
            tv.file_table.selectRow(0)
            app.processEvents()
            op_w = tv.file_table.cellWidget(0, 5)
            op_w.resize(160, 44)
            img_tv = op_w.grab().toImage()
            self.assertEqual(img_tv.pixelColor(10, 0).name().upper(), "#D96B43")
            self.assertEqual(img_tv.pixelColor(3, 10).name().upper(), "#FDF6F0")
        tv.close()

        # 大項目の省略インデント左余白が白抜けせず、行背景色（×の薄赤）で塗られること
        tab.table.clearSelection()
        img = QImage(200, 90, QImage.Format.Format_ARGB32)
        img.fill(0xFFFFFFFF)
        painter = QPainter(img)
        opt = QStyleOptionViewItem()
        opt.rect = QRect(0, 0, 175, 90)
        opt.widget = tab.table
        maj_index = tab.table.model().index(1, tab.COL_MAJOR)
        tab.editor_delegate.paint(painter, opt, maj_index)
        painter.end()
        # 左インデント領域（x=5）が白（#FFFFFF）ではなく×行背景色（#FEE2E2）であること
        self.assertEqual(img.pixelColor(5, 45).name().upper(), "#FEE2E2")

        # 4. AI修正依頼ボタン「☑ コピー済」表示・タイマー復帰・0件時ガード
        ws._on_copy_ng_for_ai()
        self.assertEqual(ws.btn_copy_ai.text(), "☑ コピー済")
        self.assertTrue(ws._copy_reset_timer.isActive())
        ws._reset_copy_ai_button()
        self.assertEqual(ws.btn_copy_ai.text(), "📋 AI修正依頼")

        # × を解除して0件時は「☑ コピー済」にならないこと
        tab._on_judge_clicked_model(row2_model, "×")
        with patch("app.ui.workspace_view.QMessageBox.information"):
            ws._on_copy_ng_for_ai()
        self.assertEqual(ws.btn_copy_ai.text(), "📋 AI修正依頼")

        # 5. 80行テーブルでの不要・行追加・再テスト追加の差分高速性と整合性確認
        tab._on_judge_clicked_model(tab.doc.test_rows[10], "×")
        app.processEvents()

        t0 = time.perf_counter()
        tab._on_toggle_exclude(0)
        t_toggle = time.perf_counter() - t0
        self.assertLess(t_toggle, 0.25)
        # 不要を解除すると継承ガイドが復帰すること
        tab._on_toggle_exclude(0)
        self.assertIn(long_prem, tab.table.cellWidget(1, tab.COL_PROCEDURE).label.text())

        t1 = time.perf_counter()
        tab._insert_new_row(5)
        t_insert = time.perf_counter() - t1
        self.assertLess(t_insert, 0.25)
        self.assertEqual(len(tab.doc.test_rows), 81)
        self.assertEqual(tab.table.item(80, tab.COL_NO).text(), "81")

        # No.11（インデックス11へ繰り下がり）に対する再テスト枝番追加の速度と状態確認
        retest_target_idx = tab._find_row_index(tab.doc.test_rows[11])
        t2 = time.perf_counter()
        tab._insert_retest_branch_row(retest_target_idx)
        t_retest = time.perf_counter() - t2
        self.assertLess(t_retest, 0.25)
        self.assertEqual(tab.doc.test_rows[retest_target_idx + 1].no_str, f"{tab.doc.test_rows[retest_target_idx].no_str}-2")
        ws.close()


if __name__ == "__main__":
    unittest.main()
