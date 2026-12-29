using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace DocSync;

/// <summary>
/// 処理済みキューの物理削除、リビジョン別差分スナップショット出力、queue.md 生成、last_sync.json および error.log 管理を行うクラス
/// </summary>
public class QueueManager
{
    /// <summary>BOMなしUTF-8エンコーディング</summary>
    private static readonly Encoding Utf8NoBom = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false);

    /// <summary>JSONシリアライズ設定（整形出力）</summary>
    private static readonly JsonSerializerOptions JsonOptions = new() { WriteIndented = true };

    /// <summary>
    /// 既存の queue.md を読み込み、処理済み（[x]）項目のリビジョンフォルダを物理削除して未処理項目のみ返す
    /// </summary>
    /// <param name="config">設定</param>
    /// <returns>(未処理項目リスト, 削除した処理済み件数)</returns>
    public (List<QueueMarkdownItem> RemainingItems, int DeletedCount) CleanupCompletedItems(IniConfig config)
    {
        /* ==================================================
         * 1. queue.md の存在確認と既存チェックリスト項目のパース
         * ================================================== */
        string queueDir = config.ResolveQueueDirectory();
        string queueMdPath = Path.Combine(queueDir, "queue.md");

        if (!File.Exists(queueMdPath))
        {
            return (new List<QueueMarkdownItem>(), 0);
        }

        List<QueueMarkdownItem> allItems = ParseExistingQueueMarkdown(queueMdPath);

        /* ==================================================
         * 2. [x] 項目のフォルダ物理削除と未処理項目の抽出
         * ================================================== */
        var remaining = new List<QueueMarkdownItem>();
        int deletedCount = 0;

        foreach (QueueMarkdownItem item in allItems)
        {
            // 処理済み（[x]）の項目は対応するリビジョンフォルダを物理削除し、queue.md からも除外する
            if (item.IsCompleted)
            {
                if (!string.IsNullOrWhiteSpace(item.FolderName))
                {
                    string targetFolder = Path.Combine(queueDir, item.FolderName);
                    if (Directory.Exists(targetFolder))
                    {
                        Directory.Delete(targetFolder, recursive: true);
                    }
                }

                deletedCount++;
            }
            else
            {
                remaining.Add(item);
            }
        }

        return (remaining, deletedCount);
    }

    /// <summary>
    /// 新規取得したリビジョン群のスナップショットフォルダを出力し、queue.md を最新状態で書き出す
    /// </summary>
    /// <param name="config">設定</param>
    /// <param name="remainingItems">既存の未処理キュー項目リスト</param>
    /// <param name="newEntries">新規にキューへ積む (リビジョン, 突き合わせ結果) のリスト</param>
    /// <returns>新規にキューへ追加した件数</returns>
    public int WriteQueueAndSnapshots(
        IniConfig config,
        List<QueueMarkdownItem> remainingItems,
        List<(RevisionEntry Revision, DocMatchResult Match)> newEntries)
    {
        /* ==================================================
         * 1. 出力先ディレクトリの準備と既存フォルダ名集合の作成
         * ================================================== */
        string queueDir = config.ResolveQueueDirectory();
        Directory.CreateDirectory(queueDir);

        // 既に未処理キューに存在するフォルダ名は重複追加しない
        var existingFolders = new HashSet<string>(
            remainingItems.Select(i => i.FolderName),
            StringComparer.OrdinalIgnoreCase
        );

        var allItemsToWrite = new List<QueueMarkdownItem>(remainingItems);
        int addedCount = 0;

        /* ==================================================
         * 2. 新規リビジョンごとのフォルダ・summary.md・log.xml・diffs/ 出力
         * ================================================== */
        foreach ((RevisionEntry rev, DocMatchResult match) in newEntries)
        {
            string folderName = BuildRevisionFolderName(rev);
            if (existingFolders.Contains(folderName))
            {
                continue;
            }

            string revDir = Path.Combine(queueDir, folderName);
            string diffsDir = Path.Combine(revDir, "diffs");
            Directory.CreateDirectory(diffsDir);

            // ファイル別diffの出力（max_diff_lines 超過時は省略注記付き）
            var savedDiffNames = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (ChangedFile cf in rev.TargetChangedFiles)
            {
                if (!rev.FileDiffs.TryGetValue(cf.RelativePath, out string? diffBody) || string.IsNullOrWhiteSpace(diffBody))
                {
                    continue;
                }

                string safeDiffFileName = BuildSafeDiffFileName(cf.RelativePath, savedDiffNames.Values);
                string truncatedDiff = TruncateDiffIfNeeded(diffBody, config.MaxDiffLines);
                File.WriteAllText(Path.Combine(diffsDir, safeDiffFileName), truncatedDiff, Utf8NoBom);
                savedDiffNames[cf.RelativePath] = safeDiffFileName;
            }

            // SVNの生ログXMLが存在する場合は log.xml として保存する
            if (!string.IsNullOrWhiteSpace(rev.RawXml))
            {
                File.WriteAllText(Path.Combine(revDir, "log.xml"), rev.RawXml, Utf8NoBom);
            }

            // リビジョン詳細サマリ（summary.md）を書き出す
            string summaryMd = BuildRevisionSummaryMarkdown(rev, match, savedDiffNames);
            File.WriteAllText(Path.Combine(revDir, "summary.md"), summaryMd, Utf8NoBom);

            // queue.md 用のチェックリスト項目を生成して追加する
            allItemsToWrite.Add(BuildQueueMarkdownItem(folderName, rev, match));
            existingFolders.Add(folderName);
            addedCount++;
        }

        /* ==================================================
         * 3. queue.md の再生成（正常終了時はエラーバナーを自動消去）
         * ================================================== */
        string queueMdPath = Path.Combine(queueDir, "queue.md");
        string queueContent = BuildQueueMarkdownDocument(allItemsToWrite, errorBanner: null);
        File.WriteAllText(queueMdPath, queueContent, Utf8NoBom);

        return addedCount;
    }

    /// <summary>
    /// 前回同期状態（last_sync.json）を読み込む
    /// </summary>
    /// <param name="config">設定</param>
    /// <returns>SyncState（ファイルが存在しない場合は null）</returns>
    public SyncState? LoadSyncState(IniConfig config)
    {
        string statePath = config.ResolveStateFilePath();
        if (!File.Exists(statePath))
        {
            return null;
        }

        try
        {
            string json = File.ReadAllText(statePath, Encoding.UTF8);
            return JsonSerializer.Deserialize<SyncState>(json);
        }
        catch
        {
            return null;
        }
    }

    /// <summary>
    /// 正常完了時のみ最新リビジョン位置を last_sync.json へ保存する
    /// </summary>
    /// <param name="config">設定</param>
    /// <param name="vcsType">"svn" または "git"</param>
    /// <param name="latestRevisionRaw">最後に処理した生リビジョンID</param>
    public void SaveSyncState(IniConfig config, string vcsType, string latestRevisionRaw)
    {
        string statePath = config.ResolveStateFilePath();
        Directory.CreateDirectory(Path.GetDirectoryName(statePath)!);

        var state = new SyncState
        {
            VcsType = vcsType,
            LastRevisionRaw = latestRevisionRaw,
            LastSyncedAt = DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss", CultureInfo.InvariantCulture)
        };

        File.WriteAllText(statePath, JsonSerializer.Serialize(state, JsonOptions), Utf8NoBom);
    }

    /// <summary>
    /// 実行エラー時に error.log へ詳細を追記し、queue.md の先頭にもエラー警告バナーを書き込む（未処理キューは保持）
    /// </summary>
    /// <param name="config">設定（読み込み失敗時は null 可）</param>
    /// <param name="ex">発生した例外</param>
    public void RecordError(IniConfig? config, Exception ex)
    {
        string timestamp = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);

        /* ==================================================
         * 1. error.log への詳細追記
         * ================================================== */
        string errorLogPath = config != null
            ? config.ResolveErrorLogPath()
            : Path.Combine(AppContext.BaseDirectory, "error.log");

        Directory.CreateDirectory(Path.GetDirectoryName(errorLogPath)!);

        var logSb = new StringBuilder();
        logSb.AppendLine($"[{timestamp}] [ERROR] {ex.Message}");
        logSb.AppendLine(ex.ToString());
        logSb.AppendLine(new string('-', 60));
        File.AppendAllText(errorLogPath, logSb.ToString(), Utf8NoBom);

        /* ==================================================
         * 2. queue.md 先頭へのエラー警告バナー出力（既存未処理項目は保護）
         * ================================================== */
        if (config == null)
        {
            return;
        }

        try
        {
            string queueDir = config.ResolveQueueDirectory();
            Directory.CreateDirectory(queueDir);
            string queueMdPath = Path.Combine(queueDir, "queue.md");

            List<QueueMarkdownItem> existingItems = File.Exists(queueMdPath)
                ? ParseExistingQueueMarkdown(queueMdPath)
                : new List<QueueMarkdownItem>();

            string firstLineError = ex.Message.Replace("\r\n", " ").Replace("\n", " ").Trim();
            string banner = $"> ⚠️ **[前回同期エラー]** {timestamp}: {firstLineError}（詳細は `harness_tools/assistance/doc_sync/error.log` を確認してください）";
            string content = BuildQueueMarkdownDocument(existingItems, errorBanner: banner);
            File.WriteAllText(queueMdPath, content, Utf8NoBom);
        }
        catch
        {
            // エラー記録中の二次例外は握りつぶして元のエラー終了を維持する
        }
    }

    /* ==================================================
     * Markdown パース・生成ヘルパー群
     * ================================================== */

    /// <summary>
    /// 既存の queue.md からチェックリスト項目（- [ ] / - [x] ブロック）を抽出する
    /// </summary>
    /// <param name="queueMdPath">queue.md のファイルパス</param>
    /// <returns>QueueMarkdownItem リスト</returns>
    private static List<QueueMarkdownItem> ParseExistingQueueMarkdown(string queueMdPath)
    {
        var items = new List<QueueMarkdownItem>();
        string[] lines = File.ReadAllLines(queueMdPath, Encoding.UTF8);

        QueueMarkdownItem? current = null;
        var itemHeaderRegex = new Regex(@"^- \[([ xX])\] \*\*([^*]+)\*\*", RegexOptions.Compiled);

        foreach (string line in lines)
        {
            Match match = itemHeaderRegex.Match(line);
            if (match.Success)
            {
                if (current != null)
                {
                    items.Add(current);
                }

                bool isCompleted = !match.Groups[1].Value.Equals(" ", StringComparison.Ordinal);
                string folderName = match.Groups[2].Value.Trim();
                current = new QueueMarkdownItem
                {
                    IsCompleted = isCompleted,
                    FolderName = folderName,
                    Lines = new List<string> { line }
                };
            }
            else if (current != null)
            {
                // チェックリスト項目にぶら下がるインデント詳細行を同一ブロックとして保持する
                if (line.StartsWith("  ", StringComparison.Ordinal) || line.StartsWith('\t'))
                {
                    current.Lines.Add(line);
                }
                else
                {
                    items.Add(current);
                    current = null;
                }
            }
        }

        if (current != null)
        {
            items.Add(current);
        }

        return items;
    }

    /// <summary>
    /// queue.md 全体のMarkdownテキストを組み立てる
    /// </summary>
    /// <param name="items">出力するチェックリスト項目一覧</param>
    /// <param name="errorBanner">エラー時に先頭へ挿入する警告バナー（正常時は null）</param>
    /// <returns>queue.md 全文</returns>
    private static string BuildQueueMarkdownDocument(List<QueueMarkdownItem> items, string? errorBanner)
    {
        var sb = new StringBuilder();
        sb.AppendLine("# ドキュメント鮮度同期キュー（`doc_sync`）");
        sb.AppendLine();

        // エラー発生時は最上部に警告バナーを表示してAIおよび人間へ即座に通知する
        if (!string.IsNullOrWhiteSpace(errorBanner))
        {
            sb.AppendLine(errorBanner);
            sb.AppendLine();
        }

        sb.AppendLine($"* 最終更新: {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
        sb.AppendLine("* 処理が完了した項目を `- [x]` に変更しておくと、次回の `doc_sync.exe` 起動時に項目およびリビジョンフォルダが自動で物理削除されます。");
        sb.AppendLine();
        sb.AppendLine("## 未処理キュー");
        sb.AppendLine();

        if (items.Count == 0)
        {
            sb.AppendLine("現在、未処理の同期対象リビジョンはありません。");
        }
        else
        {
            foreach (QueueMarkdownItem item in items)
            {
                foreach (string line in item.Lines)
                {
                    sb.AppendLine(line);
                }
                sb.AppendLine();
            }
        }

        return sb.ToString();
    }

    /// <summary>
    /// 1リビジョン分の queue.md チェックリスト項目を生成する
    /// </summary>
    /// <param name="folderName">リビジョンフォルダ名</param>
    /// <param name="rev">リビジョン情報</param>
    /// <param name="match">ドキュメント突き合わせ結果</param>
    /// <returns>QueueMarkdownItem</returns>
    private static QueueMarkdownItem BuildQueueMarkdownItem(string folderName, RevisionEntry rev, DocMatchResult match)
    {
        // 優先度ラベルの決定
        string priorityLabel = match.DirectMatches.Count > 0
            ? "高（直撃一致あり）"
            : (match.NearbyMatches.Count > 0 ? "中（近所候補あり）" : "参考（未紐付け変更）");

        string firstMsgLine = rev.Message.Replace("\r\n", "\n").Split('\n')[0].Trim();
        if (string.IsNullOrWhiteSpace(firstMsgLine))
        {
            firstMsgLine = "（コミットメッセージなし）";
        }

        var lines = new List<string>
        {
            $"- [ ] **{folderName}** | 優先度: {priorityLabel} | {rev.Date} ({rev.Author})",
            $"  - メッセージ: {firstMsgLine}",
            $"  - 詳細サマリ: `{folderName}/summary.md`（対象変更: {rev.TargetChangedFiles.Count}ファイル）"
        };

        if (match.DirectMatches.Count > 0)
        {
            string docList = string.Join(", ", match.DirectMatches.Select(m => $"`{m.Doc.DocRelativePath}`"));
            lines.Add($"  - 関連ドキュメント【高】: {docList}");
        }

        if (match.NearbyMatches.Count > 0)
        {
            string nearList = string.Join(", ", match.NearbyMatches.Select(m => $"`{m.Doc.DocRelativePath}`"));
            lines.Add($"  - 関連ドキュメント【中】: {nearList}");
        }

        return new QueueMarkdownItem
        {
            IsCompleted = false,
            FolderName = folderName,
            Lines = lines
        };
    }

    /// <summary>
    /// リビジョンフォルダ内に出力する summary.md を組み立てる
    /// </summary>
    /// <param name="rev">リビジョン情報</param>
    /// <param name="match">突き合わせ結果</param>
    /// <param name="savedDiffNames">保存されたdiffファイル名マップ</param>
    /// <returns>summary.md 本文</returns>
    private static string BuildRevisionSummaryMarkdown(
        RevisionEntry rev,
        DocMatchResult match,
        Dictionary<string, string> savedDiffNames)
    {
        var sb = new StringBuilder();
        sb.AppendLine($"# 変更サマリ: {rev.RevisionId}");
        sb.AppendLine();
        sb.AppendLine("## 1. コミット情報");
        sb.AppendLine();
        sb.AppendLine("| 項目 | 内容 |");
        sb.AppendLine("| :--- | :--- |");
        sb.AppendLine($"| **リビジョン** | `{rev.RevisionId}` (`{rev.RawId}`) |");
        sb.AppendLine($"| **日時** | {rev.Date} |");
        sb.AppendLine($"| **作成者** | {rev.Author} |");
        sb.AppendLine($"| **メッセージ** | {rev.Message.Replace("\r\n", "<br>").Replace("\n", "<br>")} |");
        sb.AppendLine();

        sb.AppendLine("## 2. 陳腐化候補ドキュメント（想定）");
        sb.AppendLine();
        if (match.DirectMatches.Count > 0)
        {
            sb.AppendLine("### 【優先度：高】`related_files` 直撃一致");
            foreach (MatchedDocEntry entry in match.DirectMatches)
            {
                string titleSuffix = string.IsNullOrWhiteSpace(entry.Doc.Title) ? string.Empty : $"（{entry.Doc.Title}）";
                sb.AppendLine($"- `{entry.Doc.DocRelativePath}`{titleSuffix}");
                sb.AppendLine($"  - トリガー変更: {string.Join(", ", entry.TriggerFiles.Select(f => $"`{f}`"))}");
            }
            sb.AppendLine();
        }

        if (match.NearbyMatches.Count > 0)
        {
            sb.AppendLine("### 【優先度：中】同一フォルダ近所一致");
            foreach (MatchedDocEntry entry in match.NearbyMatches)
            {
                string titleSuffix = string.IsNullOrWhiteSpace(entry.Doc.Title) ? string.Empty : $"（{entry.Doc.Title}）";
                sb.AppendLine($"- `{entry.Doc.DocRelativePath}`{titleSuffix}");
                sb.AppendLine($"  - 近所変更: {string.Join(", ", entry.TriggerFiles.Select(f => $"`{f}`"))}");
            }
            sb.AppendLine();
        }

        if (match.UnmappedFiles.Count > 0)
        {
            sb.AppendLine("### 【参考】未ドキュメント化（どの `related_files` にも未紐付け）");
            foreach (ChangedFile cf in match.UnmappedFiles)
            {
                sb.AppendLine($"- `[{cf.Action}] {cf.RelativePath}`");
            }
            sb.AppendLine();
        }

        if (match.AlreadySyncedDocs.Count > 0)
        {
            sb.AppendLine("### （参考）同一リビジョン内で同時更新済みのためスキップされたドキュメント");
            foreach (string docPath in match.AlreadySyncedDocs)
            {
                sb.AppendLine($"- `{docPath}`");
            }
            sb.AppendLine();
        }

        sb.AppendLine("## 3. 対象変更ファイルと差分ファイル一覧");
        sb.AppendLine();
        sb.AppendLine("| 種別 | 変更ファイルパス | 差分ファイル |");
        sb.AppendLine("| :-: | :--- | :--- |");
        foreach (ChangedFile cf in rev.TargetChangedFiles)
        {
            string diffCell = savedDiffNames.TryGetValue(cf.RelativePath, out string? diffFile)
                ? $"`diffs/{diffFile}`"
                : "（差分なし / バイナリ等）";
            sb.AppendLine($"| `{cf.Action}` | `{cf.RelativePath}` | {diffCell} |");
        }

        return sb.ToString();
    }

    /// <summary>
    /// リビジョンフォルダ名（例: r12345_20261121_tanaka）をOS安全な文字列で組み立てる
    /// </summary>
    /// <param name="rev">リビジョン情報</param>
    /// <returns>安全なフォルダ名</returns>
    private static string BuildRevisionFolderName(RevisionEntry rev)
    {
        string safeRev = SanitizeFileName(rev.RevisionId);
        string safeAuthor = SanitizeFileName(string.IsNullOrWhiteSpace(rev.Author) ? "unknown" : rev.Author);
        if (safeAuthor.Length > 20)
        {
            safeAuthor = safeAuthor[..20];
        }

        return $"{safeRev}_{rev.DateCompact}_{safeAuthor}";
    }

    /// <summary>
    /// 差分ファイル用の重複しない安全なファイル名（例: src__Controller__Billing.php.diff）を生成する
    /// </summary>
    /// <param name="relativePath">元の相対パス</param>
    /// <param name="existingNames">同一フォルダ内で使用済みのファイル名一覧</param>
    /// <returns>安全な .diff ファイル名</returns>
    private static string BuildSafeDiffFileName(string relativePath, IEnumerable<string> existingNames)
    {
        string baseName = SanitizeFileName(relativePath.Replace('/', '_').Replace('\\', '_'));
        if (baseName.Length > 100)
        {
            baseName = baseName[^100..];
        }

        string candidate = $"{baseName}.diff";
        int suffix = 2;
        var used = new HashSet<string>(existingNames, StringComparer.OrdinalIgnoreCase);
        while (used.Contains(candidate))
        {
            candidate = $"{baseName}_{suffix}.diff";
            suffix++;
        }

        return candidate;
    }

    /// <summary>
    /// Diff本文が最大行数を超える場合、先頭部分のみ残して省略注記を付与する
    /// </summary>
    /// <param name="diffBody">元のUnified Diff文字列</param>
    /// <param name="maxLines">最大許容行数</param>
    /// <returns>整形後のDiff文字列</returns>
    private static string TruncateDiffIfNeeded(string diffBody, int maxLines)
    {
        string[] lines = diffBody.Replace("\r\n", "\n").Split('\n');
        if (lines.Length <= maxLines)
        {
            return diffBody;
        }

        var sb = new StringBuilder();
        for (int i = 0; i < maxLines; i++)
        {
            sb.AppendLine(lines[i]);
        }

        sb.AppendLine();
        sb.AppendLine($"... [diffが {lines.Length} 行あるため先頭 {maxLines} 行で省略しました。必要に応じて実ソースファイルを参照してください]");
        return sb.ToString();
    }

    /// <summary>
    /// ファイル名・フォルダ名に使用できない文字をアンダースコアへ置換する
    /// </summary>
    /// <param name="name">元の文字列</param>
    /// <returns>安全な文字列</returns>
    private static string SanitizeFileName(string name)
    {
        char[] invalidChars = Path.GetInvalidFileNameChars();
        var sb = new StringBuilder(name.Length);
        foreach (char ch in name)
        {
            sb.Append(invalidChars.Contains(ch) || char.IsWhiteSpace(ch) ? '_' : ch);
        }

        return sb.ToString();
    }
}
