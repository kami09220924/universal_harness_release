@echo off
rem ASCII only to avoid cmd.exe encoding issues on Japanese Windows.
cd /d "%~dp0src"

echo ========================================================
echo  doc_sync EXE build
echo  Output: %~dp0doc_sync.exe
echo ========================================================

dotnet publish -c Release -o ..
set BUILD_ERR=%ERRORLEVEL%

echo.
if not "%BUILD_ERR%"=="0" (
    echo [ERROR] dotnet publish failed. Exit code %BUILD_ERR%
    echo Close doc_sync.exe if it is running, or check .NET 8 SDK installation.
    pause
    exit /b %BUILD_ERR%
)

echo [OK] doc_sync.exe was built.
pause
