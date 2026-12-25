# PC Monitor 한 번에 설치: Python 찾기(없으면 설치 제안) -> 가상환경 -> exe 빌드 -> C: 설치 + 바로가기
# setup.bat이 이 파일을 실행한다. 직접 실행: powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
[Environment]::CurrentDirectory = $PSScriptRoot

function Say([string]$msg, [string]$color = 'Gray') { Write-Host $msg -ForegroundColor $color }
function Step([string]$msg) { Write-Host ''; Write-Host $msg -ForegroundColor Cyan }
function Fail([string]$msg) { Write-Host ''; Write-Host $msg -ForegroundColor Red; exit 1 }

# python.org 설치판 3.11 이상인지 확인 (Microsoft Store판은 제외)
function Test-Python([string]$exe) {
    if (-not $exe -or $exe -like '*\WindowsApps\*' -or -not (Test-Path -LiteralPath $exe)) { return $false }
    try {
        $out = & $exe -c "import sys; print(sys.version_info >= (3, 11) and 'WindowsApps' not in sys.executable)" 2>$null
    } catch { return $false }
    return ($LASTEXITCODE -eq 0 -and "$out".Trim() -eq 'True')
}

function Find-Python {
    $candidates = New-Object System.Collections.Generic.List[string]
    $roots = @('C:\Python3*', "$env:LOCALAPPDATA\Programs\Python\Python3*", "$env:ProgramFiles\Python3*")
    foreach ($root in $roots) {
        Get-ChildItem -Path $root -Directory -ErrorAction SilentlyContinue |
            Sort-Object { [int]($_.Name -replace '\D', '') } -Descending |
            ForEach-Object { $candidates.Add((Join-Path $_.FullName 'python.exe')) }
    }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try {
            $p = & py -3 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $p) { $candidates.Add("$p".Trim()) }
        } catch {}
    }
    Get-Command python -All -ErrorAction SilentlyContinue | ForEach-Object { $candidates.Add($_.Source) }
    foreach ($c in $candidates) { if (Test-Python $c) { return $c } }
    return $null
}

Say '==============================================' 'White'
Say '  PC Monitor 설치를 시작할게요' 'White'
Say '  (처음에는 5~10분 정도 걸릴 수 있어요)' 'White'
Say '==============================================' 'White'

if ([Environment]::OSVersion.Version.Build -lt 22000) {
    Say '참고: PC Monitor는 Windows 11용이에요. 이 PC에서는 제대로 동작하지 않을 수 있어요.' 'Yellow'
}

# 1. Python
Step '[1/4] Python을 찾는 중...'
$venvPy = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if ((Test-Path -LiteralPath $venvPy) -and -not (Test-Python $venvPy)) {
    Say '  기존 가상환경(.venv)이 깨져 있어서 새로 만들게요.' 'Yellow'
    Remove-Item -LiteralPath (Join-Path $PSScriptRoot '.venv') -Recurse -Force
}

if (Test-Path -LiteralPath $venvPy) {
    Say '  이미 준비된 가상환경(.venv)을 사용할게요.' 'Green'
} else {
    $python = Find-Python
    if (-not $python) {
        Say '  Python 3.11 이상(python.org 설치판)을 찾지 못했어요.' 'Yellow'
        if (Get-Command winget -ErrorAction SilentlyContinue) {
            $answer = Read-Host '  지금 Python 3.14를 자동으로 설치할까요? (Y/N)'
            if ($answer -match '^[yYㅛ]') {
                Say '  Python 설치 중... (설치 창이나 권한 확인 창이 뜨면 허용해 주세요)'
                & winget install --exact --id Python.Python.3.14 --scope user --accept-package-agreements --accept-source-agreements
                $python = Find-Python
            }
        }
        if (-not $python) {
            Start-Process 'https://www.python.org/downloads/windows/'
            Fail ("  Python을 설치한 뒤 setup.bat을 다시 실행해 주세요.`n" +
                  "  방금 열린 페이지에서 'Windows installer (64-bit)'를 받아 설치하면 돼요.`n" +
                  "  (Microsoft Store판 Python은 사용할 수 없어요)")
        }
    }
    Say "  찾았어요: $python" 'Green'
    Say '  가상환경(.venv)을 만드는 중...'
    & $python -m venv .venv
    if ($LASTEXITCODE -ne 0) { Fail '  가상환경을 만들지 못했어요. 위 메시지를 확인해 주세요.' }
}

# 2. 빌드 (패키지 설치 + 아이콘 + exe)
Step '[2/4] 필요한 패키지를 받고 프로그램을 만드는 중... (인터넷 연결 필요, 몇 분 걸려요)'
# 이 폴더의 dist에서 실행 중인 PCMonitor가 있으면 빌드가 dist를 지우지 못하므로 그것만 종료
$distDir = Join-Path $PSScriptRoot 'dist'
Get-Process PCMonitor -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($distDir, [StringComparison]::OrdinalIgnoreCase) } | Stop-Process -Force -ErrorAction SilentlyContinue
& (Join-Path $PSScriptRoot 'build.bat') /nopause
if ($LASTEXITCODE -ne 0) { Fail '  빌드에 실패했어요. 위 메시지를 확인하거나 README의 "문제 해결"을 봐 주세요.' }

# 3. 설치 (C:에 복사 + 바로가기 + 실행)
Step '[3/4] 내 PC에 설치하고 바로가기를 만드는 중...'
& (Join-Path $PSScriptRoot 'install.bat') /nopause
if ($LASTEXITCODE -ne 0) { Fail '  설치에 실패했어요. 위 메시지를 확인해 주세요.' }

Step '[4/4] 완료!'
Say ''
Say '  PC Monitor가 실행됐어요. 작업표시줄 오른쪽(^ 왼쪽)에 숫자가 보이면 성공이에요.' 'Green'
Say '  - 숫자 왼쪽 클릭: 자세히 보기    - 오른쪽 클릭: 메뉴(대시보드, 디자인, 종료)' 'Green'
Say '  - 바탕화면의 "PC Monitor" 아이콘: 실행 / 이상할 때 다시 시작' 'Green'
Say '  - 다음부터는 Windows를 켜면 자동으로 실행돼요.' 'Green'
exit 0
