"""
単体テスト仕様書（MD）の内部データ構造（情報・改訂履歴・開発内容・8列テスト項目・3段階省略継承・枝番・集計）を定義するモデルモジュール
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Tuple
import re


@dataclass
class HistoryEntry:
    """
    「2. 改訂履歴」の1行分を表すデータクラス
    """
    # 改訂日（YYYY-MM-DD）
    date: str = ""
    # 改訂者名
    author: str = ""
    # 改訂内容の説明
    description: str = ""


@dataclass
class DevSectionBox:
    """
    「3. 開発内容・情報」の小見出し（###）ごとの1ボックスを表すデータクラス
    """
    # 小見出しタイトル（例: "1. 開発背景・目的"）
    heading: str = ""
    # ボックス内のMarkdown本文テキスト
    body_markdown: str = ""


@dataclass
class EffectiveProcedure:
    """
    省略解決後の有効なテスト手順（前提・操作）と継承状態を保持するデータクラス
    """
    # 有効な前提テキスト（- **前提**：... の行を含む塊、なければ空文字）
    premise: str = ""
    # 有効な操作テキスト（- **操作**：... の行を含む塊、またはラベルなし本文）
    action: str = ""
    # 前提と操作を結合した完全なテスト手順テキスト
    full_text: str = ""
    # テスト手順セル全体が空欄で直前手順を引き継いでいる場合 True
    is_full_inherited: bool = False
    # 前提のみ省略され - **操作**：... だけが記載されている場合 True
    is_premise_inherited: bool = False


def parse_procedure_parts(procedure_text: str) -> Tuple[str, str, bool, bool]:
    """
    テスト手順テキストから「前提ブロック」と「操作ブロック」を分解抽出する

    @param procedure_text テスト手順セルの生テキスト
    @return Tuple[str, str, bool, bool] (前提ブロック, 操作ブロック, 前提を含むか, 操作を含むか)
    """
    # 前後の空白を除去した文字列
    cleaned = procedure_text.strip()
    if not cleaned:
        return "", "", False, False

    # 各行を走査し、前提セクションと操作セクションの行リストへ振り分ける
    premise_lines: List[str] = []
    action_lines: List[str] = []
    other_lines: List[str] = []
    current_slot = ""

    # ラベル判定用の正規表現（"- **前提**：" または "**前提**：" 等に対応）
    premise_pattern = re.compile(r"^\s*(?:[-*]\s*)?\*\*前提\*\*[：:]")
    action_pattern = re.compile(r"^\s*(?:[-*]\s*)?\*\*操作\*\*[：:]")

    for line in cleaned.split("\n"):
        if premise_pattern.match(line):
            current_slot = "premise"
            premise_lines.append(line)
        elif action_pattern.match(line):
            current_slot = "action"
            action_lines.append(line)
        elif current_slot == "premise":
            premise_lines.append(line)
        elif current_slot == "action":
            action_lines.append(line)
        else:
            other_lines.append(line)

    has_premise = len(premise_lines) > 0
    has_action = len(action_lines) > 0

    premise_block = "\n".join(premise_lines).strip()
    action_block = "\n".join(action_lines).strip()

    # ラベルが付いていない自由記述テキストが存在する場合は操作側（汎用手順）として扱う
    if not has_premise and not has_action and other_lines:
        action_block = "\n".join(other_lines).strip()
    elif other_lines:
        prefix = "\n".join(other_lines).strip()
        if has_premise:
            premise_block = f"{prefix}\n{premise_block}".strip()
        else:
            action_block = f"{prefix}\n{action_block}".strip()

    return premise_block, action_block, has_premise, has_action


def compose_procedure_text(premise_block: str, action_block: str) -> str:
    """
    前提ブロックと操作ブロックを自然な改行区切りで1つのテスト手順テキストに結合する

    @param premise_block 前提ブロック文字列
    @param action_block 操作ブロック文字列
    @return str 結合後のテスト手順テキスト
    """
    # 空でないブロックだけを順番に並べる
    parts: List[str] = []
    if premise_block.strip():
        parts.append(premise_block.strip())
    if action_block.strip():
        parts.append(action_block.strip())
    return "\n".join(parts)


def strip_procedure_label(block_text: str) -> str:
    """
    「- **前提**：」や「- **操作**：」の装飾ラベルを除去し、ガイド表示用の簡潔な本文を返す

    @param block_text ラベル付きのブロック文字列
    @return str ラベル除去後の文字列
    """
    cleaned = block_text.strip()
    if not cleaned:
        return ""
    return re.sub(r"^\s*(?:[-*]\s*)?\*\*(?:前提|操作)\*\*[：:]\s*", "", cleaned, count=1).strip()


@dataclass
class TestItemRow:
    """
    「4. テスト項目」の1行分を表すデータクラス（新8列構造・不要マーク・枝番再テスト対応）
    """
    # 項目番号文字列（例: "1", "-5"［不要時］, "10-2"［再テスト枝番］）
    no_str: str = "1"
    # 大項目（テスト大内容 ※2行目以降の省略時は空文字）
    major_category: str = ""
    # テスト手順（前提・操作 ※直前と同一なら空欄、前提のみ同一なら操作のみ記載）
    test_procedure: str = ""
    # 確認項目（期待状態 ※必要に応じ空行＋「※〜」意図補足を含む）
    check_item: str = ""
    # 判定（"" | "○" | "×" | "△"）
    result: str = ""
    # テスト実施日（YYYY-MM-DD）
    test_date: str = ""
    # テスト実施者名
    tester: str = ""
    # 障害内容（× または △ の場合に記載）
    bug_detail: str = ""

    @property
    def is_excluded(self) -> bool:
        """
        このテスト項目が「不要（取り消し）」状態かどうかを判定する

        @return bool Noが「-」で始まっている場合はTrue
        """
        return self.no_str.strip().startswith("-")

    @property
    def clean_no(self) -> str:
        """
        不要プレフィックス「-」を除いた純粋な番号文字列（例: "5", "10-2"）を返す

        @return str 先頭の「-」を除去した番号文字列
        """
        # 先頭のハイフンと空白を除去した文字列
        stripped = self.no_str.strip().lstrip("-").strip()
        return stripped if stripped else "1"

    @property
    def base_no_int(self) -> int:
        """
        枝番（10-2等）や不要マーク（-10等）から親の整数番号（10）を取得する

        @return int 親項目の整数番号（解析不能時は0）
        """
        # ハイフン区切りの先頭トークン
        first_part = self.clean_no.split("-")[0]
        if first_part.isdigit():
            return int(first_part)
        return 0

    @property
    def branch_index(self) -> int:
        """
        枝番のインデックスを取得する（通常行は1、「10-2」は2、「10-3」は3）

        @return int 枝番数値（枝番なしの場合は1）
        """
        # ハイフンで分割したパーツ配列
        parts = self.clean_no.split("-")
        if len(parts) >= 2 and parts[1].isdigit():
            return int(parts[1])
        return 1

    @property
    def is_branch_row(self) -> bool:
        """
        この行が再テスト用の枝番行（例: 10-2）かどうかを判定する

        @return bool 枝番行であればTrue
        """
        return self.branch_index >= 2

    def set_excluded(self, excluded: bool) -> None:
        """
        不要（取り消し）状態を切り替え、No文字列の先頭「-」を付与または解除する

        @param excluded Trueなら不要マーク「-」を付与、Falseなら解除
        """
        # 純粋な番号部分
        pure = self.clean_no
        if excluded:
            self.no_str = f"-{pure}"
        else:
            self.no_str = pure


@dataclass
class TestSpecDocument:
    """
    単体テスト仕様書（.md）1ファイル全体の構造を保持するデータクラス
    """
    # 読み込んだファイルのパス
    file_path: Path
    # YAMLフロントマターの生テキスト（--- を除く中身）
    frontmatter_raw: str = ""
    # H1 タイトル（# 〇〇 単体テスト仕様書）
    title: str = ""
    # 「1. 情報」テーブルのキー・バリューペア配列（順序保持）
    info_items: List[Tuple[str, str]] = field(default_factory=list)
    # 「2. 改訂履歴」のリスト
    history_items: List[HistoryEntry] = field(default_factory=list)
    # 「3. 開発内容・情報」の小見出しBoxリスト
    dev_boxes: List[DevSectionBox] = field(default_factory=list)
    # 「4. テスト項目」の行リスト
    test_rows: List[TestItemRow] = field(default_factory=list)
    # 読み込み元のテーブル形式（"v2_8col" | "v1_7col"）
    source_format: str = "v2_8col"

    def get_info_value(self, key_keyword: str, default: str = "") -> str:
        """
        「1. 情報」から指定キーワードを含む項目の値を取得する

        @param key_keyword 検索する項目名（例: "システム名称", "開発論理名"）
        @param default 見つからない場合の既定値
        @return str 項目の値
        """
        # 情報リストを走査してキーが一致するものを返す
        for k, v in self.info_items:
            if key_keyword in k:
                return v
        return default

    def get_parent_row_indices_with_branches(self) -> set[int]:
        """
        下に再テスト枝番行（10-2等）が存在するため「過去ログ」扱いとなる行のインデックス集合を返す

        @return set[int] より新しい枝番行が存在する旧行のインデックス集合
        """
        # ==================================================
        # 1. 親番号ごとの最大枝番インデックスの特定
        # ==================================================
        # 親番号（base_no_int）ごとの最大 branch_index を記録する辞書
        max_branch_by_base: Dict[int, int] = {}
        for row in self.test_rows:
            if row.is_excluded:
                continue
            b_no = row.base_no_int
            if b_no > 0:
                current_max = max_branch_by_base.get(b_no, 0)
                if row.branch_index > current_max:
                    max_branch_by_base[b_no] = row.branch_index

        # ==================================================
        # 2. 最新枝番ではない旧行（親行）のインデックス抽出
        # ==================================================
        # 最新枝番より小さい branch_index を持つ行インデックスの集合
        superseded_indices: set[int] = set()
        for idx, row in enumerate(self.test_rows):
            if row.is_excluded:
                continue
            b_no = row.base_no_int
            if b_no > 0 and row.branch_index < max_branch_by_base.get(b_no, 1):
                superseded_indices.add(idx)

        return superseded_indices

    def resolve_effective_major_categories(self) -> List[Tuple[str, bool]]:
        """
        各テスト項目行について、（表示用の大項目名, 省略行かどうか）のリストを計算する

        @return List[Tuple[str, bool]] (大項目名, 2行目以降の省略ガイド表示ならTrue)
        """
        # 結果リスト
        resolved: List[Tuple[str, bool]] = []
        # 直近の非空の大項目名
        last_major = ""

        # 先頭行から順番に大項目を継承解決する
        for row in self.test_rows:
            current = row.major_category.strip()
            if current:
                # 不要行でなければ後続の継承元として記録し、不要行でも現在のグループ名を維持する
                if not row.is_excluded:
                    last_major = current
                elif not last_major:
                    last_major = current
                resolved.append((current, False))
            else:
                resolved.append((last_major, True))

        return resolved

    def resolve_effective_procedures(self) -> List[EffectiveProcedure]:
        """
        各テスト項目行について、3段階の省略（完全省略・前提のみ省略）を解決した有効なテスト手順リストを返す
        ※不要マーク（-）が付いた行の記載はスキップし、直前の有効行から引き継ぐ

        @return List[EffectiveProcedure] 各行の解決済みテスト手順情報
        """
        # ==================================================
        # 1. 有効な前提・操作の履歴を保持しつつ順次解決する
        # ==================================================
        # 解決結果リスト
        resolved: List[EffectiveProcedure] = []
        # 直近の有効行における前提ブロック・操作ブロック・完全手順
        last_premise = ""
        last_action = ""
        last_full = ""

        for row in self.test_rows:
            raw_proc = row.test_procedure.strip()

            # 不要（-）行は自身の継承状態を算出するが、後続有効行の継承元（last_*）は上書きしない
            if row.is_excluded:
                if not raw_proc:
                    resolved.append(
                        EffectiveProcedure(
                            premise=last_premise,
                            action=last_action,
                            full_text=last_full,
                            is_full_inherited=True,
                            is_premise_inherited=False,
                        )
                    )
                else:
                    prem, act, has_prem, has_act = parse_procedure_parts(raw_proc)
                    if has_act and not has_prem:
                        resolved.append(
                            EffectiveProcedure(
                                premise=last_premise,
                                action=act,
                                full_text=compose_procedure_text(last_premise, act),
                                is_full_inherited=False,
                                is_premise_inherited=True,
                            )
                        )
                    else:
                        resolved.append(
                            EffectiveProcedure(
                                premise=prem,
                                action=act,
                                full_text=raw_proc,
                                is_full_inherited=False,
                                is_premise_inherited=False,
                            )
                        )
                continue

            # 有効行でテスト手順が完全省略（空欄）されている場合
            if not raw_proc:
                resolved.append(
                    EffectiveProcedure(
                        premise=last_premise,
                        action=last_action,
                        full_text=last_full,
                        is_full_inherited=True,
                        is_premise_inherited=False,
                    )
                )
                continue

            # 前提・操作ブロックを解析して継承状態を判定する
            prem, act, has_prem, has_act = parse_procedure_parts(raw_proc)

            # 操作のみ記載され前提が省略されている場合は、直近の前提と合成して履歴を更新する
            if has_act and not has_prem:
                combined = compose_procedure_text(last_premise, act)
                last_action = act
                last_full = combined
                resolved.append(
                    EffectiveProcedure(
                        premise=last_premise,
                        action=act,
                        full_text=combined,
                        is_full_inherited=False,
                        is_premise_inherited=True,
                    )
                )
                continue

            # 新規に前提・操作（または汎用手順）が記載されている場合は履歴を更新する
            last_premise = prem
            last_action = act
            last_full = raw_proc
            resolved.append(
                EffectiveProcedure(
                    premise=prem,
                    action=act,
                    full_text=raw_proc,
                    is_full_inherited=False,
                    is_premise_inherited=False,
                )
            )

        return resolved

    def promote_inherited_fields_before_delete(self, row_idx: int) -> None:
        """
        指定行を削除する直前に、後続の省略行が保持していた親の大項目・テスト手順を引き継いでデータ欠損を防ぐ

        @param row_idx これから削除される行インデックス
        """
        if not (0 <= row_idx < len(self.test_rows)):
            return

        # ==================================================
        # 1. 削除前の継承解決結果とターゲット行の特定
        # ==================================================
        # 削除前に全行の有効な大項目とテスト手順を解決しておく
        eff_majors = self.resolve_effective_major_categories()
        eff_procs = self.resolve_effective_procedures()

        # 削除行以降の最初の有効行（不要行しか続かない場合は直後の行）を継承先とする
        target_idx = -1
        for candidate in range(row_idx + 1, len(self.test_rows)):
            if not self.test_rows[candidate].is_excluded:
                target_idx = candidate
                break
        if target_idx == -1 and row_idx + 1 < len(self.test_rows):
            target_idx = row_idx + 1

        if target_idx == -1:
            return

        target_row = self.test_rows[target_idx]

        # ==================================================
        # 2. 大項目の引き継ぎ（削除行から次の親行までの間に大項目入力がなければ引き継ぐ）
        # ==================================================
        # 削除行とターゲット行の間（ターゲット自身含む）に明示的な大項目が無い場合のみ補完する
        has_explicit_major_until_target = any(
            self.test_rows[i].major_category.strip() != ""
            for i in range(row_idx + 1, target_idx + 1)
        )
        if not has_explicit_major_until_target:
            inherited_major = eff_majors[target_idx][0].strip()
            if inherited_major:
                target_row.major_category = inherited_major

        # ==================================================
        # 3. テスト手順の引き継ぎ（完全省略 / 前提のみ省略の両方に対応）
        # ==================================================
        # 削除行とターゲット行の間の有効行で新規手順が定義されていない場合のみ引き継ぐ
        target_proc = eff_procs[target_idx]
        if target_proc.is_full_inherited:
            if target_proc.full_text.strip():
                target_row.test_procedure = target_proc.full_text.strip()
        elif target_proc.is_premise_inherited:
            # 削除行からターゲット行の間に前提の明示が無い場合は合成した完全手順へ昇格する
            if target_proc.premise.strip():
                target_row.test_procedure = target_proc.full_text.strip()

    def renumber_rows(self) -> None:
        """
        行の追加・削除後に、不要マーク（-）と枝番構造（10-2等）を維持したまま親番号を1から綺麗に振り直す
        """
        # ==================================================
        # 1. 親行・枝番行のグループ化と新番号の採番
        # ==================================================
        # 新しい親番号カウンタ
        next_base_no = 0
        # 現在の親グループが元々持っていた親番号（同じグループの枝番かを厳密判定するため）
        current_group_old_base = -1
        # 現在の親番号グループ内での枝番カウンタ
        branch_counter = 1

        # 全行を走査して番号を更新する
        for row in self.test_rows:
            is_excl = row.is_excluded
            old_base = row.base_no_int
            is_branch = row.is_branch_row

            # 枝番行であり、かつ元の親番号が直前の親グループと一致する場合のみ枝番としてぶら下げる
            if is_branch and next_base_no > 0 and old_base == current_group_old_base:
                branch_counter += 1
                new_pure_no = f"{next_base_no}-{branch_counter}"
            else:
                # 新しい親項目として番号を1進める（親が消えて孤立した枝番も親へ昇格する）
                next_base_no += 1
                current_group_old_base = old_base
                branch_counter = 1
                new_pure_no = str(next_base_no)

            # 不要マーク（-）の有無を反映して no_str を更新する
            row.no_str = f"-{new_pure_no}" if is_excl else new_pure_no

    def get_summary_counts(self) -> Dict[str, int]:
        """
        進捗カウンター用の集計値（対象総数、消化数、○、×、△、未実施、不要）を計算する
        ※枝番（10-2等）が存在する場合は、最新の枝番行のステータスのみを有効としてカウントする

        @return Dict[str, int] 各ステータスの件数辞書
        """
        # 下に新しい枝番が存在する旧行（過去ログ行）のインデックス集合
        superseded = self.get_parent_row_indices_with_branches()

        # カウンタ変数の初期化
        total_active = 0
        ok_count = 0
        ng_count = 0
        pending_count = 0
        untested_count = 0
        excluded_count = 0

        # 全行を走査して最新有効行のみを集計する
        for idx, row in enumerate(self.test_rows):
            # 不要（取り消し）行の場合
            if row.is_excluded:
                excluded_count += 1
                continue

            # 下に枝番（再テスト行）がある過去ログ行は現在の合否集計から除外する
            if idx in superseded:
                continue

            total_active += 1
            res = row.result.strip()

            # 判定結果ごとにカウントを振り分ける
            if res == "○":
                ok_count += 1
            elif res == "×":
                ng_count += 1
            elif res == "△":
                pending_count += 1
            else:
                untested_count += 1

        # 消化済み件数（○ + × + △）
        done_count = ok_count + ng_count + pending_count

        return {
            "total": total_active,
            "done": done_count,
            "ok": ok_count,
            "ng": ng_count,
            "pending": pending_count,
            "untested": untested_count,
            "excluded": excluded_count,
        }
