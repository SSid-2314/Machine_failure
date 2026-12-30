@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto dependencies
where py >nul 2>nul
if not errorlevel 1 (
  py -3.12 -m venv .venv
)
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto fail
:dependencies
".venv\Scripts\python.exe" -c "import sys; assert (3,11) <= sys.version_info[:2] <= (3,12)"
if errorlevel 1 goto fail
if not exist ".venv\installed" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto fail
  echo ready > ".venv\installed"
)
".venv\Scripts\python.exe" launch.py
if errorlevel 1 goto fail
exit /b
:fail
echo Check that Python 3.12 is installed and accessible. See README.md for manual setup.
pause
exit /b 1
