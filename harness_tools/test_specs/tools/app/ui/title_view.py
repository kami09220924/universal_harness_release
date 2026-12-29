"""
タイトル画面（ソフトウェアロゴ・コピーライト・未完了/完了済みMDクイック一覧・ファイル選択・設定ボタン）を担うモジュール
"""

import shutil
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPalette
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QFileDialog,
    QMessageBox,
    QApplication,
)
from app.core.config_manager import ConfigManager
from app.core.md_parser_writer import MarkdownParserWriter
from app.ui.styles import COLOR_SELECTED_ROW, FONT_FAMILY_MAIN
from app.ui.tabs.editor_delegate import TableSelectionFrameDelegate
from app.ui.tabs.widgets import CellFrameWidget


class TitleView(QWidget):
    """
    EXE起動時に最初に表示されるスタイリッシュなタイトル＆ランチャー画面ウィジェット
    """

    # テスト対象のMarkdownファイルが選択された際にパスを通知するシグナル
    file_selected = Signal(Path)
    # 設定ダイアログを開く要求シグナル
    open_settings_requested = Signal()

    def __init__(self, config_mgr: ConfigManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # 設定管理オブジェクト
        self.config_mgr = config_mgr
        # 現在一覧に表示しているモード（"active": 未完了 / "completed": ENDフォルダ完了済み）
        self.list_mode: str = "active"
        # 現在一覧テーブルに並んでいるファイルパスのリスト
        self._listed_paths: list[Path] = []
        # 前回選択していた一覧行インデックス（選択枠の差分更新用）
        self._last_selected_row: int = -1

        self._build_ui()
        self.refresh_file_list()

    def _build_ui(self) -> None:
        """
        ヒーローバナー・メインアクションボタン・テスト仕様書クイック一覧カード・コピーライトフッタを構築する
        """
        # ==================================================
        # 1. ヒーロータイトルバナー（ダークスレート背景）
        # ==================================================
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        hero_banner = QFrame(self)
        hero_banner.setObjectName("HeroBanner")
        hero_banner.setStyleSheet(
            "QFrame#HeroBanner {"
            "  background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #2C2523, stop:1 #3A312E);"
            "  border-bottom: 3px solid #D96B43;"
            "}"
        )
        hero_lay = QVBoxLayout(hero_banner)
        hero_lay.setContentsMargins(48, 30, 48, 26)
        hero_lay.setSpacing(6)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(self._render_hero_logo())
        hero_lay.addWidget(logo_lbl, alignment=Qt.AlignmentFlag.AlignLeft)

        main_layout.addWidget(hero_banner)

        # ==================================================
        # 2. 中央コンテンツ領域（設定サマリバー ＋ アクションボタン ＋ クイック一覧）
        # ==================================================
        body_wrap = QWidget(self)
        body_lay = QVBoxLayout(body_wrap)
        body_lay.setContentsMargins(48, 24, 48, 20)
        body_lay.setSpacing(18)

        # アクションボタン＆設定ステータスカード
        action_card = QFrame(body_wrap)
        action_card.setObjectName("ActionCard")
        action_card.setStyleSheet(
            "QFrame#ActionCard { background-color: #FFFFFF; border: 1px solid #E0D9CC; border-radius: 10px; }"
        )
        action_lay = QHBoxLayout(action_card)
        action_lay.setContentsMargins(24, 16, 24, 16)
        action_lay.setSpacing(14)

        # 左側：現在のテスト担当者・対象フォルダの表示
        info_col = QVBoxLayout()
        info_col.setSpacing(4)
        self.lbl_current_author = QLabel()
        self.lbl_current_author.setStyleSheet("font-size: 14px; font-weight: bold; color: #2C2523;")
        """ self.lbl_current_dir = QLabel()
        self.lbl_current_dir.setStyleSheet("font-size: 12px; color: #64748B;") """
        info_col.addWidget(self.lbl_current_author)
        # info_col.addWidget(self.lbl_current_dir)
        action_lay.addLayout(info_col, stretch=1)

        # 右側：メイン操作ボタン（ファイル選択・設定・終了）
        btn_open_dialog = QPushButton("📂 ファイル選択")
        btn_open_dialog.setObjectName("PrimaryButton")
        btn_open_dialog.setStyleSheet(
            "QPushButton#PrimaryButton { padding: 10px 22px; font-size: 14px; font-weight: bold; }"
        )
        btn_open_dialog.clicked.connect(self._on_browse_file)

        btn_settings = QPushButton("⚙️")
        btn_settings.setStyleSheet("padding: 10px 18px; font-size: 13px;")
        btn_settings.clicked.connect(self.open_settings_requested.emit)

        btn_quit = QPushButton("×")
        btn_quit.setStyleSheet("padding: 10px 16px; font-size: 13px; color: #A20;")
        btn_quit.clicked.connect(QApplication.instance().quit)

        action_lay.addWidget(btn_open_dialog)
        action_lay.addWidget(btn_settings)
        action_lay.addWidget(btn_quit)
        body_lay.addWidget(action_card)

        # ==================================================
        # 3. 対象フォルダ内のテスト仕様書クイック一覧テーブル
        # ==================================================
        list_header_row = QHBoxLayout()
        list_title = QLabel("📋 テスト仕様書一覧")
        list_title.setStyleSheet("font-size: 14px; font-weight: bold; color: #2C2523;")
        list_header_row.addWidget(list_title)
        list_header_row.addStretch()

        # 未完了（test_specs）/ 完了済み（END）切り替えトグルボタン
        self.btn_mode_active = QPushButton("未完了")
        self.btn_mode_completed = QPushButton("完了済")
        self.btn_mode_active.clicked.connect(lambda: self._switch_list_mode("active"))
        self.btn_mode_completed.clicked.connect(lambda: self._switch_list_mode("completed"))

        btn_reload = QPushButton("🔄")
        btn_reload.clicked.connect(self.refresh_file_list)

        list_header_row.addWidget(self.btn_mode_active)
        list_header_row.addWidget(self.btn_mode_completed)
        list_header_row.addWidget(btn_reload)
        body_lay.addLayout(list_header_row)

        # ファイル一覧テーブル
        self.file_table = QTableWidget(0, 6, body_wrap)
        self.file_table.setHorizontalHeaderLabels(
            ["ファイル名", "タイトル", "進捗（済/合計）", "内訳", "更新日時", "操作"]
        )
        self.file_table.verticalHeader().setVisible(False)
        self.file_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.file_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.file_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.file_table.setAlternatingRowColors(True)

        # 選択行のハイライトを薄いアイボリー＋全列貫通オレンジ選択枠にする
        list_palette = self.file_table.palette()
        list_palette.setColor(QPalette.ColorRole.Highlight, QColor(COLOR_SELECTED_ROW))
        list_palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#2C2523"))
        self.file_table.setPalette(list_palette)
        self.file_table.setItemDelegate(TableSelectionFrameDelegate(self.file_table))
        self.file_table.itemSelectionChanged.connect(self._on_file_selection_changed)

        f_header = self.file_table.horizontalHeader()
        f_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        f_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        f_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        f_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        f_header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        f_header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)

        self.file_table.setColumnWidth(0, 240)
        self.file_table.setColumnWidth(2, 140)
        self.file_table.setColumnWidth(3, 160)
        self.file_table.setColumnWidth(4, 145)
        self.file_table.setColumnWidth(5, 160)

        self.file_table.cellDoubleClicked.connect(self._on_row_double_clicked)
        body_lay.addWidget(self.file_table, stretch=1)

        main_layout.addWidget(body_wrap, stretch=1)

        # ==================================================
        # 4. 下部コピーライト・バージョンフッタバー
        # ==================================================
        footer = QFrame(self)
        footer.setObjectName("TitleFooter")
        footer.setStyleSheet(
            "QFrame#TitleFooter { background-color: #F4F1EA; border-top: 1px solid #E0D9CC; }"
        )
        footer_lay = QHBoxLayout(footer)
        footer_lay.setContentsMargins(48, 10, 48, 10)

        copy_lbl = QLabel(
            "Version 1.0.0  |  Copyright © 2026 Kaban-Mochi / Spec-First TDD AI Development Harness. All rights reserved."
        )
        copy_lbl.setStyleSheet("color: #6E655F; font-size: 11px;")
        footer_lay.addWidget(copy_lbl)
        footer_lay.addStretch()

        shortcut_lbl = QLabel("Powered by Python & PySide6 (Qt6 Native Engine)")
        shortcut_lbl.setStyleSheet("color: #A39E93; font-size: 11px;")
        footer_lay.addWidget(shortcut_lbl)

        main_layout.addWidget(footer)

    def _render_hero_logo(self) -> QPixmap:
        """
        ヒーロー用の SFT-MD ロゴを画像として描く（テキストの「SFT-MD」ラベルの代わり）

        @return QPixmap 透過背景のロゴ画像
        """
        # 高DPIでもボケないよう、実ピクセル倍で描いてから論理サイズに戻す
        dpr = self.devicePixelRatioF() or 1.0
        logical_w = 560
        logical_h = 88
        pixmap = QPixmap(int(logical_w * dpr), int(logical_h * dpr))
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # 左のマークはウィンドウと同じアイコン画像。ファイルが無いときだけ手描きに戻す
        mark = QPixmap(str(self._app_icon_path()))

        # アイコンが読めた場合は、以前の手描きと同じ 64px 枠に収めて描く
        if not mark.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawPixmap(QRectF(0, 12, 64, 64), mark, QRectF(mark.rect()))
        else:
            # アイコンファイルが無いときの手描き（テラコッタの角丸＋白い仕様書）
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#D96B43"))
            painter.drawRoundedRect(QRectF(0, 12, 64, 64), 16, 16)

            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#FAF8F5"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawRoundedRect(QRectF(18, 28, 20, 28), 3, 3)
            painter.drawLine(QPointF(23, 36), QPointF(33, 36))
            painter.drawLine(QPointF(23, 42), QPointF(33, 42))

            check = QPainterPath()
            check.moveTo(34, 48)
            check.lineTo(40, 55)
            check.lineTo(52, 38)
            painter.setPen(QPen(QColor("#FAF8F5"), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(check)

        # SFT は SVG の字（app/ui/sft_wordmark.svg）。戻すときはこの3行をコメントし、直下の drawText を戻す
        wordmark = self._render_sft_wordmark(dpr)
        if wordmark is not None:
            painter.drawPixmap(80, 8, wordmark)
            md_x = 80 + (wordmark.width() / dpr) + 16
        else:
            md_x = 188

        # 戻すときは上の SVG 描画をコメントし、この3行のコメントを外す
        # painter.setPen(QColor("#FAF8F5"))
        # painter.setFont(QFont("Segoe UI", 28, QFont.Weight.DemiBold))
        # painter.drawText(QRectF(80, 10, 120, 44), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "SFT")

        # MD をオレンジのピルに入れる
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F4A261"))
        painter.drawRoundedRect(QRectF(md_x, 16, 64, 32), 9, 9)
        painter.setPen(QColor("#2C2523"))
        painter.setFont(QFont("Segoe UI", 15, QFont.Weight.Bold))
        painter.drawText(QRectF(md_x, 16, 64, 32), Qt.AlignmentFlag.AlignCenter, "MD")

        # 下段の日本語サブタイトル
        painter.setPen(QColor("#C7BFB0"))
        painter.setFont(QFont(FONT_FAMILY_MAIN, 11))
        painter.drawText(
            QRectF(80, 52, 420, 26),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "単体テスト仕様書ランナー",
        )
        painter.end()
        return pixmap

    def _app_icon_path(self) -> Path:
        """
        タイトル左に出すアプリアイコン PNG の実ファイルパスを返す

        @return Path 開発時はソース横、EXE 時は同梱先
        """
        # PyInstaller で固めたときは展開先、それ以外はこのファイルの隣
        if getattr(sys, "frozen", False):
            return Path(sys._MEIPASS) / "app" / "ui" / "app_icon.png"

        return Path(__file__).resolve().parent / "app_icon.png"

    def _sft_svg_path(self) -> Path:
        """
        SFT ワードマーク SVG の実ファイルパスを返す

        @return Path 開発時はソース横、EXE 時は同梱先
        """
        # PyInstaller で固めたときは展開先、それ以外はこのファイルの隣
        if getattr(sys, "frozen", False):
            return Path(sys._MEIPASS) / "app" / "ui" / "sft_wordmark.svg"
        return Path(__file__).resolve().parent / "sft_wordmark.svg"

    def _render_sft_wordmark(self, dpr: float) -> QPixmap | None:
        """
        SFT の文字を SVG から画像にする

        @param dpr 画面のデバイスピクセル比
        @return QPixmap 描画できた画像。SVG が読めなければ None
        """
        svg_path = self._sft_svg_path()
        if not svg_path.is_file():
            return None

        renderer = QSvgRenderer(str(svg_path))
        if not renderer.isValid():
            return None

        # バナーに収まる高さへ縮小し、幅は SVG の比率のままにする
        logical_h = 40
        src = renderer.defaultSize()
        logical_w = max(1, int(src.width() * logical_h / max(1, src.height())))

        pixmap = QPixmap(int(logical_w * dpr), int(logical_h * dpr))
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)

        svg_painter = QPainter(pixmap)
        svg_painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(svg_painter)
        svg_painter.end()
        return pixmap

    def _switch_list_mode(self, mode: str) -> None:
        """
        一覧の表示モード（未完了 / END完了済み）を切り替える

        @param mode "active" | "completed"
        """
        self.list_mode = mode
        self.refresh_file_list()

    def refresh_file_list(self) -> None:
        """
        現在の設定値と選択モードに基づいてテスト仕様書（.md）の一覧と進捗を再読み込みする
        """
        # ==================================================
        # 1. 設定サマリ表示とトグルボタンスタイルの更新
        # ==================================================
        specs_dir = self.config_mgr.get_test_specs_dir()
        end_dir = self.config_mgr.get_completed_dir(specs_dir)

        self.lbl_current_author.setText(f"👤 テスト担当者:  {self.config_mgr.test_author}")
        # self.lbl_current_dir.setText(f"📁  {specs_dir}   （完了移動先: {end_dir.name}/）")

        act_css = (
            "QPushButton { background-color: #D96B43; color: #FFFFFF; border: 1px solid #C25934; "
            "border-radius: 6px; padding: 5px 14px; font-weight: bold; }"
        )
        inact_css = (
            "QPushButton { background-color: #FFFFFF; color: #6E655F; border: 1px solid #DED8CC; "
            "border-radius: 6px; padding: 5px 14px; }"
            "QPushButton:hover { background-color: #F5F2EB; }"
        )
        self.btn_mode_active.setStyleSheet(act_css if self.list_mode == "active" else inact_css)
        self.btn_mode_completed.setStyleSheet(act_css if self.list_mode == "completed" else inact_css)

        # ==================================================
        # 2. 対象フォルダ内の .md ファイル走査（00_README.md は除外）
        # ==================================================
        target_dir = specs_dir if self.list_mode == "active" else end_dir
        self._listed_paths = []

        if target_dir.exists():
            for p in sorted(target_dir.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True):
                if p.name.upper() == "00_README.MD" or p.name.upper() == "README.MD":
                    continue
                self._listed_paths.append(p)

        # ==================================================
        # 3. テーブルへの行描画
        # ==================================================
        self.file_table.setRowCount(len(self._listed_paths))
        self._last_selected_row = -1
        for idx, md_path in enumerate(self._listed_paths):
            try:
                doc = MarkdownParserWriter.parse_file(md_path)
                counts = doc.get_summary_counts()
                title_text = doc.title or md_path.stem
                prog_text = f"{counts['done']} / {counts['total']} 件"
                detail_text = f"○:{counts['ok']}   ×:{counts['ng']}   △:{counts['pending']}"
                has_ng = counts["ng"] > 0
            except Exception:
                title_text = md_path.stem
                prog_text = "- / -"
                detail_text = "解析エラー"
                has_ng = False

            from datetime import datetime
            mtime_str = datetime.fromtimestamp(md_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")

            name_it = QTableWidgetItem(md_path.name)
            name_it.setFont(QFont(FONT_FAMILY_MAIN, 10, QFont.Weight.Bold))

            title_it = QTableWidgetItem(title_text)

            prog_it = QTableWidgetItem(prog_text)
            prog_it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            prog_it.setFont(QFont("Cascadia Mono", 10, QFont.Weight.Bold))

            det_it = QTableWidgetItem(detail_text)
            det_it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if has_ng:
                det_it.setForeground(QColor("#B91C1C"))
                det_it.setFont(QFont(FONT_FAMILY_MAIN, 10, QFont.Weight.Bold))

            dt_it = QTableWidgetItem(mtime_str)
            dt_it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            self.file_table.setItem(idx, 0, name_it)
            self.file_table.setItem(idx, 1, title_it)
            self.file_table.setItem(idx, 2, prog_it)
            self.file_table.setItem(idx, 3, det_it)
            self.file_table.setItem(idx, 4, dt_it)

            # 操作列ボタン（開く ＋ ENDフォルダモード時は「未完了へ戻す」ボタン。交互背景＋選択枠を描画）
            row_bg_hex = "#FDFCFB" if (idx % 2 == 1) else "#FFFFFF"
            op_wrap = CellFrameWidget(bg_hex=row_bg_hex, is_last_col=True)
            op_lay = QHBoxLayout(op_wrap)
            op_lay.setContentsMargins(6, 3, 6, 3)
            op_lay.setSpacing(6)

            btn_open = QPushButton("テストを開く")
            btn_open.setObjectName("PrimaryButton")
            btn_open.setStyleSheet("padding: 4px 10px; font-size: 12px; color: #2C2523;")
            btn_open.clicked.connect(lambda checked=False, p=md_path: self.file_selected.emit(p))
            op_lay.addWidget(btn_open)

            if self.list_mode == "completed":
                btn_restore = QPushButton("戻す")
                btn_restore.setToolTip("ENDフォルダから未完了フォルダ（test_specs）へ戻します")
                btn_restore.setStyleSheet("padding: 4px 8px; font-size: 11px;")
                btn_restore.clicked.connect(lambda checked=False, p=md_path: self._restore_from_end(p))
                op_lay.addWidget(btn_restore)

            self.file_table.setCellWidget(idx, 5, op_wrap)
            self.file_table.setRowHeight(idx, 44)

    def _on_file_selection_changed(self) -> None:
        """
        ファイル一覧の選択行が変わった際、操作列（右端）の選択枠・薄背景も連動して更新する
        """
        sel_model = self.file_table.selectionModel()
        curr = self.file_table.currentRow()
        if sel_model is None or not sel_model.isRowSelected(curr, self.file_table.rootIndex()):
            curr = -1

        if self._last_selected_row >= 0 and self._last_selected_row != curr:
            prev_w = self.file_table.cellWidget(self._last_selected_row, 5)
            if isinstance(prev_w, CellFrameWidget):
                prev_w.set_selected(False)
        if curr >= 0:
            curr_w = self.file_table.cellWidget(curr, 5)
            if isinstance(curr_w, CellFrameWidget):
                curr_w.set_selected(True)
        self._last_selected_row = curr

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        """
        一覧の行がダブルクリックされた際に該当ファイルを開く

        @param row ダブルクリックされた行インデックス
        @param _col 列インデックス
        """
        if 0 <= row < len(self._listed_paths):
            self.file_selected.emit(self._listed_paths[row])

    def _on_browse_file(self) -> None:
        """
        ファイル選択ダイアログを開いて任意の .md テスト仕様書を選択する
        """
        start_dir = str(self.config_mgr.get_test_specs_dir())
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "単体テスト仕様書（Markdown）を選択",
            start_dir,
            "Markdown Files (*.md);;All Files (*)",
        )
        if chosen:
            self.file_selected.emit(Path(chosen))

    def _restore_from_end(self, end_file_path: Path) -> None:
        """
        ENDフォルダ内の完了済みファイルを元の未完了フォルダへ戻す

        @param end_file_path ENDフォルダ内のファイルパス
        """
        dest_dir = self.config_mgr.get_test_specs_dir()
        dest_path = dest_dir / end_file_path.name
        try:
            shutil.move(str(end_file_path), str(dest_path))
            self.refresh_file_list()
        except Exception as e:
            QMessageBox.critical(self, "移動エラー", f"ファイルの移動に失敗しました:\n{e}")
