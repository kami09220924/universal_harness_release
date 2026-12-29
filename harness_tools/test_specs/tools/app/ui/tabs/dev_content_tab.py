"""
タブ3「3. 開発内容・情報」の小見出しごとのBox表示、Markdownリッチ装飾（太字・インラインコード・コードブロック・個別コピー）、およびダブルクリック編集を担うモジュール
"""

from typing import List
from PySide6.QtCore import Qt, QUrl, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QTextDocument
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QScrollArea,
    QFrame,
    QLabel,
    QTextBrowser,
    QLineEdit,
    QPushButton,
    QSizePolicy,
)
from app.core.md_models import TestSpecDocument, DevSectionBox
from app.ui.styles import FONT_FAMILY_MAIN, RichTextFormatter
from app.ui.tabs.editor_delegate import MultiLineCommitTextEdit


class EditableDevBoxCard(QFrame):
    """
    「3. 開発内容・情報」の1つの小見出し（###）をカード枠で表示し、ダブルクリックで編集できるコンポーネント
    """

    # 内容が確定・変更された際に発火するシグナル
    box_changed = Signal()
    # インラインコードまたはコードブロックがコピーされた際に通知メッセージを投げるシグナル
    snippet_copied = Signal(str)

    def __init__(self, box_model: DevSectionBox, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # このカードが保持する DevSectionBox データモデル
        self.box_model = box_model
        # 現在抽出されているコピー対象コード片の配列
        self._code_snippets: List[str] = []
        # 編集モード中かどうかのフラグ（true: エディタ表示中 / false: リッチビュー表示中）
        self._is_editing = False
        # 高さ計測に使う、直前に描画したリッチHTML
        self._last_html = ""

        # カードが親レイアウトに潰されないよう縦方向はMinimumExpandingに設定する
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setStyleSheet(
            "EditableDevBoxCard {"
            "  background-color: #FFFFFF;"
            "  border: 1px solid #E0D9CC;"
            "  border-radius: 8px;"
            "}"
        )
        self._build_ui()
        self._refresh_display()

    def _build_ui(self) -> None:
        """
        カード内のヘッダ・リッチ表示領域・編集用テキスト領域を構築する
        """
        # ==================================================
        # 1. カードヘッダ（小見出しタイトル ＋ 編集ボタン）
        # ==================================================
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(18, 14, 18, 16)
        self.main_layout.setSpacing(10)

        header_layout = QHBoxLayout()
        # 通常表示時の小見出しラベル
        self.heading_label = QLabel()
        self.heading_label.setStyleSheet(
            "font-size: 14px; font-weight: bold; color: #2C2523; "
            "border-left: 4px solid #D96B43; padding-left: 8px;"
        )
        header_layout.addWidget(self.heading_label, stretch=1)

        # 編集モード時の小見出し入力欄（初期非表示）
        self.heading_edit = QLineEdit()
        self.heading_edit.setVisible(False)
        header_layout.addWidget(self.heading_edit, stretch=1)

        # 編集開始・確定トグルボタン
        self.edit_btn = QPushButton("✏️ 編集")
        self.edit_btn.setStyleSheet("padding: 3px 10px; font-size: 11px;")
        self.edit_btn.clicked.connect(self._toggle_edit_mode)
        header_layout.addWidget(self.edit_btn)

        self.main_layout.addLayout(header_layout)

        # ==================================================
        # 2. リッチMarkdown表示ブラウザと編集用エディタの構築
        # ==================================================
        # リッチHTML表示用の QTextBrowser（内部スクロールは出さず全文を広げて親ScrollAreaでスクロールさせる）
        self.viewer = QTextBrowser(self)
        self.viewer.setOpenLinks(False)
        self.viewer.setFrameShape(QFrame.Shape.NoFrame)
        self.viewer.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewer.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.viewer.setStyleSheet("background-color: transparent; border: none;")
        self.viewer.anchorClicked.connect(self._on_anchor_clicked)
        # ダブルクリックで編集モードへ入るようにビューアのviewportにイベントフィルタを設定する
        self.viewer.viewport().installEventFilter(self)
        self.main_layout.addWidget(self.viewer)

        # 編集モード用のマルチラインエディタ（Enter改行、Ctrl+Enter確定、初期非表示）
        self.body_editor = MultiLineCommitTextEdit(self)
        self.body_editor.setVisible(False)
        self.body_editor.setMinimumHeight(200)
        self.body_editor.setStyleSheet(
            "QPlainTextEdit {"
            "  background-color: #FAF8F5;"
            "  border: 2px solid #D96B43;"
            "  border-radius: 6px;"
            "  padding: 8px;"
            "  font-family: 'Noto Sans JP', 'Meiryo', sans-serif;"
            "  font-size: 13px;"
            "}"
        )
        self.body_editor.commit_requested.connect(lambda _: self._commit_edit())
        self.body_editor.cancel_requested.connect(lambda _: self._cancel_edit())
        self.main_layout.addWidget(self.body_editor)

    def showEvent(self, event) -> None:
        """
        タブが画面に表示されたタイミングで実際の横幅に基づいて初期縦幅を正確に再計算する
        """
        super().showEvent(event)
        QTimer.singleShot(0, self.recalculate_viewer_height)

    def resizeEvent(self, event) -> None:
        """
        ウィンドウ幅が変わった際にテキスト折り返し高さを再計算して見切れを防ぐ
        """
        super().resizeEvent(event)
        if not self._is_editing:
            self.recalculate_viewer_height()

    def eventFilter(self, watched, event) -> bool:
        """
        ビューアまたはカード上のダブルクリックを検知して編集モードを開始する

        @param watched イベント発生元オブジェクト
        @param event イベントオブジェクト
        @return bool イベントを消費した場合はTrue
        """
        if watched == self.viewer.viewport() and event.type() == event.Type.MouseButtonDblClick:
            self.start_edit()
            return True
        return super().eventFilter(watched, event)

    def mouseDoubleClickEvent(self, event) -> None:
        """
        カード枠や見出しがダブルクリックされた際にも編集モードを開始する
        """
        self.start_edit()
        super().mouseDoubleClickEvent(event)

    def _refresh_display(self) -> None:
        """
        モデルのMarkdownテキストをリッチHTMLに変換してビューアへ反映し、高さを自動調整する
        """
        self.heading_label.setText(self.box_model.heading)
        rendered_html, snippets = RichTextFormatter.render_dev_box_html(self.box_model.body_markdown)
        self._code_snippets = snippets
        self._last_html = rendered_html
        self.viewer.setHtml(rendered_html)
        self.recalculate_viewer_height()
        QTimer.singleShot(20, self.recalculate_viewer_height)

    def recalculate_viewer_height(self) -> None:
        """
        初期表示時でも「編集→確定」後と同じく全文が潰れずに広がるよう、非表示中でも測れる文書で高さを確定させる
        """
        # ビューアの実幅（まだレイアウト前なら親幅、それも無ければ880pxを基準にする）
        avail_width = self.viewer.viewport().width()
        if avail_width < 300:
            parent_w = self.width()
            avail_width = parent_w - 56 if parent_w > 400 else 880

        # ウィジェットが画面に出る前でも高さが取れるよう、別ドキュメントでHTMLを流し込む
        measure = QTextDocument()
        measure.setDefaultFont(QFont(FONT_FAMILY_MAIN, 10))
        measure.setHtml(self._last_html)
        measure.setTextWidth(float(max(320, avail_width)))
        doc_height = int(measure.size().height())

        # 実測が極端に小さいときだけ、文字数からの下限で潰しを防ぐ
        text_len = len(self.box_model.body_markdown.strip())
        raw_lines = self.box_model.body_markdown.count("\n") + 1
        fallback_h = max(72, max(raw_lines, (text_len // 36) + 1) * 22 + 24)
        if doc_height < 40 and text_len > 20:
            target_h = max(72, fallback_h)
        else:
            target_h = max(72, doc_height + 28)

        self.viewer.setFixedHeight(target_h)
        # カード自体の最小高さを本文に合わせて、スクロール領域に押し潰されないようにする
        self.setMinimumHeight(target_h + 78)
        self.updateGeometry()

    def _on_anchor_clicked(self, url: QUrl) -> None:
        """
        インラインコードやコードブロック横の [📋] リンクがクリックされた際にクリップボードへコピーする

        @param url クリックされたリンクURL（copy:インデックス）
        """
        scheme_str = url.toString()
        if scheme_str.startswith("copy:"):
            idx_str = scheme_str.split(":", 1)[1]
            if idx_str.isdigit():
                idx = int(idx_str)
                if 0 <= idx < len(self._code_snippets):
                    target_text = self._code_snippets[idx]
                    QGuiApplication.clipboard().setText(target_text)
                    self.snippet_copied.emit(target_text)

    def _toggle_edit_mode(self) -> None:
        """
        編集ボタン押下時に表示モードと編集モードを切り替える
        """
        if self._is_editing:
            self._commit_edit()
        else:
            self.start_edit()

    def start_edit(self) -> None:
        """
        Markdown編集モードへ切り替える
        """
        if self._is_editing:
            return
        self._is_editing = True
        self.heading_edit.setText(self.box_model.heading)
        self.body_editor.setPlainText(self.box_model.body_markdown)

        # 画面に収まる高さにする。表示中の箱より大きくすると、親スクロールの外に編集欄が埋もれる
        editor_h = self._editor_height_fitting_viewport()
        self.body_editor.setMinimumHeight(editor_h)
        self.body_editor.setMaximumHeight(editor_h)

        self.heading_label.setVisible(False)
        self.viewer.setVisible(False)
        self.heading_edit.setVisible(True)
        self.body_editor.setVisible(True)
        self.setMinimumHeight(editor_h + 88)
        self.setMaximumHeight(editor_h + 96)
        self.edit_btn.setText("✔ 確定")
        self.edit_btn.setObjectName("PrimaryButton")
        self.body_editor.setFocus()
        QTimer.singleShot(0, self._reveal_in_parent_scroll)

    def _editor_height_fitting_viewport(self) -> int:
        """
        編集欄を、見えているスクロール領域の中に収まる高さで返す

        @return int エディタの高さ（ピクセル）
        """
        # 親のスクロールが見つかるまでの仮の可視高さ
        viewport_h = 520
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                viewport_h = max(280, parent.viewport().height())
                break
            parent = parent.parentWidget()

        # 見出しと確定ボタンの分を残し、元の表示高さも超えない
        cap = max(160, viewport_h - 170)
        return max(160, min(self.viewer.height(), cap))

    def _reveal_in_parent_scroll(self) -> None:
        """
        このカードの頭が親スクロールの中に入るまでスクロールする
        """
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(self, 12, 24)
                return
            parent = parent.parentWidget()

    def _release_edit_height_cap(self) -> None:
        """
        編集用に付けたカードとエディタの高さ上限を外して、表示高さの再計算に戻す
        """
        self.body_editor.setMinimumHeight(0)
        self.body_editor.setMaximumHeight(16777215)
        self.setMaximumHeight(16777215)

    def _commit_edit(self) -> None:
        """
        編集内容をモデルに保存してリッチ表示モードへ戻す
        """
        if not self._is_editing:
            return
        self._is_editing = False
        self.box_model.heading = self.heading_edit.text().strip() or "項目"
        self.box_model.body_markdown = self.body_editor.toPlainText().strip()
        self._release_edit_height_cap()

        self.heading_edit.setVisible(False)
        self.body_editor.setVisible(False)
        self.heading_label.setVisible(True)
        self.viewer.setVisible(True)
        self.edit_btn.setText("✏️ 編集")
        self._refresh_display()
        self.box_changed.emit()

    def _cancel_edit(self) -> None:
        """
        編集をキャンセルして元の表示に戻す
        """
        if not self._is_editing:
            return
        self._is_editing = False
        self._release_edit_height_cap()
        self.heading_edit.setVisible(False)
        self.body_editor.setVisible(False)
        self.heading_label.setVisible(True)
        self.viewer.setVisible(True)
        self.edit_btn.setText("✏️ 編集")
        self.recalculate_viewer_height()


class DevContentTab(QWidget):
    """
    「3. 開発内容・情報」全体をスクロール可能なBoxカード群として表示・管理するタブウィジェット
    """

    # いずれかのBoxが編集・追加された際に発火するシグナル
    data_changed = Signal()
    # コード片がコピーされた際に通知するシグナル
    snippet_copied = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.doc: TestSpecDocument | None = None
        self._cards: List[EditableDevBoxCard] = []
        self._build_ui()

    def _build_ui(self) -> None:
        """
        スクロール領域と上部ガイドバーを構築する
        """
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        top_bar = QHBoxLayout()
        guide = QLabel(
            "💡 [📋] ...コピー　ダブルクリック...編集"
        )
        guide.setStyleSheet("color: #6E655F; font-size: 12px;")
        top_bar.addWidget(guide)
        top_bar.addStretch()

        # 他の追加ボタンと同じくオレンジ（PrimaryButton）に設定する
        add_box_btn = QPushButton("＋ 追加")
        add_box_btn.setObjectName("PrimaryButton")
        add_box_btn.clicked.connect(self._on_add_box)
        top_bar.addWidget(add_box_btn)
        layout.addLayout(top_bar)

        # カード一覧を格納するスクロールエリア（最初から縦スクロールが効くよう設定）
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setStyleSheet("background-color: transparent;")

        self.cards_container = QWidget()
        self.cards_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 10, 20)
        self.cards_layout.setSpacing(16)
        # ビューポートより中身が長いときは等分割で潰さず、縦スクロールを出す
        self.cards_layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        self.scroll_area.setWidget(self.cards_container)

        layout.addWidget(self.scroll_area, stretch=1)

    def showEvent(self, event) -> None:
        """
        開発内容タブに切り替わった瞬間に全カードの高さを再計算して親スクロールを確実に有効化する
        """
        super().showEvent(event)
        for card in self._cards:
            card.recalculate_viewer_height()

    def load_document(self, doc: TestSpecDocument) -> None:
        """
        TestSpecDocument の dev_boxes からカードウィジェット群を生成する

        @param doc 読み込んだテスト仕様書モデル
        """
        self.doc = doc
        self._cards = []

        # 既存のカードウィジェットをすべて破棄する
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # 各 DevSectionBox のカードを生成して配置する
        for box in doc.dev_boxes:
            card = EditableDevBoxCard(box, self.cards_container)
            card.box_changed.connect(self.data_changed.emit)
            card.snippet_copied.connect(self.snippet_copied.emit)
            self.cards_layout.addWidget(card)
            self._cards.append(card)

        self.cards_layout.addStretch()

    def _on_add_box(self) -> None:
        """
        新しい開発内容セクションBoxを末尾に追加する
        """
        if self.doc is None:
            return
        new_box = DevSectionBox(heading="新規セクション", body_markdown="- 仕様内容をここに記載")
        self.doc.dev_boxes.append(new_box)
        self.load_document(self.doc)
        self.data_changed.emit()

        # 追加したカードが画面の下にできるので、そこまでスクロールする
        QTimer.singleShot(0, self._scroll_to_last_card)
        QTimer.singleShot(40, self._scroll_to_last_card)

    def _scroll_to_last_card(self) -> None:
        """
        一番下の開発内容カードが見える位置までスクロールする
        """
        if not self._cards:
            return
        self.scroll_area.ensureWidgetVisible(self._cards[-1], 0, 28)
