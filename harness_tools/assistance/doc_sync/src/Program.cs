using System.Text;

namespace DocSync;

/// <summary>
/// ドキュメント鮮度監視・自動キュー生成ツール（doc_sync）のエントリポイントクラス
/// </summary>
public class Program
{
    /// <summary>
    /// 設定読み込み・処理済みキュー削除・VCS履歴取得・関連docs突き合わせ・キュー出力を一括実行する
    /// </summary>
    /// <param name="args">コマンドライン引数（--silent / --batch / --days=N）</param>
    /// <returns>終了コード（0: 正常終了 / 1: エラー終了）</returns>
    public static int Main(string[] args)
    {
        // Shift-JIS（CP932）フォールバックおよびUTF-8コンソール出力を有効化する
        Encoding.RegisterProvider(CodePagesEncodingProvider.Instance);
        Console.OutputEncoding = Encoding.UTF8;

        // 引数解析（サイレントモードおよび遡り日数上書き）
        bool isSilent = false;
        int? overrideDays = null;
        foreach (string arg in args)
        {
            if (arg.Equals("--silent", StringComparison.OrdinalIgnoreCase) ||
                arg.Equals("--batch", StringComparison.OrdinalIgnoreCase))
            {
                isSilent = true;
            }
            else if (arg.StartsWith("--days=", StringComparison.OrdinalIgnoreCase) &&
                     int.TryParse(arg["--days=".Length..], out int parsedDays) &&
                     parsedDays >= 1)
            {
                overrideDays = parsedDays;
            }
        }

        IniConfig? config = null;
        var queueManager = new QueueManager();

        try
        {
            /* ==================================================
             * 1. 設定ファイル読み込みと処理済みキューの自動掃除
             * ================================================== */
            Console.WriteLine("[doc_sync] 設定ファイルを読み込んでいます...");
            config = IniConfig.LoadFromDefaultLocation();

            (List<QueueMarkdownItem> remainingItems, int deletedCount) = queueManager.CleanupCompletedItems(config);
            if (deletedCount > 0)
            {
                Console.WriteLine($"[doc_sync] 処理済みキュー {deletedCount} 件と関連フォルダを物理削除しました。");
            }

            /* ==================================================
             * 2. VCS判別と更新履歴・ファイル別差分の取得
             * ================================================== */
            var vcsClient = new VcsClient();
            string vcsType = vcsClient.DetectVcsType(config);
            SyncState? previousState = queueManager.LoadSyncState(config);

            Console.WriteLine($"[doc_sync] VCS={vcsType} の更新履歴を取得しています...");
            List<RevisionEntry> revisions = vcsClient.FetchRevisions(vcsType, config, previousState, overrideDays);
            Console.WriteLine($"[doc_sync] {revisions.Count} 件のリビジョンを取得しました。");

            /* ==================================================
             * 3. 除外フィルタ適用と docs フロントマター突き合わせ
             * ================================================== */
            var docMatcher = new DocMatcher();
            List<DocFrontmatterInfo> allDocs = docMatcher.ScanDocsFrontmatter(config);

            var queueTargets = new List<(RevisionEntry Revision, DocMatchResult Match)>();
            int skippedEmptyCount = 0;
            int skippedSyncedCount = 0;

            foreach (RevisionEntry rev in revisions)
            {
                docMatcher.ApplyExclusionFilters(rev, config);

                // 除外フィルタ適用後に対象ファイルが0件となったリビジョンはスキップする
                if (rev.TargetChangedFiles.Count == 0)
                {
                    skippedEmptyCount++;
                    continue;
                }

                DocMatchResult match = docMatcher.MatchDocuments(rev, allDocs, config);

                // 同一リビジョン内で紐づくdocsも同時更新済みであればスキップする
                if (match.IsFullySyncedInSameRevision)
                {
                    skippedSyncedCount++;
                    continue;
                }

                queueTargets.Add((rev, match));
            }

            /* ==================================================
             * 4. キュー・差分スナップショット出力と前回同期位置の保存
             * ================================================== */
            int addedCount = queueManager.WriteQueueAndSnapshots(config, remainingItems, queueTargets);

            // リビジョンを取得できた場合のみ最終位置を保存する（エラー時は保存せず次回リトライ可能にする）
            if (revisions.Count > 0)
            {
                queueManager.SaveSyncState(config, vcsType, revisions[^1].RawId);
            }

            Console.WriteLine(
                $"[doc_sync] 完了: 新規キュー追加 {addedCount} 件 / 除外スキップ {skippedEmptyCount} 件 / 同時更新済みスキップ {skippedSyncedCount} 件"
            );
            Console.WriteLine($"[doc_sync] 出力先: {config.ResolveQueueDirectory()}");

            WaitForKeyIfInteractive(isSilent);
            return 0;
        }
        catch (Exception ex)
        {
            // エラー時は last_sync.json を更新せず error.log および queue.md へ記録して終了コード1を返す
            queueManager.RecordError(config, ex);
            Console.Error.WriteLine($"[ERROR] {ex.Message}");
            WaitForKeyIfInteractive(isSilent);
            return 1;
        }
    }

    /// <summary>
    /// 対話コンソール（ダブルクリック起動等）かつ非サイレント時のみキー入力を待機する
    /// </summary>
    /// <param name="isSilent">--silent / --batch 指定時は true</param>
    private static void WaitForKeyIfInteractive(bool isSilent)
    {
        // タスクスケジューラやリダイレクト実行時はキー待ちせず即終了する
        if (!isSilent && !Console.IsInputRedirected)
        {
            Console.WriteLine();
            Console.WriteLine("何かキーを押すと終了します...");
            Console.ReadKey(intercept: true);
        }
    }
}
