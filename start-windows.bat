@echo off
rem OpenPnID - starts the dashboard and opens it in the browser (the OpenPnID shortcut runs this file).
rem Keep the window open while you work: closing it stops the dashboard. Options are passed on: start-windows.bat --port 8016
rem start-windows.bat --update  updates OpenPnID first (the newest release; the version of before is kept), then starts it.
rem After Update in the dashboard, the dashboard stops with code 3 and this file starts it again with the new program.
setlocal EnableExtensions
title OpenPnID dashboard
set "EXE=%USERPROFILE%\.venvs\openpnid\Scripts\openpnid.exe"
if not exist "%EXE%" (
  echo OpenPnID is not installed for this user: double-click install-windows.bat first.
  pause
  exit /b 1
)
set "PORT=8015"
set "ARGS=%*"
if /i "%~1"=="--port" set "PORT=%~2"
if /i "%~1"=="--update" (
  "%EXE%" update --apply
  set "ARGS="
)
set "OPENPNID_LAUNCHER=bat"
echo OpenPnID dashboard: http://127.0.0.1:%PORT%/
echo Keep this window open while you work: closing it stops the dashboard.
echo.
start "" /min powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:%PORT%/'"
:run
"%EXE%" web %ARGS%
if "%ERRORLEVEL%"=="3" (
  echo.
  echo OpenPnID was updated: starting the dashboard again.
  goto run
)
echo.
echo The dashboard has stopped. If it says the port is in use, OpenPnID is already running: use the browser tab it opened.
pause
