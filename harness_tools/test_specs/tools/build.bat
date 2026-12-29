@echo off
rem ASCII only. Japanese text and "chcp 65001" break cmd.exe on Japanese Windows
rem (UTF-8 bytes split lines, and ^ continuations get eaten).
cd /d "%~dp0"

echo ========================================================
echo  Spec-First Unit Test Runner EXE build
echo  Output: %~dp0TestRunner.exe
echo ========================================================

rem --specpath is build_tmp, so a relative --add-data path is searched under build_tmp.
rem Pass an absolute path or PyInstaller cannot find the SVG.
python -m PyInstaller --noconsole --onefile --clean --name "TestRunner" --distpath "." --workpath "build_tmp" --specpath "build_tmp" --icon "%~dp0app\ui\app_icon.ico" --add-data "%~dp0app\ui\app_icon.png;app/ui" --add-data "%~dp0app\ui\sft_wordmark.svg;app/ui" --exclude-module PySide6.QtWebEngineWidgets --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.Qt3DCore --exclude-module PySide6.Qt3DRender --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization main.py
set BUILD_ERR=%ERRORLEVEL%

if exist "build_tmp" (
    rmdir /s /q "build_tmp"
)

echo.
if not "%BUILD_ERR%"=="0" (
    echo [ERROR] PyInstaller failed. Exit code %BUILD_ERR%
    echo Close TestRunner.exe if it is still running, then build again.
    pause
    exit /b %BUILD_ERR%
)

echo [OK] TestRunner.exe was built.
pause
