"""
テーブルセル共通のインライン編集デリゲートおよび全テーブル共通の選択行枠線描画モジュール
"""

from PySide6.QtCore import Qt, QModelIndex, QRect, Signal
from PySide6.QtGui import QBrush, QColor, QPalette, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QStyledItemDelegate,
    QPlainTextEdit,
    QStyle,
    QWidget,
    QStyleOptionViewItem,
)
from app.ui.styles import COLOR_SELECTED_BORDER, COLOR_SELECTED_ROW


def draw_row_selection_frame(
    painter: QPainter,
    rect: QRect,
    is_first_col: bool = False,
    is_last_col: bool = False,
) -> None:
    """
    選択中の行を全列貫通で目立たせるため、上下2pxの選択枠線と左右端アクセントを描画する

    @param painter 描画に使うペインタ
    @param rect 対象セルの矩形領域
    @param is_first_col テーブル先頭列ならTrue（左端に4pxの強調バーを描く）
    @param is_last_col テーブル最終列ならTrue（右端に2pxの枠線を描く）
    """
    border_color = QColor(COLOR_SELECTED_BORDER)
    painter.save()
    # 上辺・下辺に2pxの選択枠ラインを引く
    painter.fillRect(QRect(rect.left(), rect.top(), rect.width(), 2), border_color)
    painter.fillRect(QRect(rect.left(), rect.bottom() - 1, rect.width(), 2), border_color)

    # 先頭列は左端に4pxの太めアクセント、最終列は右端に2pxの枠線を描く
    if is_first_col:
        painter.fillRect(QRect(rect.left(), rect.top(), 4, rect.height()), border_color)
    if is_last_col:
        painter.fillRect(QRect(rect.right() - 1, rect.top(), 2, rect.height()), border_color)
    painter.restore()


class MultiLineCommitTextEdit(QPlainTextEdit):
    """
    Enterキーで改行、Ctrl+Enterキーで編集確定、Escキーでキャンセルを行う複数行テキストエディタ
    """

    # Ctrl+Enterが押された際に発火するシグナル
    commit_requested = Signal(QWidget)
    # Escが押された際に発火するシグナル
    cancel_requested = Signal(QWidget)

    def keyPressEvent(self, event) -> None:
        """
        キー押下イベントを捕捉し、Enter（改行）とCtrl+Enter（確定）を振り分ける

        @param event キーイベント
        """
        # 押されたキーコードと修飾キー
        key = event.key()
        modifiers = event.modifiers()

        # Ctrl + Enter（またはテンキーのEnter）の場合は編集確定シグナルを発火する
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (modifiers & Qt.KeyboardModifier.ControlModifier):
            self.commit_requested.emit(self)
            event.accept()
            return

        # Escキーの場合は編集キャンセルシグナルを発火する
        if key == Qt.Key.Key_Escape:
            self.cancel_requested.emit(self)
            event.accept()
            return

        # 通常のEnterキー等の場合は標準の改行・文字入力処理を実行する
        super().keyPressEvent(event)


class TableSelectionFrameDelegate(QStyledItemDelegate):
    """
    QTableWidget の選択行について、判定背景色を保ったまま薄いハイライトと全列貫通オレンジ選択枠を描くデリゲート
    """

    def _draw_cell_with_optional_indent(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
        indent_px: int = 0,
    ) -> None:
        """
        セル背景（既存の判定色または薄い選択色）と文字を描画し、選択中であれば上下の選択枠を重ねる

        @param painter 描画に使うペインタ
        @param option スタイルオプション
        @param index 対象セルのインデックス
        @param indent_px 大項目省略時の左パディング幅（px）
        """
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        is_selected = bool(opt.state & QStyle.StateFlag.State_Selected)

        # Qt標準の濃い選択塗りつぶしを止め、既存背景色を壊さずに自分で塗る
        opt.state &= ~QStyle.StateFlag.State_Selected
        opt.state &= ~QStyle.StateFlag.State_HasFocus

        # 背景色を決定する（既に白以外の判定色・不要色があれば維持、未判定の白ならごく薄い選択色にする）
        bg_data = index.data(Qt.ItemDataRole.BackgroundRole)
        bg_color = bg_data.color() if isinstance(bg_data, QBrush) else None
        if is_selected:
            if bg_color is None or bg_color.name().upper() == "#FFFFFF":
                opt.backgroundBrush = QBrush(QColor(COLOR_SELECTED_ROW))
            else:
                opt.backgroundBrush = QBrush(bg_color)

        style = opt.widget.style() if opt.widget else QApplication.style()

        if indent_px > 0:
            # 1. 先にセル全体の背景を欠けなく描画する（文字はいったん空にする）
            text_to_draw = opt.text
            opt.text = ""
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

            # 2. 省略大項目の文字だけを左パディング付きで折り返し描画する
            if text_to_draw:
                painter.save()
                painter.setFont(opt.font)
                fg_brush = index.data(Qt.ItemDataRole.ForegroundRole)
                fg_color = fg_brush.color() if hasattr(fg_brush, "color") else QColor("#A39E93")
                painter.setPen(fg_color)
                text_rect = QRect(
                    option.rect.left() + indent_px + 4,
                    option.rect.top() + 4,
                    max(10, option.rect.width() - indent_px - 8),
                    max(10, option.rect.height() - 8),
                )
                painter.drawText(
                    text_rect,
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
                    text_to_draw,
                )
                painter.restore()
        else:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        # 選択中の行なら、全列共通の上下オレンジ枠線（端列は左右線も）を重ねる
        if is_selected:
            col_count = index.model().columnCount() if index.model() else 1
            draw_row_selection_frame(
                painter,
                option.rect,
                is_first_col=(index.column() == 0),
                is_last_col=(index.column() == col_count - 1),
            )

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        """
        省略大項目の左パディングと選択枠を適用してセルを描画する

        @param painter 描画に使うペインタ
        @param option セルのスタイル情報
        @param index 対象セル
        """
        indent_val = index.data(Qt.ItemDataRole.UserRole + 1)
        indent_px = indent_val if isinstance(indent_val, int) and indent_val > 0 else 0
        self._draw_cell_with_optional_indent(painter, option, index, indent_px=indent_px)


class MultiLineEditorDelegate(TableSelectionFrameDelegate):
    """
    QTableWidget のセルをダブルクリックで複数行編集し、フォーカスアウトまたはCtrl+Enterで確定させるデリゲート
    """

    def createEditor(
        self,
        parent: QWidget,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> QWidget:
        """
        ダブルクリック時にセル上に展開する MultiLineCommitTextEdit を生成する

        @param parent 親ウィジェット
        @param option スタイルオプション
        @param index 対象セルのインデックス
        @return QWidget 生成したテキストエディタ
        """
        # カスタム複数行エディタの生成
        editor = MultiLineCommitTextEdit(parent)
        editor.setStyleSheet(
            "QPlainTextEdit {"
            "  background-color: #FFFFFF;"
            "  color: #2C2523;"
            "  border: 2px solid #D96B43;"
            "  border-radius: 4px;"
            "  padding: 4px;"
            "  font-family: 'Noto Sans JP', 'Meiryo', sans-serif;"
            "  font-size: 13px;"
            "}"
        )

        # Ctrl+Enter確定時およびEscキャンセル時のハンドラを接続する
        editor.commit_requested.connect(self._on_commit_editor)
        editor.cancel_requested.connect(self._on_cancel_editor)
        return editor

    def _on_commit_editor(self, editor: QWidget) -> None:
        """
        Ctrl+Enter押下時にデータをモデルへ書き戻してエディタを閉じる

        @param editor 対象のエディタウィジェット
        """
        self.commitData.emit(editor)
        self.closeEditor.emit(editor, QStyledItemDelegate.EndEditHint.NoHint)

    def _on_cancel_editor(self, editor: QWidget) -> None:
        """
        Esc押下時に変更を破棄してエディタを閉じる

        @param editor 対象のエディタウィジェット
        """
        self.closeEditor.emit(editor, QStyledItemDelegate.EndEditHint.RevertModelCache)

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:
        """
        編集開始時にセルの元テキスト（UserRoleがあればUserRole、なければEditRole）をエディタにセットする

        @param editor エディタウィジェット
        @param index 対象セルのインデックス
        """
        if isinstance(editor, MultiLineCommitTextEdit):
            # 生テキストが UserRole に保持されている場合はそちらを優先する
            raw_val = index.data(Qt.ItemDataRole.UserRole)
            if raw_val is None:
                raw_val = index.data(Qt.ItemDataRole.EditRole) or ""
            editor.setPlainText(str(raw_val))

            # カーソルを末尾に移動する
            cursor = editor.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            editor.setTextCursor(cursor)

    def setModelData(self, editor: QWidget, model, index: QModelIndex) -> None:
        """
        編集確定時にエディタ内のテキストをセルのモデルへ反映する

        @param editor エディタウィジェット
        @param model テーブルのデータモデル
        @param index 対象セルのインデックス
        """
        if isinstance(editor, MultiLineCommitTextEdit):
            new_text = editor.toPlainText()
            model.setData(index, new_text, Qt.ItemDataRole.EditRole)
            model.setData(index, new_text, Qt.ItemDataRole.UserRole)

    def updateEditorGeometry(
        self,
        editor: QWidget,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        """
        複数行の入力がしやすいよう、セルの高さが低い場合でも最低68pxの高さを確保してエディタを配置する

        @param editor エディタウィジェット
        @param option スタイルオプション
        @param index 対象セルのインデックス
        """
        rect = option.rect
        if rect.height() < 68:
            rect.setHeight(68)
        editor.setGeometry(rect)
