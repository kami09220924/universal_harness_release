using System.Text;

namespace DocSync;

/// <summary>
/// 変更ファイルへの除外フィルタ適用、docs 配下の YAML フロントマター走査、および関連ドキュメントの突き合わせを行うクラス
/// </summary>
public class DocMatcher
{
    /// <summary>
    /// docs ディレクトリ配下の全 Markdown ファイルから title と related_files を抽出する
    /// </summary>
    /// <param name="config">読み込み済みの設定</param>
    /// <returns>DocFrontmatterInfo リスト</returns>
    public List<DocFrontmatterInfo> ScanDocsFrontmatter(IniConfig config)
    {
        /* ==================================================
         * 1. docs ルートディレクトリの存在確認
         * ================================================== */
        string docsDir = config.ResolveDocsDirectory();
        var docInfos = new List<DocFrontmatterInfo>();
        if (!Directory.Exists(docsDir))
        {
            return docInfos;
        }

        /* ==================================================
         * 2. 全 .md ファイルの先頭YAMLフロントマターを高速抽出
         * ================================================== */
        foreach (string filePath in Directory.GetFiles(docsDir, "*.md", SearchOption.AllDirectories))
        {
            string docRelPath = Path.GetRelativePath(config.ProjectRootDirectory, filePath)
                .Replace('\\', '/')
                .TrimStart('/');

            DocFrontmatterInfo? parsed = ParseFrontmatter(filePath, docRelPath);
            if (parsed != null)
            {
                docInfos.Add(parsed);
            }
        }

        return docInfos;
    }

    /// <summary>
    /// リビジョンの変更ファイルに対して除外フィルタを適用し、対象ソース変更一覧（TargetChangedFiles）を構築する
    /// </summary>
    /// <param name="revision">対象リビジョン</param>
    /// <param name="config">除外ルールを含む設定</param>
    public void ApplyExclusionFilters(RevisionEntry revision, IniConfig config)
    {
        // 除外フォルダをスラッシュ統一・小文字正規化しておく
        var normalizedExcludeDirs = config.ExcludeDirs
            .Select(d => d.Replace('\\', '/').Trim('/'))
            .Where(d => !string.IsNullOrWhiteSpace(d))
            .ToList();

        revision.TargetChangedFiles = revision.AllChangedFiles
            .Where(f => !IsExcludedFile(f.RelativePath, normalizedExcludeDirs, config.ExcludeExtensions))
            .ToList();
    }

    /// <summary>
    /// リビジョンの対象変更ファイル群と docs ナレッジベースを突き合わせ、陳腐化候補および同時更新済み判定を行う
    /// </summary>
    /// <param name="revision">除外フィルタ適用済みのリビジョン</param>
    /// <param name="allDocs">スキャン済みの全ドキュメント情報</param>
    /// <param name="config">設定</param>
    /// <returns>突き合わせ結果</returns>
    public DocMatchResult MatchDocuments(RevisionEntry revision, List<DocFrontmatterInfo> allDocs, IniConfig config)
    {
        /* ==================================================
         * 1. 同一リビジョン内で更新された docs パス集合の作成
         * ================================================== */
        // 除外前の全変更ファイル一覧から、このリビジョン自体で更新されたファイルを高速照合用に保持する
        var allChangedPathsInRev = new HashSet<string>(
            revision.AllChangedFiles.Select(f => f.RelativePath),
            StringComparer.OrdinalIgnoreCase
        );

        /* ==================================================
         * 2. 完全一致（高）と同一フォルダ近所一致（中）の突き合わせ
         * ================================================== */
        // ドキュメントパスごとの完全一致トリガーファイル集合
        var directMap = new Dictionary<string, (DocFrontmatterInfo Doc, List<string> Triggers)>(StringComparer.OrdinalIgnoreCase);
        // ドキュメントパスごとの近所一致トリガーファイル集合
        var nearbyMap = new Dictionary<string, (DocFrontmatterInfo Doc, List<string> Triggers)>(StringComparer.OrdinalIgnoreCase);
        // いずれかのドキュメントにヒットした変更ファイル集合
        var matchedSourcePaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        // 同一リビジョン内で紐づくdocsも更新済みだったソースファイル集合
        var syncedSourcePaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        var result = new DocMatchResult();

        foreach (ChangedFile changed in revision.TargetChangedFiles)
        {
            string changedDir = GetParentDirectory(changed.RelativePath);

            foreach (DocFrontmatterInfo doc in allDocs)
            {
                if (doc.RelatedFiles.Count == 0)
                {
                    continue;
                }

                // 優先度高：related_files に完全一致するか判定する
                bool isDirect = doc.RelatedFiles.Any(rf => rf.Equals(changed.RelativePath, StringComparison.OrdinalIgnoreCase));
                if (isDirect)
                {
                    matchedSourcePaths.Add(changed.RelativePath);

                    // 同一リビジョン内でこのドキュメント自体も同時更新されていれば同期済み扱いとする
                    if (config.SkipIfDocUpdated && allChangedPathsInRev.Contains(doc.DocRelativePath))
                    {
                        syncedSourcePaths.Add(changed.RelativePath);
                        if (!result.AlreadySyncedDocs.Contains(doc.DocRelativePath, StringComparer.OrdinalIgnoreCase))
                        {
                            result.AlreadySyncedDocs.Add(doc.DocRelativePath);
                        }
                        continue;
                    }

                    if (!directMap.TryGetValue(doc.DocRelativePath, out var entry))
                    {
                        entry = (doc, new List<string>());
                        directMap[doc.DocRelativePath] = entry;
                    }

                    if (!entry.Triggers.Contains(changed.RelativePath, StringComparer.OrdinalIgnoreCase))
                    {
                        entry.Triggers.Add(changed.RelativePath);
                    }
                    continue;
                }

                // 優先度中：同一フォルダ配下の別ファイルを related_files に持つか判定する
                if (!string.IsNullOrEmpty(changedDir))
                {
                    bool isNearby = doc.RelatedFiles.Any(rf =>
                        GetParentDirectory(rf).Equals(changedDir, StringComparison.OrdinalIgnoreCase));

                    if (isNearby)
                    {
                        matchedSourcePaths.Add(changed.RelativePath);

                        // 既に同時更新済みのドキュメントは近所候補にも出さない
                        if (config.SkipIfDocUpdated && allChangedPathsInRev.Contains(doc.DocRelativePath))
                        {
                            continue;
                        }

                        if (!nearbyMap.TryGetValue(doc.DocRelativePath, out var nearEntry))
                        {
                            nearEntry = (doc, new List<string>());
                            nearbyMap[doc.DocRelativePath] = nearEntry;
                        }

                        if (!nearEntry.Triggers.Contains(changed.RelativePath, StringComparer.OrdinalIgnoreCase))
                        {
                            nearEntry.Triggers.Add(changed.RelativePath);
                        }
                    }
                }
            }
        }

        /* ==================================================
         * 3. 結果オブジェクトの組み立てと全件同期済み判定
         * ================================================== */
        result.DirectMatches = directMap.Values
            .OrderBy(v => v.Doc.DocRelativePath, StringComparer.OrdinalIgnoreCase)
            .Select(v => new MatchedDocEntry { Doc = v.Doc, TriggerFiles = v.Triggers })
            .ToList();

        // DirectMatches に既に含まれるドキュメントは NearbyMatches から除外する
        result.NearbyMatches = nearbyMap.Values
            .Where(v => !directMap.ContainsKey(v.Doc.DocRelativePath))
            .OrderBy(v => v.Doc.DocRelativePath, StringComparer.OrdinalIgnoreCase)
            .Select(v => new MatchedDocEntry { Doc = v.Doc, TriggerFiles = v.Triggers })
            .ToList();

        result.UnmappedFiles = revision.TargetChangedFiles
            .Where(f => !matchedSourcePaths.Contains(f.RelativePath))
            .ToList();

        // 対象ソース変更があり、すべての変更ファイルが同一リビジョン内でdocs同時更新済みかつ未処理候補ゼロならスキップ対象
        result.IsFullySyncedInSameRevision =
            config.SkipIfDocUpdated &&
            revision.TargetChangedFiles.Count > 0 &&
            result.DirectMatches.Count == 0 &&
            result.NearbyMatches.Count == 0 &&
            result.UnmappedFiles.Count == 0 &&
            syncedSourcePaths.Count == revision.TargetChangedFiles.Count;

        return result;
    }

    /// <summary>
    /// 対象ファイルパスが除外フォルダまたは除外拡張子に該当するか判定する
    /// </summary>
    /// <param name="relativePath">プロジェクトルート基準の相対パス</param>
    /// <param name="excludeDirs">正規化済み除外フォルダ一覧</param>
    /// <param name="excludeExtensions">小文字ドット付き除外拡張子一覧</param>
    /// <returns>除外対象であれば true</returns>
    private static bool IsExcludedFile(string relativePath, List<string> excludeDirs, List<string> excludeExtensions)
    {
        string normalized = relativePath.Replace('\\', '/').TrimStart('/');

        // 除外フォルダ配下（完全一致または先頭ディレクトリ一致）に該当するかチェックする
        foreach (string dir in excludeDirs)
        {
            if (normalized.Equals(dir, StringComparison.OrdinalIgnoreCase) ||
                normalized.StartsWith(dir + "/", StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
        }

        // 除外拡張子（.min.js のような複合拡張子にも対応するため EndsWith で判定）に該当するかチェックする
        foreach (string ext in excludeExtensions)
        {
            if (normalized.EndsWith(ext, StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
        }

        return false;
    }

    /// <summary>
    /// Markdown ファイル先頭の YAML フロントマターから title と related_files を読み取る
    /// </summary>
    /// <param name="filePath">絶対ファイルパス</param>
    /// <param name="docRelPath">プロジェクト相対パス</param>
    /// <returns>フロントマター情報（フロントマターが無い場合は null）</returns>
    private static DocFrontmatterInfo? ParseFrontmatter(string filePath, string docRelPath)
    {
        // 先頭行が "---" で始まらないファイルはフロントマターなしとみなす
        string[] lines = File.ReadAllLines(filePath, Encoding.UTF8);
        if (lines.Length < 3 || lines[0].Trim() != "---")
        {
            return null;
        }

        var info = new DocFrontmatterInfo { DocRelativePath = docRelPath };
        bool inRelatedFilesBlock = false;

        // 2行目から閉じ区切り "---" までを走査する
        for (int i = 1; i < lines.Length; i++)
        {
            string rawLine = lines[i];
            string trimmed = rawLine.Trim();

            // フロントマター終了区切りに到達したら抜ける
            if (trimmed == "---")
            {
                break;
            }

            // related_files のブロックスタイル要素（"- path/to/file"）の読み取り
            if (inRelatedFilesBlock)
            {
                if (trimmed.StartsWith("- ", StringComparison.Ordinal))
                {
                    string item = trimmed[2..].Trim().Trim('"', '\'').Replace('\\', '/').TrimStart('/');
                    if (!string.IsNullOrWhiteSpace(item))
                    {
                        info.RelatedFiles.Add(item);
                    }
                    continue;
                }

                // インデントされていない別キーが来たらブロック終了
                if (!string.IsNullOrWhiteSpace(trimmed) && !rawLine.StartsWith(' ') && !rawLine.StartsWith('\t'))
                {
                    inRelatedFilesBlock = false;
                }
            }

            // title キーの読み取り
            if (trimmed.StartsWith("title:", StringComparison.OrdinalIgnoreCase))
            {
                info.Title = trimmed["title:".Length..].Trim().Trim('"', '\'');
                continue;
            }

            // related_files キーの読み取り（インライン配列およびブロックスタイル両対応）
            if (trimmed.StartsWith("related_files:", StringComparison.OrdinalIgnoreCase))
            {
                string val = trimmed["related_files:".Length..].Trim();
                if (val.StartsWith('[') && val.EndsWith(']'))
                {
                    string inner = val[1..^1];
                    foreach (string part in inner.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
                    {
                        string cleaned = part.Trim('"', '\'').Replace('\\', '/').TrimStart('/');
                        if (!string.IsNullOrWhiteSpace(cleaned))
                        {
                            info.RelatedFiles.Add(cleaned);
                        }
                    }
                }
                else if (string.IsNullOrEmpty(val))
                {
                    inRelatedFilesBlock = true;
                }
            }
        }

        return info;
    }

    /// <summary>
    /// スラッシュ区切り相対パスの親ディレクトリ部分を取得する
    /// </summary>
    /// <param name="relativePath">相対パス</param>
    /// <returns>親ディレクトリパス（ルート直下ファイルの場合は空文字）</returns>
    private static string GetParentDirectory(string relativePath)
    {
        string normalized = relativePath.Replace('\\', '/').Trim('/');
        int lastSlash = normalized.LastIndexOf('/');
        return lastSlash > 0 ? normalized[..lastSlash] : string.Empty;
    }
}
