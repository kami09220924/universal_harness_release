"""
タブ2「2. 改訂履歴」のテーブル表示、行追加（当日日付＆担当者名の自動セット）、行削除、およびダブルクリック編集を担うモジュール
"""

from datetime import date
from typing import Callable
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont, QTextDocument, QTextOption
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QPushButton,
    QAbstractItemView,
)
from app.core.md_models import TestSpecDocument, HistoryEntry
from app.ui.styles import FONT_FAMILY_MAIN
from app.ui.tabs.editor_delegate import MultiLineEditorDelegate


class _CenteredDeleteHost(QWidget):
    """
    削除ボタンを、セル矩形の縦横ど真ん中に手で置く入れ物
    （レイアウト任せだとボタンだけ下にずれるため）
    """

    def __init__(self, on_click, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background-color: transparent;")

        # セル内に置く削除ボタン
        self.button = QPushButton("×", self)
        self.button.setFixedSize(28, 26)
        self.button.setStyleSheet(
            "QPushButton { color: #B91C1C; background-color: #FFF5F5; border: 1px solid #FCA5A5; "
            "border-radius: 5px; padding: 0px; margin: 0px; font-weight: bold; font-size: 13px; }"
            "QPushButton:hover { background-color: #FEE2E2; }"
        )
        self.button.clicked.connect(on_click)

    def resizeEvent(self, event) -> None:
        """
        セルの実サイズが変わったら、ボタンをその中央へ動かす
        """
        super().resizeEvent(event)

        # 端でマイナスにならないよう、はみ出すときは 0 に丸める
        x = max(0, (self.width() - self.button.width()) // 2)
        y = max(0, (self.height() - self.button.height()) // 2)
        self.button.move(x, y)


class HistoryTab(QWidget):
    """
    テスト仕様書の「2. 改訂履歴」テーブルを表示・編集するタブウィジェット
    """

    # 改訂履歴が編集・追加・削除された際に発火するシグナル
    data_changed = Signal()

    def __init__(
        self,
        get_current_tester_fn: Callable[[], str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        # 上部ヘッダの現在のテスト担当者名を取得するコールバック関数
        self._get_current_tester = get_current_tester_fn
        # 現在バインドされているドキュメントモデル
        self.doc: TestSpecDocument | None = None
        # プログラムによるテーブル更新中フラグ（true: 更新中 / false: ユーザー操作）
        self._is_updating = False

        self._build_ui()

    def _build_ui(self) -> None:
        """
        タブ内のUIレイアウトと改訂履歴テーブルを構築する
        """
        # ==================================================
        # 1. 上部ツールバー（操作ガイド ＋ 履歴行追加ボタン）
        # ==================================================
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(12)

        top_bar = QHBoxLayout()
        guide_label = QLabel(
            ""
        )
        guide_label.setStyleSheet("color: #6E655F; font-size: 12px;")
        top_bar.addWidget(guide_label)
        top_bar.addStretch()

        add_btn = QPushButton("＋ 追加")
        add_btn.setObjectName("PrimaryButton")
        add_btn.clicked.connect(self._on_add_history)
        top_bar.addWidget(add_btn)
        layout.addLayout(top_bar)

        # ==================================================
        # 2. 改訂履歴テーブル（削除列・改訂日・改訂者・改訂内容）の構築
        # ==================================================
        self.table = QTableWidget(0, 4, self)
        self.table.setHorizontalHeaderLabels(["削除", "改訂日", "改訂者", "改訂内容"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.DoubleClicked)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.table.setFont(QFont(FONT_FAMILY_MAIN, 10))

        # 行の高さは本文の折り返しで決める。編集後に1行へ潰れないよう固定モードにする
        vheader = self.table.verticalHeader()
        vheader.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        vheader.setMinimumSectionSize(48)

        # ホイールは行単位ではなくピクセル単位
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.verticalScrollBar().setSingleStep(24)

        # マルチライン編集デリゲートの適用
        self.editor_delegate = MultiLineEditorDelegate(self.table)
        self.table.setItemDelegate(self.editor_delegate)
        self.editor_delegate.closeEditor.connect(lambda *_args: QTimer.singleShot(0, self._apply_all_row_heights))

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 58)
        self.table.setColumnWidth(1, 140)
        self.table.setColumnWidth(2, 160)

        header.sectionResized.connect(lambda *_args: self._apply_all_row_heights())
        self.table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table, stretch=1)

    def load_document(self, doc: TestSpecDocument) -> None:
        """
        TestSpecDocument の改訂履歴リストをテーブルへ反映する

        @param doc 読み込んだテスト仕様書モデル
        """
        self.doc = doc
        self._is_updating = True

        self.table.setRowCount(len(doc.history_items))
        for r_idx, entry in enumerate(doc.history_items):
            # 0列目：セルの真ん中に削除ボタンを置く
            del_host = _CenteredDeleteHost(
                on_click=lambda checked=False, row=r_idx: self._on_delete_row(row),
                parent=self.table,
            )
            self.table.setCellWidget(r_idx, 0, del_host)

            # 1〜3列目：改訂日・改訂者・改訂内容（改訂内容は折り返して全文を出す）
            cell_font = QFont(FONT_FAMILY_MAIN, 10)
            dt_item = QTableWidgetItem(entry.date)
            dt_item.setData(Qt.ItemDataRole.UserRole, entry.date)
            dt_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            dt_item.setFont(cell_font)

            au_item = QTableWidgetItem(entry.author)
            au_item.setData(Qt.ItemDataRole.UserRole, entry.author)
            au_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            au_item.setFont(cell_font)

            desc_item = QTableWidgetItem(entry.description)
            desc_item.setData(Qt.ItemDataRole.UserRole, entry.description)
            desc_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            desc_item.setFont(cell_font)

            self.table.setItem(r_idx, 1, dt_item)
            self.table.setItem(r_idx, 2, au_item)
            self.table.setItem(r_idx, 3, desc_item)

        self._apply_all_row_heights()
        self._is_updating = False
        QTimer.singleShot(0, self._apply_all_row_heights)

    def _description_width(self) -> int:
        """
        改訂内容を折り返す列の内側幅を返す

        @return int 折り返し幅（ピクセル）
        """
        width = self.table.columnWidth(3)

        # まだレイアウト前で幅が狭いときは、一覧で見える程度の幅を仮定する
        if width < 120:
            width = 640
        return max(120, width - 28)

    def _height_for_description(self, text: str) -> int:
        """
        改訂内容の全文が省略されず収まる行高さを返す

        @param text 改訂内容
        @return int 行の高さ（ピクセル）
        """
        doc = QTextDocument()
        doc.setDefaultFont(QFont(FONT_FAMILY_MAIN, 10))
        wrap = doc.defaultTextOption()
        wrap.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(wrap)
        doc.setPlainText(text or "")
        doc.setTextWidth(float(self._description_width()))

        # 削除ボタン（26px）がセルの下にはみ出さない下限
        return max(48, int(doc.size().height()) + 28)

    def _apply_all_row_heights(self) -> None:
        """
        今の列幅で、改訂内容が途中で切れない高さに全行を合わせる
        """
        if self.table.rowCount() == 0:
            return
        for r in range(self.table.rowCount()):
            desc_item = self.table.item(r, 3)
            text = desc_item.text() if desc_item is not None else ""
            self.table.setRowHeight(r, self._height_for_description(text))

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        """
        セル編集時にモデルの history_items を同期して変更シグナルを発火する

        @param item 編集されたテーブルアイテム
        """
        if self._is_updating or self.doc is None:
            return

        new_list = []
        for r in range(self.table.rowCount()):
            d_it = self.table.item(r, 1)
            a_it = self.table.item(r, 2)
            c_it = self.table.item(r, 3)
            new_list.append(
                HistoryEntry(
                    date=d_it.text().strip() if d_it else "",
                    author=a_it.text().strip() if a_it else "",
                    description=c_it.text().strip() if c_it else "",
                )
            )
        self.doc.history_items = new_list
        self._apply_all_row_heights()
        self.data_changed.emit()

    def _on_add_history(self) -> None:
        """
        当日日付と現在のテスト担当者名を自動セットした新しい改訂履歴行を追加する
        """
        if self.doc is None:
            return

        # 当日日付文字列と上部入力欄のテスト者名
        today_str = date.today().strftime("%Y-%m-%d")
        tester_str = self._get_current_tester().strip()

        self.doc.history_items.append(
            HistoryEntry(
                date=today_str,
                author=tester_str,
                description="テスト実施・内容更新",
            )
        )
        self.load_document(self.doc)
        self.data_changed.emit()

        # 追加した末尾行の「改訂内容」セルを選択してすぐ編集できるようにする
        last_row = self.table.rowCount() - 1
        if last_row >= 0:
            self.table.setCurrentCell(last_row, 3)
            self.table.editItem(self.table.item(last_row, 3))

    def _on_delete_row(self, row_index: int) -> None:
        """
        指定されたインデックスの改訂履歴行を削除する

        @param row_index 削除対象の行インデックス
        """
        if self.doc is None or not (0 <= row_index < len(self.doc.history_items)):
            return
        del self.doc.history_items[row_index]
        self.load_document(self.doc)
        self.data_changed.emit()
