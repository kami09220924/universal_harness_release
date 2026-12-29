@echo off
rem ASCII only to avoid cmd.exe encoding issues on Japanese Windows.
cd /d "%~dp0src"

echo ========================================================
echo  db_doc_gen EXE build
echo  Output: %~dp0db_doc_gen.exe
echo ========================================================

dotnet publish -c Release -o ..
set BUILD_ERR=%ERRORLEVEL%

echo.
if not "%BUILD_ERR%"=="0" (
    echo [ERROR] dotnet publish failed. Exit code %BUILD_ERR%
    echo Close db_doc_gen.exe if it is running, or check .NET 8 SDK installation.
    pause
    exit /b %BUILD_ERR%
)

echo [OK] db_doc_gen.exe was built.
pause
