namespace DbDocGen;

/// <summary>
/// データベースから取得した1テーブル分のメタデータを保持するモデルクラス
/// </summary>
public class TableSchema
{
    /// <summary>テーブル名</summary>
    public string TableName { get; set; } = string.Empty;

    /// <summary>テーブルコメント（未設定時は空文字）</summary>
    public string TableComment { get; set; } = string.Empty;

    /// <summary>テーブルに属するカラム定義一覧</summary>
    public List<ColumnSchema> Columns { get; set; } = new();

    /// <summary>テーブルに設定されているインデックス一覧</summary>
    public List<IndexSchema> Indexes { get; set; } = new();

    /// <summary>DB上の明示的外部キーおよび命名規則による推測関連一覧</summary>
    public List<AssociationSchema> Associations { get; set; } = new();
}

/// <summary>
/// 1カラム分の定義情報を保持するモデルクラス
/// </summary>
public class ColumnSchema
{
    /// <summary>カラム名</summary>
    public string ColumnName { get; set; } = string.Empty;

    /// <summary>データ型（長さ・精度を含む表示用文字列）</summary>
    public string DataType { get; set; } = string.Empty;

    /// <summary>NULL許可フラグ（true: NULL許可 / false: NOT NULL）</summary>
    public bool IsNullable { get; set; }

    /// <summary>デフォルト値表現（未設定時は "-"）</summary>
    public string DefaultValue { get; set; } = "-";

    /// <summary>キー種別表示（PK / FK / UQ / -）</summary>
    public string KeyType { get; set; } = "-";

    /// <summary>カラムコメント（未設定時は空文字）</summary>
    public string Comment { get; set; } = string.Empty;
}

/// <summary>
/// インデックス定義情報を保持するモデルクラス
/// </summary>
public class IndexSchema
{
    /// <summary>インデックス名</summary>
    public string IndexName { get; set; } = string.Empty;

    /// <summary>対象カラム名（複合インデックスはカンマ区切り）</summary>
    public string Columns { get; set; } = string.Empty;

    /// <summary>ユニーク制約フラグ（true: UNIQUE / false: 通常）</summary>
    public bool IsUnique { get; set; }

    /// <summary>定義または備考（PRIMARY KEY / UNIQUE / INDEX 等）</summary>
    public string Remarks { get; set; } = string.Empty;
}

/// <summary>
/// テーブル間の外部キー制約または推測アソシエーションを保持するモデルクラス
/// </summary>
public class AssociationSchema
{
    /// <summary>参照元テーブル名</summary>
    public string SourceTable { get; set; } = string.Empty;

    /// <summary>参照元カラム名</summary>
    public string SourceColumn { get; set; } = string.Empty;

    /// <summary>参照先テーブル名</summary>
    public string TargetTable { get; set; } = string.Empty;

    /// <summary>参照先カラム名</summary>
    public string TargetColumn { get; set; } = string.Empty;

    /// <summary>制約名または種別ラベル（例: fk_posts_user_id (FK) / [推測] belongsTo）</summary>
    public string ConstraintOrType { get; set; } = string.Empty;

    /// <summary>備考（例: DB制約あり / カラム命名規則による自動検出）</summary>
    public string Remarks { get; set; } = string.Empty;

    /// <summary>命名規則からの推測フラグ（true: 推測 / false: 明示的FK）</summary>
    public bool IsInferred { get; set; }
}
