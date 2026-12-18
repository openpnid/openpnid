@echo off
rem OpenPnID - removes what install-windows.bat made: the virtual environment, the Path entry, the shortcuts and the entry in
rem Settings > Apps (which runs this file).
rem It does NOT touch your projects, nor the data and settings of the program (%LOCALAPPDATA%\openpnid, %APPDATA%\openpnid),
rem nor this folder: delete it by hand when this window is closed.
setlocal EnableExtensions
title OpenPnID - uninstall
set "VENV=%USERPROFILE%\.venvs\openpnid"
choice /c YN /m "Remove OpenPnID for this user (your projects are kept)"
if errorlevel 2 exit /b 0
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d = Join-Path $env:USERPROFILE '.venvs\openpnid\Scripts'; $p = [Environment]::GetEnvironmentVariable('Path', 'User'); if ($p) { [Environment]::SetEnvironmentVariable('Path', (($p -split ';') | Where-Object { $_ -and $_ -ne $d }) -join ';', 'User') }; foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) { $f = Join-Path $dir 'OpenPnID.lnk'; if (Test-Path $f) { Remove-Item $f } }; Remove-Item -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\OpenPnID' -Recurse -ErrorAction SilentlyContinue; 'Path entry, shortcuts and the entry in Settings > Apps removed'"
if exist "%VENV%" rmdir /s /q "%VENV%"
echo Virtual environment removed: %VENV%
echo Kept: your projects, %LOCALAPPDATA%\openpnid and %APPDATA%\openpnid ^(delete them by hand if you want everything gone^),
echo and the folder of the program.
pause
