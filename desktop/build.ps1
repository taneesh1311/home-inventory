# Builds the Windows app:  dist\Home Inventory\Home Inventory.exe  and, when Inno Setup 6 is installed,
# dist\HomeInventory-Setup-<version>.exe (the file you give to people).
#   powershell -ExecutionPolicy Bypass -File desktop\build.ps1 [-SkipTests]
param([switch]$SkipTests)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$python = Join-Path $root '.venv-desktop\Scripts\python.exe'
if (-not (Test-Path $python)) {
    py -3.13 -m venv .venv-desktop
    if ($LASTEXITCODE) { throw "Could not create the desktop environment." }
}
& $python -m pip install --quiet --upgrade pip
if ($LASTEXITCODE) { throw 'Could not update pip.' }
& $python -m pip install --quiet -r requirements-desktop.txt
if ($LASTEXITCODE) { throw 'Could not install desktop dependencies.' }
if (-not $SkipTests) {
    $env:INVENTORY_DATA = Join-Path $env:TEMP 'home-inventory-build-tests'
    & $python manage.py test --verbosity 1
    if ($LASTEXITCODE) { throw 'Tests failed; not building.' }
    Remove-Item Env:INVENTORY_DATA
}
# cloudflared for Away from home, checked against its published SHA-256.
$cloudflaredVersion = '2026.11.2'
$cloudflaredSha = '555b46c85582461d189cac30d14ad05480d612613801be9f110b8ce08c5b2113'
$cloudflared = Join-Path $root 'desktop\tools\cloudflared\cloudflared.exe'
if (-not (Test-Path $cloudflared) -or (Get-FileHash $cloudflared -Algorithm SHA256).Hash -ne $cloudflaredSha) {
    New-Item -ItemType Directory -Force (Split-Path $cloudflared) | Out-Null
    Invoke-WebRequest -UseBasicParsing -OutFile $cloudflared `
        "https://github.com/cloudflare/cloudflared/releases/download/$cloudflaredVersion/cloudflared-windows-amd64.exe"
    if ((Get-FileHash $cloudflared -Algorithm SHA256).Hash -ne $cloudflaredSha) {
        Remove-Item $cloudflared
        throw 'cloudflared download did not match its checksum.'
    }
}
& $python -m PyInstaller --noconfirm --clean --distpath dist --workpath (Join-Path $env:TEMP 'home-inventory-build') desktop\HomeInventory.spec  # scratch outside OneDrive, which locks files while syncing
if ($LASTEXITCODE) { throw 'PyInstaller failed.' }
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc /Qp desktop\installer.iss
    if ($LASTEXITCODE) { throw 'Installer build failed.' }
    Write-Host "Installer: $(Get-ChildItem dist\HomeInventory-Setup-*.exe | Select-Object -Last 1)"
} else {
    Write-Host 'Inno Setup 6 is not installed, so only the app folder was built (dist\Home Inventory).'
    Write-Host 'Install it from https://jrsoftware.org/isdl.php, then run this script again for a Setup.exe.'
}
