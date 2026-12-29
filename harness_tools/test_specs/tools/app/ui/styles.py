"""
アプリケーション全体のカラーパレット、QSS（Qt Style Sheets）、およびMarkdownテキストのHTMLリッチ変換を担うスタイルモジュール
"""

import html
import re
from typing import Tuple, List

# 共通フォントファミリ定数（Noto Sans JP / メイリオ優先）
FONT_FAMILY_MAIN = "Meiryo"
FONT_CSS_STACK = '"Noto Sans JP", "Meiryo", "Meiryo UI", sans-serif'

# ウォーム・モダンクラフト カラーパレット定数（目に優しく温かみのあるデザイン）
COLOR_HEADER_BG = "#2C2523"
COLOR_HEADER_SUB_BG = "#3A312E"
COLOR_MAIN_BG = "#FAF8F5"
COLOR_SURFACE = "#FFFFFF"
COLOR_BORDER = "#E6E1D6"
COLOR_PRIMARY = "#D96B43"
COLOR_PRIMARY_HOVER = "#C25934"
COLOR_TEXT_MAIN = "#2C2523"
COLOR_TEXT_SUB = "#6E655F"
COLOR_TEXT_MUTED = "#A39E93"
COLOR_TEXT_OK_MUTED = "#789283"

# 判定結果カラー定数（特にNGは一目で異常と分かるよう高コントラストな赤系に設定）
COLOR_OK_TEXT = "#1F7A54"
COLOR_OK_BG = "#DCFCE7"
COLOR_OK_ROW = "#F3FAF6"

COLOR_NG_TEXT = "#B91C1C"
COLOR_NG_BG = "#FEE2E2"
COLOR_NG_ROW = "#FEE2E2"
COLOR_BUG_NG_BG = "#FFE4E6"

COLOR_PENDING_TEXT = "#B45309"
COLOR_PENDING_BG = "#FEF3C7"
COLOR_PENDING_ROW = "#FFFBEB"
COLOR_BUG_PENDING_BG = "#FEF9C3"

COLOR_EXCLUDED_BG = "#F3F1EC"
COLOR_EXCLUDED_TEXT = "#A39E93"
COLOR_SELECTED_BG = "#FDF6F0"
COLOR_SELECTED_ROW = "#FDF6F0"
COLOR_SELECTED_BORDER = "#D96B43"

# アプリケーション全体に適用するメインQSS（Qt Style Sheets）
APP_STYLESHEET = """
QMainWindow, QWidget#MainRoot, QWidget, QDialog {
    font-family: "Noto Sans JP", "Meiryo", "Meiryo UI", sans-serif;
    font-size: 13px;
}

QMainWindow, QWidget#MainRoot {
    background-color: #FAF8F5;
    color: #2C2523;
}

/* 共通ボタン */
QPushButton {
    background-color: #FFFFFF;
    color: #3A312E;
    border: 1px solid #DED8CC;
    border-radius: 7px;
    padding: 5px 14px;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #F5F2EB;
    border-color: #C7BFB0;
}
QPushButton:pressed {
    background-color: #EBE6DC;
}

/* プライマリボタン（温かみのあるテラコッタアンバー） */
QPushButton#PrimaryButton {
    background-color: #D96B43;
    color: #FFFFFF;
    border: 1px solid #C25934;
}
QPushButton#PrimaryButton:hover {
    background-color: #C25934;
}

/* テスト完了ボタン（フォレストセージグリーン） */
QPushButton#CompleteButton {
    background-color: #2E7D5B;
    color: #FFFFFF;
    border: 1px solid #236347;
    border-radius: 7px;
    padding: 6px 16px;
    font-size: 13px;
    font-weight: bold;
}
QPushButton#CompleteButton:hover {
    background-color: #236347;
}

/* ヘッダ内ボタン（ウォームダーク背景用） */
QPushButton#HeaderGhostButton {
    background-color: #3A312E;
    color: #F7F4EF;
    border: 1px solid #524642;
    border-radius: 7px;
    padding: 5px 12px;
}
QPushButton#HeaderGhostButton:hover {
    background-color: #4D423E;
    border-color: #6E5F5A;
}

/* 入力ボックス */
QLineEdit {
    background-color: #FFFFFF;
    color: #2C2523;
    border: 1px solid #D6CFC2;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 13px;
}
QLineEdit:focus {
    border: 2px solid #D96B43;
}

/* タブウィジェット */
QTabWidget::pane {
    border: 1px solid #E6E1D6;
    background-color: #FAF8F5;
    border-radius: 8px;
}
QTabBar::tab {
    background-color: #EFECE6;
    color: #6E655F;
    padding: 9px 22px;
    margin-right: 4px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    font-weight: bold;
    font-size: 13px;
}
QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #D96B43;
    border-bottom: 3px solid #D96B43;
}
QTabBar::tab:hover:!selected {
    background-color: #E6E1D6;
    color: #2C2523;
}

/* テーブル共通 */
QTableWidget, QTableView {
    background-color: #FFFFFF;
    alternate-background-color: #FDFCFB;
    gridline-color: #EDE9E0;
    border: 1px solid #E0D9CC;
    border-radius: 8px;
    selection-background-color: #FDF6F0;
    selection-color: #2C2523;
    outline: none;
}
/* Windowsの青ハイライトを使わず、選択行はごく薄いアイボリー＋オレンジ選択枠にする */
QTableWidget::item:selected, QTableView::item:selected,
QTableWidget::item:selected:active, QTableView::item:selected:active,
QTableWidget::item:selected:!active, QTableView::item:selected:!active {
    background-color: #FDF6F0;
    color: #2C2523;
}
QHeaderView::section {
    background-color: #F4F1EA;
    color: #3A312E;
    font-weight: bold;
    font-size: 12px;
    padding: 8px 6px;
    border: none;
    border-right: 1px solid #E6E1D6;
    border-bottom: 2px solid #D6CFC2;
}

/* スクロールバー */
QScrollBar:vertical {
    background: #F4F1EA;
    width: 10px;
    margin: 0px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: #D6CFC2;
    min-height: 30px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover {
    background: #B8B0A0;
}
"""


class RichTextFormatter:
    """
    Markdownテキスト（太字・インラインコード・コードブロック・箇条書き・※補足行）をQtリッチテキストHTMLへ変換するヘルパークラス
    """

    @staticmethod
    def render_test_item_html(
        text: str,
        is_excluded: bool = False,
        is_superseded: bool = False,
        is_ok: bool = False,
        highlight_query: str = "",
    ) -> Tuple[str, List[str]]:
        """
        テスト手順・確認項目の文言をHTML化し、各バッククォート（`...`）の直後に個別コピーリンク `[📋]` を付与し、
        先頭が「※」で始まる意図補足行を落ち着いたサブ色で装飾する

        @param text セル内のMarkdownテキスト
        @param is_excluded 不要（取り消し）行かどうか（Trueなら打ち消し線＋グレー文字）
        @param is_superseded 枝番が存在する過去ログ親行かどうか
        @param is_ok 判定結果が「○（テスト完了）」かどうか（Trueなら文字色を薄くする）
        @param highlight_query 検索ハイライト文字列
        @return Tuple[str, List[str]] (生成されたHTML文字列, 抽出されたインラインコード文字列リスト)
        """
        # ==================================================
        # 1. インラインコード（`...`）の抽出とトークン置換
        # ==================================================
        # 抽出されたコード片の配列
        code_snippets: List[str] = []

        def _replace_code(match: re.Match) -> str:
            """
            正規表現でヒットした `...` をプレースホルダへ置き換えるクロージャ
            """
            code_val = match.group(1)
            idx = len(code_snippets)
            code_snippets.append(code_val)
            return f"@@CODE_TOKEN_{idx}@@"

        # バッククォートで囲まれた箇所を一時トークンへ置き換える
        tokenized = re.sub(r"`([^`]+)`", _replace_code, text)

        # ==================================================
        # 2. 行状態（○完了・不要取消線・過去ログ）に応じた配色の決定
        # ==================================================
        if is_excluded or is_superseded:
            text_color = "#A39E93"
            note_color = "#B0AAA0"
            code_bg = "#EFECE6"
            code_fg = "#A39E93"
            copy_color = "#B8B0A0"
        elif is_ok:
            text_color = COLOR_TEXT_OK_MUTED
            note_color = "#8DA497"
            code_bg = "#E8F2EC"
            code_fg = "#688273"
            copy_color = "#8AA696"
        else:
            text_color = "#2C2523"
            note_color = "#6E655F"
            code_bg = "#F4F1EA"
            code_fg = "#2C2523"
            copy_color = "#D96B43"

        # ==================================================
        # 3. HTMLエスケープ・太字・検索ハイライト・※補足行の行単位整形
        # ==================================================
        # 特殊文字をHTMLエスケープした文字列
        escaped = html.escape(tokenized)

        # **太字** を <b> タグへ変換する
        escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)

        # 検索ワードが指定されている場合は背景黄色でハイライトする
        if highlight_query.strip():
            esc_q = html.escape(highlight_query.strip())
            escaped = re.sub(
                f"({re.escape(esc_q)})",
                r'<span style="background-color:#FDE047; color:#0F172A; font-weight:bold;">\1</span>',
                escaped,
                flags=re.IGNORECASE,
            )

        # ※で始まるテスト意図補足行だけサブ文字色・小さめサイズで包み、他行と視覚分離する
        formatted_lines: List[str] = []
        for raw_line in escaped.split("\n"):
            if raw_line.lstrip().startswith("※"):
                formatted_lines.append(
                    f'<span style="color:{note_color}; font-size:12px;">{raw_line}</span>'
                )
            else:
                formatted_lines.append(raw_line)
        escaped = "<br>".join(formatted_lines)

        # ==================================================
        # 4. インラインコードトークンの復元と打ち消し線適用
        # ==================================================
        for idx, snippet in enumerate(code_snippets):
            esc_snip = html.escape(snippet)
            # 検索ハイライトがコード内にも一致する場合はハイライトする
            disp_snip = esc_snip
            if highlight_query.strip():
                esc_q = html.escape(highlight_query.strip())
                disp_snip = re.sub(
                    f"({re.escape(esc_q)})",
                    r'<span style="background-color:#FDE047; color:#0F172A; font-weight:bold;">\1</span>',
                    disp_snip,
                    flags=re.IGNORECASE,
                )

            code_html = (
                f'<span style="background-color:{code_bg}; color:{code_fg}; '
                f'font-family:\'Cascadia Mono\',\'Consolas\',\'Meiryo\',monospace; '
                f'padding:1px 5px; border-radius:4px;">{disp_snip}</span>'
                f'&nbsp;<a href="copy:{idx}" title="{esc_snip}" '
                f'style="text-decoration:none; color:{copy_color}; font-weight:bold;">[📋]</a>'
            )
            escaped = escaped.replace(f"@@CODE_TOKEN_{idx}@@", code_html)

        # 不要行の場合は打ち消し線タグ（<s>）で囲む
        inner = f"<s>{escaped}</s>" if is_excluded else escaped

        full_html = (
            f'<div style="color:{text_color}; font-family:\'Noto Sans JP\',\'Meiryo\',sans-serif; '
            f'font-size:13px; line-height:1.55;">{inner}</div>'
        )
        return full_html, code_snippets

    @staticmethod
    def render_procedure_cell_html(
        raw_text: str,
        inherited_premise: str = "",
        inherited_action: str = "",
        is_full_inherited: bool = False,
        is_premise_inherited: bool = False,
        is_excluded: bool = False,
        is_superseded: bool = False,
        is_ok: bool = False,
        highlight_query: str = "",
    ) -> Tuple[str, List[str]]:
        """
        「テスト手順（前提・操作）」セル用のHTMLを生成する（完全省略・前提のみ省略のガイド表示に対応）

        @param raw_text セル自身の生テキスト
        @param inherited_premise 継承解決された有効な前提テキスト（装飾ラベル除去済みでも可）
        @param inherited_action 継承解決された有効な操作テキスト
        @param is_full_inherited 手順全体が空欄省略されている場合 True
        @param is_premise_inherited 前提のみ省略され操作だけ記載されている場合 True
        @param is_excluded 不要行かどうか
        @param is_superseded 過去ログ親行かどうか
        @param is_ok 判定が○かどうか
        @param highlight_query 検索ハイライト文字列
        @return Tuple[str, List[str]] (生成HTML, コピー用コード片配列)
        """
        # ==================================================
        # 1. 完全省略（空欄）行のガイド表示HTML生成（省略せず全文を折り返し表示）
        # ==================================================
        if is_full_inherited:
            # 装飾ラベルを取り除き、引き継いだ前提・操作の全文をそのまま改行維持で表示する
            prem_clean = re.sub(r"^\s*(?:[-*]\s*)?\*\*前提\*\*[：:]\s*", "", inherited_premise.strip()).strip()
            act_clean = re.sub(r"^\s*(?:[-*]\s*)?\*\*操作\*\*[：:]\s*", "", inherited_action.strip()).strip()

            summary_parts: List[str] = []
            if prem_clean:
                prem_html = html.escape(prem_clean).replace("\n", "<br>")
                summary_parts.append(f"前提：{prem_html}")
            if act_clean:
                act_html = html.escape(act_clean).replace("\n", "<br>")
                summary_parts.append(f"操作：{act_html}")

            if summary_parts:
                detail_line = "<br>".join(summary_parts)
                guide_body = (
                    f'<span style="color:#9A9288; font-size:12px;">↳ 同上（直前の手順を継続）</span>'
                    f'<br><span style="color:#8C827A; font-size:12px;">{detail_line}</span>'
                )
            else:
                guide_body = '<span style="color:#B0AAA0; font-size:12px;">（手順未入力）</span>'

            if is_excluded:
                guide_body = f"<s>{guide_body}</s>"

            full_html = (
                f'<div style="font-family:\'Noto Sans JP\',\'Meiryo\',sans-serif; '
                f'line-height:1.5;">{guide_body}</div>'
            )
            return full_html, []

        # ==================================================
        # 2. 通常記載または前提のみ省略行のHTML生成
        # ==================================================
        base_html, snippets = RichTextFormatter.render_test_item_html(
            raw_text,
            is_excluded=is_excluded,
            is_superseded=is_superseded,
            is_ok=is_ok,
            highlight_query=highlight_query,
        )

        # 前提のみ省略されている場合は、上段に継承元の前提全文を薄字で添える
        if is_premise_inherited and inherited_premise.strip():
            prem_clean = re.sub(r"^\s*(?:[-*]\s*)?\*\*前提\*\*[：:]\s*", "", inherited_premise.strip()).strip()
            prem_html = html.escape(prem_clean).replace("\n", "<br>")
            guide_color = "#B0AAA0" if (is_excluded or is_superseded) else "#8C827A"
            guide_line = (
                f'<div style="color:{guide_color}; font-size:12px; '
                f'font-family:\'Noto Sans JP\',\'Meiryo\',sans-serif; line-height:1.45; margin-bottom:4px;">'
                f'↳ 前提：{prem_html}</div>'
            )
            return guide_line + base_html, snippets

        return base_html, snippets

    @staticmethod
    def render_dev_box_html(markdown_text: str) -> Tuple[str, List[str]]:
        """
        「3. 開発内容・情報」Box内のMarkdown（コードブロック・インラインコード・太字・箇条書き）をリッチHTMLへ変換する

        @param markdown_text Box内のMarkdown本文
        @return Tuple[str, List[str]] (生成されたHTML文字列, コピー用コード文字列リスト)
        """
        # ==================================================
        # 1. コードブロック（``` ... ```）の退避
        # ==================================================
        # コピー対象コード配列
        code_snippets: List[str] = []
        # 退避したコードブロックHTMLの配列
        code_blocks_html: List[str] = []

        def _extract_fenced_block(match: re.Match) -> str:
            """
            コードブロック（```）を整形済みHTMLテーブル枠に変換して退避するクロージャ
            """
            raw_code = match.group(2).strip("\n")
            c_idx = len(code_snippets)
            code_snippets.append(raw_code)
            esc_code = html.escape(raw_code).replace("\n", "<br>").replace(" ", "&nbsp;")
            block_html = (
                f'<table width="100%" cellspacing="0" cellpadding="8" '
                f'style="background-color:#2C2523; color:#FAF8F5; border-radius:6px; margin:6px 0;">'
                f'<tr><td style="font-family:\'Cascadia Mono\',\'Consolas\',\'Meiryo\',monospace; font-size:12px;">'
                f'{esc_code}</td>'
                f'<td align="right" valign="top" width="50">'
                f'<a href="copy:{c_idx}" style="color:#F4A261; text-decoration:none; font-size:12px;">[📋]</a>'
                f'</td></tr></table>'
            )
            b_idx = len(code_blocks_html)
            code_blocks_html.append(block_html)
            return f"@@FENCED_BLOCK_{b_idx}@@"

        text = re.sub(r"```([^\n]*)\n(.*?)```", _extract_fenced_block, markdown_text, flags=re.DOTALL)

        # ==================================================
        # 2. インラインコード（`...`）の退避
        # ==================================================
        def _extract_inline_code(match: re.Match) -> str:
            """
            インラインコードを退避するクロージャ
            """
            val = match.group(1)
            c_idx = len(code_snippets)
            code_snippets.append(val)
            return f"@@INLINE_CODE_{c_idx}@@"

        text = re.sub(r"`([^`]+)`", _extract_inline_code, text)

        # ==================================================
        # 3. 各行の箇条書き・太字のHTML変換
        # ==================================================
        html_lines: List[str] = []
        for line in text.split("\n"):
            if "@@FENCED_BLOCK_" in line:
                html_lines.append(line)
                continue

            esc_line = html.escape(line)
            # **太字** の変換
            esc_line = re.sub(r"\*\*(.+?)\*\*", r'<b style="color:#2C2523;">\1</b>', esc_line)

            # インデント付き箇条書き（  - 〇〇）と通常箇条書き（- 〇〇）の整形
            if re.match(r"^\s{2,}[-*]\s+", esc_line):
                content = re.sub(r"^\s+[-*]\s+", "", esc_line)
                html_lines.append(
                    f'<div style="margin-left:22px; margin-top:4px; margin-bottom:4px; color:#4A423E;">'
                    f'<span style="color:#8C827A;">◦</span> {content}</div>'
                )
            elif re.match(r"^\s*[-*]\s+", esc_line):
                content = re.sub(r"^\s*[-*]\s+", "", esc_line)
                html_lines.append(
                    f'<div style="margin-left:6px; margin-top:5px; margin-bottom:5px; color:#2C2523;">'
                    f'<span style="color:#D96B43; font-weight:bold;">•</span> {content}</div>'
                )
            elif esc_line.strip() == "":
                html_lines.append('<div style="height:8px;"></div>')
            else:
                html_lines.append(f'<div style="margin-top:4px; margin-bottom:4px;">{esc_line}</div>')

        joined_html = "\n".join(html_lines)

        # ==================================================
        # 4. インラインコードとコードブロックの復元
        # ==================================================
        for idx, snippet in enumerate(code_snippets):
            token = f"@@INLINE_CODE_{idx}@@"
            if token in joined_html:
                esc_s = html.escape(snippet)
                inline_badge = (
                    f'<span style="background-color:#F4F1EA; color:#2C2523; '
                    f'font-family:\'Cascadia Mono\',\'Consolas\',\'Meiryo\',monospace; '
                    f'padding:1px 6px; border-radius:4px; border:1px solid #DED8CC;">{esc_s}</span>'
                    f'&nbsp;<a href="copy:{idx}" title="{esc_s}" '
                    f'style="text-decoration:none; color:#D96B43; font-size:11px; font-weight:bold;">[📋]</a>'
                )
                joined_html = joined_html.replace(token, inline_badge)

        for b_idx, block_html in enumerate(code_blocks_html):
            joined_html = joined_html.replace(f"@@FENCED_BLOCK_{b_idx}@@", block_html)

        final_html = (
            f'<div style="font-family:\'Noto Sans JP\',\'Meiryo\',sans-serif; font-size:13px; '
            f'color:#2C2523; line-height:1.6;">{joined_html}</div>'
        )
        return final_html, code_snippets
