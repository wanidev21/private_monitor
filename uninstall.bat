@echo off
rem PC Monitor uninstall: stop the app, remove auto start, shortcuts and the installed program.
rem Settings and logs (%USERPROFILE%\.pc-monitor) are removed only if you answer Y.
rem Usage: uninstall.bat [/nopause]
setlocal
rem Leave the install folder so it can be deleted (the Start menu shortcut starts us inside it).
cd /d "%TEMP%"
set DEST=%LOCALAPPDATA%\Programs\PCMonitor
echo This removes PC Monitor from %DEST%.
if /i not "%~1"=="/nopause" (
    choice /c YN /m "Continue"
    if errorlevel 2 exit /b 1
)
echo [1/4] Stopping PC Monitor...
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { [Threading.EventWaitHandle]::OpenExisting('Local\PCMonitor_Restart').Set() | Out-Null } catch {}; $p = Get-Process PCMonitor -ErrorAction SilentlyContinue; if ($p) { $p | Wait-Process -Timeout 10 -ErrorAction SilentlyContinue }"
taskkill /im PCMonitor.exe /f >nul 2>&1
echo [2/4] Removing auto start and shortcuts...
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v PCMonitor /f >nul 2>&1
reg delete "HKCU\Software\Classes\AppUserModelId\PCMonitor.SystemMonitor" /f >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "foreach ($f in @((Join-Path ([Environment]::GetFolderPath('Desktop')) 'PC Monitor.lnk'), (Join-Path ([Environment]::GetFolderPath('Programs')) 'PC Monitor.lnk'), (Join-Path ([Environment]::GetFolderPath('Programs')) 'PC Monitor Uninstall.lnk'))) { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue }"
echo [3/4] Removing settings and logs?
if /i not "%~1"=="/nopause" (
    choice /c YN /m "Also delete settings and logs in %USERPROFILE%\.pc-monitor"
    if not errorlevel 2 rmdir /s /q "%USERPROFILE%\.pc-monitor" 2>nul
)
echo [4/4] Removing program files...
echo PC Monitor was removed.
if /i not "%~1"=="/nopause" pause
rem This script may itself live in DEST, so delete the folder from a separate process after this one exits.
rem Retry for a while: antivirus or the search indexer can hold a just-closed folder for a moment.
set "PCM_DEST=%DEST%"
start "" /min powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Sleep 2; for ($i = 0; $i -lt 10 -and (Test-Path -LiteralPath $env:PCM_DEST); $i++) { Remove-Item -LiteralPath $env:PCM_DEST -Recurse -Force -ErrorAction SilentlyContinue; Start-Sleep 1 }"
exit /b 0
