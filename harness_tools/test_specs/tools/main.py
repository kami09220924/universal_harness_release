"""
Spec-First TDD 単体テスト実行デスクトップGUIアプリ エントリポイント
"""

import sys
from pathlib import Path
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication
from app.core.config_manager import ConfigManager
from app.ui.main_window import MainWindow
from app.ui.styles import FONT_FAMILY_MAIN


def _app_icon_path() -> Path:
    """
    ウィンドウアイコン（PNG）の実ファイルパスを返す

    @return Path 開発時はソース横、EXE 時は同梱先
    """
    # PyInstaller で固めたときは展開先、それ以外は UI フォルダ
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "app" / "ui" / "app_icon.png"

    return Path(__file__).resolve().parent / "app" / "ui" / "app_icon.png"


def main() -> None:
    """
    アプリケーションを初期化してメインウィンドウを起動する
    """
    # ==================================================
    # 1. Qtアプリケーションと設定管理の初期化
    # ==================================================
    app = QApplication(sys.argv)
    app.setApplicationName("Spec-First Unit Test Runner")
    # 画面全体のフォントをメイリオにする（游ゴシック系の既定フォントを使わない）
    app.setFont(QFont(FONT_FAMILY_MAIN, 10))

    # タイトルバーとタスクバーに出すアイコン。ファイルが無いときは Qt の既定のまま起動する
    icon_path = _app_icon_path()

    # 同梱漏れでも起動は止めない
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    # harness.ini の読み込み
    config_mgr = ConfigManager()

    # ==================================================
    # 2. メインウィンドウの生成・表示（コマンドライン引数でのMD直接指定にも対応）
    # ==================================================
    window = MainWindow(config_mgr)
    window.show()

    # コマンドライン引数に .md ファイルが渡された場合は直接そのファイルを開く
    if len(sys.argv) >= 2:
        arg_path = Path(sys.argv[1]).resolve()
        if arg_path.exists() and arg_path.suffix.lower() == ".md":
            window._on_file_selected(arg_path)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
