"""
harness.ini の読み込み・保存および対象ディレクトリ・パス解決を担う管理モジュール
"""

import configparser
import sys
from pathlib import Path
from typing import Dict, Any


class ConfigManager:
    """
    設定ファイル（config/harness.ini または harness.ini）の読み書きとパス解決を行うクラス
    """

    def __init__(self) -> None:
        # ==================================================
        # 1. 基準ディレクトリと設定ファイルパスの特定
        # ==================================================
        # 実行環境（PyInstaller EXE または Pythonスクリプト）に応じた基準ディレクトリ
        self.base_dir: Path = self._detect_base_dir()

        # プロジェクトルートディレクトリの推定パス
        self.project_root: Path = self._detect_project_root(self.base_dir)

        # 使用する ini ファイルの実体パス
        self.ini_path: Path = self._resolve_ini_path(self.project_root, self.base_dir)

        # ==================================================
        # 2. 設定値のメンバ変数初期化とロード
        # ==================================================
        # システム名称
        self.system_name: str = "プロジェクト名"

        # テスト担当者（テスト作成者）のデフォルト名
        self.test_author: str = "開発者・テスト者"

        # テスト仕様書（MD）フォルダの設定値（相対パスまたは絶対パス）
        self.test_specs_dir_raw: str = "harness_tools/test_specs"

        # Task精査用モデル名（保存時に消えないよう保持）
        self.review_task_model: str = "gemini-4-argon-medium"

        # 完了済みテスト仕様書を移動するサブフォルダ名
        self.completed_dir_name: str = "END"

        # 自動保存フラグ（true: 編集・判定時に即時保存 / false: 手動保存のみ）
        self.auto_save: bool = True

        # Ctrl+Q（テストOK）押下時に自動で次の行へ移動するかのフラグ（true: 移動する / false: 留まる）
        self.auto_advance_on_ok: bool = True

        # ウィンドウ初期幅
        self.window_width: int = 1440

        # ウィンドウ初期高さ
        self.window_height: int = 900

        # 設定ファイルから値を読み込む
        self.load()

    def _detect_base_dir(self) -> Path:
        """
        スクリプトまたはEXEが配置されているディレクトリ（harness_tools/test_specs/tools/）を取得する

        @return Path 実行ファイルの親ディレクトリパス
        """
        # PyInstallerでビルドされたEXEとして実行されている場合
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent

        # 通常のPythonスクリプト（app/core/config_manager.py）として実行されている場合（2階層上が tools/）
        return Path(__file__).resolve().parent.parent.parent

    def _detect_project_root(self, base_dir: Path) -> Path:
        """
        tools/ の親階層からプロジェクトルートディレクトリを推定する

        @param base_dir ツール配置ディレクトリ
        @return Path プロジェクトルートパス
        """
        # base_dir が <root>/harness_tools/test_specs/tools の構成である場合、3階層上がプロジェクトルート
        if (
            base_dir.name.lower() == "tools"
            and base_dir.parent.name.lower() == "test_specs"
            and base_dir.parent.parent.name.lower() == "harness_tools"
        ):
            return base_dir.parent.parent.parent

        # base_dir が <root>/test_specs/tools の構成である場合、2階層上がプロジェクトルート
        if base_dir.name.lower() == "tools" and base_dir.parent.name.lower() == "test_specs":
            return base_dir.parent.parent

        # 上記以外の配置の場合は親ディレクトリを探索して config/harness.ini が存在する場所を探す
        for parent in [base_dir, base_dir.parent, base_dir.parent.parent, base_dir.parent.parent.parent]:
            if (parent / "config" / "harness.ini").exists() or (parent / "harness.ini").exists():
                return parent

        return base_dir.parent

    def _resolve_ini_path(self, project_root: Path, base_dir: Path) -> Path:
        """
        読み書き対象とする harness.ini のパスを決定する

        @param project_root プロジェクトルートパス
        @param base_dir ツール配置ディレクトリ
        @return Path harness.ini のパス
        """
        # 優先順位1: <base_dir>/harness.ini（ツール直下に個別上書き用iniがある場合）
        local_ini = base_dir / "harness.ini"
        if local_ini.exists():
            return local_ini

        # 優先順位2: <project_root>/harness_tools/config/harness.ini（標準の共通設定）
        harness_config_ini = project_root / "harness_tools" / "config" / "harness.ini"
        if harness_config_ini.exists():
            return harness_config_ini

        # 優先順位3: <project_root>/config/harness.ini
        config_ini = project_root / "config" / "harness.ini"
        if config_ini.exists():
            return config_ini

        # 優先順位4: <project_root>/harness.ini
        root_ini = project_root / "harness.ini"
        if root_ini.exists():
            return root_ini

        # いずれも存在しない場合は標準の共通設定パスを返す
        return harness_config_ini

    def _strip_quotes(self, value: str) -> str:
        """
        ini設定値の前後に付いているダブルクォーテーション・シングルクォーテーションを除去する

        @param value 元の文字列
        @return str クォート除去後の文字列
        """
        # 前後の空白を除去した文字列
        trimmed = value.strip()

        # 両端が同じクォート記号で囲まれている場合は内側だけを返す
        if len(trimmed) >= 2 and trimmed[0] == trimmed[-1] and trimmed[0] in ('"', "'"):
            return trimmed[1:-1]

        return trimmed

    def load(self) -> None:
        """
        harness.ini から設定値を読み込んでメンバ変数へ反映する
        """
        # ==================================================
        # 1. ファイル存在確認とパーサー初期化
        # ==================================================
        # 設定ファイルが存在しない場合は初期デフォルト値で自動生成して終了
        if not self.ini_path.exists():
            self.save()
            return

        # インラインコメント記号（;）を考慮したConfigParserインスタンス
        parser = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
        parser.read(self.ini_path, encoding="utf-8")

        # ==================================================
        # 2. 各セクションからの設定値取得
        # ==================================================
        # [project] セクションが存在する場合、基本設定を読み込む
        if parser.has_section("project"):
            self.system_name = self._strip_quotes(
                parser.get("project", "system_name", fallback=self.system_name)
            )
            self.test_author = self._strip_quotes(
                parser.get("project", "test_author", fallback=self.test_author)
            )
            self.test_specs_dir_raw = self._strip_quotes(
                parser.get("project", "test_specs_dir", fallback=self.test_specs_dir_raw)
            )

        # [orchestration] セクションが存在する場合、Taskモデル設定を保持する
        if parser.has_section("orchestration"):
            self.review_task_model = self._strip_quotes(
                parser.get("orchestration", "review_task_model", fallback=self.review_task_model)
            )

        # [test_runner] セクションが存在する場合、GUIアプリ専用設定を読み込む
        if parser.has_section("test_runner"):
            self.completed_dir_name = self._strip_quotes(
                parser.get("test_runner", "completed_dir_name", fallback=self.completed_dir_name)
            )

            # auto_save の真偽値文字列
            auto_save_str = self._strip_quotes(
                parser.get("test_runner", "auto_save", fallback="true")
            ).lower()
            self.auto_save = auto_save_str in ("true", "1", "yes", "on")

            # auto_advance_on_ok の真偽値文字列
            advance_str = self._strip_quotes(
                parser.get("test_runner", "auto_advance_on_ok", fallback="true")
            ).lower()
            self.auto_advance_on_ok = advance_str in ("true", "1", "yes", "on")

            # ウィンドウ幅・高さの数値取得
            try:
                self.window_width = int(
                    self._strip_quotes(parser.get("test_runner", "window_width", fallback="1440"))
                )
                self.window_height = int(
                    self._strip_quotes(parser.get("test_runner", "window_height", fallback="900"))
                )
            except ValueError:
                self.window_width = 1440
                self.window_height = 900

    def save(self) -> None:
        """
        現在のメンバ変数の設定値を harness.ini へ書き戻す
        """
        # ==================================================
        # 1. 保存先ディレクトリの準備と出力テキスト生成
        # ==================================================
        # 親フォルダが存在しない場合は作成する
        self.ini_path.parent.mkdir(parents=True, exist_ok=True)

        # 既存の harness.ini に [db_doc_gen] 等の他ツール向けセクションがある場合は消さないよう退避する
        extra_sections = ""
        if self.ini_path.exists():
            existing_text = self.ini_path.read_text(encoding="utf-8")
            marker_idx = existing_text.find("[db_doc_gen]")
            if marker_idx != -1:
                extra_sections = "\n" + existing_text[marker_idx:].lstrip("\r\n")

        # コメント付きの美しい ini フォーマットを維持してテキストを組み立てる
        ini_content = f"""[project]
; テスト仕様書に出力するシステム名称（チャットで別プロジェクト名の指定があればそちらを優先）
system_name = "{self.system_name}"
; テスト作成者・テスト担当者のデフォルト名（GUIアプリの上部「テスト者」欄にも初期入力される）
test_author = "{self.test_author}"
; テスト仕様書（MD）の専用出力ディレクトリ（harness.ini 基準の相対パス、または絶対パス）
test_specs_dir = "{self.test_specs_dir_raw}"

[orchestration]
; テスト精査・ブラッシュアップ時にCursorのTaskツール（generalPurpose）で起動するサブエージェントのモデル名（※Cursor環境専用。Antigravityでは現在モデルを自動継承）
review_task_model = "{self.review_task_model}"

[test_runner]
; 完了したテスト仕様書の移動先サブフォルダ名
completed_dir_name = "{self.completed_dir_name}"
; 編集・判定時の自動保存（true / false）
auto_save = {"true" if self.auto_save else "false"}
; Ctrl+Q（テストOK）押下時に自動で次の行へ移動するか（true / false）
auto_advance_on_ok = {"true" if self.auto_advance_on_ok else "false"}
; ウィンドウ初期サイズ
window_width = {self.window_width}
window_height = {self.window_height}
""" + extra_sections
        # UTF-8でファイルへ書き込む
        self.ini_path.write_text(ini_content, encoding="utf-8")

    def get_test_specs_dir(self) -> Path:
        """
        テスト仕様書（MD）が格納されている実体ディレクトリの絶対パスを取得する

        @return Path test_specs ディレクトリの絶対パス
        """
        # 設定値のPathオブジェクト
        raw_path = Path(self.test_specs_dir_raw)

        # 絶対パスが指定されている場合はそのまま返す
        if raw_path.is_absolute():
            return raw_path

        # iniファイル基準の相対パス（例: ".."）が存在する場合はそれを返す
        ini_relative = (self.ini_path.parent / raw_path).resolve()
        if ini_relative.exists():
            return ini_relative

        # プロジェクトルート基準の相対パスが存在する場合はそれを返す
        candidate = (self.project_root / raw_path).resolve()
        if candidate.exists():
            return candidate

        # tools/ の1つ上の親フォルダが test_specs の場合はそれを返す
        if self.base_dir.parent.exists():
            return self.base_dir.parent.resolve()

        return candidate

    def get_completed_dir(self, current_md_dir: Path | None = None) -> Path:
        """
        完了済みテスト仕様書の格納先（ENDフォルダ）の絶対パスを取得する

        @param current_md_dir 現在開いているMDファイルの親フォルダ（未指定時はデフォルト対象フォルダ）
        @return Path ENDフォルダの絶対パス
        """
        # 基準となるテスト仕様書フォルダ
        target_base = current_md_dir if current_md_dir is not None else self.get_test_specs_dir()
        return target_base / self.completed_dir_name
