"""
メインウィンドウ（タイトル画面 ⇔ 単体テスト画面のスタック切替・設定ダイアログ起動・ウィンドウサイズ記憶）を担うモジュール
"""

from pathlib import Path
from PySide6.QtWidgets import QMainWindow, QStackedWidget
from app.core.config_manager import ConfigManager
from app.ui.styles import APP_STYLESHEET
from app.ui.title_view import TitleView
from app.ui.workspace_view import WorkspaceView
from app.ui.settings_dialog import SettingsDialog


class MainWindow(QMainWindow):
    """
    アプリケーションのルートウィンドウクラス
    """

    def __init__(self, config_mgr: ConfigManager) -> None:
        super().__init__()
        # 設定管理オブジェクト
        self.config_mgr = config_mgr

        # ==================================================
        # 1. ウィンドウ基本設定とグローバルスタイルシート適用
        # ==================================================
        self.setWindowTitle("単体テストランナー SFT-MD — AI Development Harness")
        self.resize(self.config_mgr.window_width, self.config_mgr.window_height)
        self.setStyleSheet(APP_STYLESHEET)

        # ==================================================
        # 2. 画面スタック（タイトル画面 ⇔ ワークスペース画面）の構築
        # ==================================================
        self.stack = QStackedWidget(self)
        self.stack.setObjectName("MainRoot")
        self.setCentralWidget(self.stack)

        # タイトル画面と単体テスト画面のインスタンス生成
        self.title_view = TitleView(self.config_mgr, self.stack)
        self.workspace_view = WorkspaceView(self.config_mgr, self.stack)

        self.stack.addWidget(self.title_view)
        self.stack.addWidget(self.workspace_view)

        # 画面間シグナルの接続
        self.title_view.file_selected.connect(self._on_file_selected)
        self.title_view.open_settings_requested.connect(self._on_open_settings)
        self.workspace_view.back_to_title_requested.connect(self._on_back_to_title)

    def _on_file_selected(self, md_path: Path) -> None:
        """
        タイトル画面でテスト仕様書（.md）が選択された際に単体テスト画面へ切り替える

        @param md_path 選択されたMarkdownファイルパス
        """
        if self.workspace_view.open_markdown_file(md_path):
            self.setWindowTitle(f"{md_path.name} — 単体テストランナー SFT-MD")
            self.stack.setCurrentWidget(self.workspace_view)

    def _on_back_to_title(self) -> None:
        """
        単体テスト画面からタイトル画面へ戻り、ファイル一覧を最新化する
        """
        self.setWindowTitle("単体テストランナー SFT-MD — AI Development Harness")
        self.title_view.refresh_file_list()
        self.stack.setCurrentWidget(self.title_view)

    def _on_open_settings(self) -> None:
        """
        設定ダイアログを開き、保存された場合はタイトル画面の表示を更新する
        """
        dlg = SettingsDialog(self.config_mgr, self)
        if dlg.exec():
            self.title_view.refresh_file_list()
            self.workspace_view.edit_tester.setText(self.config_mgr.test_author)

    def closeEvent(self, event) -> None:
        """
        ウィンドウ終了時に現在のウィンドウサイズと編集中データを自動保存する

        @param event クローズイベント
        """
        # テスト画面を開いている場合は念のため自動保存を実行する
        if self.stack.currentWidget() == self.workspace_view and self.config_mgr.auto_save:
            self.workspace_view.save_current_document(manual=False)

        # 現在のウィンドウ幅・高さを ini ファイルへ保存する
        self.config_mgr.window_width = self.width()
        self.config_mgr.window_height = self.height()
        self.config_mgr.save()
        super().closeEvent(event)
