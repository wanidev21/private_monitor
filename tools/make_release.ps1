# Build a release zip: PCMonitor-v<version>.zip = install.bat + uninstall.bat + PCMonitor\ + chrome_extension\
# Usage (PowerShell, from anywhere):  tools\make_release.ps1 -Version 1.0.1 [-SkipBuild]
# Output: dist\release\PCMonitor-v<version>.zip  (upload it with: gh release create v<version> <zip>)
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [switch]$SkipBuild
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

if (-not $SkipBuild) {
    & (Join-Path $root 'build.bat') /nopause
    if ($LASTEXITCODE -ne 0) { throw 'build.bat failed' }
}
if (-not (Test-Path -LiteralPath 'dist\PCMonitor\PCMonitor.exe')) { throw 'dist\PCMonitor\PCMonitor.exe not found' }

$name = "PCMonitor-v$Version"
$out = Join-Path $root 'dist\release'
$stage = Join-Path $out $name
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage | Out-Null

Copy-Item -LiteralPath 'dist\PCMonitor' -Destination (Join-Path $stage 'PCMonitor') -Recurse
Copy-Item -LiteralPath 'chrome_extension' -Destination (Join-Path $stage 'chrome_extension') -Recurse
Copy-Item -LiteralPath 'install.bat', 'uninstall.bat' -Destination $stage

$zip = Join-Path $out "$name.zip"
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path $stage -DestinationPath $zip
Remove-Item -LiteralPath $stage -Recurse -Force
Write-Host ("{0}  ({1:N1} MB)" -f $zip, ((Get-Item -LiteralPath $zip).Length / 1MB))
