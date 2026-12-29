using System.Text;

namespace DocSync;

/// <summary>
/// harness.ini（共通設定）および app.ini（環境依存・認証設定）を読み込み管理するクラス
/// </summary>
public class IniConfig
{
    /* ==================================================
     * [doc_sync] セクション設定値（harness.ini）
     * ================================================== */

    /// <summary>キュー出力先ディレクトリ（設定ファイル基準の相対パスまたは絶対パス）</summary>
    public string QueueDir { get; set; } = "../assistance/doc_sync/queue";

    /// <summary>ドキュメントルートディレクトリ（設定ファイル基準の相対パスまたは絶対パス）</summary>
    public string DocsDir { get; set; } = "../../docs";

    /// <summary>初回実行時（last_sync.json 不在時）に遡る日数</summary>
    public int InitialLookbackDays { get; set; } = 1;

    /// <summary>差分抽出から除外するフォルダ一覧（プロジェクトルート基準の相対パス）</summary>
    public List<string> ExcludeDirs { get; set; } = new()
    {
        "docs", ".agents", ".cursor", "harness_tools", "vendor", "node_modules", "tmp", "logs"
    };

    /// <summary>差分抽出から除外する拡張子一覧（先頭ドット付き小文字）</summary>
    public List<string> ExcludeExtensions { get; set; } = new()
    {
        ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".pdf", ".xlsx", ".xls",
        ".zip", ".exe", ".dll", ".map", ".min.js", ".min.css"
    };

    /// <summary>1ファイルあたりのdiff最大出力行数</summary>
    public int MaxDiffLines { get; set; } = 400;

    /// <summary>同一リビジョン内で紐づくdocsも同時更新されている場合に同期済みスキップするか（true: スキップ / false: キュー出力）</summary>
    public bool SkipIfDocUpdated { get; set; } = true;

    /* ==================================================
     * [vcs] セクション設定値（app.ini）
     * ================================================== */

    /// <summary>バージョン管理種別（"auto" | "svn" | "git"）</summary>
    public string VcsType { get; set; } = "auto";

    /// <summary>svn.exe の絶対パス（空欄時は環境変数 PATH から起動）</summary>
    public string SvnExe { get; set; } = string.Empty;

    /// <summary>git.exe の絶対パス（空欄時は環境変数 PATH から起動）</summary>
    public string GitExe { get; set; } = string.Empty;

    /// <summary>SVNリポジトリURLの明示指定（空欄時は .svn から自動取得）</summary>
    public string SvnUrl { get; set; } = string.Empty;

    /// <summary>SVN認証ユーザー名（空欄時はローカルキャッシュ認証を使用）</summary>
    public string SvnUser { get; set; } = string.Empty;

    /// <summary>SVN認証パスワード（空欄時はローカルキャッシュ認証を使用）</summary>
    public string SvnPassword { get; set; } = string.Empty;

    /// <summary>Git実行時に事前に git fetch を実行するかのフラグ（true: 実行 / false: ローカル履歴のみ）</summary>
    public bool GitFetch { get; set; }

    /* ==================================================
     * 実行環境・基準ディレクトリ情報
     * ================================================== */

    /// <summary>相対パス解決の基準となる設定ファイル配置ディレクトリ</summary>
    public string ConfigBaseDirectory { get; private set; } = AppContext.BaseDirectory;

    /// <summary>プロジェクトルートの絶対パス</summary>
    public string ProjectRootDirectory { get; private set; } = AppContext.BaseDirectory;

    /// <summary>doc_sync ツール本体の配置ディレクトリ（last_sync.json / error.log の出力先）</summary>
    public string ToolDirectory { get; private set; } = AppContext.BaseDirectory;

    /// <summary>
    /// harness_tools/config/（harness.ini + app.ini）または exe横の doc_sync.ini を検索して読み込む
    /// </summary>
    /// <returns>読み込み済みの IniConfig インスタンス</returns>
    public static IniConfig LoadFromDefaultLocation()
    {
        /* ==================================================
         * 1. 実行ディレクトリと設定フォルダの特定
         * ================================================== */
        // 実行ファイル配置ディレクトリ
        string exeDir = Path.GetFullPath(AppContext.BaseDirectory);

        // 個別上書き用（exe同階層の doc_sync.ini）が存在する場合は最優先で読み込む
        string localIni = Path.Combine(exeDir, "doc_sync.ini");
        if (File.Exists(localIni))
        {
            var localConfig = new IniConfig
            {
                ConfigBaseDirectory = exeDir,
                ToolDirectory = exeDir,
                ProjectRootDirectory = ResolveProjectRoot(exeDir)
            };
            ParseIniFile(localIni, localConfig);
            return localConfig;
        }

        // 標準の共通設定フォルダ（harness_tools/config/）を探索する
        string? configDir = FindConfigDirectory(exeDir);
        if (configDir == null)
        {
            throw new FileNotFoundException(
                "設定フォルダ（harness_tools/config/）または実行ファイル横の doc_sync.ini が見つかりません。"
            );
        }

        // ツール本体ディレクトリ（doc_sync/）とプロジェクトルートを特定する
        string projectRoot = ResolveProjectRoot(configDir);
        string toolDir = Path.Combine(projectRoot, "harness_tools", "assistance", "doc_sync");
        if (!Directory.Exists(toolDir))
        {
            toolDir = exeDir;
        }

        /* ==================================================
         * 2. harness.ini と app.ini の順次読み込み
         * ================================================== */
        var config = new IniConfig
        {
            ConfigBaseDirectory = configDir,
            ProjectRootDirectory = projectRoot,
            ToolDirectory = toolDir
        };

        // 共通設定ファイル（harness.ini）が存在する場合は [doc_sync] を読み込む
        string harnessIniPath = Path.Combine(configDir, "harness.ini");
        if (File.Exists(harnessIniPath))
        {
            ParseIniFile(harnessIniPath, config);
        }

        // 環境依存設定ファイル（app.ini）が存在する場合は [vcs] を読み込む（未作成でも既定値で継続可）
        string appIniPath = Path.Combine(configDir, "app.ini");
        if (File.Exists(appIniPath))
        {
            ParseIniFile(appIniPath, config);
        }

        return config;
    }

    /// <summary>
    /// 解決済みのキュー出力先ディレクトリ絶対パスを返す
    /// </summary>
    /// <returns>queue ディレクトリの絶対パス</returns>
    public string ResolveQueueDirectory()
    {
        return ResolvePath(QueueDir, ConfigBaseDirectory);
    }

    /// <summary>
    /// 解決済みの docs ルートディレクトリ絶対パスを返す
    /// </summary>
    /// <returns>docs ディレクトリの絶対パス</returns>
    public string ResolveDocsDirectory()
    {
        return ResolvePath(DocsDir, ConfigBaseDirectory);
    }

    /// <summary>
    /// 同期状態ファイル（last_sync.json）の絶対パスを返す
    /// </summary>
    /// <returns>last_sync.json の絶対パス</returns>
    public string ResolveStateFilePath()
    {
        return Path.Combine(ToolDirectory, "last_sync.json");
    }

    /// <summary>
    /// エラーログファイル（error.log）の絶対パスを返す
    /// </summary>
    /// <returns>error.log の絶対パス</returns>
    public string ResolveErrorLogPath()
    {
        return Path.Combine(ToolDirectory, "error.log");
    }

    /// <summary>
    /// 指定された相対パスまたは絶対パスを基準ディレクトリから解決する
    /// </summary>
    /// <param name="rawPath">設定値パス</param>
    /// <param name="baseDir">基準ディレクトリ</param>
    /// <returns>正規化済みの絶対パス</returns>
    private static string ResolvePath(string rawPath, string baseDir)
    {
        // 絶対パスの場合はそのまま正規化して返す
        if (Path.IsPathRooted(rawPath))
        {
            return Path.GetFullPath(rawPath);
        }

        return Path.GetFullPath(Path.Combine(baseDir, rawPath));
    }

    /// <summary>
    /// 実行ディレクトリやカレントディレクトリから上位を辿り harness_tools/config を探索する
    /// </summary>
    /// <param name="exeDir">実行ファイル配置ディレクトリ</param>
    /// <returns>見つかった config ディレクトリの絶対パス（見つからない場合は null）</returns>
    private static string? FindConfigDirectory(string exeDir)
    {
        // 探索起点候補（実行ファイル位置およびカレントディレクトリ）
        var startDirs = new[] { exeDir, Directory.GetCurrentDirectory() };

        foreach (string start in startDirs)
        {
            DirectoryInfo? dir = new DirectoryInfo(Path.GetFullPath(start));
            for (int i = 0; i < 6 && dir != null; i++)
            {
                // <dir>/harness_tools/config が存在する場合
                string candidate1 = Path.Combine(dir.FullName, "harness_tools", "config");
                if (Directory.Exists(candidate1))
                {
                    return candidate1;
                }

                // <dir>/config が存在し、親が harness_tools の場合
                string candidate2 = Path.Combine(dir.FullName, "config");
                if (dir.Name.Equals("harness_tools", StringComparison.OrdinalIgnoreCase) && Directory.Exists(candidate2))
                {
                    return candidate2;
                }

                dir = dir.Parent;
            }
        }

        return null;
    }

    /// <summary>
    /// 設定ディレクトリまたは実行ディレクトリからプロジェクトルートを推定する
    /// </summary>
    /// <param name="startDir">探索開始ディレクトリ</param>
    /// <returns>プロジェクトルートの絶対パス</returns>
    private static string ResolveProjectRoot(string startDir)
    {
        DirectoryInfo? dir = new DirectoryInfo(Path.GetFullPath(startDir));
        for (int i = 0; i < 6 && dir != null; i++)
        {
            // .svn / .git または harness_tools が直下にあるディレクトリをプロジェクトルートとみなす
            if (Directory.Exists(Path.Combine(dir.FullName, ".svn")) ||
                Directory.Exists(Path.Combine(dir.FullName, ".git")) ||
                Directory.Exists(Path.Combine(dir.FullName, "harness_tools")))
            {
                return dir.FullName;
            }

            dir = dir.Parent;
        }

        return Path.GetFullPath(startDir);
    }

    /// <summary>
    /// 指定された ini ファイルを1行ずつ解析して設定インスタンスへ反映する
    /// </summary>
    /// <param name="iniPath">読み込む ini ファイルパス</param>
    /// <param name="config">反映先の設定インスタンス</param>
    private static void ParseIniFile(string iniPath, IniConfig config)
    {
        // 現在処理中のセクション名
        string currentSection = string.Empty;

        foreach (string rawLine in File.ReadAllLines(iniPath, Encoding.UTF8))
        {
            string line = rawLine.Trim();

            // 空行およびコメント行（; / #）はスキップ
            if (string.IsNullOrEmpty(line) || line.StartsWith(';') || line.StartsWith('#'))
            {
                continue;
            }

            // セクションヘッダ行（[section]）の判定
            if (line.StartsWith('[') && line.EndsWith(']'))
            {
                currentSection = line[1..^1].Trim().ToLowerInvariant();
                continue;
            }

            // キー=値 の分割位置（最初の = のみで分割し、値内の = を保持）
            int eqIndex = line.IndexOf('=');
            if (eqIndex <= 0)
            {
                continue;
            }

            string key = line[..eqIndex].Trim().ToLowerInvariant();
            string value = StripQuotes(line[(eqIndex + 1)..].Trim());

            ApplySetting(config, currentSection, key, value);
        }
    }

    /// <summary>
    /// 設定値の前後に付与されたクォーテーションを除去する
    /// </summary>
    /// <param name="rawValue">元の設定値文字列</param>
    /// <returns>クォート除去後の文字列</returns>
    private static string StripQuotes(string rawValue)
    {
        // 前後が同じクォート文字で囲まれている場合は内側を取り出す
        if (rawValue.Length >= 2 &&
            ((rawValue.StartsWith('"') && rawValue.EndsWith('"')) ||
             (rawValue.StartsWith('\'') && rawValue.EndsWith('\''))))
        {
            return rawValue[1..^1];
        }

        return rawValue;
    }

    /// <summary>
    /// セクションとキー名に応じて IniConfig の各プロパティへ値を設定する
    /// </summary>
    /// <param name="config">反映先の設定インスタンス</param>
    /// <param name="section">セクション名（小文字）</param>
    /// <param name="key">キー名（小文字）</param>
    /// <param name="value">設定値</param>
    private static void ApplySetting(IniConfig config, string section, string key, string value)
    {
        // [doc_sync] セクションの項目反映（harness.ini）
        if (section == "doc_sync")
        {
            switch (key)
            {
                case "queue_dir": // キュー出力先ディレクトリの場合
                    config.QueueDir = value;
                    break;
                case "docs_dir": // ドキュメントルートディレクトリの場合
                    config.DocsDir = value;
                    break;
                case "initial_lookback_days": // 初回遡り日数の場合
                    if (int.TryParse(value, out int days) && days >= 1)
                    {
                        config.InitialLookbackDays = days;
                    }
                    break;
                case "exclude_dirs": // 除外フォルダ一覧の場合
                    config.ExcludeDirs = ParseCsvList(value);
                    break;
                case "exclude_extensions": // 除外拡張子一覧の場合
                    config.ExcludeExtensions = ParseCsvList(value)
                        .Select(ext => ext.StartsWith('.') ? ext.ToLowerInvariant() : "." + ext.ToLowerInvariant())
                        .ToList();
                    break;
                case "max_diff_lines": // 1ファイルあたりdiff最大行数の場合
                    if (int.TryParse(value, out int maxLines) && maxLines >= 10)
                    {
                        config.MaxDiffLines = maxLines;
                    }
                    break;
                case "skip_if_doc_updated": // 同一リビジョン内docs同時更新スキップフラグの場合
                    config.SkipIfDocUpdated = ParseBool(value, config.SkipIfDocUpdated);
                    break;
            }

            return;
        }

        // [vcs] セクションの項目反映（app.ini）
        if (section == "vcs")
        {
            switch (key)
            {
                case "vcs_type": // バージョン管理種別の場合
                    config.VcsType = value.ToLowerInvariant();
                    break;
                case "svn_exe": // svn.exe 絶対パスの場合
                    config.SvnExe = value;
                    break;
                case "git_exe": // git.exe 絶対パスの場合
                    config.GitExe = value;
                    break;
                case "svn_url": // SVNリポジトリURL明示指定の場合
                    config.SvnUrl = value;
                    break;
                case "svn_user": // SVN認証ユーザー名の場合
                    config.SvnUser = value;
                    break;
                case "svn_password": // SVN認証パスワードの場合
                    config.SvnPassword = value;
                    break;
                case "git_fetch": // Git事前fetchフラグの場合
                    config.GitFetch = ParseBool(value, config.GitFetch);
                    break;
            }
        }
    }

    /// <summary>
    /// カンマ区切り文字列をトリム済みの非空リストへ変換する
    /// </summary>
    /// <param name="csv">カンマ区切り文字列</param>
    /// <returns>分割された文字列リスト</returns>
    private static List<string> ParseCsvList(string csv)
    {
        return csv
            .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            .Where(item => !string.IsNullOrWhiteSpace(item))
            .ToList();
    }

    /// <summary>
    /// 真偽値文字列を bool 型へ変換する
    /// </summary>
    /// <param name="value">真偽値文字列</param>
    /// <param name="fallback">変換失敗時の既定値</param>
    /// <returns>変換後の真偽値</returns>
    private static bool ParseBool(string value, bool fallback)
    {
        // true / 1 / yes / on を真、false / 0 / no / off を偽として判定する
        return value.ToLowerInvariant() switch
        {
            "true" or "1" or "yes" or "on" => true,
            "false" or "0" or "no" or "off" => false,
            _ => fallback
        };
    }
}
