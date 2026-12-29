using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml.Linq;

namespace DocSync;

/// <summary>
/// Git および SVN コマンドを実行し、更新履歴とファイル別差分（Unified Diff）を取得するクライアントクラス
/// </summary>
public class VcsClient
{
    /// <summary>SVN / Git コマンドの標準出力デコード時にUTF-8優先・Shift-JISフォールバックを行うための厳格UTF-8デコーダ</summary>
    private static readonly Encoding StrictUtf8 = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false, throwOnInvalidBytes: true);

    /// <summary>
    /// 設定とプロジェクトルート構成から使用するVCS種別（"svn" または "git"）を決定する
    /// </summary>
    /// <param name="config">読み込み済みの設定</param>
    /// <returns>"svn" または "git"</returns>
    public string DetectVcsType(IniConfig config)
    {
        /* ==================================================
         * 1. app.ini での明示指定を最優先で判定
         * ================================================== */
        if (config.VcsType == "svn" || config.VcsType == "git")
        {
            return config.VcsType;
        }

        /* ==================================================
         * 2. プロジェクトルート配下の .svn / .git フォルダから自動判別
         * ================================================== */
        // SVN作業コピーの隠しフォルダが存在する場合
        if (Directory.Exists(Path.Combine(config.ProjectRootDirectory, ".svn")))
        {
            return "svn";
        }

        // Gitリポジトリの隠しフォルダ（またはワークツリーファイル）が存在する場合
        string gitMarker = Path.Combine(config.ProjectRootDirectory, ".git");
        if (Directory.Exists(gitMarker) || File.Exists(gitMarker))
        {
            return "git";
        }

        throw new InvalidOperationException(
            $"バージョン管理フォルダ（.svn または .git）が見つかりません: {config.ProjectRootDirectory}\n" +
            "harness_tools/config/app.ini の [vcs] セクションで vcs_type（svn / git）を明示指定してください。"
        );
    }

    /// <summary>
    /// 対象VCSから前回同期位置以降（初回時は指定日数分）のリビジョン一覧と差分を取得する
    /// </summary>
    /// <param name="vcsType">"svn" または "git"</param>
    /// <param name="config">読み込み済みの設定</param>
    /// <param name="previousState">前回の同期状態（初回時は null）</param>
    /// <param name="overrideDays">コマンドライン引数で指定された遡り日数（未指定時は null）</param>
    /// <returns>時系列昇順（古い順）の RevisionEntry リスト</returns>
    public List<RevisionEntry> FetchRevisions(
        string vcsType,
        IniConfig config,
        SyncState? previousState,
        int? overrideDays)
    {
        // 初回または引数指定時の遡り日数
        int lookbackDays = overrideDays ?? config.InitialLookbackDays;

        // VCS種別に応じた履歴・差分取得処理へ振り分ける
        return vcsType switch
        {
            "svn" => FetchSvnRevisions(config, previousState, lookbackDays, overrideDays.HasValue),
            "git" => FetchGitRevisions(config, previousState, lookbackDays, overrideDays.HasValue),
            _ => throw new NotSupportedException($"未対応の vcs_type です: {vcsType}（auto / svn / git を指定してください）")
        };
    }

    /* ==================================================
     * SVN 履歴・差分取得処理
     * ================================================== */

    /// <summary>
    /// SVNサーバーから対象範囲のログXMLとリビジョン別差分を取得する
    /// </summary>
    /// <param name="config">設定</param>
    /// <param name="previousState">前回状態</param>
    /// <param name="lookbackDays">初回・上書き時の遡り日数</param>
    /// <param name="forceDaysRange">引数で日数指定された場合 true（前回位置より優先）</param>
    /// <returns>RevisionEntry リスト</returns>
    private List<RevisionEntry> FetchSvnRevisions(
        IniConfig config,
        SyncState? previousState,
        int lookbackDays,
        bool forceDaysRange)
    {
        /* ==================================================
         * 1. svn.exe 解決とリポジトリURL・strip_prefix の自動特定
         * ================================================== */
        string svnExe = ResolveExecutablePath(config.SvnExe, "svn", "svn_exe");
        (string targetUrl, string stripPrefix) = ResolveSvnUrlAndPrefix(svnExe, config);

        /* ==================================================
         * 2. 取得範囲（リビジョン指定）の決定と svn log --xml 実行
         * ================================================== */
        // 前回位置（数値リビジョン）が存在し、かつ日数強制指定でない場合は「前回+1:HEAD」とする
        string revRange;
        long? minRevisionExclusive = null;
        if (!forceDaysRange &&
            previousState != null &&
            previousState.VcsType == "svn" &&
            long.TryParse(previousState.LastRevisionRaw, out long prevRev))
        {
            revRange = $"{prevRev + 1}:HEAD";
            minRevisionExclusive = prevRev;
        }
        else
        {
            // 初回または日数指定時は「N日前の00:00:00〜HEAD」を日付リビジョン形式で指定する
            string sinceDate = DateTime.Now.Date.AddDays(-lookbackDays).ToString("yyyy-MM-ddTHH:mm:ss", CultureInfo.InvariantCulture);
            revRange = $"{{{sinceDate}}}:HEAD";
        }

        // svn log コマンド引数の組み立て
        var logArgs = new List<string> { "log", "-v", "--xml", "-r", revRange };
        AppendSvnAuthArgs(logArgs, config);
        logArgs.Add(targetUrl);

        // 新規リビジョンが存在しない場合（E195012 / E160006 等の範囲外エラー）は空リストで正常終了とする
        ProcessResult logResult = RunProcess(svnExe, logArgs, config.ProjectRootDirectory, "svn_exe", allowFailure: true);
        if (logResult.ExitCode != 0)
        {
            // 指定リビジョン以降にコミットが1件も存在しない場合のSVN標準エラーを正常な0件として扱う
            if (logResult.StdErr.Contains("E160006", StringComparison.OrdinalIgnoreCase) ||
                logResult.StdErr.Contains("No such revision", StringComparison.OrdinalIgnoreCase))
            {
                return new List<RevisionEntry>();
            }

            throw new InvalidOperationException($"svn log の実行に失敗しました（終了コード {logResult.ExitCode}）:\n{logResult.StdErr}");
        }

        /* ==================================================
         * 3. ログXMLのパースと各リビジョンの差分取得
         * ================================================== */
        List<RevisionEntry> revisions = ParseSvnLogXml(logResult.StdOut, stripPrefix, minRevisionExclusive);

        // 各リビジョンについて svn diff -c を1回ずつ実行し、ファイル単位に分割する
        foreach (RevisionEntry rev in revisions)
        {
            var diffArgs = new List<string> { "diff", "-c", rev.RawId };
            AppendSvnAuthArgs(diffArgs, config);
            diffArgs.Add(targetUrl);

            ProcessResult diffResult = RunProcess(svnExe, diffArgs, config.ProjectRootDirectory, "svn_exe", allowFailure: true);
            if (diffResult.ExitCode == 0 && !string.IsNullOrWhiteSpace(diffResult.StdOut))
            {
                rev.FileDiffs = SplitSvnUnifiedDiff(diffResult.StdOut, stripPrefix);
            }
        }

        return revisions;
    }

    /// <summary>
    /// svn info --xml から社内サーバーURLとパス先頭除去用プレフィックスを自動取得する
    /// </summary>
    /// <param name="svnExe">実行する svn コマンドパス</param>
    /// <param name="config">設定</param>
    /// <returns>(対象URL, stripPrefix)</returns>
    private (string TargetUrl, string StripPrefix) ResolveSvnUrlAndPrefix(string svnExe, IniConfig config)
    {
        // app.ini に svn_url が明示指定されている場合はそれを優先し、.svn から root を補完する
        var infoArgs = new List<string> { "info", "--xml" };
        AppendSvnAuthArgs(infoArgs, config);
        infoArgs.Add(string.IsNullOrWhiteSpace(config.SvnUrl) ? config.ProjectRootDirectory : config.SvnUrl);

        ProcessResult infoResult = RunProcess(svnExe, infoArgs, config.ProjectRootDirectory, "svn_exe", allowFailure: false);
        XDocument xmlDoc = XDocument.Parse(infoResult.StdOut);
        XElement? entry = xmlDoc.Root?.Element("entry");

        string url = !string.IsNullOrWhiteSpace(config.SvnUrl)
            ? config.SvnUrl.TrimEnd('/')
            : (entry?.Element("url")?.Value ?? string.Empty).TrimEnd('/');

        string root = (entry?.Element("repository")?.Element("root")?.Value ?? string.Empty).TrimEnd('/');

        if (string.IsNullOrWhiteSpace(url))
        {
            throw new InvalidOperationException("svn info --xml からリポジトリURLを取得できませんでした。");
        }

        // URL から リポジトリルートを引いた差分（例: "/project/trunk"）をプレフィックスとして算出する
        string stripPrefix = string.Empty;
        if (!string.IsNullOrWhiteSpace(root) && url.StartsWith(root, StringComparison.OrdinalIgnoreCase))
        {
            stripPrefix = Uri.UnescapeDataString(url[root.Length..]).TrimEnd('/');
        }

        return (url, stripPrefix);
    }

    /// <summary>
    /// svn log -v --xml の出力を解析して RevisionEntry リストへ変換する
    /// </summary>
    /// <param name="xmlText">svn log の XML 文字列</param>
    /// <param name="stripPrefix">除去すべきリポジトリ先頭パス</param>
    /// <param name="minRevisionExclusive">これ以下のリビジョンを除外する閾値（任意）</param>
    /// <returns>昇順ソートされた RevisionEntry リスト</returns>
    private static List<RevisionEntry> ParseSvnLogXml(string xmlText, string stripPrefix, long? minRevisionExclusive)
    {
        var results = new List<RevisionEntry>();
        if (string.IsNullOrWhiteSpace(xmlText))
        {
            return results;
        }

        XDocument xmlDoc = XDocument.Parse(xmlText);
        IEnumerable<XElement> logEntries = xmlDoc.Root?.Elements("logentry") ?? Enumerable.Empty<XElement>();

        foreach (XElement elem in logEntries)
        {
            string rawRev = elem.Attribute("revision")?.Value ?? string.Empty;
            if (!long.TryParse(rawRev, out long revNum))
            {
                continue;
            }

            // 前回処理済みリビジョン以下が含まれていた場合は重複防止のため除外する
            if (minRevisionExclusive.HasValue && revNum <= minRevisionExclusive.Value)
            {
                continue;
            }

            string author = (elem.Element("author")?.Value ?? "unknown").Trim();
            string rawDate = (elem.Element("date")?.Value ?? string.Empty).Trim();
            string message = (elem.Element("msg")?.Value ?? string.Empty).Trim();

            // 日付の整形（ローカルタイムへ変換）
            string formattedDate = rawDate;
            string compactDate = DateTime.Now.ToString("yyyyMMdd", CultureInfo.InvariantCulture);
            if (DateTimeOffset.TryParse(rawDate, CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out DateTimeOffset dto))
            {
                DateTime localDt = dto.ToLocalTime().DateTime;
                formattedDate = localDt.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
                compactDate = localDt.ToString("yyyyMMdd", CultureInfo.InvariantCulture);
            }

            var revEntry = new RevisionEntry
            {
                RevisionId = $"r{rawRev}",
                RawId = rawRev,
                Date = formattedDate,
                DateCompact = compactDate,
                Author = author,
                Message = message,
                RawXml = elem.ToString()
            };

            // 変更ファイル一覧（paths/path）を正規化して格納する
            IEnumerable<XElement> pathElems = elem.Element("paths")?.Elements("path") ?? Enumerable.Empty<XElement>();
            foreach (XElement p in pathElems)
            {
                string kind = p.Attribute("kind")?.Value ?? "file";
                if (kind.Equals("dir", StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }

                string action = (p.Attribute("action")?.Value ?? "M").Trim().ToUpperInvariant();
                string origPath = p.Value.Trim();
                string relPath = NormalizeSvnPath(origPath, stripPrefix);
                if (string.IsNullOrWhiteSpace(relPath))
                {
                    continue;
                }

                revEntry.AllChangedFiles.Add(new ChangedFile
                {
                    Action = action,
                    OriginalPath = origPath,
                    RelativePath = relPath
                });
            }

            results.Add(revEntry);
        }

        // 古いリビジョンから順に並べて返す
        return results.OrderBy(r => long.Parse(r.RawId, CultureInfo.InvariantCulture)).ToList();
    }

    /// <summary>
    /// svn diff の出力テキストを Index: 行ごとにファイル別辞書へ分割する
    /// </summary>
    /// <param name="rawDiff">svn diff の標準出力全文</param>
    /// <param name="stripPrefix">除去すべきプレフィックス</param>
    /// <returns>相対パスをキーとするDiff辞書</returns>
    private static Dictionary<string, string> SplitSvnUnifiedDiff(string rawDiff, string stripPrefix)
    {
        var diffs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        string[] lines = rawDiff.Replace("\r\n", "\n").Split('\n');

        string? currentPath = null;
        var buffer = new List<string>();

        foreach (string line in lines)
        {
            // "Index: <path>" を見つけたら前のファイル分を確定して次へ切り替える
            if (line.StartsWith("Index: ", StringComparison.Ordinal))
            {
                if (!string.IsNullOrWhiteSpace(currentPath) && buffer.Count > 0)
                {
                    diffs[currentPath] = string.Join("\n", buffer).TrimEnd();
                }

                string rawFilePath = line["Index: ".Length..].Trim();
                currentPath = NormalizeSvnPath(rawFilePath, stripPrefix);
                buffer = new List<string> { line };
            }
            else if (currentPath != null)
            {
                buffer.Add(line);
            }
        }

        // 末尾のファイル分を格納する
        if (!string.IsNullOrWhiteSpace(currentPath) && buffer.Count > 0)
        {
            diffs[currentPath] = string.Join("\n", buffer).TrimEnd();
        }

        return diffs;
    }

    /// <summary>
    /// SVNコマンド用の非対話オプションおよび任意認証引数を追加する
    /// </summary>
    /// <param name="args">引数リスト</param>
    /// <param name="config">設定</param>
    private static void AppendSvnAuthArgs(List<string> args, IniConfig config)
    {
        // タスクスケジューラ実行時にプロンプト待ちでハングしないよう非対話モードを強制する
        args.Add("--non-interactive");

        // app.ini にユーザー名が指定されている場合のみ認証引数を付与する
        if (!string.IsNullOrWhiteSpace(config.SvnUser))
        {
            args.Add("--username");
            args.Add(config.SvnUser);

            if (!string.IsNullOrWhiteSpace(config.SvnPassword))
            {
                args.Add("--password");
                args.Add(config.SvnPassword);
            }
        }
    }

    /// <summary>
    /// SVNのリポジトリパスから stripPrefix と先頭スラッシュを除去し、プロジェクト相対パスへ正規化する
    /// </summary>
    /// <param name="svnPath">SVNパス</param>
    /// <param name="stripPrefix">除去プレフィックス</param>
    /// <returns>正規化済み相対パス</returns>
    private static string NormalizeSvnPath(string svnPath, string stripPrefix)
    {
        string normalized = svnPath.Replace('\\', '/').Trim();

        // プレフィックスに一致する場合は先頭部分を除去する
        if (!string.IsNullOrWhiteSpace(stripPrefix))
        {
            string prefixWithSlash = stripPrefix.TrimEnd('/') + "/";
            if (normalized.StartsWith(prefixWithSlash, StringComparison.OrdinalIgnoreCase))
            {
                normalized = normalized[prefixWithSlash.Length..];
            }
            else if (normalized.Equals(stripPrefix.TrimEnd('/'), StringComparison.OrdinalIgnoreCase))
            {
                return string.Empty;
            }
        }

        return normalized.TrimStart('/');
    }

    /* ==================================================
     * Git 履歴・差分取得処理
     * ================================================== */

    /// <summary>
    /// Gitリポジトリから対象範囲のコミット一覧とファイル別差分を取得する
    /// </summary>
    /// <param name="config">設定</param>
    /// <param name="previousState">前回状態</param>
    /// <param name="lookbackDays">初回・上書き時の遡り日数</param>
    /// <param name="forceDaysRange">日数強制指定フラグ</param>
    /// <returns>時系列昇順の RevisionEntry リスト</returns>
    private List<RevisionEntry> FetchGitRevisions(
        IniConfig config,
        SyncState? previousState,
        int lookbackDays,
        bool forceDaysRange)
    {
        /* ==================================================
         * 1. git.exe 解決と任意の事前 fetch 実行
         * ================================================== */
        string gitExe = ResolveExecutablePath(config.GitExe, "git", "git_exe");

        // app.ini で git_fetch = true の場合のみ事前にリモート情報を最新化する
        if (config.GitFetch)
        {
            RunProcess(gitExe, new List<string> { "fetch", "--quiet" }, config.ProjectRootDirectory, "git_exe", allowFailure: true);
        }

        /* ==================================================
         * 2. 対象範囲の決定と git log 実行
         * ================================================== */
        var logArgs = new List<string>
        {
            "-c", "core.quotepath=false",
            "log",
            "--reverse",
            "--no-merges",
            "--name-status",
            "--date=format:%Y-%m-%d %H:%M:%S",
            "--pretty=format:===COMMIT===%n%H%n%h%n%ad%n%an%n%s%n===FILES==="
        };

        // 前回コミットハッシュが存在し、かつ日数強制指定でない場合は「前回..HEAD」を取得する
        if (!forceDaysRange &&
            previousState != null &&
            previousState.VcsType == "git" &&
            !string.IsNullOrWhiteSpace(previousState.LastRevisionRaw) &&
            IsValidGitCommit(gitExe, config.ProjectRootDirectory, previousState.LastRevisionRaw))
        {
            logArgs.Add($"{previousState.LastRevisionRaw}..HEAD");
        }
        else
        {
            // 初回または日数指定時は「N日前の00:00:00以降」を取得する
            string sinceDate = DateTime.Now.Date.AddDays(-lookbackDays).ToString("yyyy-MM-dd 00:00:00", CultureInfo.InvariantCulture);
            logArgs.Add($"--since={sinceDate}");
            logArgs.Add("HEAD");
        }

        ProcessResult logResult = RunProcess(gitExe, logArgs, config.ProjectRootDirectory, "git_exe", allowFailure: false);
        List<RevisionEntry> revisions = ParseGitLogOutput(logResult.StdOut);

        /* ==================================================
         * 3. 各コミットのファイル別差分（git show）取得
         * ================================================== */
        foreach (RevisionEntry rev in revisions)
        {
            var showArgs = new List<string>
            {
                "-c", "core.quotepath=false",
                "show",
                "--format=",
                "--unified=3",
                rev.RawId
            };

            ProcessResult showResult = RunProcess(gitExe, showArgs, config.ProjectRootDirectory, "git_exe", allowFailure: true);
            if (showResult.ExitCode == 0 && !string.IsNullOrWhiteSpace(showResult.StdOut))
            {
                rev.FileDiffs = SplitGitUnifiedDiff(showResult.StdOut);
            }
        }

        return revisions;
    }

    /// <summary>
    /// 指定されたコミットハッシュが現在のGitリポジトリ内に有効に存在するか確認する
    /// </summary>
    /// <param name="gitExe">git コマンドパス</param>
    /// <param name="workDir">作業ディレクトリ</param>
    /// <param name="commitHash">検証するコミットハッシュ</param>
    /// <returns>存在する場合は true</returns>
    private bool IsValidGitCommit(string gitExe, string workDir, string commitHash)
    {
        ProcessResult res = RunProcess(
            gitExe,
            new List<string> { "cat-file", "-e", $"{commitHash}^{{commit}}" },
            workDir,
            "git_exe",
            allowFailure: true
        );
        return res.ExitCode == 0;
    }

    /// <summary>
    /// カスタムフォーマットの git log 出力を解析して RevisionEntry リストへ変換する
    /// </summary>
    /// <param name="logText">git log 標準出力</param>
    /// <returns>RevisionEntry リスト</returns>
    private static List<RevisionEntry> ParseGitLogOutput(string logText)
    {
        var results = new List<RevisionEntry>();
        if (string.IsNullOrWhiteSpace(logText))
        {
            return results;
        }

        // ===COMMIT=== 区切りでコミット単位のブロックに分割する
        string[] blocks = logText.Replace("\r\n", "\n")
            .Split("===COMMIT===\n", StringSplitOptions.RemoveEmptyEntries);

        foreach (string block in blocks)
        {
            int filesIdx = block.IndexOf("===FILES===", StringComparison.Ordinal);
            if (filesIdx < 0)
            {
                continue;
            }

            string headerPart = block[..filesIdx];
            string filesPart = block[(filesIdx + "===FILES===".Length)..];
            string[] headerLines = headerPart.Split('\n');
            if (headerLines.Length < 5)
            {
                continue;
            }

            string fullHash = headerLines[0].Trim();
            string shortHash = headerLines[1].Trim();
            string dateStr = headerLines[2].Trim();
            string author = headerLines[3].Trim();
            string subject = headerLines[4].Trim();

            string compactDate = DateTime.Now.ToString("yyyyMMdd", CultureInfo.InvariantCulture);
            if (DateTime.TryParseExact(dateStr, "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture, DateTimeStyles.None, out DateTime parsedDt))
            {
                compactDate = parsedDt.ToString("yyyyMMdd", CultureInfo.InvariantCulture);
            }

            var rev = new RevisionEntry
            {
                RevisionId = shortHash,
                RawId = fullHash,
                Date = dateStr,
                DateCompact = compactDate,
                Author = author,
                Message = subject
            };

            // --name-status 出力の各行（例: "M\tsrc/App.php" や "R100\told.php\tnew.php"）を解析する
            foreach (string rawLine in filesPart.Split('\n', StringSplitOptions.RemoveEmptyEntries))
            {
                string line = rawLine.Trim();
                if (string.IsNullOrEmpty(line))
                {
                    continue;
                }

                string[] cols = line.Split('\t');
                if (cols.Length < 2)
                {
                    continue;
                }

                string statusCode = cols[0].Trim();
                string action = statusCode[0].ToString().ToUpperInvariant();

                // リネーム（R）やコピー（C）の場合は変更後のパス（3列目）を採用する
                string path = (action == "R" || action == "C") && cols.Length >= 3
                    ? cols[2].Trim()
                    : cols[1].Trim();

                string normalizedPath = path.Replace('\\', '/').TrimStart('/');
                rev.AllChangedFiles.Add(new ChangedFile
                {
                    Action = action,
                    OriginalPath = path,
                    RelativePath = normalizedPath
                });
            }

            results.Add(rev);
        }

        return results;
    }

    /// <summary>
    /// git show の Unified Diff 出力を "diff --git" ごとにファイル別辞書へ分割する
    /// </summary>
    /// <param name="rawDiff">git show の標準出力</param>
    /// <returns>相対パスをキーとするDiff辞書</returns>
    private static Dictionary<string, string> SplitGitUnifiedDiff(string rawDiff)
    {
        var diffs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        string[] lines = rawDiff.Replace("\r\n", "\n").Split('\n');

        string? currentPath = null;
        var buffer = new List<string>();
        var headerRegex = new Regex(@"^diff --git a/.+ b/(.+)$", RegexOptions.Compiled);

        foreach (string line in lines)
        {
            Match match = headerRegex.Match(line);
            if (match.Success)
            {
                if (!string.IsNullOrWhiteSpace(currentPath) && buffer.Count > 0)
                {
                    diffs[currentPath] = string.Join("\n", buffer).TrimEnd();
                }

                currentPath = match.Groups[1].Value.Trim().Trim('"').Replace('\\', '/').TrimStart('/');
                buffer = new List<string> { line };
            }
            else if (currentPath != null)
            {
                buffer.Add(line);
            }
        }

        // 末尾のファイル分を格納する
        if (!string.IsNullOrWhiteSpace(currentPath) && buffer.Count > 0)
        {
            diffs[currentPath] = string.Join("\n", buffer).TrimEnd();
        }

        return diffs;
    }

    /* ==================================================
     * 共通プロセス起動・文字コード解決ユーティリティ
     * ================================================== */

    /// <summary>
    /// app.ini 指定の実行ファイル絶対パスを検証し、未指定時は環境変数 PATH のコマンド名を返す
    /// </summary>
    /// <param name="configuredPath">app.ini の指定パス</param>
    /// <param name="defaultCommand">既定コマンド名（"svn" または "git"）</param>
    /// <param name="iniKeyName">エラー案内用のiniキー名</param>
    /// <returns>起動に用いる実行パスまたはコマンド名</returns>
    private static string ResolveExecutablePath(string configuredPath, string defaultCommand, string iniKeyName)
    {
        // app.ini に明示指定がある場合は存在確認を行った上でその絶対パスを使用する
        if (!string.IsNullOrWhiteSpace(configuredPath))
        {
            if (!File.Exists(configuredPath))
            {
                throw new FileNotFoundException(
                    $"app.ini の [vcs] {iniKeyName} に指定された実行ファイルが見つかりません: {configuredPath}\n" +
                    $"正しい実行ファイルの絶対パスを harness_tools/config/app.ini の {iniKeyName} に設定してください。"
                );
            }

            return configuredPath;
        }

        // 未指定時は環境変数 PATH から起動する
        return defaultCommand;
    }

    /// <summary>
    /// 外部コマンド（svn / git）を実行して標準出力・標準エラー・終了コードを取得する
    /// </summary>
    /// <param name="executable">実行ファイルまたはコマンド名</param>
    /// <param name="arguments">引数リスト</param>
    /// <param name="workingDirectory">作業ディレクトリ</param>
    /// <param name="iniKeyName">起動失敗時に案内する app.ini キー名</param>
    /// <param name="allowFailure">終了コード非0を許容するか（true: 例外を投げない / false: 例外送出）</param>
    /// <returns>プロセス実行結果</returns>
    private static ProcessResult RunProcess(
        string executable,
        List<string> arguments,
        string workingDirectory,
        string iniKeyName,
        bool allowFailure)
    {
        var psi = new ProcessStartInfo
        {
            FileName = executable,
            WorkingDirectory = workingDirectory,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true
        };

        foreach (string arg in arguments)
        {
            psi.ArgumentList.Add(arg);
        }

        try
        {
            using var proc = new Process { StartInfo = psi };
            proc.Start();

            // デッドロック防止のため標準出力・標準エラーをバイト列のまま非同期並列読み込みする
            using var outMem = new MemoryStream();
            using var errMem = new MemoryStream();
            Task copyOutTask = proc.StandardOutput.BaseStream.CopyToAsync(outMem);
            Task copyErrTask = proc.StandardError.BaseStream.CopyToAsync(errMem);

            proc.WaitForExit();
            Task.WaitAll(copyOutTask, copyErrTask);

            string stdOut = DecodeBytes(outMem.ToArray());
            string stdErr = DecodeBytes(errMem.ToArray());

            if (!allowFailure && proc.ExitCode != 0)
            {
                throw new InvalidOperationException(
                    $"コマンド実行に失敗しました ({executable} {string.Join(" ", arguments)})\n" +
                    $"終了コード: {proc.ExitCode}\n{stdErr}"
                );
            }

            return new ProcessResult(proc.ExitCode, stdOut, stdErr);
        }
        catch (Win32Exception ex)
        {
            // コマンドが環境変数 PATH から見つからない場合に app.ini への設定を案内する
            throw new FileNotFoundException(
                $"'{executable}' を起動できませんでした（環境変数 PATH に通っていない可能性があります）。\n" +
                $"harness_tools/config/app.ini の [vcs] セクションに {iniKeyName} = <実行ファイルの絶対パス> を設定してください。\n" +
                $"詳細: {ex.Message}",
                ex
            );
        }
    }

    /// <summary>
    /// バイト配列を UTF-8（厳格）でデコードし、不正バイト列がある場合は Shift-JIS（CP932）へフォールバックする
    /// </summary>
    /// <param name="bytes">コマンド出力の生バイト列</param>
    /// <returns>デコード済み文字列</returns>
    private static string DecodeBytes(byte[] bytes)
    {
        if (bytes.Length == 0)
        {
            return string.Empty;
        }

        // UTF-8 BOM が付いている場合は除去してUTF-8デコードする
        int offset = bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF ? 3 : 0;

        try
        {
            return StrictUtf8.GetString(bytes, offset, bytes.Length - offset);
        }
        catch (DecoderFallbackException)
        {
            // レガシーWindows環境（Shift-JIS / CP932）のソース差分を文字化けせず読み取るためのフォールバック
            return Encoding.GetEncoding(932).GetString(bytes);
        }
    }

    /// <summary>
    /// 外部プロセス実行結果をまとめる内部レコード
    /// </summary>
    /// <param name="ExitCode">終了コード</param>
    /// <param name="StdOut">標準出力テキスト</param>
    /// <param name="StdErr">標準エラーテキスト</param>
    private sealed record ProcessResult(int ExitCode, string StdOut, string StdErr);
}
