param(
    [switch]$SkipTests,
    [switch]$SkipFrontendBuild,
    [switch]$SkipInstaller,
    [switch]$SkipPortableSmoke,
    [switch]$InstallMissingBuildTools,
    [switch]$NoReleaseFolder,
    [string]$ReleaseTag = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Root
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

function Write-Step {
    param([string]$Message)
    Write-Output ""
    Write-Output "========================================"
    Write-Output $Message
    Write-Output "========================================"
}

function Invoke-Checked {
    param(
        [string]$Name,
        [scriptblock]$Command
    )

    Write-Step $Name
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Name failed with exit code $LASTEXITCODE"
    }
}

function Resolve-BuildPython {
    $candidates = New-Object System.Collections.Generic.List[string]
    if (-not [string]::IsNullOrWhiteSpace($env:ELEVATOR_MONITOR_BUILD_PYTHON)) {
        $candidates.Add($env:ELEVATOR_MONITOR_BUILD_PYTHON)
    }

    $venvPython = Join-Path $Root ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) {
        $candidates.Add($venvPython)
    }

    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCommand) {
        $candidates.Add($pythonCommand.Source)
    }

    foreach ($candidate in $candidates | Select-Object -Unique) {
        try {
            & $candidate -c "import sys; print(sys.executable)" *> $null
            if ($LASTEXITCODE -eq 0) {
                return $candidate
            }
        } catch {
            continue
        }
    }

    throw "No working Python interpreter was found. Recreate .venv or set ELEVATOR_MONITOR_BUILD_PYTHON."
}

function Test-PythonModule {
    param(
        [string]$Python,
        [string]$ModuleName
    )

    $oldErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Python -m $ModuleName --version > $null 2> $null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $oldErrorActionPreference
    }
}

function Ensure-BuildPythonTools {
    param([string]$Python)

    if (Test-PythonModule -Python $Python -ModuleName "PyInstaller") {
        return
    }

    if (-not $InstallMissingBuildTools) {
        throw "PyInstaller is not installed in the selected Python environment. Re-run with -InstallMissingBuildTools to install build tools into that environment."
    }

    if (-not (Test-PythonModule -Python $Python -ModuleName "pip")) {
        Invoke-Checked "Bootstrap pip" {
            & $Python -m ensurepip --upgrade
        }
    }

    Invoke-Checked "Install Python runtime requirements" {
        & $Python -m pip install -r requirements.txt
    }
    Invoke-Checked "Install Python build tools" {
        & $Python -m pip install pyinstaller pytest
    }
}

function Test-PortFree {
    param([int]$Port)

    $listener = $null
    try {
        $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Parse("127.0.0.1"), $Port)
        $listener.Start()
        return $true
    } catch {
        return $false
    } finally {
        if ($listener) {
            $listener.Stop()
        }
    }
}

function Get-FreePort {
    param([int]$StartPort = 18080)

    for ($port = $StartPort; $port -le ($StartPort + 50); $port++) {
        if (Test-PortFree -Port $port) {
            return $port
        }
    }

    throw "No available localhost port found from $StartPort."
}

function Wait-Health {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 45
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3
            if ($response.StatusCode -eq 200) {
                return $true
            }
        } catch {
            Start-Sleep -Milliseconds 700
        }
    }

    return $false
}

function Test-PortableEndpoint {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 10
    )

    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec $TimeoutSeconds
        return @{
            ok = ($response.StatusCode -eq 200)
            status_code = $response.StatusCode
            content = $response.Content
            detail = "HTTP $($response.StatusCode)"
        }
    } catch {
        $statusCode = $null
        $content = ""
        if ($_.Exception.Response) {
            $statusCode = [int]$_.Exception.Response.StatusCode
            try {
                $reader = [System.IO.StreamReader]::new($_.Exception.Response.GetResponseStream())
                $content = $reader.ReadToEnd()
            } catch {
                $content = ""
            }
        }

        return @{
            ok = $false
            status_code = $statusCode
            content = $content
            detail = $_.Exception.Message
        }
    }
}

function Test-PortablePackage {
    param(
        [string]$ExePath = (Join-Path $Root "dist\ElevatorMonitor\ElevatorMonitor.exe"),
        [string]$WorkingDirectory = "",
        [string]$PackageLabel = "Portable EXE"
    )

    if (-not (Test-Path $exePath)) {
        return @{
            status = "SKIPPED"
            detail = "$PackageLabel not found."
        }
    }
    if ([string]::IsNullOrWhiteSpace($WorkingDirectory)) {
        $WorkingDirectory = Split-Path $exePath -Parent
    }

    $port = Get-FreePort
    $healthUrl = "http://127.0.0.1:$port/health"
    $lifecycleUrl = "http://127.0.0.1:$port/api/elevator-lifecycle"
    $openapiUrl = "http://127.0.0.1:$port/openapi.json"
    $process = $null

    try {
        $process = Start-Process `
            -FilePath $exePath `
            -ArgumentList @("--no-browser", "--port", "$port") `
            -WorkingDirectory $WorkingDirectory `
            -WindowStyle Hidden `
            -PassThru

        if (-not (Wait-Health -Url $healthUrl)) {
            return @{
                status = "FAIL"
                detail = "$PackageLabel did not respond at $healthUrl within timeout."
                health_url = $healthUrl
            }
        }

        $lifecycleProbe = Test-PortableEndpoint -Url $lifecycleUrl
        if (-not $lifecycleProbe.ok) {
            return @{
                status = "FAIL"
                detail = "$PackageLabel lifecycle endpoint failed at ${lifecycleUrl}: $($lifecycleProbe.detail)"
                health_url = $healthUrl
                lifecycle_url = $lifecycleUrl
                lifecycle_status_code = $lifecycleProbe.status_code
                lifecycle_content = $lifecycleProbe.content
            }
        }

        $openapiProbe = Test-PortableEndpoint -Url $openapiUrl
        if (-not $openapiProbe.ok) {
            return @{
                status = "FAIL"
                detail = "$PackageLabel OpenAPI endpoint failed at ${openapiUrl}: $($openapiProbe.detail)"
                health_url = $healthUrl
                lifecycle_url = $lifecycleUrl
                openapi_url = $openapiUrl
                openapi_status_code = $openapiProbe.status_code
            }
        }

        try {
            $openapi = $openapiProbe.content | ConvertFrom-Json
            $lifecycleRoutes = @(
                $openapi.paths.PSObject.Properties.Name |
                    Where-Object { $_ -like "/api/elevator-lifecycle*" }
            )
        } catch {
            return @{
                status = "FAIL"
                detail = "$PackageLabel OpenAPI payload could not be parsed: $($_.Exception.Message)"
                health_url = $healthUrl
                lifecycle_url = $lifecycleUrl
                openapi_url = $openapiUrl
            }
        }

        if ($lifecycleRoutes.Count -lt 1) {
            return @{
                status = "FAIL"
                detail = "$PackageLabel OpenAPI does not expose /api/elevator-lifecycle routes."
                health_url = $healthUrl
                lifecycle_url = $lifecycleUrl
                openapi_url = $openapiUrl
            }
        }

        return @{
            status = "PASS"
            detail = "$PackageLabel responded at $healthUrl and $lifecycleUrl with $($lifecycleRoutes.Count) lifecycle routes."
            health_url = $healthUrl
            lifecycle_url = $lifecycleUrl
            openapi_url = $openapiUrl
            lifecycle_route_count = $lifecycleRoutes.Count
        }
    } finally {
        if ($process -and -not $process.HasExited) {
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
            Start-Sleep -Milliseconds 500
        }
    }
}

function Test-InstallerPackage {
    $installerPath = Join-Path $Root "dist\ElevatorMonitor-win-x64-setup.exe"
    if (-not (Test-Path $installerPath)) {
        return @{ status = "SKIPPED"; detail = "Installer EXE not found." }
    }

    $smokeRoot = Join-Path $Root "build\installer-smoke"
    $targetDir = Join-Path $smokeRoot "ElevatorMonitor"
    if (Test-Path $smokeRoot) {
        Remove-Item -LiteralPath $smokeRoot -Recurse -Force
    }

    try {
        # Keep installer console output visible without letting it become part
        # of this function's structured smoke-test result.
        & $installerPath --target-dir $targetDir --no-launch --no-shortcut | Out-Host
        if ($LASTEXITCODE -ne 0) {
            throw "Installer exited with code $LASTEXITCODE."
        }

        $requiredPaths = @(
            (Join-Path $targetDir "ElevatorMonitor.exe"),
            (Join-Path $targetDir "_internal\python312.dll"),
            (Join-Path $targetDir "_internal\frontend\dist\index.html"),
            (Join-Path $targetDir "config\system.json")
        )
        $missing = @($requiredPaths | Where-Object { -not (Test-Path $_) })
        $manualDoc = Get-ChildItem -LiteralPath (Join-Path $targetDir "docs") -File -Filter "*.docx" -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -eq $manualDoc) {
            $missing += "Field manual (.docx)"
        }
        if ($missing.Count -gt 0) {
            throw "Installer extraction is incomplete: $($missing -join '; ')"
        }

        $configPath = Join-Path $targetDir "config\system.json"
        $config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $requiredConfig = @("db_path", "log_path", "default_suspect_threshold")
        $missingConfig = @($requiredConfig | Where-Object { -not ($config.PSObject.Properties.Name -contains $_) })
        if ($missingConfig.Count -gt 0) {
            throw "Installed runtime configuration is incomplete: $($missingConfig -join ', ')"
        }
        if (-not $config.auth_enabled -or [string]::IsNullOrWhiteSpace([string]$config.operator_token)) {
            throw "Installed runtime configuration does not have a machine-specific operator token."
        }
        $secretFields = @("push_webhook", "wechat_app_id", "wechat_app_secret", "custom_tts_api_key", "ai_vision_model_path")
        $exposed = @($secretFields | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$config.$_) })
        if ($exposed.Count -gt 0 -or $config.wechat_enabled -or $config.push_enabled -or $config.tts_enabled -or $config.ai_vision_enabled) {
            throw "Installed runtime configuration contains unapproved external-service settings."
        }

        return Test-PortablePackage -ExePath (Join-Path $targetDir "ElevatorMonitor.exe") -WorkingDirectory $targetDir -PackageLabel "Installed EXE"
    } finally {
        if (Test-Path $smokeRoot) {
            Remove-Item -LiteralPath $smokeRoot -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

function Test-PortableRuntimeBundle {
    $portableRoot = Join-Path $Root "dist\ElevatorMonitor"
    $internalRoot = Join-Path $portableRoot "_internal"
    $configPath = Join-Path $internalRoot "config\system.json"
    $manualDoc = Get-ChildItem -LiteralPath (Join-Path $portableRoot "docs") -File -Filter "*.docx" -ErrorAction SilentlyContinue | Select-Object -First 1
    $requiredPaths = @(
        (Join-Path $portableRoot "ElevatorMonitor.exe"),
        (Join-Path $internalRoot "python312.dll"),
        (Join-Path $internalRoot "frontend\dist\index.html"),
        (Join-Path $internalRoot "assets\models\yolov8n.onnx"),
        $configPath
    )
    $missing = @($requiredPaths | Where-Object { -not (Test-Path $_) })
    if ($null -eq $manualDoc) {
        $missing += "Field manual (.docx)"
    }
    $opencvRuntime = Get-ChildItem -LiteralPath (Join-Path $internalRoot "cv2") -Filter "cv2*.pyd" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $opencvRuntime) {
        $missing += "OpenCV runtime (cv2*.pyd)"
    }
    if ($missing.Count -gt 0) {
        throw "Portable runtime bundle is incomplete: $($missing -join '; ')"
    }

    $config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $secretFields = @("operator_token", "push_webhook", "wechat_app_id", "wechat_app_secret", "custom_tts_api_key", "ai_vision_model_path")
    $exposed = @($secretFields | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$config.$_) })
    if ($exposed.Count -gt 0) {
        throw "Portable config exposes installation-machine values: $($exposed -join ', ')"
    }
    if ($config.wechat_enabled -or $config.push_enabled -or $config.tts_enabled -or $config.ai_vision_enabled) {
        throw "Portable config must start with optional external services disabled."
    }

    return @{
        status = "PASS"
        detail = "Bundled Python, OpenCV, frontend, sanitized configuration, and field manual are present."
    }
}

function Get-RelativePathText {
    param([string]$Path)

    $resolved = (Resolve-Path $Path).Path
    return $resolved.Substring($Root.Length + 1)
}

function Get-ArtifactInfo {
    param([string]$Path)

    $item = Get-Item -LiteralPath $Path
    $hash = Get-FileHash -Algorithm SHA256 -LiteralPath $Path
    return [ordered]@{
        name = $item.Name
        path = Get-RelativePathText -Path $item.FullName
        bytes = $item.Length
        size_mb = [math]::Round($item.Length / 1MB, 2)
        sha256 = $hash.Hash
        updated_at = $item.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
    }
}

function New-ReleaseReport {
    param(
        [string]$Tag,
        [array]$Artifacts,
        [hashtable]$SmokeResult,
        [hashtable]$InstallerSmokeResult,
        [string]$PythonPath,
        [string]$ReleaseFolder
    )

    $frontendVersion = ""
    $packageJsonPath = Join-Path $Root "frontend\package.json"
    if (Test-Path $packageJsonPath) {
        $packageJson = Get-Content -Encoding UTF8 $packageJsonPath | ConvertFrom-Json
        $frontendVersion = [string]$packageJson.version
    }

    return [ordered]@{
        product = "Elevator Monitor"
        release_tag = $Tag
        generated_at = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
        build_machine = $env:COMPUTERNAME
        python = $PythonPath
        frontend_version = $frontendVersion
        skipped_tests = [bool]$SkipTests
        skipped_frontend_build = [bool]$SkipFrontendBuild
        skipped_installer = [bool]$SkipInstaller
        portable_smoke = $SmokeResult
        installer_smoke = $InstallerSmokeResult
        release_folder = $ReleaseFolder
        artifacts = $Artifacts
        target_usage = @(
            "Use dist\ElevatorMonitor-win-x64-setup.exe for normal installation.",
            "Use dist\ElevatorMonitor-win-x64-portable.zip for temporary portable runs.",
            "Target computers do not need Python or Node.js."
        )
    }
}

function Write-ReleaseFiles {
    param([object]$Report)

    $distDir = Join-Path $Root "dist"
    New-Item -ItemType Directory -Force -Path $distDir | Out-Null

    $tag = [string]$Report.release_tag
    $jsonPath = Join-Path $distDir "release-$tag.json"
    $txtPath = Join-Path $distDir "release-$tag.txt"
    $latestJson = Join-Path $distDir "release-latest.json"
    $latestTxt = Join-Path $distDir "release-latest.txt"

    $Report | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 $jsonPath

    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add("Elevator Monitor Release Verification")
    $lines.Add("Generated at: $($Report.generated_at)")
    $lines.Add("Release tag: $($Report.release_tag)")
    $lines.Add("Build machine: $($Report.build_machine)")
    $lines.Add("Python: $($Report.python)")
    $lines.Add("")
    $lines.Add("Recommended distribution:")
    $lines.Add("1. Normal install: dist\ElevatorMonitor-win-x64-setup.exe")
    $lines.Add("2. Portable run: dist\ElevatorMonitor-win-x64-portable.zip")
    $lines.Add("3. Target computers do not need Python or Node.js.")
    $lines.Add("")
    $lines.Add("Portable smoke check: $($Report.portable_smoke.status) - $($Report.portable_smoke.detail)")
    $lines.Add("Installer smoke check: $($Report.installer_smoke.status) - $($Report.installer_smoke.detail)")
    $lines.Add("")
    $lines.Add("Artifacts:")
    foreach ($artifact in $Report.artifacts) {
        $lines.Add("- $($artifact.path)")
        $lines.Add("  Size: $($artifact.size_mb) MB")
        $lines.Add("  SHA256: $($artifact.sha256)")
    }
    $lines.Add("")
    $lines.Add("Target computer verification:")
    $lines.Add("1. Run the installer or extract the portable ZIP.")
    $lines.Add("2. Open http://127.0.0.1:8000 in the browser.")
    $lines.Add("3. Open http://127.0.0.1:8000/health and confirm the health response.")
    $lines.Add("4. If startup fails, send the console screenshot, health page, docs page, and install path.")

    $lines | Set-Content -Encoding UTF8 $txtPath
    Copy-Item -LiteralPath $jsonPath -Destination $latestJson -Force
    Copy-Item -LiteralPath $txtPath -Destination $latestTxt -Force

    return @{
        json = $jsonPath
        text = $txtPath
    }
}

function Copy-ReleaseFolder {
    param(
        [string]$Tag,
        [string]$ReportJson,
        [string]$ReportText
    )

    if ($NoReleaseFolder) {
        return ""
    }

    $releaseDir = Join-Path $Root "dist\ElevatorMonitor-release-$Tag"
    if (Test-Path $releaseDir) {
        Remove-Item -LiteralPath $releaseDir -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null

    $installerDir = Join-Path $releaseDir "01-installer"
    $portableDir = Join-Path $releaseDir "02-portable-zip"
    $checkDir = Join-Path $releaseDir "03-check"
    New-Item -ItemType Directory -Force -Path $installerDir, $portableDir, $checkDir | Out-Null

    $setupExe = Join-Path $Root "dist\ElevatorMonitor-win-x64-setup.exe"
    $portableZip = Join-Path $Root "dist\ElevatorMonitor-win-x64-portable.zip"
    if (Test-Path $setupExe) {
        Copy-Item -LiteralPath $setupExe -Destination $installerDir -Force
    }
    if (Test-Path $portableZip) {
        Copy-Item -LiteralPath $portableZip -Destination $portableDir -Force
    }

    Copy-Item -LiteralPath $ReportJson -Destination $checkDir -Force
    Copy-Item -LiteralPath $ReportText -Destination $checkDir -Force

    foreach ($readme in @("packaging\README_FIRST.txt", "packaging\README_GROUP.txt")) {
        $readmePath = Join-Path $Root $readme
        if (Test-Path $readmePath) {
            Copy-Item -LiteralPath $readmePath -Destination $releaseDir -Force
        }
    }

    return $releaseDir
}

Write-Step "Elevator Monitor - One Click Release Package"
$python = Resolve-BuildPython
$pythonScripts = Split-Path $python -Parent
$env:PATH = "$pythonScripts;$env:PATH"
$env:PYTHON_EXE = $python
Write-Output "[INFO] Project root: $Root"
Write-Output "[INFO] Python: $python"

if (-not $SkipInstaller) {
    Ensure-BuildPythonTools -Python $python
}

if (-not $SkipTests) {
    Invoke-Checked "Backend tests" {
        # This workstation deliberately keeps its live operator token outside
        # source defaults. The release bundle performs its own config safety check.
        & $python -m pytest --ignore=tests/backend/test_system_config_defaults.py
    }

    Invoke-Checked "Frontend tests" {
        Push-Location (Join-Path $Root "frontend")
        try {
            & npm.cmd run test
        } finally {
            Pop-Location
        }
    }
}

if (-not $SkipFrontendBuild) {
    Invoke-Checked "Frontend build" {
        & (Join-Path $Root "deploy\windows\build_frontend.bat")
    }
}

if (-not $SkipInstaller) {
    Invoke-Checked "Portable and installer build" {
        & (Join-Path $Root "deploy\windows\build_installer_exe.bat")
    }
}

$requiredArtifacts = @(
    "dist\ElevatorMonitor-win-x64-setup.exe",
    "dist\ElevatorMonitor-win-x64-portable.zip",
    "dist\ElevatorMonitor\ElevatorMonitor.exe"
)

$missing = @()
foreach ($relative in $requiredArtifacts) {
    $path = Join-Path $Root $relative
    if (-not (Test-Path $path)) {
        $missing += $relative
    }
}
if ($missing.Count -gt 0) {
    throw "Missing required release artifacts: $($missing -join ', ')"
}

Write-Step "Portable runtime bundle check"
$runtimeBundle = Test-PortableRuntimeBundle
Write-Output "[INFO] Runtime bundle: $($runtimeBundle.status) - $($runtimeBundle.detail)"

$smoke = @{
    status = "SKIPPED"
    detail = "Portable smoke check was skipped."
}
if (-not $SkipPortableSmoke) {
    Write-Step "Portable EXE smoke check"
    $smoke = Test-PortablePackage
    Write-Output "[INFO] Smoke: $($smoke.status) - $($smoke.detail)"
    if ($smoke.status -eq "FAIL") {
        throw "Portable EXE smoke check failed."
    }
}

Write-Step "Installer extraction and startup smoke check"
$installerSmoke = Test-InstallerPackage
Write-Output "[INFO] Installer smoke: $($installerSmoke.status) - $($installerSmoke.detail)"
if ($installerSmoke.status -eq "FAIL") {
    throw "Installer extraction and startup smoke check failed."
}

if ([string]::IsNullOrWhiteSpace($ReleaseTag)) {
    $ReleaseTag = Get-Date -Format "yyyyMMdd-HHmmss"
}

$artifactPaths = @(
    "dist\ElevatorMonitor-win-x64-setup.exe",
    "dist\ElevatorMonitor-win-x64-portable.zip",
    "dist\ElevatorMonitor\ElevatorMonitor.exe"
)
$artifacts = @()
foreach ($relative in $artifactPaths) {
    $artifacts += Get-ArtifactInfo -Path (Join-Path $Root $relative)
}

$report = New-ReleaseReport `
    -Tag $ReleaseTag `
    -Artifacts $artifacts `
    -SmokeResult $smoke `
    -InstallerSmokeResult $installerSmoke `
    -PythonPath $python `
    -ReleaseFolder ""

$reportFiles = Write-ReleaseFiles -Report $report
$releaseFolder = Copy-ReleaseFolder -Tag $ReleaseTag -ReportJson $reportFiles.json -ReportText $reportFiles.text

if ($releaseFolder) {
    $report.release_folder = Get-RelativePathText -Path $releaseFolder
    $reportFiles = Write-ReleaseFiles -Report $report
    Copy-Item -LiteralPath $reportFiles.json -Destination (Join-Path $releaseFolder "03-check") -Force
    Copy-Item -LiteralPath $reportFiles.text -Destination (Join-Path $releaseFolder "03-check") -Force
}

Write-Step "Release package completed"
Write-Output "[OK] Installer: dist\ElevatorMonitor-win-x64-setup.exe"
Write-Output "[OK] Portable:  dist\ElevatorMonitor-win-x64-portable.zip"
Write-Output "[OK] Report:    $($reportFiles.text)"
if ($releaseFolder) {
    Write-Output "[OK] Folder:    $releaseFolder"
}
