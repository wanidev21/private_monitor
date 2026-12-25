@echo off
rem PC Monitor install: copy to %LOCALAPPDATA%\Programs\PCMonitor, create shortcuts, start.
rem Source: dist\PCMonitor (after build.bat) or PCMonitor\ next to this file (release zip).
rem Usage: install.bat [/nopause]
setlocal
cd /d "%~dp0"
set SRC=dist\PCMonitor
if exist "PCMonitor\PCMonitor.exe" set SRC=PCMonitor
set DEST=%LOCALAPPDATA%\Programs\PCMonitor
if not exist "%SRC%\PCMonitor.exe" (
    echo PCMonitor.exe not found. Run setup.bat or build.bat first.
    goto :error
)
echo [1/4] Stopping running PC Monitor...
rem Ask the running instance to quit normally - saves the last minute of the CSV log - then force as a fallback.
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { [Threading.EventWaitHandle]::OpenExisting('Local\PCMonitor_Restart').Set() | Out-Null } catch {}; $p = Get-Process PCMonitor -ErrorAction SilentlyContinue; if ($p) { $p | Wait-Process -Timeout 10 -ErrorAction SilentlyContinue }"
taskkill /im PCMonitor.exe /f >nul 2>&1
echo [2/4] Copying to %DEST% ...
robocopy "%SRC%" "%DEST%" /MIR /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :error
copy /y "uninstall.bat" "%DEST%\uninstall.bat" >nul 2>&1
echo [3/4] Creating shortcuts...
rem The path goes through an environment variable so quotes in the user name cannot break the command.
set "PCM_DEST=%DEST%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$dest = $env:PCM_DEST; $w = New-Object -ComObject WScript.Shell; foreach ($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) { $s = $w.CreateShortcut((Join-Path $d 'PC Monitor.lnk')); $s.TargetPath = (Join-Path $dest 'PCMonitor.exe'); $s.WorkingDirectory = $dest; $s.Description = 'PC Monitor - double-click to start or restart'; $s.Save() }; $u = Join-Path $dest 'uninstall.bat'; if (Test-Path -LiteralPath $u) { $s = $w.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'PC Monitor Uninstall.lnk')); $s.TargetPath = $u; $s.WorkingDirectory = $dest; $s.Description = 'Remove PC Monitor'; $s.Save() }" || goto :error
echo [4/4] Starting PC Monitor...
start "" "%DEST%\PCMonitor.exe"
echo Installed: %DEST%\PCMonitor.exe
echo Desktop / Start menu shortcut: "PC Monitor" - double-click to start or restart.
echo To remove: Start menu "PC Monitor Uninstall".
if /i not "%~1"=="/nopause" pause
exit /b 0
:error
echo Install failed.
if /i not "%~1"=="/nopause" pause
exit /b 1
