# Write winget manifests for a release that is already uploaded to GitHub Releases.
# Usage:  tools\make_winget_manifest.ps1 -Version 1.2.0
#   reads  dist\release\PCMonitor-v<version>.zip   (the exact file uploaded to the release, for the SHA256)
#   writes packaging\winget\manifests\w\wanidev21\PCMonitor\<version>\*.yaml
# Then:   winget validate --manifest packaging\winget\manifests\w\wanidev21\PCMonitor\<version>
#         winget install --manifest  packaging\winget\manifests\w\wanidev21\PCMonitor\<version>   (local test; needs LocalManifestFiles enabled)
# Submitting = a pull request to github.com/microsoft/winget-pkgs with that folder.
param([Parameter(Mandatory = $true)][string]$Version)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$id = 'wanidev21.PCMonitor'
$zip = Join-Path $root "dist\release\PCMonitor-v$Version.zip"
if (-not (Test-Path -LiteralPath $zip)) { throw "$zip not found - run tools\make_release.ps1 -Version $Version first" }
$sha = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
$url = "https://github.com/wanidev21/private_monitor/releases/download/v$Version/PCMonitor-v$Version.zip"
$dir = Join-Path $root "packaging\winget\manifests\w\wanidev21\PCMonitor\$Version"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$schema = '1.28.0'

$files = @{
"$id.yaml" = @"
# yaml-language-server: `$schema=https://aka.ms/winget-manifest.version.$schema.schema.json
PackageIdentifier: $id
PackageVersion: $Version
DefaultLocale: ko-KR
ManifestType: version
ManifestVersion: $schema
"@
"$id.installer.yaml" = @"
# yaml-language-server: `$schema=https://aka.ms/winget-manifest.installer.$schema.schema.json
PackageIdentifier: $id
PackageVersion: $Version
MinimumOSVersion: 10.0.22000.0
InstallerType: zip
NestedInstallerType: portable
NestedInstallerFiles:
- RelativeFilePath: PCMonitor-v$Version\PCMonitor\PCMonitor.exe
  PortableCommandAlias: pcmonitor
Installers:
- Architecture: x64
  InstallerUrl: $url
  InstallerSha256: $sha
ManifestType: installer
ManifestVersion: $schema
"@
"$id.locale.ko-KR.yaml" = @"
# yaml-language-server: `$schema=https://aka.ms/winget-manifest.defaultLocale.$schema.schema.json
PackageIdentifier: $id
PackageVersion: $Version
PackageLocale: ko-KR
Publisher: wanidev21
PublisherUrl: https://github.com/wanidev21
PackageName: PC Monitor
PackageUrl: https://github.com/wanidev21/private_monitor
License: Freeware
ShortDescription: Windows 11 작업표시줄에 CPU·RAM·GPU·디스크·네트워크 사용량을 실시간으로 표시합니다.
Description: 작업표시줄 오버레이(디자인 6종), 상세 팝업, 웹 대시보드, 임계값 알림, CSV 기록을 제공하는 가벼운 시스템 모니터입니다. 실행하면 Windows 시작 시 자동 실행으로 등록됩니다.
Tags:
- system-monitor
- taskbar
- cpu
- gpu
- ram
ReleaseNotesUrl: https://github.com/wanidev21/private_monitor/releases/tag/v$Version
ManifestType: defaultLocale
ManifestVersion: $schema
"@
}
foreach ($name in $files.Keys) {
    $text = $files[$name] -replace "`r?`n", "`n"
    [IO.File]::WriteAllText((Join-Path $dir $name), $text + "`n", (New-Object Text.UTF8Encoding($false)))
}
Write-Host "wrote $dir"
Write-Host "sha256 $sha"
