@echo off
rem ASCII only, for the same reason as build.bat. Do not add chcp 65001 or Japanese.
cd /d "%~dp0"

echo ========================================================
echo  Spec-First Unit Test Runner dev mode
echo  Saving a .py file restarts the window.
echo  Press Ctrl+C in this console to quit.
echo ========================================================

python -m watchdog.watchmedo auto-restart --directory="." --patterns="*.py" --recursive -- python main.py %*
