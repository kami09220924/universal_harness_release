using System.Text;

namespace DbDocGen;

/// <summary>
/// harness.ini（共通設定）および app.ini（機密設定）を読み込み・管理するクラス
/// </summary>
public class IniConfig
{
    /* ==================================================
     * [database] セクション設定値（app.ini）
     * ================================================== */

    /// <summary>RDBMSドライバ種別（pgsql / mysql / sqlserver / sqlite）</summary>
    public string Driver { get; set; } = "pgsql";

    /// <summary>接続先ホスト名またはIPアドレス</summary>
    public string Host { get; set; } = "127.0.0.1";

    /// <summary>接続ポート番号</summary>
    public int Port { get; set; } = 5432;

    /// <summary>データベース名（SQLite時はファイルパス）</summary>
    public string DbName { get; set; } = string.Empty;

    /// <summary>対象スキーマ名（PostgreSQL / SQL Server用）</summary>
    public string Schema { get; set; } = "public";

    /// <summary>DB接続ユーザー名</summary>
    public string User { get; set; } = string.Empty;

    /// <summary>DB接続パスワード</summary>
    public string Password { get; set; } = string.Empty;

    /// <summary>SQL ServerのWindows認証使用フラグ（true: Windows認証 / false: SQL認証）</summary>
    public bool TrustedConnection { get; set; }

    /// <summary>SQL Serverの自己署名証明書信頼フラグ（true: 信頼する / false: 検証する）</summary>
    public bool TrustServerCertificate { get; set; } = true;

    /* ==================================================
     * [db_doc_gen] / [output] セクション設定値（harness.ini）
     * ================================================== */

    /// <summary>Markdown出力先ディレクトリ（設定ファイル基準の相対パスまたは絶対パス）</summary>
    public string OutputDir { get; set; } = "../../docs/DB";

    /// <summary>生成前に自動生成済みMDを削除するかどうかのフラグ（true: 削除 / false: 残す）</summary>
    public bool CleanBeforeGenerate { get; set; } = true;

    /// <summary>YAMLフロントマターに出力する category 値</summary>
    public string Category { get; set; } = "業務ナレッジ";

    /// <summary>YAMLフロントマターへ追加する任意タグ一覧（既定は空としテーブル名のみを主役タグにする）</summary>
    public List<string> ExtraTags { get; set; } = new();

    /// <summary>命名規則（*_id）からアソシエーションを自動検出して _associations.md を生成するか（true: 生成 / false: しない）</summary>
    public bool InferAssociations { get; set; } = true;

    /// <summary>output_dir 解決時の基準ディレクトリ（harness.ini または db_doc_gen.ini の親ディレクトリ）</summary>
    public string OutputBaseDirectory { get; private set; } = AppContext.BaseDirectory;

    /// <summary>SQLite の dbname パス解決時の基準ディレクトリ（app.ini または db_doc_gen.ini の親ディレクトリ）</summary>
    public string DatabaseBaseDirectory { get; private set; } = AppContext.BaseDirectory;

    /// <summary>
    /// harness_tools/config/（harness.ini + app.ini）または exe横の db_doc_gen.ini を検索して読み込む
    /// </summary>
    /// <returns>読み込んだ設定インスタンス</returns>
    public static IniConfig LoadFromDefaultLocation()
    {
        /* ==================================================
         * 1. 設定ファイル配置ディレクトリの特定
         * ================================================== */
        // 実行ファイル配置ディレクトリ
        string exeDir = AppContext.BaseDirectory;

        // 配布・個別上書き用（exeと同階層の db_doc_gen.ini）が存在する場合はそれを最優先で読み込む
        string localDbIni = Path.Combine(exeDir, "db_doc_gen.ini");
        if (File.Exists(localDbIni))
        {
            var localConfig = new IniConfig
            {
                OutputBaseDirectory = Path.GetDirectoryName(Path.GetFullPath(localDbIni)) ?? exeDir,
                DatabaseBaseDirectory = Path.GetDirectoryName(Path.GetFullPath(localDbIni)) ?? exeDir
            };
            ParseIniFile(localDbIni, localConfig);
            return localConfig;
        }

        // 標準の共通設定フォルダ（harness_tools/config/）を探索する
        string? configDir = FindConfigDirectory(exeDir);
        if (configDir == null)
        {
            throw new FileNotFoundException(
                "設定フォルダ（harness_tools/config/）または実行ファイル横の db_doc_gen.ini が見つかりません。"
            );
        }

        string harnessIniPath = Path.Combine(configDir, "harness.ini");
        string appIniPath = Path.Combine(configDir, "app.ini");

        // app.ini が存在しない場合はテンプレートからの作成を案内して終了する
        if (!File.Exists(appIniPath))
        {
            throw new FileNotFoundException(
                $"機密設定ファイルが見つかりません: {appIniPath}\n" +
                "同フォルダの app.ini.example をコピーして app.ini を作成してください。"
            );
        }

        /* ==================================================
         * 2. harness.ini と app.ini の順次読み込み
         * ================================================== */
        var config = new IniConfig
        {
            OutputBaseDirectory = configDir,
            DatabaseBaseDirectory = configDir
        };

        // harness.ini が存在する場合は出力設定（[db_doc_gen] / [output]）を読み込む
        if (File.Exists(harnessIniPath))
        {
            ParseIniFile(harnessIniPath, config);
        }

        // app.ini からDB接続設定（[database]）を読み込む
        ParseIniFile(appIniPath, config);

        return config;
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
    /// 解決済みの出力先ディレクトリ絶対パスを取得する
    /// </summary>
    /// <returns>出力先ディレクトリの絶対パス</returns>
    public string ResolveOutputDirectory()
    {
        // 絶対パスの場合はそのまま正規化して返す
        if (Path.IsPathRooted(OutputDir))
        {
            return Path.GetFullPath(OutputDir);
        }

        // 設定ファイル基準の相対パスを絶対パスへ解決して返す
        return Path.GetFullPath(Path.Combine(OutputBaseDirectory, OutputDir));
    }

    /// <summary>
    /// SQLite用のDBファイル絶対パスを取得する
    /// </summary>
    /// <returns>SQLiteデータベースファイルの絶対パス</returns>
    public string ResolveSqlitePath()
    {
        // 絶対パスの場合はそのまま返す
        if (Path.IsPathRooted(DbName))
        {
            return Path.GetFullPath(DbName);
        }

        // 設定ファイル基準の相対パスを絶対パスへ解決して返す
        return Path.GetFullPath(Path.Combine(DatabaseBaseDirectory, DbName));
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
        // [database] セクションの項目反映（app.ini）
        if (section == "database")
        {
            switch (key)
            {
                case "driver": // RDBMS種別の場合
                    config.Driver = value.ToLowerInvariant();
                    break;
                case "host": // 接続先ホストの場合
                    config.Host = value;
                    break;
                case "port": // ポート番号の場合
                    if (int.TryParse(value, out int port))
                    {
                        config.Port = port;
                    }
                    break;
                case "dbname": // DB名またはSQLiteファイルパスの場合
                    config.DbName = value;
                    break;
                case "schema": // スキーマ名の場合
                    config.Schema = value;
                    break;
                case "user": // ユーザー名の場合
                    config.User = value;
                    break;
                case "password": // パスワードの場合
                    config.Password = value;
                    break;
                case "trusted_connection": // SQL Server Windows認証フラグの場合
                    config.TrustedConnection = ParseBool(value, config.TrustedConnection);
                    break;
                case "trust_server_certificate": // SQL Server 証明書信頼フラグの場合
                    config.TrustServerCertificate = ParseBool(value, config.TrustServerCertificate);
                    break;
            }

            return;
        }

        // [db_doc_gen] または互換の [output] セクションの項目反映（harness.ini）
        if (section == "db_doc_gen" || section == "output")
        {
            switch (key)
            {
                case "output_dir": // 出力先ディレクトリの場合
                    config.OutputDir = value;
                    break;
                case "clean_before_generate": // 生成前クリーンアップフラグの場合
                    config.CleanBeforeGenerate = ParseBool(value, config.CleanBeforeGenerate);
                    break;
                case "category": // YAMLフロントマターのcategory値の場合
                    config.Category = value;
                    break;
                case "extra_tags": // 追加タグ（カンマ区切り）の場合
                    config.ExtraTags = value
                        .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                        .Where(t => !string.IsNullOrWhiteSpace(t))
                        .ToList();
                    break;
                case "infer_associations": // アソシエーション自動検出フラグの場合
                    config.InferAssociations = ParseBool(value, config.InferAssociations);
                    break;
            }
        }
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
