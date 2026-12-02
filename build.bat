@echo off
REM Builds dist\CompanySystemsMonitor.exe (standalone, no Python needed to run it).
REM Run from anywhere; requires Python 3.12 on the BUILD machine only.
setlocal
cd /d "%~dp0"

echo [1/5] Installing build requirements...
python -m pip install -r requirements.txt || goto :fail

echo [2/5] Running the automated tests...
python -m pytest tests -q -p no:cacheprovider || goto :fail

echo [3/5] Generating the application icon...
python tools\make_icon.py || goto :fail

echo [4/5] Building the EXE with PyInstaller...
python -m PyInstaller --noconfirm --clean CompanySystemsMonitor.spec || goto :fail

echo [5/5] Self-testing the built EXE...
if exist dist\selftest_result.txt del dist\selftest_result.txt
start /wait "" "dist\CompanySystemsMonitor.exe" --selftest "dist\selftest_result.txt"
if not exist dist\selftest_result.txt goto :fail
type dist\selftest_result.txt
findstr /C:"SELFTEST OK" dist\selftest_result.txt >nul || goto :fail
del dist\selftest_result.txt

echo.
echo BUILD OK: dist\CompanySystemsMonitor.exe
echo Copy that single file to the monitoring PC. Its data, backups and logs folders
echo are created next to it on first run (see README.md, "Moving to another PC").
exit /b 0

:fail
echo.
echo BUILD FAILED. See the messages above.
exit /b 1
