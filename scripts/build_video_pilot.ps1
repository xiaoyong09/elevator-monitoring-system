$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectDir
$pythonExe = Join-Path $projectDir '.venv\Scripts\python.exe'
$releaseDate = (& $pythonExe -c "from scripts.video_pilot_release import RELEASE_DATE; print(RELEASE_DATE)").Trim()
$releaseBuild = Join-Path $projectDir "build\video-pilot-$releaseDate"
New-Item -ItemType Directory -Force (Join-Path $releaseBuild 'defaults') | Out-Null
Copy-Item -LiteralPath 'config\video-only.json' -Destination (Join-Path $releaseBuild 'defaults\system.json')
& $pythonExe -m PyInstaller packaging/video_pilot.spec --noconfirm --distpath "dist/video-pilot-$releaseDate" --workpath "build/video-pilot-$releaseDate/portable"
if ($LASTEXITCODE -ne 0) { throw 'Portable build failed' }
& $pythonExe scripts/package_video_pilot.py stage
if ($LASTEXITCODE -ne 0) { throw 'Payload staging failed' }
& $pythonExe -m PyInstaller packaging/video_pilot_installer.spec --noconfirm --distpath "dist/video-pilot-$releaseDate" --workpath "build/video-pilot-$releaseDate/installer"
if ($LASTEXITCODE -ne 0) { throw 'Installer build failed' }
Write-Output 'Build complete. Run verify_video_pilot_package.py on portable AND a fresh installed copy, then package_video_pilot.py deliver.'
