"""
単体テスト仕様書（.md）の6ブロック構造を解析するパーサーと、テーブル構造を壊さず安全に再生成・自動保存するライターモジュール
"""

import re
from pathlib import Path
from typing import List, Tuple
from app.core.md_models import (
    TestSpecDocument,
    HistoryEntry,
    DevSectionBox,
    TestItemRow,
)


def split_legacy_test_content(legacy_text: str) -> Tuple[str, str]:
    """
    旧7列フォーマットの「テスト項目」セル文字列を、新8列の「テスト手順」と「確認項目」へ分割する

    @param legacy_text 旧7列テーブルのテスト項目文字列
    @return Tuple[str, str] (テスト手順テキスト, 確認項目テキスト)
    """
    # 前後の空白を除去した文字列
    cleaned = legacy_text.strip()
    if not cleaned:
        return "", ""

    # "- **結果**：" または "**結果**：" の開始行を探索する
    lines = cleaned.split("\n")
    result_pattern = re.compile(r"^\s*(?:[-*]\s*)?\*\*結果\*\*[：:]\s*(.*)$")

    result_idx = -1
    first_result_inline = ""
    for idx, line in enumerate(lines):
        m = result_pattern.match(line)
        if m:
            result_idx = idx
            first_result_inline = m.group(1).strip()
            break

    # 「結果」ラベルが見つからない単純記述はデータ欠損を防ぐためテスト手順側へ保持する
    if result_idx == -1:
        return cleaned, ""

    # 結果行より前を「テスト手順」、結果行以降を「確認項目」として組み立てる
    proc_text = "\n".join(lines[:result_idx]).strip()

    check_lines: List[str] = []
    if first_result_inline:
        check_lines.append(first_result_inline)
    for extra_line in lines[result_idx + 1 :]:
        # 旧形式の "  ・〇〇" の先頭2スペースを揃えて読みやすく整える
        normalized = re.sub(r"^\s{2}(?=・)", "", extra_line)
        check_lines.append(normalized)

    check_text = "\n".join(check_lines).strip()
    return proc_text, check_text


class MarkdownParserWriter:
    """
    単体テスト仕様書（Markdown）の読み込み解析と、フォーマットを保持した書き出しを行うクラス
    """

    @staticmethod
    def parse_file(file_path: Path) -> TestSpecDocument:
        """
        指定されたMarkdownファイルを読み込み、TestSpecDocumentオブジェクトへ変換する

        @param file_path 読み込む .md ファイルのパス
        @return TestSpecDocument 解析されたテスト仕様書データ
        """
        # ==================================================
        # 1. ファイル全文の読み込みとドキュメント初期化
        # ==================================================
        # ファイルの内容（UTF-8）
        raw_text = file_path.read_text(encoding="utf-8")
        # 改行コードをLFに統一したテキスト
        text = raw_text.replace("\r\n", "\n")

        # 返却用のドキュメントインスタンス
        doc = TestSpecDocument(file_path=file_path)

        # ==================================================
        # 2. 先頭YAMLフロントマターの抽出
        # ==================================================
        # 先頭の --- から次の --- までを抽出する正規表現マッチ
        fm_match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
        if fm_match:
            doc.frontmatter_raw = fm_match.group(1).strip()
            body_text = fm_match.group(2)
        else:
            body_text = text

        # ==================================================
        # 3. H1タイトルとH2セクション（## 1〜4）の分割解析
        # ==================================================
        # H1タイトル（# 〇〇）の抽出
        h1_match = re.search(r"^#\s+(.+)$", body_text, re.MULTILINE)
        if h1_match:
            doc.title = h1_match.group(1).strip()

        # H2見出し（## ...）の位置で行を分割して各セクションの本文を取り出す
        sections = MarkdownParserWriter._split_h2_sections(body_text)

        # 各H2セクションを番号とタイトルに応じて解析する
        for sec_title, sec_content in sections:
            normalized_title = sec_title.strip()
            if re.match(r"^1\b", normalized_title) or (
                "情報" in normalized_title and "開発内容" not in normalized_title
            ):
                doc.info_items = MarkdownParserWriter._parse_info_table(sec_content)
            elif re.match(r"^2\b", normalized_title) or "改訂履歴" in normalized_title:
                doc.history_items = MarkdownParserWriter._parse_history_table(sec_content)
            elif re.match(r"^3\b", normalized_title) or "開発内容" in normalized_title:
                doc.dev_boxes = MarkdownParserWriter._parse_dev_boxes(sec_content)
            elif re.match(r"^4\b", normalized_title) or "テスト項目" in normalized_title:
                rows, fmt = MarkdownParserWriter._parse_test_items_table(sec_content)
                doc.test_rows = rows
                doc.source_format = fmt

        return doc

    @staticmethod
    def _split_h2_sections(body_text: str) -> List[Tuple[str, str]]:
        """
        本文テキストを `## 見出し` ごとに（見出し文字列, セクション本文）のリストに分割する

        @param body_text フロントマターを除いたMarkdown本文
        @return List[Tuple[str, str]] (H2見出し名, セクション内容) の配列
        """
        # 行ごとのリスト
        lines = body_text.split("\n")
        # 抽出されたセクションの配列
        sections: List[Tuple[str, str]] = []
        # 現在処理中のH2見出し名
        current_title: str | None = None
        # 現在処理中のセクション行バッファ
        current_lines: List[str] = []
        # コードブロック（```）の内部かどうかのフラグ（true: コードブロック内 / false: 通常本文）
        in_code_block = False

        # 1行ずつ走査してコードブロック外の `## ` 見出しで区切る
        for line in lines:
            if line.strip().startswith("```"):
                in_code_block = not in_code_block

            # コードブロック外で `## ` で始まる行を見つけた場合
            if not in_code_block and re.match(r"^##\s+(.+)$", line):
                if current_title is not None:
                    sections.append((current_title, "\n".join(current_lines).strip()))
                current_title = re.sub(r"^##\s+", "", line).strip()
                current_lines = []
            else:
                if current_title is not None:
                    current_lines.append(line)

        # 最後のセクションを格納する
        if current_title is not None:
            sections.append((current_title, "\n".join(current_lines).strip()))

        return sections

    @staticmethod
    def _split_md_table_row(line: str) -> List[str]:
        """
        Markdownテーブルの1行（`| a | b |`）を、エスケープされた `\|` やバッククォート内を考慮してセル配列に分割する

        @param line テーブルの1行文字列
        @return List[str] 各セルの文字列リスト
        """
        # 両端の空白を除去した文字列
        s = line.strip()
        if s.startswith("|"):
            s = s[1:]
        if s.endswith("|") and not s.endswith(r"\|"):
            s = s[:-1]

        # セル分割結果の配列
        cells: List[str] = []
        # 現在のセルの文字バッファ
        buf: List[str] = []
        # バッククォート（`）の内部かどうかのフラグ（true: インラインコード内 / false: 外）
        in_code = False
        i = 0

        # 1文字ずつ走査して、エスケープされていないかつインラインコード外の `|` で分割する
        while i < len(s):
            ch = s[i]
            # バックスラッシュによるエスケープ（\|）の場合
            if ch == "\\" and i + 1 < len(s) and s[i + 1] == "|":
                buf.append("|")
                i += 2
                continue

            # バッククォートによるインラインコードの開始・終了
            if ch == "`":
                in_code = not in_code
                buf.append(ch)
                i += 1
                continue

            # インラインコード外のパイプ記号であればセル区切りとする
            if ch == "|" and not in_code:
                cell_text = "".join(buf).strip().replace("<br>", "\n").replace("<br/>", "\n")
                cells.append(cell_text)
                buf = []
                i += 1
                continue

            buf.append(ch)
            i += 1

        # 最後のセルを追加する
        last_cell = "".join(buf).strip().replace("<br>", "\n").replace("<br/>", "\n")
        cells.append(last_cell)
        return cells

    @staticmethod
    def _is_separator_row(cells: List[str]) -> bool:
        """
        テーブルの行がヘッダ区切り行（`| :--- | :---: |` 等）かどうかを判定する

        @param cells 分割されたセル配列
        @return bool 区切り行であればTrue
        """
        if not cells:
            return False
        # すべてのセルが `:`, `-`, 空白のみで構成されているかをチェック
        return all(bool(re.match(r"^[:\-\s]+$", c)) and "-" in c for c in cells if c != "")

    @staticmethod
    def _parse_info_table(section_text: str) -> List[Tuple[str, str]]:
        """
        「1. 情報」セクションのテーブルから（項目名, 内容）のリストを抽出する

        @param section_text セクション本文
        @return List[Tuple[str, str]] (項目名, 値) のリスト
        """
        # 結果リスト
        items: List[Tuple[str, str]] = []
        # テーブルデータ行のカウント（0行目はヘッダ行）
        table_row_idx = 0

        # 各行を走査してテーブル行を抽出する
        for line in section_text.split("\n"):
            stripped = line.strip()
            if not stripped.startswith("|"):
                continue

            cells = MarkdownParserWriter._split_md_table_row(stripped)
            if MarkdownParserWriter._is_separator_row(cells):
                continue

            # 最初の行が「項目 | 内容」のヘッダ行である場合はスキップする
            if table_row_idx == 0 and len(cells) >= 2 and ("項目" in cells[0] and "内容" in cells[1]):
                table_row_idx += 1
                continue

            if len(cells) >= 2:
                # 項目名から太字記号（**）を除去して格納する
                clean_key = re.sub(r"^\*\*|\*\*$", "", cells[0].strip()).strip()
                items.append((clean_key, cells[1].strip()))
                table_row_idx += 1

        return items

    @staticmethod
    def _parse_history_table(section_text: str) -> List[HistoryEntry]:
        """
        「2. 改訂履歴」セクションのテーブルから HistoryEntry のリストを抽出する

        @param section_text セクション本文
        @return List[HistoryEntry] 改訂履歴リスト
        """
        # 結果リスト
        entries: List[HistoryEntry] = []
        table_row_idx = 0

        # 各行を走査して改訂履歴行を抽出する
        for line in section_text.split("\n"):
            stripped = line.strip()
            if not stripped.startswith("|"):
                continue

            cells = MarkdownParserWriter._split_md_table_row(stripped)
            if MarkdownParserWriter._is_separator_row(cells):
                continue

            # ヘッダ行（改訂日 | 改訂者 | 改訂内容）はスキップする
            if table_row_idx == 0 and len(cells) >= 3 and "改訂" in cells[0]:
                table_row_idx += 1
                continue

            if len(cells) >= 3:
                entries.append(
                    HistoryEntry(
                        date=cells[0].strip(),
                        author=cells[1].strip(),
                        description=cells[2].strip(),
                    )
                )
                table_row_idx += 1

        return entries

    @staticmethod
    def _parse_dev_boxes(section_text: str) -> List[DevSectionBox]:
        """
        「3. 開発内容・情報」セクションを `### 小見出し` ごとの DevSectionBox リストに分解する

        @param section_text セクション本文
        @return List[DevSectionBox] 小見出しごとのBoxリスト
        """
        # 末尾の水平線（---）を除去したテキスト
        cleaned = re.sub(r"\n---\s*$", "", section_text.strip())
        lines = cleaned.split("\n")

        # 抽出されたBoxリスト
        boxes: List[DevSectionBox] = []
        current_heading: str | None = None
        current_lines: List[str] = []
        in_code_block = False

        # コードブロック外の `### ` で分割する
        for line in lines:
            if line.strip().startswith("```"):
                in_code_block = not in_code_block

            if not in_code_block and re.match(r"^###\s+(.+)$", line):
                if current_heading is not None or current_lines:
                    boxes.append(
                        DevSectionBox(
                            heading=current_heading or "概要",
                            body_markdown="\n".join(current_lines).strip(),
                        )
                    )
                current_heading = re.sub(r"^###\s+", "", line).strip()
                current_lines = []
            else:
                current_lines.append(line)

        # 最後のBoxを追加する
        if current_heading is not None or any(l.strip() for l in current_lines):
            boxes.append(
                DevSectionBox(
                    heading=current_heading or "開発内容",
                    body_markdown="\n".join(current_lines).strip(),
                )
            )

        return boxes

    @staticmethod
    def _parse_test_items_table(section_text: str) -> Tuple[List[TestItemRow], str]:
        """
        「4. テスト項目」セクションのテーブルを解析し、新8列・旧7列を自動判別して TestItemRow のリストを返す

        @param section_text セクション本文
        @return Tuple[List[TestItemRow], str] (テスト項目行リスト, フォーマット種別 "v2_8col" | "v1_7col")
        """
        # ==================================================
        # 1. テーブル行の走査とヘッダ列数による形式判定
        # ==================================================
        rows: List[TestItemRow] = []
        header_passed = False
        detected_format: str | None = None

        for line in section_text.split("\n"):
            stripped = line.strip()
            if not stripped.startswith("|"):
                continue

            cells = MarkdownParserWriter._split_md_table_row(stripped)
            if MarkdownParserWriter._is_separator_row(cells):
                header_passed = True
                continue

            # 区切り行より前のヘッダ行から新8列／旧7列を判定する
            if not header_passed and len(cells) >= 2 and ("No" in cells[0] or "大項目" in cells[1]):
                header_joined = " ".join(cells)
                if len(cells) >= 8 or "確認項目" in header_joined or "テスト手順" in header_joined:
                    detected_format = "v2_8col"
                else:
                    detected_format = "v1_7col"
                continue

            # ヘッダが見つからない場合でもデータ行の列数で安全にフォールバック判定する
            row_format = detected_format or ("v2_8col" if len(cells) >= 8 else "v1_7col")
            if detected_format is None:
                detected_format = row_format

            # ==================================================
            # 2. フォーマット種別に応じた行データの生成
            # ==================================================
            if row_format == "v2_8col":
                # 8列に満たない場合は空文字でパディングする
                while len(cells) < 8:
                    cells.append("")

                rows.append(
                    TestItemRow(
                        no_str=cells[0].strip(),
                        major_category=cells[1].strip(),
                        test_procedure=cells[2].strip(),
                        check_item=cells[3].strip(),
                        result=cells[4].strip(),
                        test_date=cells[5].strip(),
                        tester=cells[6].strip(),
                        bug_detail=cells[7].strip(),
                    )
                )
            else:
                # 旧7列形式は「テスト項目」セルをテスト手順と確認項目へ後方互換変換する
                while len(cells) < 7:
                    cells.append("")

                proc_text, check_text = split_legacy_test_content(cells[2])
                rows.append(
                    TestItemRow(
                        no_str=cells[0].strip(),
                        major_category=cells[1].strip(),
                        test_procedure=proc_text,
                        check_item=check_text,
                        result=cells[3].strip(),
                        test_date=cells[4].strip(),
                        tester=cells[5].strip(),
                        bug_detail=cells[6].strip(),
                    )
                )

        return rows, (detected_format or "v2_8col")

    @staticmethod
    def _escape_cell(text: str) -> str:
        """
        Markdownテーブルのセル内に書き込む文字列を安全にエスケープする（改行は<br>、インラインコード外の|は\|）

        @param text セルの文字列
        @return str エスケープ後の1行文字列
        """
        # 改行を <br> に変換した文字列
        line_joined = text.replace("\r\n", "\n").replace("\n", "<br>").strip()

        # インラインコード外のパイプ文字をエスケープする
        out: List[str] = []
        in_code = False
        for ch in line_joined:
            if ch == "`":
                in_code = not in_code
                out.append(ch)
            elif ch == "|" and not in_code:
                out.append(r"\|")
            else:
                out.append(ch)

        return "".join(out)

    @staticmethod
    def to_markdown(doc: TestSpecDocument) -> str:
        """
        TestSpecDocument オブジェクトから新8列標準フォーマットのMarkdown全文を再生成する

        @param doc テスト仕様書データモデル
        @return str Markdownテキスト全文
        """
        # ==================================================
        # 1. YAMLフロントマターとH1タイトルの出力
        # ==================================================
        # 出力ブロックを格納するリスト
        blocks: List[str] = []

        # フロントマターがある場合は先頭に出力する
        if doc.frontmatter_raw.strip():
            blocks.append(f"---\n{doc.frontmatter_raw.strip()}\n---")

        # H1タイトル
        title_str = doc.title.strip() if doc.title.strip() else doc.file_path.stem
        blocks.append(f"# {title_str}")

        # ==================================================
        # 2. 「## 1. 情報」セクションの出力
        # ==================================================
        info_lines = [
            "## 1. 情報",
            "",
            "| 項目 | 内容 |",
            "| :--- | :--- |",
        ]
        for k, v in doc.info_items:
            esc_k = MarkdownParserWriter._escape_cell(k)
            esc_v = MarkdownParserWriter._escape_cell(v)
            info_lines.append(f"| **{esc_k}** | {esc_v} |")
        info_lines.append("")
        info_lines.append("---")
        blocks.append("\n".join(info_lines))

        # ==================================================
        # 3. 「## 2. 改訂履歴」セクションの出力
        # ==================================================
        hist_lines = [
            "## 2. 改訂履歴",
            "",
            "| 改訂日 | 改訂者 | 改訂内容 |",
            "| :--- | :--- | :--- |",
        ]
        for h in doc.history_items:
            esc_d = MarkdownParserWriter._escape_cell(h.date)
            esc_a = MarkdownParserWriter._escape_cell(h.author)
            esc_desc = MarkdownParserWriter._escape_cell(h.description)
            hist_lines.append(f"| {esc_d} | {esc_a} | {esc_desc} |")
        hist_lines.append("")
        hist_lines.append("---")
        blocks.append("\n".join(hist_lines))

        # ==================================================
        # 4. 「## 3. 開発内容・情報」セクションの出力
        # ==================================================
        dev_lines = ["## 3. 開発内容・情報", ""]
        for idx, box in enumerate(doc.dev_boxes):
            dev_lines.append(f"### {box.heading.strip()}")
            if box.body_markdown.strip():
                dev_lines.append(box.body_markdown.strip())
            if idx < len(doc.dev_boxes) - 1:
                dev_lines.append("")
        dev_lines.append("")
        dev_lines.append("---")
        blocks.append("\n".join(dev_lines))

        # ==================================================
        # 5. 「## 4. テスト項目」セクションの出力（新8列構成）
        # ==================================================
        test_lines = [
            "## 4. テスト項目",
            "",
            "| No | 大項目（テスト大内容） | テスト手順（前提・操作） | 確認項目 | 判定 | テスト日 | テスト者 | 障害内容 |",
            "| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :--- |",
        ]
        for r in doc.test_rows:
            c_no = MarkdownParserWriter._escape_cell(r.no_str)
            c_maj = MarkdownParserWriter._escape_cell(r.major_category)
            c_proc = MarkdownParserWriter._escape_cell(r.test_procedure)
            c_chk = MarkdownParserWriter._escape_cell(r.check_item)
            c_res = MarkdownParserWriter._escape_cell(r.result)
            c_dt = MarkdownParserWriter._escape_cell(r.test_date)
            c_tst = MarkdownParserWriter._escape_cell(r.tester)
            c_bug = MarkdownParserWriter._escape_cell(r.bug_detail)

            # 空欄セルのスペース整形を綺麗に行う
            f_maj = f" {c_maj} " if c_maj else " "
            f_proc = f" {c_proc} " if c_proc else " "
            f_chk = f" {c_chk} " if c_chk else " "
            f_res = f" {c_res} " if c_res else " "
            f_dt = f" {c_dt} " if c_dt else " "
            f_tst = f" {c_tst} " if c_tst else " "
            f_bug = f" {c_bug} " if c_bug else " "

            test_lines.append(f"| {c_no} |{f_maj}|{f_proc}|{f_chk}|{f_res}|{f_dt}|{f_tst}|{f_bug}|")

        blocks.append("\n".join(test_lines))

        return "\n\n".join(blocks) + "\n"

    @staticmethod
    def save_document(doc: TestSpecDocument) -> None:
        """
        TestSpecDocument を元のファイルパスへUTF-8で安全に上書き保存する

        @param doc 保存対象のテスト仕様書データモデル
        """
        # 再生成したMarkdownテキスト
        md_text = MarkdownParserWriter.to_markdown(doc)
        # ファイルへUTF-8で書き込む
        doc.file_path.write_text(md_text, encoding="utf-8")
