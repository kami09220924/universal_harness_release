using System.Data.Common;
using Microsoft.Data.SqlClient;
using Microsoft.Data.Sqlite;
using MySqlConnector;
using Npgsql;

namespace DbDocGen;

/// <summary>
/// 各RDBMS（PostgreSQL / MySQL / SQL Server / SQLite）からテーブル・カラム・インデックス・外部キーを取得し、アソシエーション解析を行うクラス
/// </summary>
public class SchemaReader
{
    /// <summary>
    /// ini設定に基づいてDBへ接続し、全テーブルのスキーマ情報を取得する
    /// </summary>
    /// <param name="config">DB接続・出力設定</param>
    /// <returns>テーブル名昇順の TableSchema リスト</returns>
    public List<TableSchema> ReadAllTables(IniConfig config)
    {
        /* ==================================================
         * 1. ドライバに応じたDB接続とメタデータ取得
         * ================================================== */
        // 取得結果のテーブル一覧
        List<TableSchema> tables = config.Driver switch
        {
            "pgsql" => ReadPostgreSql(config),
            "mysql" => ReadMySql(config),
            "sqlserver" => ReadSqlServer(config),
            "sqlite" => ReadSqlite(config),
            _ => throw new NotSupportedException($"未対応の driver です: {config.Driver}（pgsql / mysql / sqlserver / sqlite を指定してください）")
        };

        /* ==================================================
         * 2. カラムのキー表示統合と *_id 命名規則による推測アソシエーション補完
         * ================================================== */
        // ユニークインデックスおよびFK制約の情報を各カラムの KeyType 表示へ反映する
        PopulateColumnKeyTypes(tables);

        // infer_associations が有効な場合、明示的FKがない *_id カラムの関連を自動推測して追加する
        if (config.InferAssociations)
        {
            AppendInferredAssociations(tables);
        }

        return tables.OrderBy(t => t.TableName, StringComparer.OrdinalIgnoreCase).ToList();
    }

    /* ==================================================
     * PostgreSQL 取得処理
     * ================================================== */

    /// <summary>
    /// PostgreSQL からテーブル・カラム・インデックス・外部キー情報を取得する
    /// </summary>
    /// <param name="config">DB接続設定</param>
    /// <returns>TableSchema リスト</returns>
    private static List<TableSchema> ReadPostgreSql(IniConfig config)
    {
        // 接続文字列の組み立て
        string connStr = $"Host={config.Host};Port={config.Port};Database={config.DbName};Username={config.User};Password={config.Password}";
        using var conn = new NpgsqlConnection(connStr);
        conn.Open();

        // 対象スキーマ内のテーブル一覧とテーブルコメントを取得する
        var tables = new Dictionary<string, TableSchema>(StringComparer.OrdinalIgnoreCase);
        const string tableSql = @"
            SELECT c.relname AS table_name,
                   COALESCE(obj_description(c.oid, 'pg_class'), '') AS table_comment
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = @schema
              AND c.relkind IN ('r', 'p')
            ORDER BY c.relname;";

        using (var cmd = new NpgsqlCommand(tableSql, conn))
        {
            cmd.Parameters.AddWithValue("schema", config.Schema);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(0);
                tables[tableName] = new TableSchema
                {
                    TableName = tableName,
                    TableComment = reader.GetString(1)
                };
            }
        }

        // カラム定義とカラムコメントを取得する
        const string colSql = @"
            SELECT a.attname AS column_name,
                   c.relname AS table_name,
                   pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
                   NOT a.attnotnull AS is_nullable,
                   COALESCE(pg_get_expr(d.adbin, d.adrelid), '-') AS default_value,
                   COALESCE(col_description(c.oid, a.attnum), '') AS column_comment
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
            WHERE n.nspname = @schema
              AND c.relkind IN ('r', 'p')
              AND a.attnum > 0
              AND NOT a.attisdropped
            ORDER BY c.relname, a.attnum;";

        using (var cmd = new NpgsqlCommand(colSql, conn))
        {
            cmd.Parameters.AddWithValue("schema", config.Schema);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(1);
                if (!tables.TryGetValue(tableName, out var table))
                {
                    continue;
                }

                table.Columns.Add(new ColumnSchema
                {
                    ColumnName = reader.GetString(0),
                    DataType = reader.GetString(2),
                    IsNullable = reader.GetBoolean(3),
                    DefaultValue = reader.GetString(4),
                    Comment = reader.GetString(5)
                });
            }
        }

        // インデックス定義（PK / UNIQUE / 通常INDEX）を取得する
        const string idxSql = @"
            SELECT t.relname AS table_name,
                   i.relname AS index_name,
                   ix.indisprimary AS is_primary,
                   ix.indisunique AS is_unique,
                   STRING_AGG(a.attname, ', ' ORDER BY k.ord) AS columns
            FROM pg_index ix
            JOIN pg_class t ON t.oid = ix.indrelid
            JOIN pg_class i ON i.oid = ix.indexrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            JOIN LATERAL UNNEST(ix.indkey) WITH ORDINALITY AS k(attnum, ord) ON true
            JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
            WHERE n.nspname = @schema
              AND t.relkind IN ('r', 'p')
            GROUP BY t.relname, i.relname, ix.indisprimary, ix.indisunique
            ORDER BY t.relname, ix.indisprimary DESC, i.relname;";

        using (var cmd = new NpgsqlCommand(idxSql, conn))
        {
            cmd.Parameters.AddWithValue("schema", config.Schema);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(0);
                if (!tables.TryGetValue(tableName, out var table))
                {
                    continue;
                }

                bool isPrimary = reader.GetBoolean(2);
                bool isUnique = reader.GetBoolean(3);
                table.Indexes.Add(new IndexSchema
                {
                    IndexName = reader.GetString(1),
                    Columns = reader.GetString(4),
                    IsUnique = isUnique,
                    Remarks = isPrimary ? "PRIMARY KEY" : (isUnique ? "UNIQUE" : "INDEX")
                });
            }
        }

        // 明示的な外部キー制約を取得する
        const string fkSql = @"
            SELECT tc.constraint_name,
                   tc.table_name,
                   kcu.column_name,
                   ccu.table_name AS target_table,
                   ccu.column_name AS target_column
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_schema = @schema
            ORDER BY tc.table_name, kcu.ordinal_position;";

        using (var cmd = new NpgsqlCommand(fkSql, conn))
        {
            cmd.Parameters.AddWithValue("schema", config.Schema);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(1);
                if (!tables.TryGetValue(tableName, out var table))
                {
                    continue;
                }

                table.Associations.Add(new AssociationSchema
                {
                    ConstraintOrType = $"{reader.GetString(0)} (FK)",
                    SourceTable = tableName,
                    SourceColumn = reader.GetString(2),
                    TargetTable = reader.GetString(3),
                    TargetColumn = reader.GetString(4),
                    Remarks = "DB制約あり",
                    IsInferred = false
                });
            }
        }

        return tables.Values.ToList();
    }

    /* ==================================================
     * MySQL / MariaDB 取得処理
     * ================================================== */

    /// <summary>
    /// MySQL / MariaDB からテーブル・カラム・インデックス・外部キー情報を取得する
    /// </summary>
    /// <param name="config">DB接続設定</param>
    /// <returns>TableSchema リスト</returns>
    private static List<TableSchema> ReadMySql(IniConfig config)
    {
        // 接続文字列の組み立て
        string connStr = $"Server={config.Host};Port={config.Port};Database={config.DbName};User ID={config.User};Password={config.Password};";
        using var conn = new MySqlConnection(connStr);
        conn.Open();

        // テーブル一覧とテーブルコメントを取得する
        var tables = new Dictionary<string, TableSchema>(StringComparer.OrdinalIgnoreCase);
        const string tableSql = @"
            SELECT TABLE_NAME,
                   COALESCE(TABLE_COMMENT, '') AS TABLE_COMMENT
            FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = @db
              AND TABLE_TYPE = 'BASE TABLE'
            ORDER BY TABLE_NAME;";

        using (var cmd = new MySqlCommand(tableSql, conn))
        {
            cmd.Parameters.AddWithValue("@db", config.DbName);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(0);
                tables[tableName] = new TableSchema
                {
                    TableName = tableName,
                    TableComment = reader.GetString(1)
                };
            }
        }

        // カラム定義とカラムコメントを取得する
        const string colSql = @"
            SELECT TABLE_NAME,
                   COLUMN_NAME,
                   COLUMN_TYPE,
                   IS_NULLABLE,
                   COLUMN_DEFAULT,
                   COLUMN_KEY,
                   COALESCE(COLUMN_COMMENT, '') AS COLUMN_COMMENT
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = @db
            ORDER BY TABLE_NAME, ORDINAL_POSITION;";

        using (var cmd = new MySqlCommand(colSql, conn))
        {
            cmd.Parameters.AddWithValue("@db", config.DbName);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(0);
                if (!tables.TryGetValue(tableName, out var table))
                {
                    continue;
                }

                string colKey = reader.IsDBNull(5) ? string.Empty : reader.GetString(5);
                table.Columns.Add(new ColumnSchema
                {
                    ColumnName = reader.GetString(1),
                    DataType = reader.GetString(2),
                    IsNullable = string.Equals(reader.GetString(3), "YES", StringComparison.OrdinalIgnoreCase),
                    DefaultValue = reader.IsDBNull(4) ? "-" : reader.GetString(4),
                    KeyType = colKey == "PRI" ? "PK" : (colKey == "UNI" ? "UQ" : "-"),
                    Comment = reader.GetString(6)
                });
            }
        }

        // インデックス定義を取得する
        const string idxSql = @"
            SELECT TABLE_NAME,
                   INDEX_NAME,
                   NON_UNIQUE,
                   GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX SEPARATOR ', ') AS COLUMNS
            FROM information_schema.STATISTICS
            WHERE TABLE_SCHEMA = @db
            GROUP BY TABLE_NAME, INDEX_NAME, NON_UNIQUE
            ORDER BY TABLE_NAME, INDEX_NAME;";

        using (var cmd = new MySqlCommand(idxSql, conn))
        {
            cmd.Parameters.AddWithValue("@db", config.DbName);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(0);
                if (!tables.TryGetValue(tableName, out var table))
                {
                    continue;
                }

                string indexName = reader.GetString(1);
                bool isUnique = reader.GetInt32(2) == 0;
                table.Indexes.Add(new IndexSchema
                {
                    IndexName = indexName,
                    Columns = reader.IsDBNull(3) ? string.Empty : reader.GetString(3),
                    IsUnique = isUnique,
                    Remarks = string.Equals(indexName, "PRIMARY", StringComparison.OrdinalIgnoreCase) ? "PRIMARY KEY" : (isUnique ? "UNIQUE" : "INDEX")
                });
            }
        }

        // 明示的な外部キー制約を取得する
        const string fkSql = @"
            SELECT CONSTRAINT_NAME,
                   TABLE_NAME,
                   COLUMN_NAME,
                   REFERENCED_TABLE_NAME,
                   REFERENCED_COLUMN_NAME
            FROM information_schema.KEY_COLUMN_USAGE
            WHERE TABLE_SCHEMA = @db
              AND REFERENCED_TABLE_NAME IS NOT NULL
            ORDER BY TABLE_NAME, ORDINAL_POSITION;";

        using (var cmd = new MySqlCommand(fkSql, conn))
        {
            cmd.Parameters.AddWithValue("@db", config.DbName);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(1);
                if (!tables.TryGetValue(tableName, out var table))
                {
                    continue;
                }

                table.Associations.Add(new AssociationSchema
                {
                    ConstraintOrType = $"{reader.GetString(0)} (FK)",
                    SourceTable = tableName,
                    SourceColumn = reader.GetString(2),
                    TargetTable = reader.GetString(3),
                    TargetColumn = reader.GetString(4),
                    Remarks = "DB制約あり",
                    IsInferred = false
                });
            }
        }

        return tables.Values.ToList();
    }

    /* ==================================================
     * SQL Server 取得処理
     * ================================================== */

    /// <summary>
    /// SQL Server からテーブル・カラム・インデックス・外部キー情報を取得する
    /// </summary>
    /// <param name="config">DB接続設定</param>
    /// <returns>TableSchema リスト</returns>
    private static List<TableSchema> ReadSqlServer(IniConfig config)
    {
        // Windows認証またはSQL認証に応じた接続文字列を組み立てる
        var builder = new SqlConnectionStringBuilder
        {
            DataSource = config.Port > 0 && !config.Host.Contains('\\') ? $"{config.Host},{config.Port}" : config.Host,
            InitialCatalog = config.DbName,
            IntegratedSecurity = config.TrustedConnection,
            TrustServerCertificate = config.TrustServerCertificate
        };

        // SQL認証時はユーザー名・パスワードを設定する
        if (!config.TrustedConnection)
        {
            builder.UserID = config.User;
            builder.Password = config.Password;
        }

        using var conn = new SqlConnection(builder.ConnectionString);
        conn.Open();

        // テーブル一覧とMS_Descriptionコメントを取得する
        var tables = new Dictionary<string, TableSchema>(StringComparer.OrdinalIgnoreCase);
        const string tableSql = @"
            SELECT t.name AS table_name,
                   CAST(COALESCE(ep.value, '') AS NVARCHAR(MAX)) AS table_comment
            FROM sys.tables t
            JOIN sys.schemas s ON s.schema_id = t.schema_id
            LEFT JOIN sys.extended_properties ep
              ON ep.major_id = t.object_id AND ep.minor_id = 0 AND ep.name = 'MS_Description'
            WHERE s.name = @schema
              AND t.is_ms_shipped = 0
            ORDER BY t.name;";

        using (var cmd = new SqlCommand(tableSql, conn))
        {
            cmd.Parameters.AddWithValue("@schema", config.Schema);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(0);
                tables[tableName] = new TableSchema
                {
                    TableName = tableName,
                    TableComment = reader.GetString(1)
                };
            }
        }

        // カラム定義とMS_Descriptionコメントを取得する
        const string colSql = @"
            SELECT t.name AS table_name,
                   c.name AS column_name,
                   CASE
                       WHEN tp.name IN ('varchar', 'nvarchar', 'char', 'nchar', 'varbinary')
                           THEN tp.name + '(' + CASE WHEN c.max_length = -1 THEN 'MAX' ELSE CAST(CASE WHEN tp.name LIKE 'n%' THEN c.max_length / 2 ELSE c.max_length END AS VARCHAR) END + ')'
                       WHEN tp.name IN ('decimal', 'numeric')
                           THEN tp.name + '(' + CAST(c.precision AS VARCHAR) + ',' + CAST(c.scale AS VARCHAR) + ')'
                       ELSE tp.name
                   END AS data_type,
                   c.is_nullable,
                   COALESCE(dc.definition, '-') AS default_value,
                   CAST(COALESCE(ep.value, '') AS NVARCHAR(MAX)) AS column_comment
            FROM sys.columns c
            JOIN sys.tables t ON t.object_id = c.object_id
            JOIN sys.schemas s ON s.schema_id = t.schema_id
            JOIN sys.types tp ON tp.user_type_id = c.user_type_id
            LEFT JOIN sys.default_constraints dc ON dc.parent_object_id = c.object_id AND dc.parent_column_id = c.column_id
            LEFT JOIN sys.extended_properties ep ON ep.major_id = c.object_id AND ep.minor_id = c.column_id AND ep.name = 'MS_Description'
            WHERE s.name = @schema
              AND t.is_ms_shipped = 0
            ORDER BY t.name, c.column_id;";

        using (var cmd = new SqlCommand(colSql, conn))
        {
            cmd.Parameters.AddWithValue("@schema", config.Schema);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(0);
                if (!tables.TryGetValue(tableName, out var table))
                {
                    continue;
                }

                table.Columns.Add(new ColumnSchema
                {
                    ColumnName = reader.GetString(1),
                    DataType = reader.GetString(2),
                    IsNullable = reader.GetBoolean(3),
                    DefaultValue = reader.GetString(4),
                    Comment = reader.GetString(5)
                });
            }
        }

        // インデックス定義を取得する
        const string idxSql = @"
            SELECT t.name AS table_name,
                   i.name AS index_name,
                   i.is_primary_key,
                   i.is_unique,
                   STRING_AGG(c.name, ', ') WITHIN GROUP (ORDER BY ic.key_ordinal) AS columns
            FROM sys.indexes i
            JOIN sys.tables t ON t.object_id = i.object_id
            JOIN sys.schemas s ON s.schema_id = t.schema_id
            JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id AND ic.is_included_column = 0
            JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
            WHERE s.name = @schema
              AND i.name IS NOT NULL
            GROUP BY t.name, i.name, i.is_primary_key, i.is_unique
            ORDER BY t.name, i.is_primary_key DESC, i.name;";

        using (var cmd = new SqlCommand(idxSql, conn))
        {
            cmd.Parameters.AddWithValue("@schema", config.Schema);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(0);
                if (!tables.TryGetValue(tableName, out var table))
                {
                    continue;
                }

                bool isPrimary = reader.GetBoolean(2);
                bool isUnique = reader.GetBoolean(3);
                table.Indexes.Add(new IndexSchema
                {
                    IndexName = reader.GetString(1),
                    Columns = reader.GetString(4),
                    IsUnique = isUnique,
                    Remarks = isPrimary ? "PRIMARY KEY" : (isUnique ? "UNIQUE" : "INDEX")
                });
            }
        }

        // 明示的な外部キー制約を取得する
        const string fkSql = @"
            SELECT fk.name AS constraint_name,
                   tp.name AS source_table,
                   cp.name AS source_column,
                   tr.name AS target_table,
                   cr.name AS target_column
            FROM sys.foreign_keys fk
            JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id
            JOIN sys.tables tp ON tp.object_id = fkc.parent_object_id
            JOIN sys.schemas sp ON sp.schema_id = tp.schema_id
            JOIN sys.columns cp ON cp.object_id = fkc.parent_object_id AND cp.column_id = fkc.parent_column_id
            JOIN sys.tables tr ON tr.object_id = fkc.referenced_object_id
            JOIN sys.columns cr ON cr.object_id = fkc.referenced_object_id AND cr.column_id = fkc.referenced_column_id
            WHERE sp.name = @schema
            ORDER BY tp.name, fkc.constraint_column_id;";

        using (var cmd = new SqlCommand(fkSql, conn))
        {
            cmd.Parameters.AddWithValue("@schema", config.Schema);
            using var reader = cmd.ExecuteReader();
            while (reader.Read())
            {
                string tableName = reader.GetString(1);
                if (!tables.TryGetValue(tableName, out var table))
                {
                    continue;
                }

                table.Associations.Add(new AssociationSchema
                {
                    ConstraintOrType = $"{reader.GetString(0)} (FK)",
                    SourceTable = tableName,
                    SourceColumn = reader.GetString(2),
                    TargetTable = reader.GetString(3),
                    TargetColumn = reader.GetString(4),
                    Remarks = "DB制約あり",
                    IsInferred = false
                });
            }
        }

        return tables.Values.ToList();
    }

    /* ==================================================
     * SQLite 取得処理
     * ================================================== */

    /// <summary>
    /// SQLite からテーブル・カラム・インデックス・外部キー情報を取得する
    /// </summary>
    /// <param name="config">DB接続設定</param>
    /// <returns>TableSchema リスト</returns>
    private static List<TableSchema> ReadSqlite(IniConfig config)
    {
        // SQLiteファイルパスの解決と存在確認
        string sqlitePath = config.ResolveSqlitePath();
        if (!File.Exists(sqlitePath))
        {
            throw new FileNotFoundException($"SQLiteデータベースファイルが見つかりません: {sqlitePath}");
        }

        using var conn = new SqliteConnection($"Data Source={sqlitePath};Mode=ReadOnly");
        conn.Open();

        // システム内部テーブルを除いたテーブル一覧を取得する
        var tables = new List<TableSchema>();
        const string tableSql = @"
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            ORDER BY name;";

        using (var cmd = new SqliteCommand(tableSql, conn))
        using (var reader = cmd.ExecuteReader())
        {
            while (reader.Read())
            {
                tables.Add(new TableSchema
                {
                    TableName = reader.GetString(0)
                });
            }
        }

        // 各テーブルに対して PRAGMA を実行しカラム・インデックス・FKを取得する
        foreach (TableSchema table in tables)
        {
            string escapedTable = table.TableName.Replace("\"", "\"\"", StringComparison.Ordinal);

            // カラム定義取得（PRAGMA table_info）
            using (var cmd = new SqliteCommand($"PRAGMA table_info(\"{escapedTable}\");", conn))
            using (var reader = cmd.ExecuteReader())
            {
                while (reader.Read())
                {
                    bool isNotNull = reader.GetInt32(3) == 1;
                    bool isPk = reader.GetInt32(5) > 0;
                    table.Columns.Add(new ColumnSchema
                    {
                        ColumnName = reader.GetString(1),
                        DataType = reader.IsDBNull(2) ? "TEXT" : reader.GetString(2),
                        IsNullable = !isNotNull && !isPk,
                        DefaultValue = reader.IsDBNull(4) ? "-" : reader.GetString(4),
                        KeyType = isPk ? "PK" : "-"
                    });
                }
            }

            // インデックス一覧取得（PRAGMA index_list + PRAGMA index_info）
            var rawIndexes = new List<(string Name, bool IsUnique, string Origin)>();
            using (var cmd = new SqliteCommand($"PRAGMA index_list(\"{escapedTable}\");", conn))
            using (var reader = cmd.ExecuteReader())
            {
                while (reader.Read())
                {
                    rawIndexes.Add((
                        reader.GetString(1),
                        reader.GetInt32(2) == 1,
                        reader.GetString(3)
                    ));
                }
            }

            // インデックスごとの構成カラムを取得する
            foreach (var rawIdx in rawIndexes)
            {
                string escapedIdx = rawIdx.Name.Replace("\"", "\"\"", StringComparison.Ordinal);
                var idxCols = new List<string>();
                using (var cmd = new SqliteCommand($"PRAGMA index_info(\"{escapedIdx}\");", conn))
                using (var reader = cmd.ExecuteReader())
                {
                    while (reader.Read())
                    {
                        if (!reader.IsDBNull(2))
                        {
                            idxCols.Add(reader.GetString(2));
                        }
                    }
                }

                table.Indexes.Add(new IndexSchema
                {
                    IndexName = rawIdx.Name,
                    Columns = string.Join(", ", idxCols),
                    IsUnique = rawIdx.IsUnique,
                    Remarks = rawIdx.Origin == "pk" ? "PRIMARY KEY" : (rawIdx.IsUnique ? "UNIQUE" : "INDEX")
                });
            }

            // 外部キー制約取得（PRAGMA foreign_key_list）
            using (var cmd = new SqliteCommand($"PRAGMA foreign_key_list(\"{escapedTable}\");", conn))
            using (var reader = cmd.ExecuteReader())
            {
                while (reader.Read())
                {
                    int fkId = reader.GetInt32(0);
                    table.Associations.Add(new AssociationSchema
                    {
                        ConstraintOrType = $"fk_{table.TableName}_{fkId} (FK)",
                        SourceTable = table.TableName,
                        SourceColumn = reader.GetString(3),
                        TargetTable = reader.GetString(2),
                        TargetColumn = reader.IsDBNull(4) ? "id" : reader.GetString(4),
                        Remarks = "DB制約あり",
                        IsInferred = false
                    });
                }
            }
        }

        return tables;
    }

    /* ==================================================
     * キー種別補完 ＆ アソシエーション自動推測ロジック
     * ================================================== */

    /// <summary>
    /// インデックスおよび外部キー情報をもとに各カラムの KeyType（PK / FK / UQ）を補完する
    /// </summary>
    /// <param name="tables">全テーブル情報</param>
    private static void PopulateColumnKeyTypes(List<TableSchema> tables)
    {
        foreach (TableSchema table in tables)
        {
            // PRIMARY KEY対象カラム集合
            var pkCols = new HashSet<string>(
                table.Indexes
                    .Where(i => i.Remarks == "PRIMARY KEY")
                    .SelectMany(i => i.Columns.Split(',', StringSplitOptions.TrimEntries)),
                StringComparer.OrdinalIgnoreCase
            );

            // UNIQUE対象カラム集合（単一カラムのユニークインデックス）
            var uqCols = new HashSet<string>(
                table.Indexes
                    .Where(i => i.IsUnique && i.Remarks != "PRIMARY KEY" && !i.Columns.Contains(','))
                    .Select(i => i.Columns.Trim()),
                StringComparer.OrdinalIgnoreCase
            );

            // 外部キー対象カラム集合
            var fkCols = new HashSet<string>(
                table.Associations.Select(a => a.SourceColumn),
                StringComparer.OrdinalIgnoreCase
            );

            foreach (ColumnSchema col in table.Columns)
            {
                var keys = new List<string>();
                if (pkCols.Contains(col.ColumnName) || col.KeyType.Contains("PK", StringComparison.Ordinal))
                {
                    keys.Add("PK");
                }
                if (fkCols.Contains(col.ColumnName))
                {
                    keys.Add("FK");
                }
                if (uqCols.Contains(col.ColumnName) || col.KeyType.Contains("UQ", StringComparison.Ordinal))
                {
                    keys.Add("UQ");
                }

                col.KeyType = keys.Count > 0 ? string.Join(",", keys.Distinct()) : "-";
            }
        }
    }

    /// <summary>
    /// *_id 命名規則のカラムを走査し、既存テーブルと一致する推測アソシエーションを追加する
    /// </summary>
    /// <param name="tables">全テーブル情報</param>
    private static void AppendInferredAssociations(List<TableSchema> tables)
    {
        // 大文字小文字を区別しないテーブル名参照用マップ
        var tableLookup = tables.ToDictionary(t => t.TableName, StringComparer.OrdinalIgnoreCase);

        foreach (TableSchema table in tables)
        {
            // 既に明示的FKが設定されているカラムは重複推測から除外する
            var existingFkCols = new HashSet<string>(
                table.Associations.Select(a => a.SourceColumn),
                StringComparer.OrdinalIgnoreCase
            );

            foreach (ColumnSchema col in table.Columns)
            {
                // *_id 形式でないカラム、または明示的FKがあるカラムはスキップ
                if (!col.ColumnName.EndsWith("_id", StringComparison.OrdinalIgnoreCase) ||
                    col.ColumnName.Length <= 3 ||
                    existingFkCols.Contains(col.ColumnName))
                {
                    continue;
                }

                // プレフィックス部分から単数形・複数形の候補テーブル名を探索する
                string baseName = col.ColumnName[..^3];
                TableSchema? targetTable = FindMatchingTargetTable(baseName, tableLookup);

                // 相手先テーブルが存在する場合に自動検出の関連として追加
                if (targetTable != null)
                {
                    table.Associations.Add(new AssociationSchema
                    {
                        ConstraintOrType = "belongsTo",
                        SourceTable = table.TableName,
                        SourceColumn = col.ColumnName,
                        TargetTable = targetTable.TableName,
                        TargetColumn = "id",
                        Remarks = "自動検出",
                        IsInferred = true
                    });
                }
            }
        }
    }

    /// <summary>
    /// カラムのプレフィックス（例: user / category / item）から対応する単数形・複数形テーブルを検索する
    /// </summary>
    /// <param name="baseName">_id を除いたカラム名プレフィックス</param>
    /// <param name="tableLookup">テーブル名辞書</param>
    /// <returns>一致した相手テーブル（見つからない場合は null）</returns>
    private static TableSchema? FindMatchingTargetTable(string baseName, Dictionary<string, TableSchema> tableLookup)
    {
        // 候補リスト（同名の単数形、+s、y->ies、+es）
        var candidates = new List<string>
        {
            baseName,
            $"{baseName}s",
            $"{baseName}es"
        };

        // 末尾が y の場合は ies 変化形も候補へ追加する（例: category -> categories）
        if (baseName.EndsWith("y", StringComparison.OrdinalIgnoreCase) && baseName.Length > 1)
        {
            candidates.Add($"{baseName[..^1]}ies");
        }

        // 候補リストの順に存在するテーブルを返す
        foreach (string candidate in candidates)
        {
            if (tableLookup.TryGetValue(candidate, out TableSchema? matched))
            {
                return matched;
            }
        }

        return null;
    }
}
