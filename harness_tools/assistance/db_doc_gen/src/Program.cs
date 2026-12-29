using System.Text;

namespace DbDocGen;

/// <summary>
/// DB定義ドキュメント生成ツール（db_doc_gen）のエントリポイントクラス
/// </summary>
public class Program
{
    /// <summary>
    /// 設定ファイルを読み込み、DBスキーマ解析とMarkdown出力を実行する
    /// </summary>
    /// <param name="args">コマンドライン引数（未使用）</param>
    /// <returns>終了コード（0: 正常終了 / 1: エラー終了）</returns>
    public static int Main(string[] args)
    {
        // コンソール出力の文字化けを防ぐためUTF-8を設定する
        Console.OutputEncoding = Encoding.UTF8;

        try
        {
            /* ==================================================
             * 1. 設定ファイル（db_doc_gen.ini）の読み込み
             * ================================================== */
            Console.WriteLine("[db_doc_gen] 設定ファイルを読み込んでいます...");
            IniConfig config = IniConfig.LoadFromDefaultLocation();

            /* ==================================================
             * 2. DBスキーマ情報の取得とアソシエーション解析
             * ================================================== */
            Console.WriteLine($"[db_doc_gen] DBへ接続しています (driver={config.Driver})...");
            var reader = new SchemaReader();
            List<TableSchema> tables = reader.ReadAllTables(config);
            Console.WriteLine($"[db_doc_gen] {tables.Count} 件のテーブルを取得しました。");

            /* ==================================================
             * 3. Markdownファイル生成・出力
             * ================================================== */
            var writer = new MarkdownWriter();
            int fileCount = writer.WriteAll(tables, config);
            Console.WriteLine($"[db_doc_gen] 出力完了: {fileCount} ファイルを {config.ResolveOutputDirectory()} へ生成しました。");

            WaitForKeyIfInteractive();
            return 0;
        }
        catch (Exception ex)
        {
            // エラー内容を標準エラー出力へ表示し、ダブルクリック起動時にメッセージを読めるよう待機する
            Console.Error.WriteLine($"[ERROR] {ex.Message}");
            WaitForKeyIfInteractive();
            return 1;
        }
    }

    /// <summary>
    /// 対話コンソール（ダブルクリック起動等）の場合、結果を視認できるようキー入力を待機する
    /// </summary>
    private static void WaitForKeyIfInteractive()
    {
        // パイプやリダイレクト実行時は自動終了させ、画面起動時のみキー待ちを行う
        if (!Console.IsInputRedirected)
        {
            Console.WriteLine();
            Console.WriteLine("何かキーを押すと終了します...");
            Console.ReadKey(intercept: true);
        }
    }
}
