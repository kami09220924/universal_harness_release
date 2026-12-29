"""
harness.ini の設定（デフォルトテスト担当者、対象フォルダパス、完了フォルダ名、自動保存、Ctrl+Q次行自動移動）をGUI上で編集・保存する設定ダイアログモジュール
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLabel,
    QLineEdit,
    QCheckBox,
    QPushButton,
    QFileDialog,
    QWidget,
    QFrame,
)
from app.core.config_manager import ConfigManager


class SettingsDialog(QDialog):
    """
    設定ファイル（harness.ini）の項目を編集するモーダルダイアログクラス
    """

    def __init__(self, config_mgr: ConfigManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # 設定管理オブジェクト
        self.config_mgr = config_mgr

        self.setWindowTitle("環境設定（harness.ini）")
        self.setMinimumWidth(560)
        self._build_ui()
        self._load_current_values()

    def _build_ui(self) -> None:
        """
        ダイアログのフォームUIと保存・キャンセルボタンを構築する
        """
        # ==================================================
        # 1. ヘッダと設定フォームの構築
        # ==================================================
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 20, 24, 20)
        main_layout.setSpacing(16)

        title_lbl = QLabel("⚙️ テストランナー＆ハーネス設定")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: bold; color: #0F172A;")
        main_layout.addWidget(title_lbl)

        path_info_lbl = QLabel(f"設定ファイルパス: {self.config_mgr.ini_path}")
        path_info_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        main_layout.addWidget(path_info_lbl)

        card = QFrame(self)
        card.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 8px; padding: 8px; }"
        )
        form = QFormLayout(card)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)

        # デフォルトテスト担当者名
        self.edit_author = QLineEdit()
        self.edit_author.setPlaceholderText("例: テスト作成/担当者")
        form.addRow(QLabel("デフォルトテスト担当者:"), self.edit_author)

        # システム名称
        self.edit_system_name = QLineEdit()
        form.addRow(QLabel("デフォルトシステム名称:"), self.edit_system_name)

        # テスト仕様書対象フォルダ（参照ボタン付き）
        dir_row = QHBoxLayout()
        self.edit_specs_dir = QLineEdit()
        btn_browse = QPushButton("フォルダ選択...")
        btn_browse.clicked.connect(self._on_browse_dir)
        dir_row.addWidget(self.edit_specs_dir, stretch=1)
        dir_row.addWidget(btn_browse)
        form.addRow(QLabel("テスト仕様書フォルダ:"), dir_row)

        # 完了移動先フォルダ名
        self.edit_completed_dir = QLineEdit()
        self.edit_completed_dir.setPlaceholderText("END")
        form.addRow(QLabel("テスト完了時の移動先フォルダ名:"), self.edit_completed_dir)

        # 自動保存チェックボックス
        self.chk_auto_save = QCheckBox("判定・編集のたびにMarkdownファイルへ自動保存する（推奨）")
        form.addRow(QLabel("自動保存:"), self.chk_auto_save)

        # Ctrl+Q時の自動次行移動チェックボックス
        self.chk_auto_advance = QCheckBox("Ctrl+Q（テストOK）押下時に自動で次のテスト項目行へ選択移動する")
        form.addRow(QLabel("ショートカット動作:"), self.chk_auto_advance)

        main_layout.addWidget(card)

        # ==================================================
        # 2. 下部アクションボタン（キャンセル / 保存）
        # ==================================================
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        btn_cancel = QPushButton("キャンセル")
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton("設定を保存")
        btn_save.setObjectName("PrimaryButton")
        btn_save.clicked.connect(self._on_save)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        main_layout.addLayout(btn_row)

    def _load_current_values(self) -> None:
        """
        現在の ConfigManager の値を入力欄へセットする
        """
        self.edit_author.setText(self.config_mgr.test_author)
        self.edit_system_name.setText(self.config_mgr.system_name)
        self.edit_specs_dir.setText(self.config_mgr.test_specs_dir_raw)
        self.edit_completed_dir.setText(self.config_mgr.completed_dir_name)
        self.chk_auto_save.setChecked(self.config_mgr.auto_save)
        self.chk_auto_advance.setChecked(self.config_mgr.auto_advance_on_ok)

    def _on_browse_dir(self) -> None:
        """
        フォルダ選択ダイアログを開いて対象フォルダパスを入力欄へ反映する
        """
        start_dir = str(self.config_mgr.get_test_specs_dir())
        chosen = QFileDialog.getExistingDirectory(self, "テスト仕様書（MD）フォルダを選択", start_dir)
        if chosen:
            self.edit_specs_dir.setText(chosen)

    def _on_save(self) -> None:
        """
        入力内容を ConfigManager に反映して harness.ini へ保存し、ダイアログを閉じる
        """
        self.config_mgr.test_author = self.edit_author.text().strip() or "テスト担当者"
        self.config_mgr.system_name = self.edit_system_name.text().strip()
        self.config_mgr.test_specs_dir_raw = self.edit_specs_dir.text().strip() or "test_specs"
        self.config_mgr.completed_dir_name = self.edit_completed_dir.text().strip() or "END"
        self.config_mgr.auto_save = self.chk_auto_save.isChecked()
        self.config_mgr.auto_advance_on_ok = self.chk_auto_advance.isChecked()

        self.config_mgr.save()
        self.accept()
