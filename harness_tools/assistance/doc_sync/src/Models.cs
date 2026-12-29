namespace DocSync;

/// <summary>
/// Git または SVN から取得した1リビジョン（1コミット）分の変更情報を保持するモデルクラス
/// </summary>
public class RevisionEntry
{
    /// <summary>リビジョン識別子（SVNは "r12345"、Gitは短縮または完全ハッシュ）</summary>
    public string RevisionId { get; set; } = string.Empty;

    /// <summary>生の識別子（SVNは数値文字列 "12345"、Gitは完全コミットハッシュ）</summary>
    public string RawId { get; set; } = string.Empty;

    /// <summary>コミット日時（ISO 8601 または YYYY-MM-DD HH:mm:ss 形式）</summary>
    public string Date { get; set; } = string.Empty;

    /// <summary>フォルダ名生成用の日付文字列（yyyyMMdd 形式）</summary>
    public string DateCompact { get; set; } = string.Empty;

    /// <summary>コミット作成者名</summary>
    public string Author { get; set; } = string.Empty;

    /// <summary>コミットメッセージ本文</summary>
    public string Message { get; set; } = string.Empty;

    /// <summary>SVNのlogエントリー生XML（Gitの場合は空文字）</summary>
    public string RawXml { get; set; } = string.Empty;

    /// <summary>除外フィルタ適用前の全変更ファイル一覧（docs同時更新判定に使用）</summary>
    public List<ChangedFile> AllChangedFiles { get; set; } = new();

    /// <summary>除外フィルタ適用後の対象ソース変更ファイル一覧</summary>
    public List<ChangedFile> TargetChangedFiles { get; set; } = new();

    /// <summary>ファイル相対パスをキー、Unified Diff 本文を値とする差分マップ</summary>
    public Dictionary<string, string> FileDiffs { get; set; } = new(StringComparer.OrdinalIgnoreCase);
}

/// <summary>
/// リビジョン内で変更された1ファイル分の情報を保持するモデルクラス
/// </summary>
public class ChangedFile
{
    /// <summary>変更種別（A: 追加 / M: 変更 / D: 削除 / R: リネーム・置換）</summary>
    public string Action { get; set; } = "M";

    /// <summary>プロジェクトルートからの正規化済み相対パス（スラッシュ区切り）</summary>
    public string RelativePath { get; set; } = string.Empty;

    /// <summary>VCSログから取得した元のパス表現</summary>
    public string OriginalPath { get; set; } = string.Empty;
}

/// <summary>
/// docs 配下の Markdown ファイルから抽出したフロントマター情報を保持するモデルクラス
/// </summary>
public class DocFrontmatterInfo
{
    /// <summary>プロジェクトルートからの docs 相対パス（スラッシュ区切り）</summary>
    public string DocRelativePath { get; set; } = string.Empty;

    /// <summary>ドキュメントのタイトル（title フィールド）</summary>
    public string Title { get; set; } = string.Empty;

    /// <summary>フロントマターの related_files に記載されたソース相対パス一覧</summary>
    public List<string> RelatedFiles { get; set; } = new();
}

/// <summary>
/// 1リビジョンの変更ファイルと docs ナレッジベースとの突き合わせ結果を保持するモデルクラス
/// </summary>
public class DocMatchResult
{
    /// <summary>related_files に完全一致したドキュメント一覧（優先度：高）</summary>
    public List<MatchedDocEntry> DirectMatches { get; set; } = new();

    /// <summary>同一フォルダ配下の別ファイルを related_files に持つドキュメント一覧（優先度：中）</summary>
    public List<MatchedDocEntry> NearbyMatches { get; set; } = new();

    /// <summary>どのドキュメントにも紐づかなかった変更ソースファイル一覧</summary>
    public List<ChangedFile> UnmappedFiles { get; set; } = new();

    /// <summary>同一リビジョン内で紐づく docs が同時更新されておりスキップされたドキュメント一覧</summary>
    public List<string> AlreadySyncedDocs { get; set; } = new();

    /// <summary>変更された対象ファイルすべてが同一リビジョン内でドキュメント同期済みかどうか（true: スキップ対象 / false: キュー出力対象）</summary>
    public bool IsFullySyncedInSameRevision { get; set; }
}

/// <summary>
/// 突き合わせでヒットしたドキュメントと、そのトリガーになった変更ソースの組を保持するモデルクラス
/// </summary>
public class MatchedDocEntry
{
    /// <summary>ヒットしたドキュメントの情報</summary>
    public DocFrontmatterInfo Doc { get; set; } = new();

    /// <summary>このドキュメントにヒットした変更ソースの相対パス一覧</summary>
    public List<string> TriggerFiles { get; set; } = new();
}

/// <summary>
/// 前回同期位置（last_sync.json）の永続化モデルクラス
/// </summary>
public class SyncState
{
    /// <summary>使用したVCS種別（"svn" または "git"）</summary>
    public string VcsType { get; set; } = string.Empty;

    /// <summary>最後に正常処理した生の識別子（SVNは数値リビジョン文字列、Gitは完全ハッシュ）</summary>
    public string LastRevisionRaw { get; set; } = string.Empty;

    /// <summary>最終同期実行日時（ISO 8601 形式）</summary>
    public string LastSyncedAt { get; set; } = string.Empty;
}

/// <summary>
/// queue.md 内の1チェックリスト項目（処理済み判定および保持用）を表すモデルクラス
/// </summary>
public class QueueMarkdownItem
{
    /// <summary>処理済みフラグ（true: [x] 削除対象 / false: [ ] 未処理保持）</summary>
    public bool IsCompleted { get; set; }

    /// <summary>紐づくリビジョンフォルダ名（例: r12345_20261121_tanaka）</summary>
    public string FolderName { get; set; } = string.Empty;

    /// <summary>項目全体を構成する元のMarkdown行リスト</summary>
    public List<string> Lines { get; set; } = new();
}
