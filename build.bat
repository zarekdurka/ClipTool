@echo off
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
setlocal
set "NONINTERACTIVE="
if /i "%~1"=="--release" set "NONINTERACTIVE=1"
title ClipTool - Build

echo ========================================
echo          ClipTool BUILD
echo ========================================
echo.

REM FFmpeg essentials (small build), stored in .\ffmpeg
set "FF=%CD%\ffmpeg\ffmpeg.exe"
if exist "%FF%" goto :ff_check

echo Downloading FFmpeg essentials, about 115 MB, only once...
set "FFURL=https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
set "FFZIP=%TEMP%\ffmpeg-essentials.zip"
set "FFSHA="
curl -L --fail -o "%FFZIP%" "%FFURL%"
if errorlevel 1 goto :ff_fail
for /f "delims=" %%h in ('curl -sL --fail "%FFURL%.sha256"') do set "FFSHA=%%h"
if not defined FFSHA goto :ff_fail
certutil -hashfile "%FFZIP%" SHA256 | findstr /i /c:"%FFSHA%" >nul
if errorlevel 1 goto :ff_fail
if not exist "ffmpeg" mkdir "ffmpeg"
"%SystemRoot%\System32\tar.exe" -xf "%FFZIP%" -C "ffmpeg" --strip-components=2 "*/bin/ffmpeg.exe"
if errorlevel 1 goto :ff_fail
del /q "%FFZIP%"
if not exist "%FF%" goto :ff_fail

:ff_check
"%FF%" -hide_banner -filters 2>nul | findstr /c:"ddagrab" >nul
if errorlevel 1 goto :ff_fail
for %%E in (h264_nvenc hevc_nvenc h264_amf h264_qsv libx264) do (
    "%FF%" -hide_banner -encoders 2>nul | findstr /c:"%%E" >nul
    if errorlevel 1 goto :ff_fail
)
if not exist "ffmpeg-multi-gpu\ffmpeg.exe" goto :ff_fail
"ffmpeg-multi-gpu\ffmpeg.exe" -hide_banner -filters 2>nul | findstr /c:"cliptool_d3d11_stack" >nul
if errorlevel 1 goto :ff_fail
if not exist "capture-wgc\ClipToolCapture.exe" goto :ff_fail
goto :ff_ready

:ff_fail
echo ERROR: could not get a working FFmpeg essentials.
goto :fail

:ff_ready
echo FFmpeg: %FF%
echo.

REM Проверка файлов проекта
if not exist "ClipTool_Qt.pyw" (
    echo ERROR: ClipTool_Qt.pyw not found.
    goto :fail
)

if not exist "updater.py" (
    echo ERROR: updater.py not found.
    goto :fail
)

if not exist "installer\ClipTool.iss" (
    echo ERROR: installer\ClipTool.iss not found.
    goto :fail
)

REM Установка зависимостей
echo [1/5] Installing packages...

python -m pip install pyinstaller PySide6 pyaudiowpatch numpy pillow

if errorlevel 1 goto :fail

REM Создание иконки
echo.
echo [2/5] Making icon...

python make_icon.py
if errorlevel 1 goto :fail

REM PyInstaller replaces the previous output and reuses analysis where possible.
echo.
echo [3/5] Preparing build directories...

if not exist "dist" mkdir "dist"
if not exist "dist_installer" mkdir "dist_installer"

REM Сборка НОВОГО Qt интерфейса
echo.
echo Building ClipTool Qt...

powershell.exe -NoLogo -NoProfile -Command "$exe = Join-Path (Get-Location) 'dist\ClipTool\ClipTool.exe'; if (Get-Process ClipTool -ErrorAction SilentlyContinue | Where-Object Path -eq $exe) { Write-Host 'ERROR: Close ClipTool from the system tray before rebuilding dist.'; exit 1 }"
if errorlevel 1 goto :fail

python -m PyInstaller --noconfirm ClipTool.spec

if errorlevel 1 goto :fail

if not exist "dist\ClipTool\ClipTool.exe" (
    echo ERROR: ClipTool.exe was not created.
    goto :fail
)

REM Remove Qt files the app does not use (smaller installer)
if exist "dist\ClipTool\PySide6\opengl32sw.dll" del /q "dist\ClipTool\PySide6\opengl32sw.dll"
if exist "dist\ClipTool\PySide6\translations" rmdir /s /q "dist\ClipTool\PySide6\translations"

REM Копируем иконку рядом с exe
copy /y "cliptool.ico" "dist\ClipTool\cliptool.ico" >nul

REM Проверка FFmpeg
if not exist "dist\ClipTool\ffmpeg.exe" (
    echo ERROR: FFmpeg was not bundled.
    goto :fail
)

if not exist "dist\ClipTool\ffmpeg-multi-gpu\ffmpeg.exe" (
    echo ERROR: GPU FFmpeg was not bundled.
    goto :fail
)

echo.
echo Qt build completed successfully.

REM Поиск Inno Setup
echo.
echo [4/5] Searching Inno Setup...

set "ISCC="

for %%P in (
 "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
 "%ProgramFiles%\Inno Setup 6\ISCC.exe"
 "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
 "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
 "%ProgramFiles%\Inno Setup 7\ISCC.exe"
 "%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe"
) do if exist "%%~P" set "ISCC=%%~P"

if not defined ISCC (
    echo ERROR: Inno Setup not found.
    goto :fail
)

echo Using: %ISCC%

REM Сборка установщика
echo.
echo [5/5] Building ClipTool installer...

set "TRIES=0"

:iscc_try
set /a TRIES+=1

"%ISCC%" "installer\ClipTool.iss"

if not errorlevel 1 goto :wrap_setup

if %TRIES% lss 3 (
    echo Installer failed. Retrying in 8 seconds...
    timeout /t 8 /nobreak >nul
    goto :iscc_try
)

goto :fail

:wrap_setup
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "installer\Build-SetupWindow.ps1"
if errorlevel 1 goto :fail

:success

if not exist "dist_installer\ClipTool-Setup.exe" (
    echo ERROR: Installer was not created.
    goto :fail
)

echo.
echo ========================================
echo          BUILD SUCCESSFUL!
echo ========================================
echo.
echo Application:
echo dist\ClipTool\ClipTool.exe
echo.
echo Installer:
echo dist_installer\ClipTool-Setup.exe
echo.
echo FFmpeg is bundled.
echo.
if not defined NONINTERACTIVE pause
exit /b 0

:fail
echo.
echo ========================================
echo             BUILD FAILED
echo ========================================
echo.
echo Send the error screenshot if something failed.
if not defined NONINTERACTIVE pause
exit /b 1
