<# :
@echo off
setlocal EnableExtensions
chcp 65001 >nul

set "BAT_SELF=%~f0"
set "SMALL_TEST_CONFIG=%~dp0..\..\config\harness.ini"
set "SMALL_TEST_NO_PAUSE=0"

:parse_args
if "%~1"=="" goto :run_ps
if /I "%~1"=="--no-pause" (
    set "SMALL_TEST_NO_PAUSE=1"
    shift
    goto :parse_args
)
if /I "%~1"=="--ci" (
    set "SMALL_TEST_NO_PAUSE=1"
    shift
    goto :parse_args
)
if /I "%~1"=="-q" (
    set "SMALL_TEST_NO_PAUSE=1"
    shift
    goto :parse_args
)
if /I "%~1"=="--config" (
    if not "%~2"=="" (
        set "SMALL_TEST_CONFIG=%~2"
        shift
    )
    shift
    goto :parse_args
)
shift
goto :parse_args

:run_ps
powershell -NoProfile -ExecutionPolicy Bypass -Command "$src = [System.IO.File]::ReadAllText($env:BAT_SELF, [System.Text.Encoding]::UTF8); & ([scriptblock]::Create($src))"
set "EXIT_CODE=%ERRORLEVEL%"

if "%SMALL_TEST_NO_PAUSE%"=="0" (
    echo %CMDCMDLINE% | find /I "/c" >nul
    if not errorlevel 1 (
        echo.
        pause
    )
)

exit /b %EXIT_CODE%
#>

# ==============================================================================
# Small test（Pure Unit Test）統一実行ランナー（PowerShell 本体）
# ------------------------------------------------------------------------------
# ※上部バッチ制御部は cmd.exe の UTF-8 読み取り位置ズレを防ぐため純ASCII記述
# ==============================================================================

# コンソール出力を UTF-8 に統一
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

# ===== 1. 設定ファイル（harness.ini）の存在確認と解決 =====
$rawConfigPath = $env:SMALL_TEST_CONFIG

# 相対パス指定の場合は絶対パスへ正規化
$iniPath = [System.IO.Path]::GetFullPath($rawConfigPath)

# 設定ファイルが存在しない場合は異常終了
if (-not (Test-Path -LiteralPath $iniPath -PathType Leaf)) {
    Write-Host "[ERROR] 設定ファイルが見つかりません: $iniPath"
    exit 1
}

# ===== 2. [small_test] セクションのパース =====
# 実行対象コマンドの格納先（単一コマンドと連番コマンドを分離保持）
$singleCommand = $null
$indexedCommands = @()

# 作業ディレクトリのデフォルト値（harness.ini 基準でプロジェクトルート）
$workingDirSetting = "../../"

# 現在走査中のセクションが [small_test] かどうか（true: 対象内 / false: 対象外）
$inSmallTestSection = $false

$lines = [System.IO.File]::ReadAllLines($iniPath, [System.Text.Encoding]::UTF8)

foreach ($rawLine in $lines) {
    $line = $rawLine.Trim()

    # 空行およびコメント行（; または #）はスキップ
    if ($line -eq "" -or $line.StartsWith(";") -or $line.StartsWith("#")) {
        continue
    }

    # セクション見出し行（[...]）の判定
    if ($line -match '^\[([^\]]+)\]$') {
        $sectionName = $Matches[1].Trim().ToLowerInvariant()
        $inSmallTestSection = ($sectionName -eq "small_test")
        continue
    }

    # [small_test] 以外のセクションは無視
    if (-not $inSmallTestSection) {
        continue
    }

    # key = value 形式の行を解析
    if ($line -match '^([^=]+?)=(.*)$') {
        $key = $Matches[1].Trim().ToLowerInvariant()
        $val = $Matches[2].Trim()

        # 値の前後にダブルクォートまたはシングルクォートが付いている場合は除去
        if (($val.StartsWith('"') -and $val.EndsWith('"') -and $val.Length -ge 2) -or
            ($val.StartsWith("'") -and $val.EndsWith("'") -and $val.Length -ge 2)) {
            $val = $val.Substring(1, $val.Length - 2).Trim()
        }

        # 作業ディレクトリ設定の取得
        if ($key -eq "working_dir" -and $val -ne "") {
            $workingDirSetting = $val
            continue
        }

        # 単一コマンド（command）の取得
        if ($key -eq "command" -and $val -ne "") {
            $singleCommand = $val
            continue
        }

        # 複数言語向け連番コマンド（command_1, command_2, ...）の取得
        if ($key -match '^command_(\d+)$' -and $val -ne "") {
            $indexedCommands += [PSCustomObject]@{
                Order   = [int]$Matches[1]
                Command = $val
            }
            continue
        }
    }
}

# 実行するコマンドリストを順序通りに構築（command -> command_1, command_2 ... の順）
$commandsToRun = @()

if ($null -ne $singleCommand) {
    $commandsToRun += $singleCommand
}

if ($indexedCommands.Count -gt 0) {
    $sortedCommands = $indexedCommands | Sort-Object -Property Order
    foreach ($item in $sortedCommands) {
        $commandsToRun += $item.Command
    }
}

# ===== 3. コマンド未設定時のオプトインスキップ =====
if ($commandsToRun.Count -eq 0) {
    Write-Host "[SKIP] harness.ini の [small_test] コマンドが未設定のため、Small test をスキップしました。"
    exit 0
}

# ===== 4. 作業ディレクトリの解決と存在確認 =====
$iniDir = Split-Path -Path $iniPath -Parent

if ([System.IO.Path]::IsPathRooted($workingDirSetting)) {
    $resolvedWorkingDir = [System.IO.Path]::GetFullPath($workingDirSetting)
} else {
    $resolvedWorkingDir = [System.IO.Path]::GetFullPath((Join-Path -Path $iniDir -ChildPath $workingDirSetting))
}

if (-not (Test-Path -LiteralPath $resolvedWorkingDir -PathType Container)) {
    Write-Host "[ERROR] 作業ディレクトリが見つかりません: $resolvedWorkingDir"
    exit 1
}

# ===== 5. Small test コマンドの順次実行 =====
$totalCount = $commandsToRun.Count
$failedCount = 0
$currentIndex = 0

Write-Host "=========================================================="
Write-Host " Small test Runner ($totalCount 件のコマンドを実行)"
Write-Host " WorkingDir: $resolvedWorkingDir"
Write-Host "=========================================================="

Push-Location -LiteralPath $resolvedWorkingDir

try {
    foreach ($cmdText in $commandsToRun) {
        $currentIndex++
        Write-Host ""
        Write-Host "[RUN $currentIndex/$totalCount] $cmdText"

        # cmd /c 経由で実行し、各言語のランナー（PHPUnit / Vitest / pytest / go test 等）を共通実行する
        cmd /c $cmdText
        $cmdExitCode = $LASTEXITCODE

        if ($cmdExitCode -ne 0) {
            Write-Host "[NG  $currentIndex/$totalCount] 失敗しました (ExitCode: $cmdExitCode)"
            $failedCount++
        } else {
            Write-Host "[OK  $currentIndex/$totalCount] 成功しました"
        }
    }
} finally {
    Pop-Location
}

# ===== 6. 実行サマリー出力と終了コード返却 =====
Write-Host ""
Write-Host "=========================================================="

if ($failedCount -gt 0) {
    Write-Host "[FAIL] Small test 失敗: $failedCount/$totalCount 件のコマンドでエラーが発生しました。"
    Write-Host "=========================================================="
    exit 1
} else {
    Write-Host "[PASS] Small test 完了: $totalCount/$totalCount 件すべて成功しました。"
    Write-Host "=========================================================="
    exit 0
}
