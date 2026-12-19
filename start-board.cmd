@echo off
setlocal
if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0board.py" %*
) else (
  echo Run setup-board.cmd to install the board environment.
  pause
  exit /b 1
)
