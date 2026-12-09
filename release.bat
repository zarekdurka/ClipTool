@echo off
setlocal
set "PATH=%PATH%;%ProgramFiles%\GitHub CLI;%LOCALAPPDATA%\Programs\GitHub CLI"
set "REPO=zarekdurka/ClipTool"

set "TAG=%~1"
if not defined TAG set /p "TAG=Version, for example v1.7 : "
if not defined TAG goto fail

set "FILE=%~f2"
if "%~2"=="" set "FILE=C:\Temp\ClipTool-Setup.exe"
if not exist "%FILE%" echo File not found: "%FILE%"
if not exist "%FILE%" goto fail
for %%F in ("%FILE%") do set "NAME=%%~nxF"

gh release view %TAG% --repo %REPO% >nul 2>&1
if errorlevel 1 gh release create %TAG% --repo %REPO% --draft --title %TAG% --notes ""
if errorlevel 1 goto fail

set "ID="
for /f "delims=" %%I in ('gh release view %TAG% --repo %REPO% --json databaseId -q .databaseId') do set "ID=%%I"
if not defined ID goto fail
set "TOKEN="
for /f "delims=" %%T in ('gh auth token') do set "TOKEN=%%T"
if not defined TOKEN goto fail

gh release delete-asset %TAG% "%NAME%" --repo %REPO% --yes >nul 2>&1

echo Uploading "%NAME%" to %TAG% ... do not close this window.
curl.exe --http1.1 --progress-bar --fail-with-body -o "%TEMP%\upload_result.json" -X POST -H "Authorization: Bearer %TOKEN%" -H "Content-Type: application/octet-stream" -T "%FILE%" "https://uploads.github.com/repos/%REPO%/releases/%ID%/assets?name=%NAME%"
if errorlevel 1 goto fail

echo DONE. "%NAME%" is in release %TAG%.
pause
exit /b 0

:fail
echo FAILED. Send me the lines above.
pause
exit /b 1
