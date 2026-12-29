"""
単体テスト画面（上部固定ヘッダ領域 ＋ 4タブ管理 ＋ AI依頼コピー ＋ Excel出力 ＋ テスト完了END移動）を担うワークスペースモジュール
"""

import shutil
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QFrame,
    QFileDialog,
    QMessageBox,
)
from app.core.config_manager import ConfigManager
from app.core.md_models import TestSpecDocument
from app.core.md_parser_writer import MarkdownParserWriter
from app.core.excel_exporter import ExcelExporter
from app.ui.tabs.info_tab import InfoTab
from app.ui.tabs.history_tab import HistoryTab
from app.ui.tabs.dev_content_tab import DevContentTab
from app.ui.tabs.test_items_tab import TestItemsTab


class WorkspaceView(QWidget):
    """
    選択された単体テスト仕様書（.md）を表示・操作・編集するメインワークスペース画面ウィジェット
    """

    # タイトル画面へ戻る際に発火するシグナル
    back_to_title_requested = Signal()

    def __init__(self, config_mgr: ConfigManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # 設定管理オブジェクト
        self.config_mgr = config_mgr
        # 現在開いているテスト仕様書データモデル
        self.doc: TestSpecDocument | None = None
        # 画面上で1度でも編集・判定が行われたかの変更フラグ（未編集で旧フォーマットを上書きしないため）
        self._is_dirty: bool = False
        # 「☑ コピー済」ボタン表示を一定時間後に戻すための単発タイマー
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._reset_copy_ai_button)

        self._build_ui()
        self._setup_shortcuts()

    def _build_ui(self) -> None:
        """
        上部固定ヘッダ領域、4つのタブ領域、および下部ステータストーストバーを構築する
        """
        # ==================================================
        # 1. 上部固定ヘッダ領域（どのタブでも常時上部に固定表示・スッキリ整理版）
        # ==================================================
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        header_frame = QFrame(self)
        header_frame.setObjectName("WorkspaceHeaderFrame")
        header_frame.setStyleSheet(
            "QFrame#WorkspaceHeaderFrame {"
            "  background-color: #2C2523;"
            "  border-bottom: 2px solid #D96B43;"
            "}"
        )
        header_lay = QVBoxLayout(header_frame)
        header_lay.setContentsMargins(18, 10, 18, 10)
        header_lay.setSpacing(8)

        # 上段バー：戻るボタン ＋ タイトル ＋ サブ情報バッジ ＋ 保存ステータス・保存・テスト完了ボタン
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        btn_back = QPushButton("← 一覧へ")
        btn_back.setObjectName("HeaderGhostButton")
        btn_back.clicked.connect(self._on_back_clicked)
        top_row.addWidget(btn_back)

        # タイトルと基本情報をスッキリ見やすく配置
        self.lbl_doc_title = QLabel("テスト仕様書タイトル")
        self.lbl_doc_title.setStyleSheet("color: #FAF8F5; font-size: 16px; font-weight: bold; padding-left: 4px;")
        top_row.addWidget(self.lbl_doc_title)

        self.lbl_doc_meta = QLabel("")
        self.lbl_doc_meta.setStyleSheet(
            "background-color: #3A312E; color: #D6CFC2; border-radius: 5px; "
            "padding: 3px 10px; font-size: 11px;"
        )
        top_row.addWidget(self.lbl_doc_meta)
        top_row.addStretch(1)

        # 保存ステータスラベル ＆ 手動保存ボタン
        self.lbl_save_status = QLabel("✔ 自動保存済み")
        self.lbl_save_status.setStyleSheet("color: #6EE7B7; font-size: 12px; font-weight: bold; padding-right: 4px;")
        top_row.addWidget(self.lbl_save_status)

        btn_save = QPushButton("💾 保存")
        btn_save.setObjectName("HeaderGhostButton")
        btn_save.setToolTip("Ctrl+S")
        btn_save.clicked.connect(lambda: self.save_current_document(manual=True))
        top_row.addWidget(btn_save)

        # テスト完了ボタン（ENDフォルダへ移動）
        btn_complete = QPushButton("🏁 テスト完了")
        btn_complete.setObjectName("CompleteButton")
        btn_complete.clicked.connect(self._on_complete_test_clicked)
        top_row.addWidget(btn_complete)

        header_lay.addLayout(top_row)

        # 下段バー：テスト者入力欄 ＋ 進捗サマリバッジ ＋ AI修正依頼 ＋ Excel出力
        sub_row = QHBoxLayout()
        sub_row.setSpacing(10)

        tester_lbl = QLabel("👤 テスト者:")
        tester_lbl.setStyleSheet("color: #E6E1D6; font-weight: bold; font-size: 12px;")
        sub_row.addWidget(tester_lbl)

        self.edit_tester = QLineEdit()
        self.edit_tester.setFixedWidth(140)
        self.edit_tester.setPlaceholderText("テスト担当者名")
        self.edit_tester.setText(self.config_mgr.test_author)
        self.edit_tester.textChanged.connect(self._on_tester_name_edited)
        sub_row.addWidget(self.edit_tester)

        # 進捗カウンター表示バッジ
        self.lbl_progress = QLabel("0 / 0")
        self.lbl_progress.setStyleSheet(
            "background-color: #3A312E; color: #FAF8F5; border: 1px solid #524642; "
            "border-radius: 6px; padding: 4px 12px; font-weight: bold; font-size: 12px;"
        )
        sub_row.addWidget(self.lbl_progress)

        sub_row.addStretch()

        # AIへのNG項目バグ修正依頼コピーボタン
        self.btn_copy_ai = QPushButton("📋 AI修正依頼")
        self.btn_copy_ai.setObjectName("HeaderGhostButton")
        self.btn_copy_ai.clicked.connect(self._on_copy_ng_for_ai)
        sub_row.addWidget(self.btn_copy_ai)

        # Excel（.xlsx）出力ボタン
        btn_excel = QPushButton("📊 Excel出力")
        btn_excel.setObjectName("HeaderGhostButton")
        btn_excel.clicked.connect(self._on_export_excel)
        sub_row.addWidget(btn_excel)

        header_lay.addLayout(sub_row)
        main_layout.addWidget(header_frame)

        # ==================================================
        # 2. 4つの切り替えタブ領域（1.情報 / 2.改訂履歴 / 3.開発内容 / 4.テスト項目）
        # ==================================================
        tab_wrap = QWidget(self)
        tab_lay = QVBoxLayout(tab_wrap)
        tab_lay.setContentsMargins(14, 12, 14, 8)
        tab_lay.setSpacing(6)

        self.tabs = QTabWidget(tab_wrap)

        self.info_tab = InfoTab(self.tabs)
        self.history_tab = HistoryTab(get_current_tester_fn=self.get_current_tester, parent=self.tabs)
        self.dev_tab = DevContentTab(self.tabs)
        self.test_items_tab = TestItemsTab(
            get_current_tester_fn=self.get_current_tester,
            get_auto_advance_fn=lambda: self.config_mgr.auto_advance_on_ok,
            parent=self.tabs,
        )

        # タブの追加（1〜4の順で並べ、初期選択は本題の「4. テスト項目」にする）
        self.tabs.addTab(self.info_tab, "1. 情報")
        self.tabs.addTab(self.history_tab, "2. 改訂履歴")
        self.tabs.addTab(self.dev_tab, "3. 開発内容・情報")
        self.tabs.addTab(self.test_items_tab, "4. テスト項目")

        # 各タブからの変更シグナルを自動保存・ヘッダ更新へ接続する
        self.info_tab.data_changed.connect(self._on_any_data_changed)
        self.history_tab.data_changed.connect(self._on_any_data_changed)
        self.dev_tab.data_changed.connect(self._on_any_data_changed)
        self.dev_tab.snippet_copied.connect(
            lambda s: self.show_status_toast(f"📋 コードをコピーしました: {s[:45]}")
        )
        self.test_items_tab.data_changed.connect(self._on_any_data_changed)
        self.test_items_tab.status_message.connect(self.show_status_toast)

        tab_lay.addWidget(self.tabs, stretch=1)
        main_layout.addWidget(tab_wrap, stretch=1)

        # ==================================================
        # 3. 下部ステータストーストバー
        # ==================================================
        status_bar = QFrame(self)
        status_bar.setObjectName("WorkspaceStatusBar")
        status_bar.setStyleSheet("QFrame#WorkspaceStatusBar { background-color: #F4F1EA; border-top: 1px solid #E0D9CC; }")
        status_lay = QHBoxLayout(status_bar)
        status_lay.setContentsMargins(20, 6, 20, 6)

        self.lbl_toast = QLabel("準備完了")
        self.lbl_toast.setStyleSheet("color: #4A423E; font-size: 12px;")
        status_lay.addWidget(self.lbl_toast)
        status_lay.addStretch()

        self.lbl_file_path = QLabel("")
        self.lbl_file_path.setStyleSheet("color: #8C827A; font-size: 11px;")
        status_lay.addWidget(self.lbl_file_path)

        main_layout.addWidget(status_bar)

    def _setup_shortcuts(self) -> None:
        """
        ワークスペース全体で有効な Ctrl+S（手動保存）ショートカットを登録する
        """
        self.shortcut_save = QShortcut(QKeySequence("Ctrl+S"), self)
        self.shortcut_save.setContext(Qt.ShortcutContext.WindowShortcut)
        self.shortcut_save.activated.connect(lambda: self.save_current_document(manual=True))

    def get_current_tester(self) -> str:
        """
        現在上部ヘッダに入力されているテスト者名を返す

        @return str テスト者名
        """
        return self.edit_tester.text().strip() or self.config_mgr.test_author

    def _on_tester_name_edited(self, new_name: str) -> None:
        """
        テスト者入力欄が変更された際、ini設定のデフォルト値も同期更新する

        @param new_name 入力されたテスト者名
        """
        if new_name.strip():
            self.config_mgr.test_author = new_name.strip()
            self.config_mgr.save()

    def open_markdown_file(self, file_path: Path) -> bool:
        """
        指定されたMarkdownファイルを解析して全タブおよび上部固定ヘッダへ展開する

        @param file_path 開く .md ファイルパス
        @return bool 読み込み成功時はTrue
        """
        try:
            self.doc = MarkdownParserWriter.parse_file(file_path)
        except Exception as e:
            QMessageBox.critical(
                self,
                "ファイル読み込みエラー",
                f"テスト仕様書の解析に失敗しました:\n{file_path}\n\n詳細: {e}",
            )
            return False

        # テスト者欄の初期化と未変更フラグ・コピーボタン表示のリセット
        self._is_dirty = False
        self._reset_copy_ai_button()
        self.edit_tester.setText(self.config_mgr.test_author)

        # 各タブへドキュメントをロードする
        self.info_tab.load_document(self.doc)
        self.history_tab.load_document(self.doc)
        self.dev_tab.load_document(self.doc)
        self.test_items_tab.load_document(self.doc)

        # 本題である「4. テスト項目」タブを初期表示にする
        self.tabs.setCurrentWidget(self.test_items_tab)

        self._refresh_header_summary()
        self.lbl_file_path.setText(f"ファイル: {file_path}")
        self.show_status_toast(f"📂 「{file_path.name}」を読み込みました")
        return True

    def _refresh_header_summary(self) -> None:
        """
        上部固定ヘッダのタイトル・基本情報メタデータ・進捗カウンターを最新状態に更新する
        """
        if self.doc is None:
            return

        self.lbl_doc_title.setText(self.doc.title or self.doc.file_path.stem)

        sys_name = self.doc.get_info_value("システム名称", "-")
        logic_name = self.doc.get_info_value("開発論理名", "-")
        phys_name = self.doc.get_info_value("開発物理名", "-")
        author = self.doc.get_info_value("テスト作成者", "-")
        created = self.doc.get_info_value("作成日", "-")

        self.lbl_doc_meta.setText(f"{sys_name}  /  {phys_name}  （作成: {author} {created}）")
        self.lbl_doc_meta.setToolTip(
            f"システム: {sys_name}\n開発論理名: {logic_name}\n開発物理名: {phys_name}\n作成者: {author} ({created})"
        )

        counts = self.doc.get_summary_counts()
        self.lbl_progress.setText(
            f"{counts['done']} / {counts['total']}   "
            f"( ○:{counts['ok']}   ×:{counts['ng']}   △:{counts['pending']}   "
            f"未:{counts['untested']}   不要:{counts['excluded']} )"
        )

    def _on_any_data_changed(self) -> None:
        """
        いずれかのタブで編集・判定が行われた際にヘッダを更新し、自動保存設定がONならファイルへ保存する
        """
        self._is_dirty = True
        self._refresh_header_summary()
        if self.config_mgr.auto_save:
            self.save_current_document(manual=False)
        else:
            self.lbl_save_status.setText("未保存の変更あり")
            self.lbl_save_status.setStyleSheet("color: #FBBF24; font-size: 12px; font-weight: bold;")

    def save_current_document(self, manual: bool = False) -> None:
        """
        現在の TestSpecDocument を元のMarkdownファイルへ上書き保存する

        @param manual 手動保存ボタン（Ctrl+S）による呼び出しならTrue
        """
        if self.doc is None:
            return

        # 未編集のまま一覧へ戻る・閉じる場合の自動保存ではファイルを書き換えない
        if not manual and not self._is_dirty:
            return

        try:
            MarkdownParserWriter.save_document(self.doc)
            self._is_dirty = False
            now_str = datetime.now().strftime("%H:%M:%S")
            mode_label = "保存完了" if manual else "自動保存済み"
            self.lbl_save_status.setText(f"✔ {mode_label}")
            self.lbl_save_status.setStyleSheet("color: #34D399; font-size: 12px; font-weight: bold;")
            if manual:
                self.show_status_toast(f"💾 ファイルへ保存しました ({now_str})")
        except Exception as e:
            QMessageBox.critical(self, "保存エラー", f"ファイルの保存に失敗しました:\n{e}")

    def show_status_toast(self, message: str) -> None:
        """
        下部ステータスバーに操作結果メッセージを表示する

        @param message 表示するステータスメッセージ
        """
        self.lbl_toast.setText(message)

    def build_ng_report_text(self) -> str:
        """
        現在未解決の×・△項目について、省略された大項目・テスト手順を親行から補完したAI修正依頼テキストを生成する

        @return str クリップボードへコピーする修正依頼テキスト（未解決項目が無ければ空文字）
        """
        if self.doc is None:
            return ""

        superseded = self.doc.get_parent_row_indices_with_branches()
        eff_majors = self.doc.resolve_effective_major_categories()
        eff_procs = self.doc.resolve_effective_procedures()

        ng_entries = [
            (idx, r)
            for idx, r in enumerate(self.doc.test_rows)
            if (not r.is_excluded) and (idx not in superseded) and (r.result in ("×", "△"))
        ]
        if not ng_entries:
            return ""

        lines = [
            f"単体テスト仕様書 `{self.doc.file_path.name}`（{self.doc.title}）のテストを実施した結果、以下の項目がNG（×/△）でした。原因を調査し修正してください。",
            "",
        ]
        for idx, r in ng_entries:
            major_label = eff_majors[idx][0].strip() or "（大項目なし）"
            proc_text = eff_procs[idx].full_text.strip().replace("\n", " / ") or "（テスト手順なし）"
            check_text = r.check_item.strip().replace("\n", " / ") or "（確認項目なし）"
            bug_note = r.bug_detail.strip() if r.bug_detail.strip() else "（障害内容未記入）"

            lines.append(f"- **No.{r.no_str} [{r.result}]**（{major_label}）")
            lines.append(f"  - **テスト手順**: {proc_text}")
            lines.append(f"  - **確認項目**: {check_text}")
            lines.append(f"  - **障害内容**: {bug_note}")

        return "\n".join(lines)

    def _reset_copy_ai_button(self) -> None:
        """
        「☑ コピー済」表示になっているAI修正依頼ボタンを元の表示とスタイルへ戻す
        """
        self._copy_reset_timer.stop()
        self.btn_copy_ai.setText("📋 AI修正依頼")
        self.btn_copy_ai.setStyleSheet("")

    def _on_copy_ng_for_ai(self) -> None:
        """
        現在未解決の×・△項目と障害内容を抽出し、AIへの修正依頼プロンプト形式でクリップボードへコピーする
        """
        if self.doc is None:
            return

        prompt_text = self.build_ng_report_text()
        if not prompt_text:
            QMessageBox.information(
                self,
                "NG項目なし",
                "現在、未解決の「×」または「△」の項目はありません。",
            )
            return

        ng_count = prompt_text.count("- **No.")
        QGuiApplication.clipboard().setText(prompt_text)
        self.show_status_toast(f"📋 NG項目（{ng_count}件）をAI修正依頼形式でクリップボードにコピーしました！")

        # コピーできたことが一目で分かるようボタンを「☑ コピー済」に変え、2秒後に戻す（連打時はタイマー再起動）
        self.btn_copy_ai.setText("☑ コピー済")
        self.btn_copy_ai.setStyleSheet(
            "QPushButton { background-color: #1F7A54; color: #FFFFFF; border: 1px solid #155E3F; "
            "border-radius: 7px; padding: 5px 12px; font-weight: bold; }"
        )
        self._copy_reset_timer.start(2000)

    def _on_export_excel(self) -> None:
        """
        現在のテスト仕様書を整形済みの .xlsx ファイルとしてエクスポートする
        """
        if self.doc is None:
            return

        default_xlsx = self.doc.file_path.with_suffix(".xlsx")
        save_path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Excelファイル（.xlsx）として出力",
            str(default_xlsx),
            "Excel Workbook (*.xlsx)",
        )
        if not save_path_str:
            return

        try:
            out_path = Path(save_path_str)
            ExcelExporter.export_to_xlsx(self.doc, out_path)
            self.show_status_toast(f"📊 Excelファイルを出力しました: {out_path.name}")
            QMessageBox.information(
                self,
                "Excel出力完了",
                f"整形済みのExcelテスト仕様書を出力しました:\n{out_path}",
            )
        except Exception as e:
            QMessageBox.critical(self, "Excel出力エラー", f"Excelファイルの出力に失敗しました:\n{e}")

    def _on_complete_test_clicked(self) -> None:
        """
        「テスト完了」ボタン押下時に、現在の変更を保存した上で対象MDファイルを同階層の END フォルダへ移動する
        """
        if self.doc is None:
            return

        # 未消化や未解決のNGが残っていないかチェックして警告文を組み立てる
        counts = self.doc.get_summary_counts()
        end_dir = self.config_mgr.get_completed_dir(self.doc.file_path.parent)

        if counts["untested"] > 0 or counts["ng"] > 0 or counts["pending"] > 0:
            msg = (
                f"⚠️ まだ完了していない項目が残っています。\n\n"
                f"・未実施: {counts['untested']} 件\n"
                f"・NG (×): {counts['ng']} 件\n"
                f"・保留 (△): {counts['pending']} 件\n\n"
                f"本当にテスト完了として「{end_dir.name}/」フォルダへ移動しますか？"
            )
        else:
            msg = (
                f"すべての有効テスト項目（{counts['ok']} 件）が合格しています！\n\n"
                f"このテスト仕様書を完了とし、「{end_dir.name}/」フォルダへ移動しますか？"
            )

        ans = QMessageBox.question(
            self,
            "テスト完了（ENDフォルダへ移動）",
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        # 最新の状態を保存してから END フォルダへ移動する
        self.save_current_document(manual=False)
        try:
            end_dir.mkdir(parents=True, exist_ok=True)
            dest_path = end_dir / self.doc.file_path.name
            shutil.move(str(self.doc.file_path), str(dest_path))
            QMessageBox.information(
                self,
                "テスト完了",
                f"テスト仕様書を完了フォルダへ移動しました:\n{dest_path}",
            )
            self.back_to_title_requested.emit()
        except Exception as e:
            QMessageBox.critical(self, "移動エラー", f"ENDフォルダへの移動に失敗しました:\n{e}")

    def _on_back_clicked(self) -> None:
        """
        タイトルへ戻る前に最新状態を保存して遷移シグナルを発火する
        """
        if self.doc is not None and self.config_mgr.auto_save:
            self.save_current_document(manual=False)
        self.back_to_title_requested.emit()
