"""
タブ1「1. 情報」のメタ情報テーブル表示およびダブルクリック編集を担うモジュール
（※メタ情報のため行の追加・削除ボタンは設けず、シンプルに値の編集のみを行う）
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
)
from app.core.md_models import TestSpecDocument
from app.ui.styles import FONT_FAMILY_MAIN
from app.ui.tabs.editor_delegate import MultiLineEditorDelegate


class InfoTab(QWidget):
    """
    テスト仕様書の「タイトル」および「1. 情報」テーブルを表示・編集するタブウィジェット
    """

    # 情報またはタイトルが編集・変更された際に発火するシグナル
    data_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # 現在バインドされているドキュメントモデル
        self.doc: TestSpecDocument | None = None
        # 内部更新中フラグ（true: プログラムからのテーブル更新中 / false: ユーザー操作）
        self._is_updating = False

        self._build_ui()

    def _build_ui(self) -> None:
        """
        タブ内のUIレイアウトと2列テーブル（項目・内容）を構築する
        """
        # ==================================================
        # 1. メインレイアウトと情報テーブルの構築
        # ==================================================
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(12)

        # メタ情報のため削除列や追加ボタンは設けず「項目」「内容」の2列のみとする
        self.table = QTableWidget(0, 2, self)
        self.table.setHorizontalHeaderLabels(["項目", "内容"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.DoubleClicked)

        # マルチライン編集デリゲートの適用
        self.editor_delegate = MultiLineEditorDelegate(self.table)
        self.table.setItemDelegate(self.editor_delegate)

        # 列幅の設定（0列目は項目幅、1列目はストレッチ）
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 240)

        self.table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table, stretch=1)

    def load_document(self, doc: TestSpecDocument) -> None:
        """
        TestSpecDocument の内容をテーブルへ反映する

        @param doc 読み込んだテスト仕様書モデル
        """
        self.doc = doc
        self._is_updating = True

        # 先頭行（0行目）はドキュメントのH1タイトル、1行目以降は info_items とする
        total_rows = 1 + len(doc.info_items)
        self.table.setRowCount(total_rows)

        # 0行目：ドキュメントタイトル（H1）
        title_key_item = QTableWidgetItem("テスト仕様書タイトル（H1）")
        title_key_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        title_key_item.setBackground(QColor("#F4F1EA"))
        title_key_item.setFont(QFont(FONT_FAMILY_MAIN, 10, QFont.Weight.Bold))

        title_val_item = QTableWidgetItem(doc.title)
        title_val_item.setData(Qt.ItemDataRole.UserRole, doc.title)
        title_val_item.setFont(QFont(FONT_FAMILY_MAIN, 10, QFont.Weight.Bold))

        self.table.setItem(0, 0, title_key_item)
        self.table.setItem(0, 1, title_val_item)
        self.table.setRowHeight(0, 44)

        # 1行目以降：1. 情報の各キー・バリュー（項目名は固定表示、内容列のみ編集可能）
        for idx, (k, v) in enumerate(doc.info_items, start=1):
            k_item = QTableWidgetItem(k)
            k_item.setData(Qt.ItemDataRole.UserRole, k)
            k_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            k_item.setBackground(QColor("#FAF8F5"))
            k_item.setFont(QFont(FONT_FAMILY_MAIN, 10, QFont.Weight.Bold))

            v_item = QTableWidgetItem(v)
            v_item.setData(Qt.ItemDataRole.UserRole, v)
            v_item.setFont(QFont(FONT_FAMILY_MAIN, 10))

            self.table.setItem(idx, 0, k_item)
            self.table.setItem(idx, 1, v_item)
            self.table.setRowHeight(idx, 42)

        self._is_updating = False

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        """
        セルが編集された際に TestSpecDocument モデルを更新して保存シグナルを発火する

        @param item 変更されたテーブルアイテム
        """
        if self._is_updating or self.doc is None:
            return

        row = item.row()
        # 0行目の場合はH1タイトルを更新する
        if row == 0:
            val_item = self.table.item(0, 1)
            if val_item is not None:
                self.doc.title = val_item.text().strip()
        else:
            # 1行目以降は info_items リストを再構築する
            new_info = []
            for r in range(1, self.table.rowCount()):
                k_it = self.table.item(r, 0)
                v_it = self.table.item(r, 1)
                k_str = k_it.text().strip() if k_it else ""
                v_str = v_it.text().strip() if v_it else ""
                if k_str or v_str:
                    new_info.append((k_str, v_str))
            self.doc.info_items = new_info

        self.data_changed.emit()
