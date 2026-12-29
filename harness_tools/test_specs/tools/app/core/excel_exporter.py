"""
単体テスト仕様書（TestSpecDocument）から納品・提出用の整形済みExcel（.xlsx）ファイルを出力するモジュール
"""

from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from app.core.md_models import TestSpecDocument


class ExcelExporter:
    """
    openpyxl を用いて TestSpecDocument を2シート構成（「単体テスト項目」「情報・履歴・開発内容」）の .xlsx に出力するクラス
    """

    @staticmethod
    def export_to_xlsx(doc: TestSpecDocument, output_path: Path) -> None:
        """
        テスト仕様書データを新8列構成で指定パスへ .xlsx 形式で書き出す

        @param doc 出力対象のテスト仕様書データモデル
        @param output_path 保存先の .xlsx ファイルパス
        """
        # ==================================================
        # 1. ワークブックと共通スタイル（色・フォント・罫線）の定義
        # ==================================================
        # 新規ワークブックの作成
        wb = openpyxl.Workbook()

        # メインシート「単体テスト項目」の設定
        ws_items = wb.active
        ws_items.title = "単体テスト項目"

        # サブシート「情報・履歴・開発内容」の作成
        ws_overview = wb.create_sheet(title="情報・履歴・開発内容")

        # 細い実線ボーダーの定義
        thin_side = Side(style="thin", color="CBD5E1")
        cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

        # ヘッダ用背景塗りつぶし（ディープスレート）と白太字フォント
        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        header_font = Font(name="Yu Gothic UI", size=10, bold=True, color="FFFFFF")

        # サブヘッダ用背景塗りつぶし（ライトスレート）と太字フォント
        sub_header_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
        sub_header_font = Font(name="Yu Gothic UI", size=10, bold=True, color="0F172A")

        # 通常セルのフォント
        normal_font = Font(name="Yu Gothic UI", size=10, color="1E293B")
        # 不要（取り消し）行のフォント（グレー＋打ち消し線）と背景色
        excluded_font = Font(name="Yu Gothic UI", size=10, color="94A3B8", strike=True)
        excluded_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

        # 判定記号別の背景色とフォント
        ok_fill = PatternFill(start_color="F0FDF4", end_color="F0FDF4", fill_type="solid")
        ok_font = Font(name="Yu Gothic UI", size=11, bold=True, color="15803D")

        ng_fill = PatternFill(start_color="FEF2F2", end_color="FEF2F2", fill_type="solid")
        ng_font = Font(name="Yu Gothic UI", size=11, bold=True, color="B91C1C")

        pending_fill = PatternFill(start_color="FFFBEB", end_color="FFFBEB", fill_type="solid")
        pending_font = Font(name="Yu Gothic UI", size=11, bold=True, color="B45309")

        # ==================================================
        # 2. シート1「単体テスト項目」の出力（新8列構成）
        # ==================================================
        # 最上部にタイトルと基本情報バーを配置する
        ws_items["A1"] = doc.title or "単体テスト仕様書"
        ws_items["A1"].font = Font(name="Yu Gothic UI", size=14, bold=True, color="0F172A")

        # 基本情報の横並び出力（2行目）
        sys_name = doc.get_info_value("システム名称")
        logic_name = doc.get_info_value("開発論理名")
        phys_name = doc.get_info_value("開発物理名")
        author_name = doc.get_info_value("テスト作成者")
        created_dt = doc.get_info_value("作成日")
        ws_items["A2"] = (
            f"システム: {sys_name}  |  論理名: {logic_name}  |  "
            f"物理名: {phys_name}  |  作成者: {author_name}  |  作成日: {created_dt}"
        )
        ws_items["A2"].font = Font(name="Yu Gothic UI", size=9, color="475569")

        # テスト項目テーブルのヘッダ（4行目・8列）
        headers = [
            "No",
            "大項目（テスト大内容）",
            "テスト手順（前提・操作）",
            "確認項目",
            "判定",
            "テスト日",
            "テスト者",
            "障害内容",
        ]
        header_row_idx = 4
        for col_idx, text in enumerate(headers, start=1):
            cell = ws_items.cell(row=header_row_idx, column=col_idx, value=text)
            cell.fill = header_fill
            cell.font = header_font
            cell.border = cell_border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws_items.row_dimensions[header_row_idx].height = 26

        # テスト項目データの各行を出力する
        for r_offset, item in enumerate(doc.test_rows):
            row_num = header_row_idx + 1 + r_offset
            row_values = [
                item.no_str,
                item.major_category,
                item.test_procedure,
                item.check_item,
                item.result,
                item.test_date,
                item.tester,
                item.bug_detail,
            ]

            # 行の判定状態に応じたベース背景色を決定する
            row_fill = None
            if item.is_excluded:
                row_fill = excluded_fill
            elif item.result == "○":
                row_fill = ok_fill
            elif item.result == "×":
                row_fill = ng_fill
            elif item.result == "△":
                row_fill = pending_fill

            for col_idx, val in enumerate(row_values, start=1):
                cell = ws_items.cell(row=row_num, column=col_idx, value=val)
                cell.border = cell_border

                # 列ごとの文字揃え設定（No・判定・日付・テスト者は中央揃え、それ以外は左揃え折り返し）
                if col_idx in (1, 5, 6, 7):
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

                # フォントと背景色の適用（5列目が判定列）
                if item.is_excluded:
                    cell.font = excluded_font
                elif col_idx == 5 and item.result == "○":
                    cell.font = ok_font
                elif col_idx == 5 and item.result == "×":
                    cell.font = ng_font
                elif col_idx == 5 and item.result == "△":
                    cell.font = pending_font
                else:
                    cell.font = normal_font

                if row_fill is not None:
                    cell.fill = row_fill

        # 列幅の最適化設定（8列分）
        col_widths = {1: 8, 2: 22, 3: 46, 4: 46, 5: 8, 6: 14, 7: 14, 8: 34}
        for col_idx, width in col_widths.items():
            ws_items.column_dimensions[get_column_letter(col_idx)].width = width

        # ウィンドウ枠の固定（4行目まで固定）
        ws_items.freeze_panes = "A5"

        # ==================================================
        # 3. シート2「情報・履歴・開発内容」の出力
        # ==================================================
        curr_row = 1
        ws_overview.cell(row=curr_row, column=1, value="1. 情報").font = Font(
            name="Yu Gothic UI", size=12, bold=True, color="0F172A"
        )
        curr_row += 1

        # 1. 情報テーブルの出力
        for k, v in doc.info_items:
            c1 = ws_overview.cell(row=curr_row, column=1, value=k)
            c2 = ws_overview.cell(row=curr_row, column=2, value=v)
            c1.fill = sub_header_fill
            c1.font = sub_header_font
            c2.font = normal_font
            c1.border = cell_border
            c2.border = cell_border
            curr_row += 1

        curr_row += 1
        ws_overview.cell(row=curr_row, column=1, value="2. 改訂履歴").font = Font(
            name="Yu Gothic UI", size=12, bold=True, color="0F172A"
        )
        curr_row += 1

        # 2. 改訂履歴ヘッダとデータの出力
        for col_idx, h_text in enumerate(["改訂日", "改訂者", "改訂内容"], start=1):
            hc = ws_overview.cell(row=curr_row, column=col_idx, value=h_text)
            hc.fill = header_fill
            hc.font = header_font
            hc.border = cell_border
        curr_row += 1

        for h in doc.history_items:
            for col_idx, h_val in enumerate([h.date, h.author, h.description], start=1):
                dc = ws_overview.cell(row=curr_row, column=col_idx, value=h_val)
                dc.font = normal_font
                dc.border = cell_border
                dc.alignment = Alignment(vertical="top", wrap_text=True)
            curr_row += 1

        curr_row += 1
        ws_overview.cell(row=curr_row, column=1, value="3. 開発内容・情報").font = Font(
            name="Yu Gothic UI", size=12, bold=True, color="0F172A"
        )
        curr_row += 1

        # 3. 開発内容・情報の各Boxを出力する
        for box in doc.dev_boxes:
            hc = ws_overview.cell(row=curr_row, column=1, value=box.heading)
            hc.fill = sub_header_fill
            hc.font = sub_header_font
            hc.border = cell_border
            curr_row += 1

            bc = ws_overview.cell(row=curr_row, column=1, value=box.body_markdown)
            bc.font = normal_font
            bc.border = cell_border
            bc.alignment = Alignment(vertical="top", wrap_text=True)
            curr_row += 2

        ws_overview.column_dimensions["A"].width = 24
        ws_overview.column_dimensions["B"].width = 20
        ws_overview.column_dimensions["C"].width = 80

        # ==================================================
        # 4. ファイルへの保存
        # ==================================================
        wb.save(str(output_path))
