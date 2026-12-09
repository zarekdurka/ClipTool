@echo off
cd /d "%~dp0"
python -m pip install PySide6
if errorlevel 1 (
  pause
  exit /b 1
)
python ClipTool_Qt.pyw
pause
