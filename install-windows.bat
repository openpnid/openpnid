@echo off
rem OpenPnID - installation on Windows: double-click this file.
rem It does what the help, chapter Installation, section "Install on Windows", tells to type:
rem   1. finds Python 3.11 or newer (offers to install it with winget if it is missing);
rem   2. makes the virtual environment %USERPROFILE%\.venvs\openpnid and installs OpenPnID from this folder (pip install -e);
rem   3. adds its Scripts folder to the Path of the user, so "openpnid" works in a new window;
rem   4. puts an "OpenPnID" shortcut on the Desktop and in the Start menu (it runs start-windows.bat) and lists OpenPnID in
rem      Settings > Apps (for this user: uninstall from there, it runs uninstall-windows.bat);
rem   5. offers to install draw.io desktop and LibreOffice with winget if they are not found.
rem install-windows.bat --unattended asks nothing (no winget, does not start the dashboard): for the automatic tests.
rem Nothing needs administrator rights. Keep this folder: the program runs from it (an update = replace the folder, or git pull).
setlocal EnableExtensions
title OpenPnID - installation
cd /d "%~dp0"
set "APP=%~dp0"
if "%APP:~-1%"=="\" set "APP=%APP:~0,-1%"
set "VENV=%USERPROFILE%\.venvs\openpnid"
set "UNATTENDED="
if /i "%~1"=="--unattended" set "UNATTENDED=1"
set "HAVE_WINGET="
where winget >nul 2>nul && set "HAVE_WINGET=1"

echo ============================================================
echo  OpenPnID - installation for Windows
echo ============================================================
echo  Program folder:       %APP%
echo  Virtual environment:  %VENV%
echo.

if not exist "%APP%\pyproject.toml" (
  echo This file must stay in the folder of OpenPnID ^(next to pyproject.toml^).
  goto fail
)

rem ---------------------------------------------------------------- 1. Python
call :findpy
if defined PY goto havepy
echo Python 3.11 or newer was not found.
if defined UNATTENDED goto fail
if not defined HAVE_WINGET goto pymanual
choice /c YN /m "Install Python 3.12 now with winget"
if errorlevel 2 goto pymanual
rem --source winget: the same package is also in the Microsoft Store source, and without it winget stops and asks which one
rem (and the Store source can fail on its own, e.g. "server certificate did not match"). 0.15.110.
winget install -e --id Python.Python.3.12 --source winget --scope user --accept-package-agreements --accept-source-agreements
if errorlevel 1 (
  echo.
  echo winget could not install Python ^(see the messages above^).
  goto pymanual
)
echo.
echo Python is installed. Close this window and double-click install-windows.bat again
echo ^(a new window is needed to find Python^).
pause
exit /b 0
:pymanual
echo Install Python from https://www.python.org/downloads/windows/
echo and tick "Add python.exe to PATH" in the installer; then double-click install-windows.bat again.
start "" https://www.python.org/downloads/windows/
goto fail
:havepy
for /f "delims=" %%v in ('%PY% -c "import sys; print(sys.version.split()[0])"') do set "PYVER=%%v"
echo [1/5] Python %PYVER% found ^(%PY%^).

rem ---------------------------------------------------------------- 2. virtual environment and OpenPnID
if exist "%VENV%\Scripts\python.exe" goto havevenv
echo [2/5] Creating the virtual environment...
%PY% -m venv "%VENV%"
if errorlevel 1 goto fail
:havevenv
echo [2/5] Installing OpenPnID into the virtual environment ^(needs the internet the first time^)...
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -q -e "%APP%"
if errorlevel 1 goto fail
"%VENV%\Scripts\openpnid.exe" --version
if errorlevel 1 goto fail

rem ---------------------------------------------------------------- 3. Path of the user
echo [3/5] Path of the user...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d = Join-Path $env:USERPROFILE '.venvs\openpnid\Scripts'; $p = [Environment]::GetEnvironmentVariable('Path', 'User'); if (-not $p) { $p = '' }; if (($p -split ';') -notcontains $d) { [Environment]::SetEnvironmentVariable('Path', ($p.TrimEnd(';') + ';' + $d).TrimStart(';'), 'User'); '      added: ' + $d } else { '      already there: ' + $d }"

rem ---------------------------------------------------------------- 4. shortcuts
echo [4/5] Shortcuts...
set "OPNP_APP=%APP%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$app = $env:OPNP_APP; $s = New-Object -ComObject WScript.Shell; foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) { $l = $s.CreateShortcut((Join-Path $dir 'OpenPnID.lnk')); $l.TargetPath = (Join-Path $app 'start-windows.bat'); $l.WorkingDirectory = $app; $l.IconLocation = (Join-Path $app 'openpnid\webui\static\openpnid.ico'); $l.Description = 'OpenPnID - the dashboard in your browser'; $l.Save() }; '      OpenPnID on the Desktop and in the Start menu'"
set "OPNP_VER="
for /f "tokens=2" %%v in ('"%VENV%\Scripts\openpnid.exe" --version') do set "OPNP_VER=%%v"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$app = $env:OPNP_APP; $k = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\OpenPnID'; New-Item -Path $k -Force | Out-Null; function P($n, $v, $t = 'String') { New-ItemProperty -Path $k -Name $n -Value $v -PropertyType $t -Force | Out-Null }; P 'DisplayName' 'OpenPnID'; P 'DisplayVersion' $env:OPNP_VER; P 'Publisher' '15P Solutions'; P 'URLInfoAbout' 'https://openpnid.org'; P 'DisplayIcon' (Join-Path $app 'openpnid\webui\static\openpnid.ico'); P 'InstallLocation' $app; P 'UninstallString' ([char]34 + (Join-Path $app 'uninstall-windows.bat') + [char]34); P 'NoModify' 1 'DWord'; P 'NoRepair' 1 'DWord'; '      OpenPnID in Settings > Apps (uninstall it from there)'"

rem ---------------------------------------------------------------- 5. draw.io desktop and LibreOffice (optional)
echo [5/5] draw.io desktop and LibreOffice ^(optional^)...
call :finddrawio
if defined DRAWIO (
  echo       draw.io desktop: found
) else (
  echo       draw.io desktop: not found - without it the dashboard shows no picture of the drawings and makes no PDF.
  if defined HAVE_WINGET call :offer "draw.io desktop" JGraph.Draw
  if not defined HAVE_WINGET echo       Install it from https://github.com/jgraph/drawio-desktop/releases ^(the Windows .exe^).
)
call :findlibre
if defined LIBRE (
  echo       LibreOffice: found
) else (
  echo       LibreOffice: not found - it opens the lists ^(.ods^) and the datasheets ^(.odt^).
  if defined HAVE_WINGET call :offer "LibreOffice" TheDocumentFoundation.LibreOffice
  if not defined HAVE_WINGET echo       Install it from https://www.libreoffice.org/download/
)

echo.
echo ============================================================
echo  OpenPnID is installed.
echo  Start it with the OpenPnID shortcut on the Desktop, or type "openpnid web" in a NEW window.
echo  The help is in the dashboard ^(?^); the first steps are in README.md.
echo ============================================================
if defined UNATTENDED exit /b 0
choice /c YN /m "Start OpenPnID now"
if errorlevel 2 exit /b 0
call "%APP%\start-windows.bat"
exit /b 0

rem ---------------------------------------------------------------- subroutines
:findpy
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if not errorlevel 1 (set "PY=py -3" & goto :eof)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python"
goto :eof

:finddrawio
set "DRAWIO="
if exist "%ProgramFiles%\draw.io\draw.io.exe" set "DRAWIO=1"
if exist "%LOCALAPPDATA%\Programs\draw.io\draw.io.exe" set "DRAWIO=1"
where draw.io >nul 2>nul && set "DRAWIO=1"
goto :eof

:findlibre
set "LIBRE="
if exist "%ProgramFiles%\LibreOffice\program\soffice.exe" set "LIBRE=1"
if exist "%ProgramFiles(x86)%\LibreOffice\program\soffice.exe" set "LIBRE=1"
goto :eof

:offer
if defined UNATTENDED goto :eof
choice /c YN /m "      Install %~1 now with winget"
if errorlevel 2 goto :eof
winget install -e --id %2 --source winget --accept-package-agreements --accept-source-agreements
if errorlevel 1 echo       winget could not install %~1: install it by hand ^(see the help, chapter Installation^).
goto :eof

:fail
echo.
echo The installation did not finish. Read the messages above; the help, chapter Installation, section
echo "Install on Windows", has the same steps one by one and what to do when one of them fails.
if not defined UNATTENDED pause
exit /b 1
