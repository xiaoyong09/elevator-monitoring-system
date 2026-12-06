$ErrorActionPreference = 'Stop'
$officeRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $officeRoot
$officePython = Join-Path $officeRoot '.venv\Scripts\python.exe'
$officeKey = (& $officePython -c "from scripts.video_pilot_release import BUILD_KEY; print(BUILD_KEY)").Trim()
$officeBuild = Join-Path $officeRoot "build\office-test-$officeKey"
New-Item -ItemType Directory -Force (Join-Path $officeBuild 'defaults') | Out-Null
Copy-Item -LiteralPath 'config\video-only.json' -Destination (Join-Path $officeBuild 'defaults\system.json')
& $officePython -m PyInstaller packaging/office_test.spec --noconfirm --distpath "dist/office-test-$officeKey" --workpath "build/office-test-$officeKey/portable"
if ($LASTEXITCODE -ne 0) { throw 'Office app build failed' }
& $officePython scripts/package_office_test.py stage
if ($LASTEXITCODE -ne 0) { throw 'Office payload stage failed' }
& $officePython -m PyInstaller packaging/office_test_installer.spec --noconfirm --distpath "dist/office-test-$officeKey" --workpath "build/office-test-$officeKey/installer"
if ($LASTEXITCODE -ne 0) { throw 'Office installer build failed' }
