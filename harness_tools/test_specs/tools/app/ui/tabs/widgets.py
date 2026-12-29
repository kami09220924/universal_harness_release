"""
「4. テスト項目」テーブル等で共通利用するスムーズスクローラー・直接背景描画セルコンテナ・リッチMarkdown編集セルウィジェットモジュール
"""

from typing import List, Tuple
from PySide6.QtCore import Qt, QEvent, QObject, QPropertyAnimation, QEasingCurve, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QLabel,
    QSizePolicy,
    QApplication,
)
from app.core.md_models import EffectiveProcedure, TestItemRow
from app.ui.styles import COLOR_SELECTED_ROW, RichTextFormatter
from app.ui.tabs.editor_delegate import MultiLineCommitTextEdit, draw_row_selection_frame


def paint_cell_background_and_selection(
    widget: QWidget,
    bg_hex: str,
    is_selected: bool,
    is_first_col: bool = False,
    is_last_col: bool = False,
) -> None:
    """
    QSS継承やQPalette上書きに邪魔されず、セルウィジェットの背景色と選択枠をpaintEventで直接描画する

    @param widget 描画対象のセルウィジェット
    @param bg_hex 行状態に応じた背景色HEX
    @param is_selected この行が現在選択中ならTrue
    @param is_first_col テーブル先頭列ならTrue
    @param is_last_col テーブル最終列ならTrue
    """
    painter = QPainter(widget)
    # 未判定の白行が選択されている場合のみごく薄い選択背景色に変え、既存の判定色は維持する
    fill_hex = bg_hex
    if is_selected and bg_hex.strip().upper() == "#FFFFFF":
        fill_hex = COLOR_SELECTED_ROW
    painter.fillRect(widget.rect(), QColor(fill_hex))

    if is_selected:
        draw_row_selection_frame(
            painter,
            widget.rect(),
            is_first_col=is_first_col,
            is_last_col=is_last_col,
        )
    painter.end()


class CellFrameWidget(QWidget):
    """
    テーブルセル内にボタン等を配置する際、QSSに影響されず100%確実に背景色と選択枠を描画する軽量コンテナ
    """

    def __init__(
        self,
        bg_hex: str = "#FFFFFF",
        is_first_col: bool = False,
        is_last_col: bool = False,
        is_selected: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        # セルの現在背景色HEX
        self.bg_hex = bg_hex
        # テーブル端列フラグ（左端／右端の選択枠描画に使用）
        self.is_first_col = is_first_col
        self.is_last_col = is_last_col
        # 所属行が選択中かどうかのフラグ
        self.is_selected = is_selected

    def set_visual_state(self, bg_hex: str, is_selected: bool) -> None:
        """
        背景色や選択状態が変化した際に再描画を要求する

        @param bg_hex 新しい背景色HEX
        @param is_selected 行が選択中ならTrue
        """
        if self.bg_hex != bg_hex or self.is_selected != is_selected:
            self.bg_hex = bg_hex
            self.is_selected = is_selected
            self.update()

    def set_selected(self, is_selected: bool) -> None:
        """
        選択状態だけを切り替えて即座に再描画する

        @param is_selected 行が選択中ならTrue
        """
        if self.is_selected != is_selected:
            self.is_selected = is_selected
            self.update()

    def paintEvent(self, event) -> None:
        """
        セル背景色と選択枠を直接描画する
        """
        paint_cell_background_and_selection(
            self,
            bg_hex=self.bg_hex,
            is_selected=self.is_selected,
            is_first_col=self.is_first_col,
            is_last_col=self.is_last_col,
        )


class SmoothWheelScroller(QObject):
    """
    テスト項目テーブルのホイール操作を、行単位のガタつきではなく短い距離の滑らかな移動にするスクローラー
    """

    def __init__(self, scroll_bar, table: QWidget) -> None:
        super().__init__(table)
        # 動かす縦スクロールバー
        self._bar = scroll_bar
        # このテーブルの中で起きたホイールだけを拾う
        self._table = table
        # アニメーションの着地点（連続ホイールはここへ加算する）
        self._target = scroll_bar.value()

        self._anim = QPropertyAnimation(scroll_bar, b"value", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        scroll_bar.sliderPressed.connect(self._anim.stop)
        scroll_bar.valueChanged.connect(self._sync_target_if_idle)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def _sync_target_if_idle(self, value: int) -> None:
        """
        ドラッグなど、アニメーション以外でバーが動いたときは次のホイールの起点を合わせる

        @param value 現在のスクロール位置
        """
        if self._anim.state() != QPropertyAnimation.State.Running:
            self._target = value

    def eventFilter(self, watched, event) -> bool:
        """
        テーブル内のホイールイベントを受け取り、縦位置を少しずつアニメーションさせる

        @param watched イベントの宛先
        @param event イベント
        @return bool このホイールを処理したら True
        """
        if event.type() != QEvent.Type.Wheel or not isinstance(watched, QWidget):
            return False

        # このテーブルの外、またはスクロールバー自体の操作は触らない
        if watched is not self._table and not self._table.isAncestorOf(watched):
            return False
        if watched is self._bar or self._bar.isAncestorOf(watched):
            return False

        # トラックパッドのピクセル量を優先し、ノッチ式マウスは1段を約56pxにする
        delta_y = event.pixelDelta().y()
        if delta_y == 0:
            delta_y = int(event.angleDelta().y() / 120 * 56)
        if delta_y == 0:
            return False

        if self._anim.state() != QPropertyAnimation.State.Running:
            self._target = self._bar.value()

        # 上方向のホイール（正の delta）はスクロール値を減らす
        self._target = max(self._bar.minimum(), min(self._bar.maximum(), self._target - delta_y))
        self._anim.stop()
        self._anim.setStartValue(self._bar.value())
        self._anim.setEndValue(self._target)
        self._anim.start()
        return True


class RichMarkdownCellWidget(QWidget):
    """
    「テスト手順」列および「確認項目」列で、インラインコードコピー `[📋]`・※補足行装飾・全文薄字ガイド表示・直接背景＆選択枠描画・遅延生成ダブルクリック編集を両立するセルウィジェット
    """

    # テキストが編集・確定された際に（行モデル, 新テキスト）を通知するシグナル
    text_committed = Signal(object, str)
    # インラインコードがコピーされた際にコピー文字列を通知するシグナル
    snippet_copied = Signal(str)
    # セルがクリックされた際に行モデルを通知して行選択させるシグナル
    row_activated = Signal(object)

    def __init__(
        self,
        row_model: TestItemRow,
        mode: str,
        raw_text: str,
        is_excluded: bool,
        is_superseded: bool,
        bg_hex: str,
        is_ok: bool = False,
        highlight_query: str = "",
        effective_proc: EffectiveProcedure | None = None,
        is_selected: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        # 紐づく行データモデル（行追加・削除によるインデックスずれを防ぐためオブジェクト参照で保持）
        self.row_model = row_model
        # 表示モード（"procedure": テスト手順列 / "check": 確認項目列）
        self.mode = mode
        # セル自身の生テキスト（編集欄には常にこの生テキストを展開する）
        self.raw_text = raw_text
        # 不要（取り消し）行フラグ
        self.is_excluded = is_excluded
        # 過去ログ親行フラグ
        self.is_superseded = is_superseded
        # 行背景色
        self.bg_hex = bg_hex
        # 判定が○（テスト完了）かどうか
        self.is_ok = is_ok
        # 検索ハイライトに使う文字列
        self.highlight_query = highlight_query
        # テスト手順列用の省略解決結果
        self.effective_proc = effective_proc
        # 所属行が選択中かどうかのフラグ
        self.is_selected = is_selected
        # 抽出されたインラインコード配列
        self._snippets: List[str] = []
        # 編集モード中かどうかのフラグ（true: 編集中 / false: リッチ表示中）
        self._is_editing = False
        # 初期描画コスト削減のため、ダブルクリック時に初めて生成するエディタ参照
        self.editor: MultiLineCommitTextEdit | None = None

        self._build_ui()
        self._render_view()

    def _build_ui(self) -> None:
        """
        軽量表示用のリッチラベルのみを初期配置する（エディタは編集開始時に遅延生成する）
        """
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 6, 10, 6)
        self._layout.setSpacing(0)

        # 通常表示用のリッチテキストラベル（親paintEventの背景・選択枠が透けるよう透過にする）
        self.label = QLabel(self)
        self.label.setWordWrap(True)
        # 上揃えにしないと行高が足りないときに文頭が先に切れる
        self.label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.label.setStyleSheet("background-color: transparent;")
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.label.setOpenExternalLinks(False)
        self.label.linkActivated.connect(self._on_link_activated)
        self.label.installEventFilter(self)
        self._layout.addWidget(self.label)

    def paintEvent(self, event) -> None:
        """
        親QSSに影響されず確実にセル背景色と選択枠を描画する
        """
        paint_cell_background_and_selection(
            self,
            bg_hex=self.bg_hex,
            is_selected=self.is_selected,
            is_first_col=False,
            is_last_col=False,
        )

    def set_selected(self, is_selected: bool) -> None:
        """
        行選択状態を切り替えて即座に再描画する

        @param is_selected 行が選択中ならTrue
        """
        if self.is_selected != is_selected:
            self.is_selected = is_selected
            self.update()

    def _ensure_editor(self) -> MultiLineCommitTextEdit:
        """
        インライン編集用エディタを初回編集時にだけ生成して返す

        @return MultiLineCommitTextEdit 編集用テキストエディタ
        """
        if self.editor is None:
            editor = MultiLineCommitTextEdit(self)
            editor.setVisible(False)
            editor.setMinimumHeight(68)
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
            editor.commit_requested.connect(lambda _: self.commit_edit())
            editor.cancel_requested.connect(lambda _: self.cancel_edit())
            editor.installEventFilter(self)
            self._layout.addWidget(editor)
            self.editor = editor
        return self.editor

    def build_rendered_html(self) -> Tuple[str, List[str]]:
        """
        現在の状態に応じた表示用HTMLとコピーコード片を組み立てる

        @return Tuple[str, List[str]] (HTML文字列, コピーコード片リスト)
        """
        ok_muted = self.is_ok and not self.is_excluded and not self.is_superseded
        if self.mode == "procedure" and self.effective_proc is not None:
            html_str, snippets = RichTextFormatter.render_procedure_cell_html(
                raw_text=self.raw_text,
                inherited_premise=self.effective_proc.premise,
                inherited_action=self.effective_proc.action,
                is_full_inherited=self.effective_proc.is_full_inherited,
                is_premise_inherited=self.effective_proc.is_premise_inherited,
                is_excluded=self.is_excluded,
                is_superseded=self.is_superseded,
                is_ok=ok_muted,
                highlight_query=self.highlight_query,
            )
            return html_str, snippets

        html_str, snippets = RichTextFormatter.render_test_item_html(
            self.raw_text,
            is_excluded=self.is_excluded,
            is_superseded=self.is_superseded,
            is_ok=ok_muted,
            highlight_query=self.highlight_query,
        )
        return html_str, snippets

    def _render_view(self) -> None:
        """
        現在保持している生テキストと継承情報から表示HTMLを再描画し、背景を塗る
        """
        html_str, snippets = self.build_rendered_html()
        self._snippets = snippets
        self.label.setText(html_str)
        self.update()

    def update_visual_state(
        self,
        raw_text: str,
        is_excluded: bool,
        is_superseded: bool,
        bg_hex: str,
        is_ok: bool = False,
        highlight_query: str = "",
        effective_proc: EffectiveProcedure | None = None,
        is_selected: bool | None = None,
    ) -> None:
        """
        ウィジェットを再生成せずに背景色・選択枠・○の薄字・継承ガイド・検索ハイライトを高速更新する

        @param raw_text セル自身の生テキスト
        @param is_excluded 不要行フラグ
        @param is_superseded 過去ログ親行フラグ
        @param bg_hex 新しい背景色HEX
        @param is_ok 判定が○かどうか
        @param highlight_query 検索ハイライト文字列
        @param effective_proc テスト手順列の省略解決情報
        @param is_selected 選択状態（Noneなら現状維持）
        """
        need_html_rebuild = (
            self.raw_text != raw_text
            or self.is_excluded != is_excluded
            or self.is_superseded != is_superseded
            or self.is_ok != is_ok
            or self.highlight_query != highlight_query
            or self.effective_proc != effective_proc
        )
        bg_or_sel_changed = self.bg_hex != bg_hex
        if is_selected is not None and self.is_selected != is_selected:
            self.is_selected = is_selected
            bg_or_sel_changed = True

        self.raw_text = raw_text
        self.is_excluded = is_excluded
        self.is_superseded = is_superseded
        self.bg_hex = bg_hex
        self.is_ok = is_ok
        self.highlight_query = highlight_query
        self.effective_proc = effective_proc

        if need_html_rebuild:
            self._render_view()
        elif bg_or_sel_changed:
            self.update()

    def _on_link_activated(self, link: str) -> None:
        """
        `[📋]` リンクがクリックされた際、該当するインラインコード文字列だけをクリップボードへコピーする

        @param link リンク文字列（copy:インデックス）
        """
        self.row_activated.emit(self.row_model)
        if link.startswith("copy:"):
            idx_part = link.split(":", 1)[1]
            if idx_part.isdigit():
                idx = int(idx_part)
                if 0 <= idx < len(self._snippets):
                    code_text = self._snippets[idx]
                    QGuiApplication.clipboard().setText(code_text)
                    self.snippet_copied.emit(code_text)

    def eventFilter(self, watched, event) -> bool:
        """
        クリックで行選択、ダブルクリックで編集開始、エディタからのフォーカスアウトで編集確定を行う

        @param watched イベント発生元ウィジェット
        @param event イベント
        @return bool イベント処理済みならTrue
        """
        # ラベルのクリック・ダブルクリック制御
        if watched == self.label:
            if event.type() == event.Type.MouseButtonPress:
                self.row_activated.emit(self.row_model)
            elif event.type() == event.Type.MouseButtonDblClick:
                self.row_activated.emit(self.row_model)
                self.start_edit()
                return True

        # エディタからフォーカスが外れた場合は確定して閉じる
        if self.editor is not None and watched == self.editor and event.type() == event.Type.FocusOut:
            if self._is_editing:
                self.commit_edit()
            return False

        return super().eventFilter(watched, event)

    def start_edit(self) -> None:
        """
        ダブルクリック時にテキスト編集モードへ切り替える（ガイド文字を含めない生のテキストを編集する）
        """
        if self._is_editing:
            return
        self._is_editing = True
        editor = self._ensure_editor()
        editor.setPlainText(self.raw_text)
        self.label.setVisible(False)
        editor.setVisible(True)
        editor.setFocus()

        cursor = editor.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        editor.setTextCursor(cursor)

    def commit_edit(self) -> None:
        """
        編集内容を確定して表示モードへ戻す
        """
        if not self._is_editing or self.editor is None:
            return
        self._is_editing = False
        new_val = self.editor.toPlainText().strip()
        self.raw_text = new_val
        self.editor.setVisible(False)
        self.label.setVisible(True)
        self._render_view()
        self.text_committed.emit(self.row_model, new_val)

    def cancel_edit(self) -> None:
        """
        編集をキャンセルして元のテキスト表示に戻す
        """
        if not self._is_editing or self.editor is None:
            return
        self._is_editing = False
        self.editor.setVisible(False)
        self.label.setVisible(True)
