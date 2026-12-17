$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$distRoot = Join-Path $projectRoot "dist\ElevatorMonitor"
$docsRoot = Join-Path $distRoot "docs"
$zipPath = Join-Path $projectRoot "dist\ElevatorMonitor-win-x64-portable.zip"

if (-not (Test-Path $distRoot)) {
    throw "Portable dist folder not found: $distRoot"
}

New-Item -ItemType Directory -Force -Path $docsRoot | Out-Null

$launcherAscii = Join-Path $projectRoot "packaging\portable_launcher.bat"
$startupGuard = Join-Path $projectRoot "packaging\startup_upgrade_guard.ps1"
$launcherEn = Join-Path $distRoot "START_PORTABLE.bat"
$startupGuardTarget = Join-Path $distRoot "startup_upgrade_guard.ps1"
$readmeFirst = Join-Path $projectRoot "packaging\README_FIRST.txt"
$readmeGroup = Join-Path $projectRoot "packaging\README_GROUP.txt"
$outputDocRoot = Join-Path $projectRoot "output\doc"

Copy-Item -LiteralPath $launcherAscii -Destination $launcherEn -Force
Copy-Item -LiteralPath $startupGuard -Destination $startupGuardTarget -Force

if (Test-Path $readmeFirst) {
    Copy-Item -LiteralPath $readmeFirst -Destination (Join-Path $distRoot "README_FIRST.txt") -Force
}

if (Test-Path $readmeGroup) {
    Copy-Item -LiteralPath $readmeGroup -Destination (Join-Path $distRoot "README_GROUP.txt") -Force
}

$docPdf = Get-ChildItem -LiteralPath (Join-Path $projectRoot "docs") -File |
    Where-Object { $_.Name -like "*v2.pdf" } |
    Select-Object -First 1
$docMd = Get-ChildItem -LiteralPath (Join-Path $projectRoot "docs") -File |
    Where-Object { $_.Extension -eq ".md" -and $_.Name -like "*调试操作说明书*" } |
    Select-Object -First 1
$dsChecklist = Join-Path $projectRoot "docs\ds-ipc-k34h-lt-field-checklist.md"
$dsQuickstart = Join-Path $projectRoot "docs\ds-ipc-k34h-lt-field-quickstart.md"

if ($docPdf) {
    Copy-Item -LiteralPath $docPdf.FullName -Destination (Join-Path $docsRoot $docPdf.Name) -Force
}

if ($docMd) {
    Copy-Item -LiteralPath $docMd.FullName -Destination (Join-Path $docsRoot $docMd.Name) -Force
}

if (Test-Path $dsChecklist) {
    Copy-Item -LiteralPath $dsChecklist -Destination (Join-Path $docsRoot "ds-ipc-k34h-lt-field-checklist.md") -Force
}

if (Test-Path $dsQuickstart) {
    Copy-Item -LiteralPath $dsQuickstart -Destination (Join-Path $docsRoot "ds-ipc-k34h-lt-field-quickstart.md") -Force
}

if (Test-Path (Join-Path $projectRoot "docs")) {
    Get-ChildItem -LiteralPath (Join-Path $projectRoot "docs") -File -Filter *.docx | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $docsRoot $_.Name) -Force
    }
}

if (Test-Path $outputDocRoot) {
    Get-ChildItem -LiteralPath $outputDocRoot -File -Filter *.docx | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $docsRoot $_.Name) -Force
    }
}

if (Test-Path $zipPath) {
    $removed = $false
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Remove-Item -LiteralPath $zipPath -Force -ErrorAction Stop
            $removed = $true
            break
        } catch {
            if ($attempt -lt 3) {
                Start-Sleep -Seconds 2
            }
        }
    }

    if (-not $removed -and (Test-Path $zipPath)) {
        $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $zipPath = Join-Path $projectRoot "dist\ElevatorMonitor-win-x64-portable-$timestamp.zip"
    }
}

Compress-Archive -Path (Join-Path $distRoot "*") -DestinationPath $zipPath
Write-Output "[INFO] Portable zip output: $zipPath"
