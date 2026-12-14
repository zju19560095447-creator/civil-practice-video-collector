@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
py -3 -c "import sys;sys.exit(sys.version_info < (3,9))" >nul 2>&1
if not errorlevel 1 (
  py -3 launch.py
  goto finish
)
python -c "import sys;sys.exit(sys.version_info < (3,9))" >nul 2>&1
if errorlevel 1 (
  echo Please install Python 3.12 from python.org and enable Add Python to PATH.
  pause
  exit /b 1
)
python launch.py
:finish
if errorlevel 1 pause
endlocal
