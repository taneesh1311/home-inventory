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
}
& $python -m pip install --quiet --upgrade pip
& $python -m pip install --quiet -r requirements-desktop.txt
if (-not $SkipTests) {
    $env:INVENTORY_DATA = Join-Path $env:TEMP 'home-inventory-build-tests'
    & $python manage.py test --verbosity 1
    if ($LASTEXITCODE) { throw 'Tests failed; not building.' }
    Remove-Item Env:INVENTORY_DATA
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
