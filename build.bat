@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "FF="
for /f "delims=" %%i in ('where ffmpeg.exe 2^>nul') do if not defined FF set "FF=%%i"
if not defined FF for /f "delims=" %%i in ('where ffmpeg 2^>nul') do if not defined FF set "FF=%%i"
if not defined FF if exist "dist\ffmpeg.exe" set "FF=%CD%\dist\ffmpeg.exe"
if not defined FF (
    echo FFmpeg was not found.
    echo Install a full FFmpeg build with ddagrab and add it to PATH,
    echo or put ffmpeg.exe into the existing dist folder.
    goto :fail
)

if not exist "%FF%" (
    echo FFmpeg file does not exist: "%FF%"
    goto :fail
)

echo [1/4] Installing packages...
python -m pip install --upgrade pyinstaller pystray pillow customtkinter pyaudiowpatch numpy || goto :fail

echo [2/4] Making icon...
python make_icon.py || goto :fail

echo [3/4] Building one-file ClipTool.exe with embedded FFmpeg...
python -m PyInstaller --noconfirm --clean --onefile --noconsole --name ClipTool --icon cliptool.ico --collect-all customtkinter --collect-all pyaudiowpatch --hidden-import pystray._win32 --add-binary "%FF%;." ClipTool.pyw || goto :fail

if not exist "dist\ClipTool.exe" (
    echo Build finished but dist\ClipTool.exe was not created.
    goto :fail
)

if exist "dist\ffmpeg.exe" del /q "dist\ffmpeg.exe"

echo [4/4] Building installer (optional - skipped if Inno Setup is not installed)...
if exist "dist_installer\ClipTool-Setup.exe" del /q "dist_installer\ClipTool-Setup.exe"
set "ISCC="
for %%P in (
    "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe"
    "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" "%ProgramFiles%\Inno Setup 7\ISCC.exe"
) do if exist %%P set "ISCC=%%~P"
if defined ISCC (
    "%ISCC%" "installer\ClipTool.iss"
    if errorlevel 1 echo [!] Installer build failed, but dist\ClipTool.exe above is still fine.
) else (
    echo Inno Setup not found - skipping installer. Get it free from jrsoftware.org/isinfo.php
    echo if you want a one-click Setup.exe too. dist\ClipTool.exe still works on its own.
)

echo.
echo DONE. Files for users:
echo   dist\ClipTool.exe           - single portable EXE, no install needed
if exist "dist_installer\ClipTool-Setup.exe" echo   dist_installer\ClipTool-Setup.exe - installer (install folder + shortcut)
echo.
echo FFmpeg is embedded in ClipTool.exe. First startup may take longer
 echo because the bundled FFmpeg is unpacked to a temporary folder.
pause
exit /b 0

:fail
echo.
echo FAILED. Send a screenshot of this window.
pause
exit /b 1
