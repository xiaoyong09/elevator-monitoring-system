Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $root

Write-Output "========================================"
Write-Output "Elevator Monitor - Build Installer EXE"
Write-Output "========================================"
Write-Output ""

$python = if ([string]::IsNullOrWhiteSpace($env:PYTHON_EXE)) { "python" } else { $env:PYTHON_EXE }

& ".\deploy\windows\build_portable_exe.bat"
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

& $python -m PyInstaller --version *> $null
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is not installed in the current Python environment."
}

$stageDir = Join-Path $root "build\installer-stage"
$targetExe = Join-Path $root "dist\ElevatorMonitor-win-x64-setup.exe"

if (Test-Path $stageDir) {
    Remove-Item $stageDir -Recurse -Force
}
New-Item -ItemType Directory -Path $stageDir | Out-Null

if (Test-Path $targetExe) {
    Remove-Item $targetExe -Force
}

Compress-Archive -Path "dist\ElevatorMonitor\*" -DestinationPath (Join-Path $stageDir "payload.zip") -Force

& $python -m PyInstaller packaging\installer_exe.spec --noconfirm --distpath dist --workpath build\installer-exe\work --clean
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

if (-not (Test-Path $targetExe)) {
    throw "Installer build finished without setup exe."
}

Write-Output ""
Write-Output "[OK] Installer build completed."
Write-Output "[INFO] Output: dist\ElevatorMonitor-win-x64-setup.exe"
