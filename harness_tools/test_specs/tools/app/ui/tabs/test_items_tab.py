"""
タブ4「4. テスト項目」（メイン画面）の10列テーブル表示、全文薄字ガイド、高速差分更新、○×△縦並び判定（×/△時自動障害編集）、枝番再テスト、検索、Ctrl+Q/Wショートカットを担うモジュール
"""

from datetime import date
from typing import Callable, List, Set
from PySide6.QtCore import Qt, QEvent, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QShortcut,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QPushButton,
    QFrame,
    QMessageBox,
    QAbstractItemView,
)
from app.core.md_models import EffectiveProcedure, TestSpecDocument, TestItemRow
from app.ui.styles import (
    RichTextFormatter,
    FONT_FAMILY_MAIN,
    COLOR_OK_ROW,
    COLOR_NG_ROW,
    COLOR_BUG_NG_BG,
    COLOR_PENDING_ROW,
    COLOR_BUG_PENDING_BG,
    COLOR_EXCLUDED_BG,
    COLOR_EXCLUDED_TEXT,
    COLOR_TEXT_OK_MUTED,
)
from app.ui.tabs.editor_delegate import MultiLineEditorDelegate
from app.ui.tabs.widgets import CellFrameWidget, RichMarkdownCellWidget, SmoothWheelScroller


# テーブル内のアクション／判定／追加ボタン共通のスタイルシート（1回の適用で高速描画するためテーブルへ一括設定）
TABLE_BUTTONS_QSS = """
QPushButton[btnRole="excl"] {
    background: #FAF8F5; color: #6E655F; border: 1px solid #D6CFC2;
    border-radius: 4px; padding: 0px; font-size: 11px; font-weight: normal;
}
QPushButton[btnRole="excl"]:hover { background: #EFECE6; color: #2C2523; }
QPushButton[btnRole="exclActive"] {
    background: #78716C; color: #FFFFFF; border: none;
    border-radius: 4px; padding: 0px; font-size: 11px; font-weight: bold;
}
QPushButton[btnRole="exclActive"]:hover { background: #57534E; }
QPushButton[btnRole="del"] {
    color: #B91C1C; background: #FFF5F5; border: 1px solid #FCA5A5;
    border-radius: 4px; padding: 0px; font-weight: bold; font-size: 12px;
}
QPushButton[btnRole="del"]:hover { background: #FEE2E2; }
QPushButton[btnRole="add"] {
    background: #FFFFFF; color: #D96B43; border: 1px solid #F4A261;
    border-radius: 5px; padding: 0px; font-weight: bold; font-size: 13px;
}
QPushButton[btnRole="add"]:hover { background: #FDECE6; }
QPushButton[btnRole="retest"] {
    background: #FEF3C7; color: #B45309; border: 1px solid #FCD34D;
    border-radius: 5px; padding: 0px; font-size: 12px; font-weight: normal;
}
QPushButton[btnRole="retest"]:hover { background: #FDE68A; }

QPushButton[btnRole="judge_ok"] {
    background-color: #EDF7F2; color: #1F7A54; border: 1px solid #A7F3D0;
    border-radius: 5px; padding: 0px; font-weight: bold; font-size: 12px;
}
QPushButton[btnRole="judge_ok"]:hover { background-color: #1F7A54; color: #FFFFFF; }
QPushButton[btnRole="judge_ok"][selected="true"] {
    background-color: #1F7A54; color: #FFFFFF; border: 2px solid #155E3F; font-size: 13px;
}

QPushButton[btnRole="judge_ng"] {
    background-color: #FFF1F2; color: #BE123C; border: 1px solid #FDA4AF;
    border-radius: 5px; padding: 0px; font-weight: bold; font-size: 12px;
}
QPushButton[btnRole="judge_ng"]:hover { background-color: #DC2626; color: #FFFFFF; }
QPushButton[btnRole="judge_ng"][selected="true"] {
    background-color: #DC2626; color: #FFFFFF; border: 2px solid #991B1B; font-size: 13px;
}

QPushButton[btnRole="judge_pending"] {
    background-color: #FFFBEB; color: #B45309; border: 1px solid #FDE68A;
    border-radius: 5px; padding: 0px; font-weight: bold; font-size: 12px;
}
QPushButton[btnRole="judge_pending"]:hover { background-color: #D97706; color: #FFFFFF; }
QPushButton[btnRole="judge_pending"][selected="true"] {
    background-color: #D97706; color: #FFFFFF; border: 2px solid #B45309; font-size: 13px;
}
"""


class TestItemsTab(QWidget):
    """
    「4. テスト項目」テーブルの表示・判定操作・ショートカット・フィルタ・再テスト枝番生成を担うメインタブウィジェット
    """

    # データ変更時に自動保存と進捗更新を要求するシグナル
    data_changed = Signal()
    # クリップボードコピー完了時等にトーストメッセージを通知するシグナル
    status_message = Signal(str)

    # テーブル列インデックス定数（新8列＋削除/不要列＋追加/再テスト列の全10列構成）
    COL_ACTION = 0
    COL_NO = 1
    COL_MAJOR = 2
    COL_PROCEDURE = 3
    COL_CHECK = 4
    COL_JUDGE = 5
    COL_DATE = 6
    COL_TESTER = 7
    COL_BUG = 8
    COL_ADD = 9
    # 省略された大項目セルだけ左にパディングを付けるためのカスタムロール
    ROLE_MAJOR_INDENT = Qt.ItemDataRole.UserRole + 1

    def __init__(
        self,
        get_current_tester_fn: Callable[[], str],
        get_auto_advance_fn: Callable[[], bool],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        # 上部ヘッダのテスト者名を取得するコールバック
        self._get_tester = get_current_tester_fn
        # Ctrl+Q押下時に自動で次行へ進む設定を取得するコールバック
        self._get_auto_advance = get_auto_advance_fn
        # バインドされているテスト仕様書モデル
        self.doc: TestSpecDocument | None = None
        # 現在の表示フィルタ（"all" | "untested" | "ng_only"）
        self.current_filter: str = "all"
        # 内部テーブル更新中フラグ
        self._is_updating = False
        # Ctrl+F の検索文字列（空ならハイライトなし）
        self._search_query = ""
        # 検索にヒットした行インデックス
        self._search_hits: List[int] = []
        # いま表示しているヒットの位置（-1 は未選択）
        self._search_hit_pos = -1
        # 前回選択枠を描画していた行インデックス（差分更新用）
        self._last_selected_row: int = -1

        self._build_ui()
        self._setup_shortcuts()

    def _build_ui(self) -> None:
        """
        操作ツールバー（フィルタ・一括操作）とテスト項目テーブルを構築する
        """
        # ==================================================
        # 1. 上部サブツールバー
        # ==================================================
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.btn_filter_all = QPushButton("すべて")
        self.btn_filter_untested = QPushButton("未実施のみ")
        self.btn_filter_ng = QPushButton("×・△のみ")

        self.btn_filter_all.clicked.connect(lambda: self.set_filter("all"))
        self.btn_filter_untested.clicked.connect(lambda: self.set_filter("untested"))
        self.btn_filter_ng.clicked.connect(lambda: self.set_filter("ng_only"))

        bar.addWidget(self.btn_filter_all)
        bar.addWidget(self.btn_filter_untested)
        bar.addWidget(self.btn_filter_ng)

        # 区切り線
        sep1 = QFrame()
        sep1.setFrameShape(QFrame.Shape.VLine)
        sep1.setStyleSheet("color: #E0D9CC;")
        bar.addWidget(sep1)

        # ボタンが横いっぱいに広がらないよう中央にスペーサーを配置する
        bar.addStretch()

        # 未実施を一括○ボタン
        btn_bulk_ok = QPushButton("✔ 未実施をすべて○")
        btn_bulk_ok.clicked.connect(self._on_bulk_mark_untested_ok)
        bar.addWidget(btn_bulk_ok)

        # 全クリアボタン
        btn_clear_all = QPushButton("クリア")
        btn_clear_all.clicked.connect(self._on_bulk_clear_all)
        bar.addWidget(btn_clear_all)

        # 末尾への新規行追加ボタン
        btn_add_bottom = QPushButton("＋ 末尾に行追加")
        btn_add_bottom.setObjectName("PrimaryButton")
        btn_add_bottom.clicked.connect(self._on_add_row_bottom)
        bar.addWidget(btn_add_bottom)

        layout.addLayout(bar)

        # ==================================================
        # 2. Ctrl+F 検索バー（初期は非表示）
        # ==================================================
        self.search_frame = QFrame(self)
        self.search_frame.setVisible(False)
        self.search_frame.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border: 1px solid #E0D9CC; border-radius: 8px; }"
        )
        search_lay = QHBoxLayout(self.search_frame)
        search_lay.setContentsMargins(10, 6, 10, 6)
        search_lay.setSpacing(8)

        search_caption = QLabel("検索")
        search_caption.setStyleSheet("color: #6E655F; font-weight: bold; border: none;")
        search_lay.addWidget(search_caption)

        # テスト手順・確認項目本文を部分一致で探す入力欄
        self.search_edit = QLineEdit(self.search_frame)
        self.search_edit.setPlaceholderText("テスト手順・確認項目を検索")
        self.search_edit.textChanged.connect(self._on_search_text_changed)
        self.search_edit.returnPressed.connect(self._search_next)
        self.search_edit.installEventFilter(self)
        search_lay.addWidget(self.search_edit, stretch=1)

        # ヒット件数（例: 2 / 5）
        self.search_count_label = QLabel("")
        self.search_count_label.setStyleSheet("color: #6E655F; border: none; min-width: 64px;")
        search_lay.addWidget(self.search_count_label)

        btn_prev = QPushButton("前")
        btn_prev.setFixedWidth(48)
        btn_prev.clicked.connect(self._search_prev)
        search_lay.addWidget(btn_prev)

        btn_next = QPushButton("次")
        btn_next.setFixedWidth(48)
        btn_next.clicked.connect(self._search_next)
        search_lay.addWidget(btn_next)

        btn_close_search = QPushButton("×")
        btn_close_search.setFixedWidth(36)
        btn_close_search.clicked.connect(self._close_search)
        search_lay.addWidget(btn_close_search)

        layout.addWidget(self.search_frame)

        # ==================================================
        # 3. テスト項目メインテーブル（10列）の構築
        # ==================================================
        self.table = QTableWidget(0, 10, self)
        self.table.setStyleSheet(TABLE_BUTTONS_QSS)
        self.table.setHorizontalHeaderLabels(
            [
                "削除/不要",
                "No",
                "大項目",
                "テスト手順（前提・操作）",
                "確認項目",
                "判定",
                "テスト日",
                "テスト者",
                "障害内容",
                "追加/\n再テスト",
            ]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.DoubleClicked)
        self.table.setWordWrap(True)

        # 行高は本文の実測で決める。上限で切らないよう最大セクション高も外す
        vheader = self.table.verticalHeader()
        vheader.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        vheader.setMinimumSectionSize(86)
        vheader.setMaximumSectionSize(16777215)

        # ホイールは1行飛ばしにせず、短い距離をアニメーションで滑らせる
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.verticalScrollBar().setSingleStep(24)
        self._smooth_wheel = SmoothWheelScroller(self.table.verticalScrollBar(), self.table)

        # ダブルクリックマルチライン編集デリゲートを通常セル列へ適用する
        self.editor_delegate = MultiLineEditorDelegate(self.table)
        self.table.setItemDelegate(self.editor_delegate)

        # ヘッダ設定（「追加/\n再テスト」の2行表示が綺麗に収まる高さを確保する）
        header = self.table.horizontalHeader()
        header.setMinimumHeight(44)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setSectionResizeMode(self.COL_ACTION, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(self.COL_NO, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(self.COL_MAJOR, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(self.COL_PROCEDURE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(self.COL_CHECK, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(self.COL_JUDGE, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(self.COL_DATE, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(self.COL_TESTER, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(self.COL_BUG, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(self.COL_ADD, QHeaderView.ResizeMode.Fixed)

        self.table.setColumnWidth(self.COL_ACTION, 64)
        self.table.setColumnWidth(self.COL_NO, 54)
        self.table.setColumnWidth(self.COL_MAJOR, 175)
        self.table.setColumnWidth(self.COL_JUDGE, 58)
        self.table.setColumnWidth(self.COL_DATE, 96)
        self.table.setColumnWidth(self.COL_TESTER, 92)
        self.table.setColumnWidth(self.COL_BUG, 220)
        self.table.setColumnWidth(self.COL_ADD, 78)

        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self._on_table_selection_changed)
        header.sectionResized.connect(self._schedule_row_height_recalc)
        layout.addWidget(self.table, stretch=1)

        # 列幅が変わったあと、折り返しに合わせて行高を取り直すタイマー
        self._height_timer = QTimer(self)
        self._height_timer.setSingleShot(True)
        self._height_timer.timeout.connect(self._recalculate_all_row_heights)

        self._update_filter_buttons_style()

    def _setup_shortcuts(self) -> None:
        """
        選択行に対する Ctrl+Q（テストOK）、Ctrl+W（テストNG＆障害内容フォーカス）、Ctrl+F（検索）ショートカットを登録する
        """
        # Ctrl+Q ショートカット（選択行を○にする）
        self.shortcut_ok = QShortcut(QKeySequence("Ctrl+Q"), self)
        self.shortcut_ok.setContext(Qt.ShortcutContext.WindowShortcut)
        self.shortcut_ok.activated.connect(self._on_shortcut_ok)

        # Ctrl+W ショートカット（選択行を×にして障害内容欄を編集開始する）
        self.shortcut_ng = QShortcut(QKeySequence("Ctrl+W"), self)
        self.shortcut_ng.setContext(Qt.ShortcutContext.WindowShortcut)
        self.shortcut_ng.activated.connect(self._on_shortcut_ng)

        # Ctrl+F ショートカット（文字列検索バーを開く）
        self.shortcut_find = QShortcut(QKeySequence("Ctrl+F"), self)
        self.shortcut_find.setContext(Qt.ShortcutContext.WindowShortcut)
        self.shortcut_find.activated.connect(self._open_search)

    def _find_row_index(self, row_model: TestItemRow) -> int:
        """
        行データモデルのオブジェクト参照から現在のテーブル行インデックスを安全に逆引きする

        @param row_model 対象の TestItemRow インスタンス
        @return int 現在の行インデックス（見つからない場合は -1）
        """
        if self.doc is None:
            return -1
        for idx, r in enumerate(self.doc.test_rows):
            if r is row_model:
                return idx
        return -1

    def _select_row_by_model(self, row_model: TestItemRow) -> None:
        """
        指定された行モデルに対応するテーブル行を選択状態にする

        @param row_model 対象の TestItemRow インスタンス
        """
        idx = self._find_row_index(row_model)
        if idx >= 0:
            self.table.selectRow(idx)

    def load_document(self, doc: TestSpecDocument) -> None:
        """
        TestSpecDocument のテスト項目リストをテーブルに描画する

        @param doc 読み込んだテスト仕様書モデル
        """
        self.doc = doc
        self.refresh_table()
        QTimer.singleShot(0, self._recalculate_all_row_heights)

    def showEvent(self, event) -> None:
        """
        タブが表示されたタイミングで、実際の列幅に合わせて行高を取り直す
        """
        super().showEvent(event)
        QTimer.singleShot(0, self._recalculate_all_row_heights)

    def _schedule_row_height_recalc(self, *_args) -> None:
        """
        列幅変更の直後に行高の再計算を予約する
        """
        if hasattr(self, "_height_timer"):
            self._height_timer.start(40)

    def _usable_column_width(self, column: int, fallback: int) -> int:
        """
        折り返し計算に使う列の内側幅を返す

        @param column 対象列インデックス
        @param fallback まだレイアウト前で幅が取れないときの仮定幅
        @return int テキストを流し込む幅（ピクセル）
        """
        width = self.table.columnWidth(column)

        # レイアウト前は幅が極端に狭いので、見切れない側（狭め）に倒した仮定幅を使う
        if width < 80:
            width = fallback
        return max(80, width - 24)

    def _measure_text_block_height(self, text: str, text_width: int, use_html: bool) -> int:
        """
        指定幅で折り返したときのテキストブロック高さを実測する（上限なし）

        @param text 測る文字列（use_html が True なら HTML）
        @param text_width 折り返し幅
        @param use_html HTMLとして測るかどうか
        @return int 高さ（ピクセル）
        """
        if not text.strip():
            return 0

        doc = QTextDocument()
        doc.setDefaultFont(QFont(FONT_FAMILY_MAIN, 10))
        wrap = doc.defaultTextOption()
        wrap.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(wrap)

        # テスト手順・確認項目はHTML、障害内容や大項目はプレーンテキストとして流し込む
        if use_html:
            doc.setHtml(text)
        else:
            doc.setPlainText(text)
        doc.setTextWidth(float(text_width))
        return int(doc.size().height()) + 8

    def _calc_row_height(
        self,
        row_model: TestItemRow,
        eff_proc: EffectiveProcedure,
        is_superseded: bool = False,
    ) -> int:
        """
        テスト手順・確認項目・障害内容・大項目を実幅で折り返して測り、見切れない行高さを返す

        @param row_model テスト項目行データモデル
        @param eff_proc 継承解決済みテスト手順
        @param is_superseded 過去ログ親行かどうか
        @return int 行の高さ（ピクセル）
        """
        # 縦並びの○×△ボタン3つが収まる最小高さ
        min_height = 92
        is_ok = (row_model.result == "○") and (not row_model.is_excluded) and (not is_superseded)

        # テスト手順列（省略ガイド全文表示含む）の実測高さ
        proc_html, _ = RichTextFormatter.render_procedure_cell_html(
            raw_text=row_model.test_procedure,
            inherited_premise=eff_proc.premise,
            inherited_action=eff_proc.action,
            is_full_inherited=eff_proc.is_full_inherited,
            is_premise_inherited=eff_proc.is_premise_inherited,
            is_excluded=row_model.is_excluded,
            is_superseded=is_superseded,
            is_ok=is_ok,
            highlight_query=self._search_query,
        )
        proc_h = self._measure_text_block_height(
            proc_html, self._usable_column_width(self.COL_PROCEDURE, 300), True
        )

        # 確認項目列（空行＋※補足行含む）の実測高さ
        check_html, _ = RichTextFormatter.render_test_item_html(
            row_model.check_item,
            is_excluded=row_model.is_excluded,
            is_superseded=is_superseded,
            is_ok=is_ok,
            highlight_query=self._search_query,
        )
        check_h = self._measure_text_block_height(
            check_html, self._usable_column_width(self.COL_CHECK, 300), True
        )

        # 障害内容と大項目も、それぞれの列幅で折り返して測る
        bug_h = self._measure_text_block_height(
            row_model.bug_detail, self._usable_column_width(self.COL_BUG, 200), False
        )
        major_h = self._measure_text_block_height(
            row_model.major_category, self._usable_column_width(self.COL_MAJOR, 150), False
        )

        # セル上下の余白を足す（長い本文もすべて表示するため上限は設けない）
        return max(min_height, proc_h + 20, check_h + 20, bug_h + 18, major_h + 18)

    def _recalculate_all_row_heights(self) -> None:
        """
        全文を描き直さず、今の列幅で全行の高さを取り直す
        """
        if self.doc is None or self._is_updating:
            return

        eff_procs = self.doc.resolve_effective_procedures()
        superseded = self.doc.get_parent_row_indices_with_branches()
        for r_idx, row_model in enumerate(self.doc.test_rows):
            self.table.setRowHeight(
                r_idx,
                self._calc_row_height(row_model, eff_procs[r_idx], r_idx in superseded),
            )

    def refresh_table(self, keep_row_index: int | None = None) -> None:
        """
        初期ロードや一括変更時にテーブル全行を構築・描画する

        @param keep_row_index 再描画後に選択状態を維持する行インデックス
        """
        if self.doc is None:
            return

        # 現在のスクロール位置と選択行を退避する
        v_scroll_val = self.table.verticalScrollBar().value()
        if keep_row_index is None:
            keep_row_index = self.table.currentRow()

        self._is_updating = True
        self.table.setUpdatesEnabled(False)

        rows = self.doc.test_rows
        self._last_selected_row = -1
        self.table.setRowCount(len(rows))

        # 大項目およびテスト手順の省略継承と、過去ログ親行のインデックス集合を解決する
        effective_majors = self.doc.resolve_effective_major_categories()
        effective_procs = self.doc.resolve_effective_procedures()
        superseded_indices = self.doc.get_parent_row_indices_with_branches()

        # 各行のウィジェットとアイテムを生成して配置する
        for r_idx, row_model in enumerate(rows):
            eff_major, is_inherited = effective_majors[r_idx]
            eff_proc = effective_procs[r_idx]
            is_superseded = r_idx in superseded_indices
            self._populate_single_row(r_idx, row_model, eff_major, is_inherited, eff_proc, is_superseded)
            self.table.setRowHeight(r_idx, self._calc_row_height(row_model, eff_proc, is_superseded))

        self._apply_row_visibility_filter(superseded_indices)
        self.table.setUpdatesEnabled(True)
        self._is_updating = False

        # 選択行とスクロール位置を復元し、全列ウィジェットの選択枠状態を同期する
        if keep_row_index is not None and 0 <= keep_row_index < self.table.rowCount():
            self.table.selectRow(keep_row_index)
        self._sync_all_row_selection_widgets()
        self.table.verticalScrollBar().setValue(v_scroll_val)

    def _is_row_selected(self, r_idx: int) -> bool:
        """
        指定行が現在テーブル上で選択中かどうかを返す

        @param r_idx 判定対象の行インデックス
        @return bool 選択中であればTrue
        """
        sel_model = self.table.selectionModel()
        if sel_model is None:
            return False
        return sel_model.isRowSelected(r_idx, self.table.rootIndex())

    def _set_row_widgets_selected(self, r_idx: int, selected: bool) -> None:
        """
        指定行に配置されている全cellWidgetへ選択状態を反映する

        @param r_idx 対象行インデックス
        @param selected 選択中ならTrue
        """
        if not (0 <= r_idx < self.table.rowCount()):
            return
        for col in (self.COL_ACTION, self.COL_PROCEDURE, self.COL_CHECK, self.COL_JUDGE, self.COL_ADD):
            w = self.table.cellWidget(r_idx, col)
            if isinstance(w, (CellFrameWidget, RichMarkdownCellWidget)):
                w.set_selected(selected)

    def _sync_all_row_selection_widgets(self) -> None:
        """
        テーブル全行のcellWidget選択状態を現在の選択行に合わせて同期する
        """
        curr = self.table.currentRow()
        for r_idx in range(self.table.rowCount()):
            self._set_row_widgets_selected(r_idx, self._is_row_selected(r_idx))
        self._last_selected_row = curr if (curr >= 0 and self._is_row_selected(curr)) else -1

    def _on_table_selection_changed(self) -> None:
        """
        選択行が変わったとき、前回行と今回行の2行だけ選択枠・薄背景を再描画する
        """
        if self._is_updating:
            return
        curr = self.table.currentRow()
        if not self._is_row_selected(curr):
            curr = -1

        if self._last_selected_row >= 0 and self._last_selected_row != curr:
            self._set_row_widgets_selected(self._last_selected_row, False)
        if curr >= 0:
            self._set_row_widgets_selected(curr, True)
        self._last_selected_row = curr

    def _sync_rows_after_structural_change(
        self,
        force_update_indices: Set[int] | None = None,
    ) -> None:
        """
        行追加・削除・再テスト追加・不要切替・手順/大項目編集後に、全ウィジェットを再生成せず
        「実際に変更・影響が出た行だけ」を差分更新する（70行以上でも数ミリ秒で完了させるため）

        @param force_update_indices 必ず行全体を再同期するインデックス集合
        """
        if self.doc is None:
            return

        force_set = force_update_indices or set()
        effective_majors = self.doc.resolve_effective_major_categories()
        effective_procs = self.doc.resolve_effective_procedures()
        superseded_indices = self.doc.get_parent_row_indices_with_branches()

        self._is_updating = True
        self.table.setUpdatesEnabled(False)

        for r_idx, row_model in enumerate(self.doc.test_rows):
            eff_major, is_inherited = effective_majors[r_idx]
            eff_proc = effective_procs[r_idx]
            is_superseded = r_idx in superseded_indices
            is_excl = row_model.is_excluded

            # 1. 変化があるかどうかを高速に判定する
            no_item = self.table.item(r_idx, self.COL_NO)
            maj_item = self.table.item(r_idx, self.COL_MAJOR)
            proc_widget = self.table.cellWidget(r_idx, self.COL_PROCEDURE)

            expected_major_disp = f"↳ {eff_major}" if (is_inherited and eff_major) else row_model.major_category
            major_changed = (
                maj_item is None
                or maj_item.text() != expected_major_disp
                or maj_item.data(Qt.ItemDataRole.UserRole) != row_model.major_category
            )
            proc_changed = (
                not isinstance(proc_widget, RichMarkdownCellWidget)
                or proc_widget.effective_proc != eff_proc
                or proc_widget.raw_text != row_model.test_procedure
                or proc_widget.is_excluded != is_excl
                or proc_widget.is_superseded != is_superseded
            )

            # 継承状態や過去ログ状態が変わった行・明示指定行だけフル更新する
            if (r_idx in force_set) or major_changed or proc_changed:
                self._apply_row_update_internal(
                    r_idx, row_model, eff_major, is_inherited, eff_proc, is_superseded
                )
            elif no_item is not None and no_item.text() != row_model.no_str:
                # 連番だけ繰り上がった・繰り下がった行はNoセル文字列のみ高速書き換えする
                no_item.setText(row_model.no_str)
                no_item.setData(Qt.ItemDataRole.UserRole, row_model.no_str)
                text_qcolor = self._text_color_for_row(row_model, is_excl, is_superseded)
                no_item.setForeground(QColor("#D96B43") if row_model.is_branch_row and not is_excl else text_qcolor)

        self._apply_row_visibility_filter(superseded_indices)
        self.table.setUpdatesEnabled(True)
        self._is_updating = False

    def _apply_row_update_internal(
        self,
        r_idx: int,
        row_model: TestItemRow,
        eff_major: str,
        is_inherited: bool,
        eff_proc: EffectiveProcedure,
        is_superseded: bool,
    ) -> None:
        """
        指定1行のボタン・リッチセル・テキストセル・行高さを最新状態へ更新する（内部共通処理）
        """
        bg_hex = self._get_row_bg_color(row_model, is_superseded)
        bg_qcolor = QColor(bg_hex)
        is_excl = row_model.is_excluded

        cell_font = QFont(FONT_FAMILY_MAIN, 10)
        if is_excl:
            cell_font.setStrikeOut(True)

        text_qcolor = self._text_color_for_row(row_model, is_excl, is_superseded)
        is_ok = (row_model.result == "○") and (not is_excl) and (not is_superseded)

        # 1. 操作列（不要＋削除）・判定列・追加列はボタン状態が変わったときだけ再生成し、同状態なら背景色・選択枠のみ更新する
        btn_state_key = f"{is_excl}|{row_model.result}"
        is_sel = self._is_row_selected(r_idx)
        for col_btn, builder_fn in (
            (self.COL_ACTION, self._set_action_cell_widget),
            (self.COL_JUDGE, self._set_judge_cell_widget),
            (self.COL_ADD, self._set_add_cell_widget),
        ):
            existing_w = self.table.cellWidget(r_idx, col_btn)
            if isinstance(existing_w, CellFrameWidget) and existing_w.property("_btn_state") == btn_state_key:
                existing_w.set_visual_state(bg_hex, is_sel)
            else:
                builder_fn(r_idx, row_model, bg_hex, is_excl)
                new_w = self.table.cellWidget(r_idx, col_btn)
                if new_w is not None:
                    new_w.setProperty("_btn_state", btn_state_key)

        # 2. テスト手順ウィジェットと確認項目ウィジェットを更新する
        proc_widget = self.table.cellWidget(r_idx, self.COL_PROCEDURE)
        if isinstance(proc_widget, RichMarkdownCellWidget):
            proc_widget.update_visual_state(
                raw_text=row_model.test_procedure,
                is_excluded=is_excl,
                is_superseded=is_superseded,
                bg_hex=bg_hex,
                is_ok=is_ok,
                highlight_query=self._search_query,
                effective_proc=eff_proc,
                is_selected=is_sel,
            )

        check_widget = self.table.cellWidget(r_idx, self.COL_CHECK)
        if isinstance(check_widget, RichMarkdownCellWidget):
            check_widget.update_visual_state(
                raw_text=row_model.check_item,
                is_excluded=is_excl,
                is_superseded=is_superseded,
                bg_hex=bg_hex,
                is_ok=is_ok,
                highlight_query=self._search_query,
                is_selected=is_sel,
            )

        for col_bg in (self.COL_PROCEDURE, self.COL_CHECK):
            bg_item = self.table.item(r_idx, col_bg)
            if bg_item is not None:
                bg_item.setBackground(bg_qcolor)

        # 3. No・大項目・テスト日・テスト者・障害内容セルを更新する
        self._update_text_cells_for_row(
            r_idx, row_model, eff_major, is_inherited, is_excl, bg_qcolor, text_qcolor, cell_font
        )
        self.table.setRowHeight(r_idx, self._calc_row_height(row_model, eff_proc, is_superseded))

    def _update_single_row_in_place(self, r_idx: int) -> None:
        """
        判定ボタン（○×△）や確認項目のみの編集時に、テーブル全体を再構築せず該当行のみを高速更新する

        @param r_idx 更新対象の行インデックス
        """
        if self.doc is None or not (0 <= r_idx < len(self.doc.test_rows)):
            return

        self._is_updating = True
        effective_majors = self.doc.resolve_effective_major_categories()
        effective_procs = self.doc.resolve_effective_procedures()
        superseded_indices = self.doc.get_parent_row_indices_with_branches()

        row_model = self.doc.test_rows[r_idx]
        eff_major, is_inherited = effective_majors[r_idx]
        eff_proc = effective_procs[r_idx]
        is_superseded = r_idx in superseded_indices

        self._apply_row_update_internal(
            r_idx, row_model, eff_major, is_inherited, eff_proc, is_superseded
        )
        self._apply_row_visibility_filter(superseded_indices)
        self._is_updating = False

    def _text_color_for_row(
        self,
        row_model: TestItemRow,
        is_excl: bool,
        is_superseded: bool,
    ) -> QColor:
        """
        行の状態に応じた文字色を返す（○の行は本文以外のセルも一段薄くする）

        @param row_model テスト項目行モデル
        @param is_excl 不要行かどうか
        @param is_superseded 過去ログ親行かどうか
        @return QColor セル文字色
        """
        # 不要行と過去ログは一番薄いグレーにする
        if is_excl or is_superseded:
            return QColor(COLOR_EXCLUDED_TEXT)

        # ○が付いた行は完了が分かるよう文字色を落とす（Excel出力側は変えない）
        if row_model.result == "○":
            return QColor(COLOR_TEXT_OK_MUTED)
        return QColor("#2C2523")

    def eventFilter(self, watched, event) -> bool:
        """
        検索欄の Esc で閉じ、Shift+Enter で前のヒットへ移動する

        @param watched イベント発生元
        @param event イベント
        @return bool 処理したら True
        """
        if watched == self.search_edit and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            modifiers = event.modifiers()

            # Esc で検索を閉じてハイライトを消す
            if key == Qt.Key.Key_Escape:
                self._close_search()
                return True

            # Shift+Enter は前のヒットへ戻す（Enter単体は次へ）
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                modifiers & Qt.KeyboardModifier.ShiftModifier
            ):
                self._search_prev()
                return True

        return super().eventFilter(watched, event)

    def _open_search(self) -> None:
        """
        Ctrl+F で検索バーを出し、入力欄へフォーカスする
        """
        # このタブが見えていないときは何もしない
        if not self.isVisible():
            return
        self.search_frame.setVisible(True)
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _close_search(self) -> None:
        """
        検索バーを閉じてハイライトをクリアする
        """
        self.search_frame.setVisible(False)
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self._search_query = ""
        self._search_hits = []
        self._search_hit_pos = -1
        self.search_count_label.setText("")
        self._refresh_search_highlights(jump=False)
        self.table.setFocus()

    def _on_search_text_changed(self, text: str) -> None:
        """
        検索文字列が変わったら一致箇所を黄色にし、先頭ヒットへ移動する

        @param text 入力中の検索文字列
        """
        self._search_query = text.strip()
        self._refresh_search_highlights(jump=True)

    def _collect_search_hits(self) -> None:
        """
        テスト手順・確認項目・大項目・障害内容に検索文字列が含まれる行を集める
        """
        self._search_hits = []
        if self.doc is None or not self._search_query:
            return

        needle = self._search_query.casefold()
        for idx, row_model in enumerate(self.doc.test_rows):
            if (
                needle in row_model.test_procedure.casefold()
                or needle in row_model.check_item.casefold()
                or needle in row_model.major_category.casefold()
                or needle in row_model.bug_detail.casefold()
            ):
                self._search_hits.append(idx)

    def _refresh_search_highlights(self, jump: bool) -> None:
        """
        全行のテスト手順・確認項目表示へ検索ハイライトを反映する

        @param jump True なら先頭ヒットを選択してスクロールする
        """
        if self.doc is None:
            return

        self._collect_search_hits()
        eff_procs = self.doc.resolve_effective_procedures()
        superseded = self.doc.get_parent_row_indices_with_branches()

        for r_idx, row_model in enumerate(self.doc.test_rows):
            is_superseded = r_idx in superseded
            is_ok = (row_model.result == "○") and (not row_model.is_excluded) and (not is_superseded)
            bg_hex = self._get_row_bg_color(row_model, is_superseded)

            proc_widget = self.table.cellWidget(r_idx, self.COL_PROCEDURE)
            if isinstance(proc_widget, RichMarkdownCellWidget):
                proc_widget.update_visual_state(
                    raw_text=row_model.test_procedure,
                    is_excluded=row_model.is_excluded,
                    is_superseded=is_superseded,
                    bg_hex=bg_hex,
                    is_ok=is_ok,
                    highlight_query=self._search_query,
                    effective_proc=eff_procs[r_idx],
                )

            check_widget = self.table.cellWidget(r_idx, self.COL_CHECK)
            if isinstance(check_widget, RichMarkdownCellWidget):
                check_widget.update_visual_state(
                    raw_text=row_model.check_item,
                    is_excluded=row_model.is_excluded,
                    is_superseded=is_superseded,
                    bg_hex=bg_hex,
                    is_ok=is_ok,
                    highlight_query=self._search_query,
                )

        self._update_search_count_label()
        if jump and self._search_hits:
            self._search_hit_pos = 0
            guard = 0
            while self.table.isRowHidden(self._search_hits[self._search_hit_pos]) and guard < len(self._search_hits):
                self._search_hit_pos = (self._search_hit_pos + 1) % len(self._search_hits)
                guard += 1
            self._focus_search_hit()
        elif not self._search_hits:
            self._search_hit_pos = -1

    def _update_search_count_label(self) -> None:
        """
        検索バーの件数表示を今のヒット位置に合わせる
        """
        if not self._search_query:
            self.search_count_label.setText("")
            return
        if not self._search_hits:
            self.search_count_label.setText("0 件")
            return

        pos = self._search_hit_pos + 1 if self._search_hit_pos >= 0 else 1
        self.search_count_label.setText(f"{pos} / {len(self._search_hits)}")

    def _focus_search_hit(self) -> None:
        """
        現在位置のヒット行を選択して画面内に出す
        """
        if not self._search_hits:
            return
        if not (0 <= self._search_hit_pos < len(self._search_hits)):
            self._search_hit_pos = 0

        row = self._search_hits[self._search_hit_pos]

        # フィルタで隠れている行は飛ばして、見えるヒットだけを辿る
        if self.table.isRowHidden(row):
            return

        self.table.selectRow(row)
        anchor = self.table.item(row, self.COL_NO)
        if anchor is not None:
            self.table.scrollToItem(anchor, QTableWidget.ScrollHint.PositionAtCenter)
        self._update_search_count_label()

    def _search_next(self) -> None:
        """
        次の検索ヒットへ移動する
        """
        if not self._search_hits:
            self._refresh_search_highlights(jump=True)
            return
        self._search_hit_pos = (self._search_hit_pos + 1) % len(self._search_hits)
        guard = 0
        while self.table.isRowHidden(self._search_hits[self._search_hit_pos]) and guard < len(self._search_hits):
            self._search_hit_pos = (self._search_hit_pos + 1) % len(self._search_hits)
            guard += 1
        self._focus_search_hit()

    def _search_prev(self) -> None:
        """
        前の検索ヒットへ移動する
        """
        if not self._search_hits:
            return
        self._search_hit_pos = (self._search_hit_pos - 1) % len(self._search_hits)
        guard = 0
        while self.table.isRowHidden(self._search_hits[self._search_hit_pos]) and guard < len(self._search_hits):
            self._search_hit_pos = (self._search_hit_pos - 1) % len(self._search_hits)
            guard += 1
        self._focus_search_hit()

    def _get_row_bg_color(self, row_model: TestItemRow, is_superseded: bool) -> str:
        """
        行の状態（不要・過去ログ・○・×・△・未実施）に応じた背景色HEXコードを返す

        @param row_model テスト項目行モデル
        @param is_superseded 下に枝番行がある過去ログ親行かどうか
        @return str 背景色HEX文字列
        """
        if row_model.is_excluded or is_superseded:
            return COLOR_EXCLUDED_BG
        if row_model.result == "○":
            return COLOR_OK_ROW
        if row_model.result == "×":
            return COLOR_NG_ROW
        if row_model.result == "△":
            return COLOR_PENDING_ROW
        return "#FFFFFF"

    def _set_action_cell_widget(
        self,
        r_idx: int,
        row_model: TestItemRow,
        bg_hex: str,
        is_excl: bool,
    ) -> None:
        """
        列0（削除/不要の統合列）の縦並びボタンウィジェットを生成・配置する

        @param r_idx 行インデックス
        @param row_model 行データモデル（行位置ズレ防止のためモデル参照で接続する）
        @param bg_hex 行背景色HEX
        @param is_excl 不要状態フラグ
        """
        act_wrap = CellFrameWidget(
            bg_hex=bg_hex,
            is_first_col=True,
            is_selected=self._is_row_selected(r_idx),
        )
        act_wrap.setProperty("_btn_state", f"{is_excl}|{row_model.result}")
        act_lay = QVBoxLayout(act_wrap)
        act_lay.setContentsMargins(4, 4, 4, 4)
        act_lay.setSpacing(4)
        act_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 上段：不要（または解除）ボタン
        excl_btn = QPushButton("解除" if is_excl else "不要")
        excl_btn.setFixedSize(48, 24)
        excl_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        excl_btn.setProperty("btnRole", "exclActive" if is_excl else "excl")
        excl_btn.clicked.connect(lambda checked=False, rm=row_model: self._on_toggle_exclude_model(rm))

        # 下段：削除（×）ボタン
        del_btn = QPushButton("×")
        del_btn.setFixedSize(48, 22)
        del_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        del_btn.setProperty("btnRole", "del")
        del_btn.clicked.connect(lambda checked=False, rm=row_model: self._on_delete_row_model(rm))

        act_lay.addWidget(excl_btn)
        act_lay.addWidget(del_btn)
        self.table.setCellWidget(r_idx, self.COL_ACTION, act_wrap)

    def _set_judge_cell_widget(
        self,
        r_idx: int,
        row_model: TestItemRow,
        bg_hex: str,
        is_excl: bool,
    ) -> None:
        """
        列5（判定）の○・×・△縦並びカラーボタン群を生成・配置する

        @param r_idx 行インデックス
        @param row_model 行データモデル
        @param bg_hex 行背景色HEX
        @param is_excl 不要状態フラグ
        """
        judge_wrap = CellFrameWidget(
            bg_hex=bg_hex,
            is_selected=self._is_row_selected(r_idx),
        )
        judge_wrap.setProperty("_btn_state", f"{is_excl}|{row_model.result}")
        judge_lay = QVBoxLayout(judge_wrap)
        judge_lay.setContentsMargins(4, 4, 4, 4)
        judge_lay.setSpacing(3)
        judge_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 判定記号ごとのロール名とショートカットヒント
        btn_specs = [
            ("○", "judge_ok", "Ctrl+Q"),
            ("×", "judge_ng", "Ctrl+W"),
            ("△", "judge_pending", ""),
        ]

        for mark, role_name, tip in btn_specs:
            btn = QPushButton(mark)
            btn.setFixedSize(42, 23)
            # 障害内容自動編集を開いた直後にボタン側へフォーカスが戻らないようNoFocusにする
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setEnabled(not is_excl)
            if tip:
                btn.setToolTip(tip)

            btn.setProperty("btnRole", role_name)
            btn.setProperty("selected", "true" if row_model.result == mark else "false")
            btn.clicked.connect(lambda checked=False, rm=row_model, m=mark: self._on_judge_clicked_model(rm, m))
            judge_lay.addWidget(btn)

        self.table.setCellWidget(r_idx, self.COL_JUDGE, judge_wrap)

    def _set_add_cell_widget(
        self,
        r_idx: int,
        row_model: TestItemRow,
        bg_hex: str,
        is_excl: bool,
    ) -> None:
        """
        列9（行追加＋ / 再テスト枝番追加🔄）のボタンウィジェットを生成・配置する

        @param r_idx 行インデックス
        @param row_model 行データモデル
        @param bg_hex 行背景色HEX
        @param is_excl 不要状態フラグ
        """
        add_wrap = CellFrameWidget(
            bg_hex=bg_hex,
            is_last_col=True,
            is_selected=self._is_row_selected(r_idx),
        )
        add_wrap.setProperty("_btn_state", f"{is_excl}|{row_model.result}")
        add_lay = QVBoxLayout(add_wrap)
        add_lay.setContentsMargins(4, 4, 4, 4)
        add_lay.setSpacing(4)
        add_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        add_btn = QPushButton("＋")
        add_btn.setFixedSize(44, 24)
        add_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        add_btn.setProperty("btnRole", "add")
        add_btn.clicked.connect(lambda checked=False, rm=row_model: self._on_insert_after_model(rm))
        add_lay.addWidget(add_btn)

        # × または △ の行には直下に枝番（10-2）を作る「🔄」ボタンを表示する
        if row_model.result in ("×", "△") and not is_excl:
            re_btn = QPushButton("🔄")
            re_btn.setFixedSize(44, 24)
            re_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            re_btn.setProperty("btnRole", "retest")
            re_btn.clicked.connect(lambda checked=False, rm=row_model: self._on_insert_retest_model(rm))
            add_lay.addWidget(re_btn)

        self.table.setCellWidget(r_idx, self.COL_ADD, add_wrap)

    def _update_text_cells_for_row(
        self,
        r_idx: int,
        row_model: TestItemRow,
        eff_major: str,
        is_inherited: bool,
        is_excl: bool,
        bg_qcolor: QColor,
        text_qcolor: QColor,
        cell_font: QFont,
    ) -> None:
        """
        No・大項目・テスト日・テスト者・障害内容の各QTableWidgetItemを生成または更新する
        """
        # 列1: No
        no_item = QTableWidgetItem(row_model.no_str)
        no_item.setData(Qt.ItemDataRole.UserRole, row_model.no_str)
        no_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        no_font = QFont("Cascadia Mono", 10, QFont.Weight.Bold)
        if is_excl:
            no_font.setStrikeOut(True)
        no_item.setFont(no_font)
        no_item.setBackground(bg_qcolor)
        no_item.setForeground(QColor("#D96B43") if row_model.is_branch_row and not is_excl else text_qcolor)
        self.table.setItem(r_idx, self.COL_NO, no_item)

        # 列2: 大項目（省略行は矢印付きで、左にパディングを付ける ※ツールチップは使わない）
        if is_inherited and eff_major:
            display_major = f"↳ {eff_major}"
            major_indent = 22
        else:
            display_major = row_model.major_category
            major_indent = 0
        maj_item = QTableWidgetItem(display_major)
        maj_item.setData(Qt.ItemDataRole.UserRole, row_model.major_category)
        maj_item.setData(self.ROLE_MAJOR_INDENT, major_indent)
        maj_font = QFont(FONT_FAMILY_MAIN, 10, QFont.Weight.Normal if is_inherited else QFont.Weight.Bold)
        if is_excl:
            maj_font.setStrikeOut(True)
        maj_item.setFont(maj_font)
        maj_item.setBackground(bg_qcolor)
        maj_item.setForeground(QColor("#A39E93") if is_inherited else text_qcolor)
        self.table.setItem(r_idx, self.COL_MAJOR, maj_item)

        # 列6・列7: テスト日・テスト者
        dt_item = QTableWidgetItem(row_model.test_date)
        dt_item.setData(Qt.ItemDataRole.UserRole, row_model.test_date)
        dt_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        dt_item.setFont(cell_font)
        dt_item.setBackground(bg_qcolor)
        dt_item.setForeground(text_qcolor)
        self.table.setItem(r_idx, self.COL_DATE, dt_item)

        tester_item = QTableWidgetItem(row_model.tester)
        tester_item.setData(Qt.ItemDataRole.UserRole, row_model.tester)
        tester_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        tester_item.setFont(cell_font)
        tester_item.setBackground(bg_qcolor)
        tester_item.setForeground(text_qcolor)
        self.table.setItem(r_idx, self.COL_TESTER, tester_item)

        # 列8: 障害内容（×は薄い赤、△は薄い黄色の入力可能背景にし、それ以外は行背景色でロック）
        can_edit_bug = (row_model.result in ("×", "△")) and (not is_excl)
        bug_item = QTableWidgetItem(row_model.bug_detail)
        bug_item.setData(Qt.ItemDataRole.UserRole, row_model.bug_detail)
        if can_edit_bug:
            bug_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEditable
            )
            bug_bg = COLOR_BUG_NG_BG if row_model.result == "×" else COLOR_BUG_PENDING_BG
            bug_item.setBackground(QColor(bug_bg))
            bug_item.setForeground(QColor("#991B1B" if row_model.result == "×" else "#92400E"))
        else:
            bug_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            bug_item.setBackground(bg_qcolor)
            bug_item.setForeground(QColor("#A39E93"))

        bug_item.setFont(cell_font)
        self.table.setItem(r_idx, self.COL_BUG, bug_item)

    def _populate_single_row(
        self,
        r_idx: int,
        row_model: TestItemRow,
        eff_major: str,
        is_inherited: bool,
        eff_proc: EffectiveProcedure,
        is_superseded: bool,
    ) -> None:
        """
        テーブルの1行分の各セルおよびボタンウィジェットを初期構築する

        @param r_idx 行インデックス
        @param row_model テスト項目行モデル
        @param eff_major 有効な大項目名
        @param is_inherited 2行目以降の省略行かどうか
        @param eff_proc 継承解決済みテスト手順
        @param is_superseded 下に枝番がある過去ログ親行かどうか
        """
        bg_hex = self._get_row_bg_color(row_model, is_superseded)
        bg_qcolor = QColor(bg_hex)
        is_excl = row_model.is_excluded

        cell_font = QFont(FONT_FAMILY_MAIN, 10)
        if is_excl:
            cell_font.setStrikeOut(True)

        text_qcolor = self._text_color_for_row(row_model, is_excl, is_superseded)
        is_ok = (row_model.result == "○") and (not is_excl) and (not is_superseded)

        # ボタン系セルの構築
        self._set_action_cell_widget(r_idx, row_model, bg_hex, is_excl)
        self._set_judge_cell_widget(r_idx, row_model, bg_hex, is_excl)
        self._set_add_cell_widget(r_idx, row_model, bg_hex, is_excl)

        # 列3（テスト手順）と列4（確認項目）の裏アイテムは空文字にして背景色だけ塗る
        for col_bg in (self.COL_PROCEDURE, self.COL_CHECK):
            empty_bg_item = QTableWidgetItem("")
            empty_bg_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            empty_bg_item.setBackground(bg_qcolor)
            self.table.setItem(r_idx, col_bg, empty_bg_item)

        # 列3: テスト手順リッチセルウィジェット
        is_sel = self._is_row_selected(r_idx)
        proc_widget = RichMarkdownCellWidget(
            row_model=row_model,
            mode="procedure",
            raw_text=row_model.test_procedure,
            is_excluded=is_excl,
            is_superseded=is_superseded,
            bg_hex=bg_hex,
            is_ok=is_ok,
            highlight_query=self._search_query,
            effective_proc=eff_proc,
            is_selected=is_sel,
            parent=self.table,
        )
        proc_widget.row_activated.connect(self._select_row_by_model)
        proc_widget.snippet_copied.connect(
            lambda code_str: self.status_message.emit(f"📋 コピーしました: {code_str}")
        )
        proc_widget.text_committed.connect(self._on_procedure_widget_committed)
        self.table.setCellWidget(r_idx, self.COL_PROCEDURE, proc_widget)

        # 列4: 確認項目リッチセルウィジェット
        check_widget = RichMarkdownCellWidget(
            row_model=row_model,
            mode="check",
            raw_text=row_model.check_item,
            is_excluded=is_excl,
            is_superseded=is_superseded,
            bg_hex=bg_hex,
            is_ok=is_ok,
            highlight_query=self._search_query,
            is_selected=is_sel,
            parent=self.table,
        )
        check_widget.row_activated.connect(self._select_row_by_model)
        check_widget.snippet_copied.connect(
            lambda code_str: self.status_message.emit(f"📋 コピーしました: {code_str}")
        )
        check_widget.text_committed.connect(self._on_check_widget_committed)
        self.table.setCellWidget(r_idx, self.COL_CHECK, check_widget)

        # テキスト系セルの構築
        self._update_text_cells_for_row(
            r_idx, row_model, eff_major, is_inherited, is_excl, bg_qcolor, text_qcolor, cell_font
        )

    def _on_procedure_widget_committed(self, row_model: TestItemRow, new_text: str) -> None:
        """
        テスト手順ウィジェットのダブルクリック編集が確定した際にモデルを更新し、影響行だけ差分更新する

        @param row_model 行データモデル
        @param new_text 新しいテスト手順テキスト
        """
        row_idx = self._find_row_index(row_model)
        if row_idx < 0:
            return
        row_model.test_procedure = new_text
        self._sync_rows_after_structural_change({row_idx})
        self.table.selectRow(row_idx)
        self.data_changed.emit()

    def _on_check_widget_committed(self, row_model: TestItemRow, new_text: str) -> None:
        """
        確認項目ウィジェットのダブルクリック編集が確定した際に該当行のみ高速更新する

        @param row_model 行データモデル
        @param new_text 新しい確認項目テキスト
        """
        row_idx = self._find_row_index(row_model)
        if row_idx < 0:
            return
        row_model.check_item = new_text
        self._update_single_row_in_place(row_idx)
        self.data_changed.emit()

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        """
        No・大項目・テスト日・テスト者・障害内容セルが編集確定された際にモデルへ反映する

        @param item 変更されたテーブルアイテム
        """
        if self._is_updating or self.doc is None:
            return

        r_idx = item.row()
        col = item.column()
        if not (0 <= r_idx < len(self.doc.test_rows)):
            return

        row_model = self.doc.test_rows[r_idx]
        new_val = item.text().strip()

        if col == self.COL_NO:
            row_model.no_str = new_val or "1"
        elif col == self.COL_MAJOR:
            # ガイド表示文字列（↳ ...）のまま確定された場合は空欄として扱う
            if new_val.startswith("↳ "):
                row_model.major_category = ""
            else:
                row_model.major_category = new_val
            # 大項目が変わった場合は後続の継承表示だけ差分更新する
            self._sync_rows_after_structural_change({r_idx})
            self.table.selectRow(r_idx)
            self.data_changed.emit()
            return
        elif col == self.COL_DATE:
            row_model.test_date = new_val
        elif col == self.COL_TESTER:
            row_model.tester = new_val
        elif col == self.COL_BUG:
            row_model.bug_detail = new_val

        self._update_single_row_in_place(r_idx)
        self.data_changed.emit()

    def _on_judge_clicked_model(self, row_model: TestItemRow, mark: str) -> None:
        """
        行データモデル経由で判定ボタン押下を処理する（×・△設定時は自動で障害内容欄を編集開始する）

        @param row_model 行データモデル
        @param mark 判定記号（"○" | "×" | "△"）
        """
        row_idx = self._find_row_index(row_model)
        if row_idx >= 0:
            self._on_judge_clicked(row_idx, mark, force_set=False, focus_bug_on_ng=True)

    def _on_judge_clicked(
        self,
        row_idx: int,
        mark: str,
        force_set: bool = False,
        focus_bug_on_ng: bool = False,
    ) -> None:
        """
        ○ / × / △ ボタン押下（またはCtrl+Q/Wショートカット）時に判定結果・当日日付・テスト者を高速セットする

        @param row_idx 対象行インデックス
        @param mark 判定記号（"○" | "×" | "△"）
        @param force_set Trueなら既に同じ記号でも解除せず上書き維持する（ショートカット用）
        @param focus_bug_on_ng Trueなら×・△設定後に障害内容セルの編集を自動で開く
        """
        if self.doc is None or not (0 <= row_idx < len(self.doc.test_rows)):
            return

        row_model = self.doc.test_rows[row_idx]
        if row_model.is_excluded:
            return

        # 同じボタンをもう一度押した場合は未判定（空欄）に戻す（force_set時は維持）
        if not force_set and row_model.result == mark:
            row_model.result = ""
            row_model.test_date = ""
            row_model.tester = ""
        else:
            row_model.result = mark
            row_model.test_date = date.today().strftime("%Y-%m-%d")
            row_model.tester = self._get_tester().strip()

        # 全行再生成ではなく対象行のみをインプレース更新する
        self._update_single_row_in_place(row_idx)
        self.table.selectRow(row_idx)
        self.data_changed.emit()

        # × または △ が新規設定・切替された場合のみ障害内容欄へ即座にフォーカスしてエディタを開く（解除時は開かない）
        if focus_bug_on_ng and row_model.result in ("×", "△"):
            bug_item = self.table.item(row_idx, self.COL_BUG)
            if bug_item is not None:
                self.table.setCurrentCell(row_idx, self.COL_BUG)
                self.table.editItem(bug_item)

    def _on_shortcut_ok(self) -> None:
        """
        Ctrl+Q 押下時に選択中の行を「○（テストOK）」にし、設定に応じて次の可視行へ移動する
        """
        row_idx = self.table.currentRow()
        if row_idx < 0:
            return

        self._on_judge_clicked(row_idx, "○", force_set=True, focus_bug_on_ng=False)
        self.status_message.emit(f"✔ No.{self.doc.test_rows[row_idx].no_str} を「○（OK）」にしました")

        # 自動次行移動がONの場合は次の非表示でない行を選択する
        if self._get_auto_advance():
            next_r = row_idx + 1
            while next_r < self.table.rowCount() and self.table.isRowHidden(next_r):
                next_r += 1
            if next_r < self.table.rowCount():
                self.table.selectRow(next_r)

    def _on_shortcut_ng(self) -> None:
        """
        Ctrl+W 押下時に選択中の行を「×（テストNG）」にし、障害内容セルを編集状態にする
        """
        row_idx = self.table.currentRow()
        if row_idx < 0:
            return

        self._on_judge_clicked(row_idx, "×", force_set=True, focus_bug_on_ng=True)
        self.status_message.emit(
            f"❌ No.{self.doc.test_rows[row_idx].no_str} を「×（NG）」にしました。障害内容を入力してください"
        )

    def _on_toggle_exclude_model(self, row_model: TestItemRow) -> None:
        """
        行データモデル経由で不要トグルを実行する

        @param row_model 行データモデル
        """
        row_idx = self._find_row_index(row_model)
        if row_idx >= 0:
            self._on_toggle_exclude(row_idx)

    def _on_toggle_exclude(self, row_idx: int) -> None:
        """
        不要ボタン押下時に行の取り消し状態（Noへの「-」付与＋グレー背景＋取消線）を切り替え、影響行だけを差分更新する

        @param row_idx 対象行インデックス
        """
        if self.doc is None or not (0 <= row_idx < len(self.doc.test_rows)):
            return
        row_model = self.doc.test_rows[row_idx]
        row_model.set_excluded(not row_model.is_excluded)
        # 対象行自身と、後続の省略継承が変わった行のみ高速差分更新する
        self._sync_rows_after_structural_change({row_idx})
        self.table.selectRow(row_idx)
        self.data_changed.emit()

    def _on_delete_row_model(self, row_model: TestItemRow) -> None:
        """
        行データモデル経由で行削除を実行する

        @param row_model 行データモデル
        """
        row_idx = self._find_row_index(row_model)
        if row_idx >= 0:
            self._on_delete_row(row_idx)

    def _on_delete_row(self, row_idx: int) -> None:
        """
        ×ボタン押下時に後続の省略行へ親情報を引き継いだ上で該当1行だけを差分削除し、Noを振り直す

        @param row_idx 削除対象の行インデックス
        """
        if self.doc is None or not (0 <= row_idx < len(self.doc.test_rows)):
            return

        # 削除前に、後続の省略行へ親の大項目・テスト手順を引き継いで情報消失を防ぐ
        self.doc.promote_inherited_fields_before_delete(row_idx)
        del self.doc.test_rows[row_idx]
        self.doc.renumber_rows()

        self._is_updating = True
        self.table.setUpdatesEnabled(False)
        self.table.removeRow(row_idx)
        self.table.setUpdatesEnabled(True)
        self._is_updating = False

        # 削除位置の前後（親の過去ログ解消や引き継ぎ先行）とNo連番を差分更新する
        force_set: Set[int] = set()
        if 0 <= row_idx - 1 < len(self.doc.test_rows):
            force_set.add(row_idx - 1)
        if 0 <= row_idx < len(self.doc.test_rows):
            force_set.add(row_idx)
        self._sync_rows_after_structural_change(force_set)

        next_sel = min(row_idx, len(self.doc.test_rows) - 1) if self.doc.test_rows else -1
        if next_sel >= 0:
            self.table.selectRow(next_sel)
        self._sync_all_row_selection_widgets()
        self.data_changed.emit()

    def _insert_row_at_model(
        self,
        insert_pos: int,
        new_row: TestItemRow,
        extra_force_indices: Set[int] | None = None,
    ) -> None:
        """
        指定位置へ新しい1行を差分挿入し、全行を再生成せずに番号と影響行だけを更新する

        @param insert_pos 挿入位置インデックス
        @param new_row 挿入する TestItemRow インスタンス
        @param extra_force_indices 追加で再同期する行インデックス集合（親行の過去ログ反映等）
        """
        if self.doc is None:
            return

        self.doc.test_rows.insert(insert_pos, new_row)
        self.doc.renumber_rows()

        effective_majors = self.doc.resolve_effective_major_categories()
        effective_procs = self.doc.resolve_effective_procedures()
        superseded_indices = self.doc.get_parent_row_indices_with_branches()

        self._is_updating = True
        self.table.setUpdatesEnabled(False)
        self.table.insertRow(insert_pos)

        eff_major, is_inherited = effective_majors[insert_pos]
        eff_proc = effective_procs[insert_pos]
        is_superseded = insert_pos in superseded_indices
        self._populate_single_row(insert_pos, new_row, eff_major, is_inherited, eff_proc, is_superseded)
        self.table.setRowHeight(insert_pos, self._calc_row_height(new_row, eff_proc, is_superseded))

        self.table.setUpdatesEnabled(True)
        self._is_updating = False

        # 後続のNo連番と、親行・影響行の省略表示だけを差分同期する
        self._sync_rows_after_structural_change(extra_force_indices or set())
        self.table.selectRow(insert_pos)
        self._sync_all_row_selection_widgets()

    def _on_add_row_bottom(self) -> None:
        """
        末尾への新規行追加ボタン押下時のハンドラ
        """
        last_idx = len(self.doc.test_rows) - 1 if self.doc else -1
        self._insert_new_row(last_idx)

    def _on_insert_after_model(self, row_model: TestItemRow) -> None:
        """
        行データモデル経由で直下への新規行追加を実行する

        @param row_model 行データモデル
        """
        row_idx = self._find_row_index(row_model)
        if row_idx >= 0:
            self._insert_new_row(row_idx)

    def _insert_new_row(self, after_row_idx: int) -> None:
        """
        指定行の直下に新しいテスト項目行を差分挿入し、Noを振り直す

        @param after_row_idx 挿入位置の直前の行インデックス
        """
        if self.doc is None:
            return

        insert_pos = max(0, after_row_idx + 1)
        new_row = TestItemRow(
            no_str=str(insert_pos + 1),
            major_category="",
            test_procedure="",
            check_item="新規確認項目",
        )
        self._insert_row_at_model(insert_pos, new_row)
        self.data_changed.emit()

    def _on_insert_retest_model(self, row_model: TestItemRow) -> None:
        """
        行データモデル経由で再テスト枝番行の挿入を実行する

        @param row_model 行データモデル
        """
        row_idx = self._find_row_index(row_model)
        if row_idx >= 0:
            self._insert_retest_branch_row(row_idx)

    def _insert_retest_branch_row(self, parent_row_idx: int) -> None:
        """
        指定されたNG/保留行の過去ログを残したまま、直下に再テスト用の枝番行（例: 10-2）を差分挿入する

        @param parent_row_idx 親となる行インデックス
        """
        if self.doc is None or not (0 <= parent_row_idx < len(self.doc.test_rows)):
            return

        parent_row = self.doc.test_rows[parent_row_idx]
        base_no = parent_row.base_no_int
        if base_no <= 0:
            return

        # 同じ親番号を持つ既存の最大枝番と挿入位置・対象親グループインデックスを探す
        max_branch = 1
        insert_pos = parent_row_idx + 1
        group_indices: Set[int] = set()
        for idx, r in enumerate(self.doc.test_rows):
            if r.base_no_int == base_no:
                group_indices.add(idx)
                if r.branch_index > max_branch:
                    max_branch = r.branch_index
                insert_pos = idx + 1

        new_branch_no = f"{base_no}-{max_branch + 1}"
        # 再テスト枝番行は大項目とテスト手順を省略（空欄）とし、確認項目のみ親行から複製する
        branch_row = TestItemRow(
            no_str=new_branch_no,
            major_category="",
            test_procedure="",
            check_item=parent_row.check_item,
            result="",
            test_date="",
            tester="",
            bug_detail="",
        )
        self._insert_row_at_model(insert_pos, branch_row, extra_force_indices=group_indices)
        self.data_changed.emit()
        self.status_message.emit(f"🔄 再テスト用の枝番行（No.{new_branch_no}）を追加しました")

    def create_retest_branches_for_all_ng(self) -> None:
        """
        現在未解決のすべての×・△項目に対して、一括で再テスト用の枝番行（10-2等）を挿入する
        """
        if self.doc is None:
            return

        superseded = self.doc.get_parent_row_indices_with_branches()
        # 最新の有効行のうち、結果が × または △ である親番号リストを収集する
        target_indices: List[int] = []
        for idx, r in enumerate(self.doc.test_rows):
            if not r.is_excluded and idx not in superseded and r.result in ("×", "△"):
                target_indices.append(idx)

        if not target_indices:
            QMessageBox.information(
                self,
                "再テスト枝番生成",
                "現在、未解決の「×」または「△」の項目はありません。",
            )
            return

        # 下の行から順番に挿入することでインデックスのズレを防ぐ
        for idx in reversed(target_indices):
            self._insert_retest_branch_row(idx)

        self.status_message.emit(f"🔄 未解決のNG/保留項目（{len(target_indices)}件）に再テスト枝番行を一括追加しました")

    def set_filter(self, filter_mode: str) -> None:
        """
        表示フィルタ（すべて / 未実施のみ / ×・△のみ）を切り替える

        @param filter_mode "all" | "untested" | "ng_only"
        """
        self.current_filter = filter_mode
        self._update_filter_buttons_style()
        if self.doc is not None:
            superseded = self.doc.get_parent_row_indices_with_branches()
            self._apply_row_visibility_filter(superseded)

    def _update_filter_buttons_style(self) -> None:
        """
        現在選択されているフィルタボタンをアクティブ色でハイライトする
        """
        active_css = (
            "QPushButton { background-color: #D96B43; color: #FFFFFF; border: 1px solid #C25934; "
            "border-radius: 6px; padding: 5px 14px; font-weight: bold; }"
        )
        inactive_css = (
            "QPushButton { background-color: #FFFFFF; color: #6E655F; border: 1px solid #DED8CC; "
            "border-radius: 6px; padding: 5px 14px; }"
            "QPushButton:hover { background-color: #F5F2EB; color: #2C2523; }"
        )
        self.btn_filter_all.setStyleSheet(active_css if self.current_filter == "all" else inactive_css)
        self.btn_filter_untested.setStyleSheet(
            active_css if self.current_filter == "untested" else inactive_css
        )
        self.btn_filter_ng.setStyleSheet(active_css if self.current_filter == "ng_only" else inactive_css)

    def _apply_row_visibility_filter(self, superseded_indices: set[int]) -> None:
        """
        現在のフィルタ条件に従ってテーブル各行の表示/非表示を切り替える

        @param superseded_indices 過去ログ親行のインデックス集合
        """
        if self.doc is None:
            return

        for idx, r in enumerate(self.doc.test_rows):
            if self.current_filter == "all":
                self.table.setRowHidden(idx, False)
            elif self.current_filter == "untested":
                # 不要行でも過去ログ行でもなく、結果が空欄の行のみ表示する
                show = (not r.is_excluded) and (idx not in superseded_indices) and (r.result.strip() == "")
                self.table.setRowHidden(idx, not show)
            elif self.current_filter == "ng_only":
                # 不要行でも過去ログ行でもなく、結果が × または △ の行のみ表示する
                show = (
                    (not r.is_excluded)
                    and (idx not in superseded_indices)
                    and (r.result.strip() in ("×", "△"))
                )
                self.table.setRowHidden(idx, not show)

    def _on_bulk_mark_untested_ok(self) -> None:
        """
        未実施の有効項目をすべて一括で「○（OK）」にする（確認ダイアログ付き）
        """
        if self.doc is None:
            return

        ans = QMessageBox.question(
            self,
            "一括OK確認",
            "現在未実施（空欄）のすべての有効テスト項目を一括で「○（OK）」にしますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        superseded = self.doc.get_parent_row_indices_with_branches()
        today_str = date.today().strftime("%Y-%m-%d")
        tester_str = self._get_tester().strip()

        for idx, r in enumerate(self.doc.test_rows):
            if not r.is_excluded and idx not in superseded and r.result.strip() == "":
                r.result = "○"
                r.test_date = today_str
                r.tester = tester_str

        self.refresh_table()
        self.data_changed.emit()

    def _on_bulk_clear_all(self) -> None:
        """
        すべてのテスト項目の判定結果・テスト日・テスト者・障害内容をクリアする（確認ダイアログ付き）
        """
        if self.doc is None:
            return

        ans = QMessageBox.question(
            self,
            "全判定クリア確認",
            "すべてのテスト項目の判定（○/×/△）・テスト日・障害内容をクリアして未実施に戻しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        for r in self.doc.test_rows:
            r.result = ""
            r.test_date = ""
            r.tester = ""
            r.bug_detail = ""

        self.refresh_table()
        self.data_changed.emit()
