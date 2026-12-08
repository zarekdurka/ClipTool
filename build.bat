
@echo off
chcp 65001 >nul
cd /d "%~dp0"
title ClipTool 1.4 - Build

echo ========================================
echo          ClipTool 1.4 BUILD
echo ========================================
echo.

REM Поиск FFmpeg
set "FF="

for /f "delims=" %%i in ('where ffmpeg.exe 2^>nul') do if not defined FF set "FF=%%i"
for /f "delims=" %%i in ('where ffmpeg 2^>nul') do if not defined FF set "FF=%%i"

if not defined FF if exist "dist\ffmpeg.exe" set "FF=%CD%\dist\ffmpeg.exe"

if not defined FF (
    echo ERROR: FFmpeg was not found.
    echo Install FFmpeg with ddagrab and add it to PATH.
    goto :fail
)

if not exist "%FF%" (
    echo ERROR: FFmpeg file does not exist.
    goto :fail
)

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

python -m pip install --upgrade pyinstaller PySide6 pyaudiowpatch numpy pillow

if errorlevel 1 goto :fail

REM Создание иконки
echo.
echo [2/5] Making icon...

python make_icon.py
if errorlevel 1 goto :fail

REM Очистка старой сборки
echo.
echo [3/5] Cleaning previous build...

if exist "build\ClipTool" rmdir /s /q "build\ClipTool"
if exist "dist\ClipTool" rmdir /s /q "dist\ClipTool"

if not exist "dist" mkdir "dist"
if not exist "dist_installer" mkdir "dist_installer"

REM Сборка НОВОГО Qt интерфейса
echo.
echo Building ClipTool 1.4 Qt...

python -m PyInstaller ^
 --noconfirm ^
 --clean ^
 --onedir ^
 --noconsole ^
 --name ClipTool ^
 --icon cliptool.ico ^
 --contents-directory . ^
 --collect-all pyaudiowpatch ^
 --hidden-import PySide6.QtMultimedia ^
 --hidden-import PySide6.QtMultimediaWidgets ^
 --add-binary "%FF%;." ^
 --add-data "applepay.mp3;." ^
 ClipTool_Qt.pyw

if errorlevel 1 goto :fail

if not exist "dist\ClipTool\ClipTool.exe" (
    echo ERROR: ClipTool.exe was not created.
    goto :fail
)

REM Копируем иконку рядом с exe
copy /y "cliptool.ico" "dist\ClipTool\cliptool.ico" >nul

REM Проверка FFmpeg
if not exist "dist\ClipTool\ffmpeg.exe" (
    echo ERROR: FFmpeg was not bundled.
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

REM Удаление старого установщика
if exist "dist_installer\ClipTool-Setup.exe" (
    del /q "dist_installer\ClipTool-Setup.exe"
)

REM Сборка установщика
echo.
echo [5/5] Building ClipTool 1.4 installer...

set "TRIES=0"

:iscc_try
set /a TRIES+=1

"%ISCC%" "installer\ClipTool.iss"

if not errorlevel 1 goto :success

if %TRIES% lss 3 (
    echo Installer failed. Retrying in 8 seconds...
    timeout /t 8 /nobreak >nul
    goto :iscc_try
)

goto :fail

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
echo Version: 1.4
echo.
pause
exit /b 0

:fail
echo.
echo ========================================
echo             BUILD FAILED
echo ========================================
echo.
echo Send the error screenshot if something failed.
pause
exit /b 1
