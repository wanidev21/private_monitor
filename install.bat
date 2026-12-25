@echo off
setlocal
cd /d "%~dp0"
set SRC=dist\PCMonitor
rem Release zip layout: install.bat next to a PCMonitor folder
if exist "PCMonitor\PCMonitor.exe" set SRC=PCMonitor
set DEST=%LOCALAPPDATA%\Programs\PCMonitor
if not exist "%SRC%\PCMonitor.exe" (
    echo PCMonitor.exe not found. Run setup.bat or build.bat first.
    goto :error
)
echo [1/4] Stopping running PC Monitor...
taskkill /im PCMonitor.exe /f >nul 2>&1
ping -n 3 127.0.0.1 >nul
echo [2/4] Copying to %DEST% ...
robocopy "%SRC%" "%DEST%" /MIR /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :error
echo [3/4] Creating shortcuts...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w = New-Object -ComObject WScript.Shell; foreach ($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) { $s = $w.CreateShortcut((Join-Path $d 'PC Monitor.lnk')); $s.TargetPath = '%DEST%\PCMonitor.exe'; $s.WorkingDirectory = '%DEST%'; $s.Description = 'PC Monitor - double-click to start or restart'; $s.Save() }" || goto :error
echo [4/4] Starting PC Monitor...
start "" "%DEST%\PCMonitor.exe"
echo Installed: %DEST%\PCMonitor.exe
echo Desktop / Start menu shortcut: "PC Monitor" - double-click to start or restart.
if /i not "%~1"=="/nopause" pause
exit /b 0
:error
echo Install failed.
if /i not "%~1"=="/nopause" pause
exit /b 1
