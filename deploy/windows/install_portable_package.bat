@echo off
setlocal

set "TARGET=%LOCALAPPDATA%\Programs\ElevatorMonitor"
if not "%~1"=="" (
  set "TARGET=%~1"
)

echo ========================================
echo Elevator Monitor - Install Package
echo ========================================
echo Target: %TARGET%
echo.

if not exist "%~dp0payload.zip" (
  echo [FAIL] payload.zip not found in installer bundle.
  exit /b 1
)

if exist "%TARGET%" (
  echo [INFO] Removing old installation...
  rmdir /s /q "%TARGET%"
)

mkdir "%TARGET%" >nul 2>nul

set "ELEVATOR_MONITOR_INSTALL_TARGET=%TARGET%"
set "ELEVATOR_MONITOR_PAYLOAD_ZIP=%~dp0payload.zip"

powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath '%~dp0payload.zip' -DestinationPath '%TARGET%' -Force"
if errorlevel 1 (
  echo [FAIL] Failed to extract payload.
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference = 'Stop'; " ^
  "$configPath = Join-Path $env:ELEVATOR_MONITOR_INSTALL_TARGET 'config\system.json'; " ^
  "$payload = $null; if (Test-Path -LiteralPath $configPath) { $payload = Get-Content -Raw -Encoding UTF8 -LiteralPath $configPath | ConvertFrom-Json }; " ^
  "if ($null -eq $payload) { $payload = New-Object psobject }; " ^
  "function Set-JsonValue([object]$Object, [string]$Name, [object]$Value) { if ($Object.PSObject.Properties.Match($Name).Count) { $Object.$Name = $Value } else { Add-Member -InputObject $Object -NotePropertyName $Name -NotePropertyValue $Value } }; " ^
  "if ($env:ELEVATOR_MONITOR_ALLOW_OPEN_WRITE -eq '1') { Set-JsonValue $payload 'auth_enabled' $false } else { Set-JsonValue $payload 'auth_enabled' $true; $token = [string]$payload.operator_token; if ([string]::IsNullOrWhiteSpace($token)) { $bytes = New-Object byte[] 24; $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }; Set-JsonValue $payload 'operator_token' ([Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')) } }; " ^
  "New-Item -ItemType Directory -Force -Path (Split-Path $configPath -Parent) | Out-Null; " ^
  "$payload | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 -LiteralPath $configPath"
if errorlevel 1 (
  echo [FAIL] Failed to enforce field write protection defaults.
  exit /b 1
)

if exist "%~dp0README.txt" (
  copy /y "%~dp0README.txt" "%TARGET%\README.txt" >nul
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference = 'Stop'; " ^
  "$target = [System.IO.Path]::GetFullPath($env:ELEVATOR_MONITOR_INSTALL_TARGET); " ^
  "$stateRoot = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'ElevatorMonitor' } else { Join-Path $HOME '.ElevatorMonitor' }; " ^
  "$marker = Join-Path $stateRoot 'current_install.json'; " ^
  "$hash = ''; if (Test-Path -LiteralPath $env:ELEVATOR_MONITOR_PAYLOAD_ZIP) { $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $env:ELEVATOR_MONITOR_PAYLOAD_ZIP).Hash }; " ^
  "New-Item -ItemType Directory -Force -Path $stateRoot | Out-Null; " ^
  "$payload = [ordered]@{ app_name = 'ElevatorMonitor'; product_name = '电梯监控系统'; install_dir = $target; exe_path = (Join-Path $target 'ElevatorMonitor.exe'); installed_at = (Get-Date).ToString('s'); installed_by = 'install_portable_package.bat' }; " ^
  "if ($hash) { $payload['package_id'] = 'payload-sha256:' + $hash }; " ^
  "$payload | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 -LiteralPath $marker; " ^
  "Write-Output ('[INFO] Install marker: ' + $marker)"
if errorlevel 1 (
  echo [WARN] Failed to write install marker. Startup guard may not detect old launch paths.
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$target = [System.IO.Path]::GetFullPath($env:ELEVATOR_MONITOR_INSTALL_TARGET); " ^
  "$exe = Join-Path $target 'ElevatorMonitor.exe'; " ^
  "$shell = New-Object -ComObject WScript.Shell; " ^
  "$desktop = [Environment]::GetFolderPath('Desktop'); " ^
  "$shortcut = $shell.CreateShortcut((Join-Path $desktop '电梯监控系统.lnk')); " ^
  "$shortcut.TargetPath = $exe; " ^
  "$shortcut.WorkingDirectory = $target; " ^
  "$shortcut.IconLocation = $exe; " ^
  "$shortcut.Save(); " ^
  "$trimChars = [char[]](92, 47); " ^
  "function Normalize-PathText([string]$PathText) { if ([string]::IsNullOrWhiteSpace($PathText)) { return '' }; try { return ([System.IO.Path]::GetFullPath($PathText)).TrimEnd($trimChars).ToLowerInvariant() } catch { return $PathText.Trim().TrimEnd($trimChars).ToLowerInvariant() } }; " ^
  "$expected = Normalize-PathText $exe; " ^
  "$dirs = New-Object System.Collections.Generic.List[string]; $dirs.Add($desktop); $common = [Environment]::GetFolderPath('CommonDesktopDirectory'); if ($common -and $common -ne $desktop) { $dirs.Add($common) }; " ^
  "$stale = @(); foreach ($dir in $dirs) { if (-not (Test-Path -LiteralPath $dir)) { continue }; foreach ($item in Get-ChildItem -LiteralPath $dir -Filter '*.lnk' -ErrorAction SilentlyContinue) { try { $link = $shell.CreateShortcut($item.FullName); $targetPath = [string]$link.TargetPath; if ([System.IO.Path]::GetFileName($targetPath) -ieq 'ElevatorMonitor.exe' -and (Normalize-PathText $targetPath) -ne $expected) { $stale += [pscustomobject]@{ path = $item.FullName; target_path = $targetPath } } } catch {} } }; " ^
  "if ($stale.Count -gt 0) { Write-Output '[WARN] Found desktop shortcuts pointing to old ElevatorMonitor folders.'; foreach ($old in $stale) { Write-Output ('[WARN] Old shortcut: ' + $old.path); Write-Output ('       Target: ' + $old.target_path) }; Write-Output '[FIX] Delete those old icons and keep the newly created 电梯监控系统 shortcut.' }"

echo.
echo [OK] Installation completed.
echo [INFO] Desktop shortcut created if the desktop is writable.
echo [INFO] Launching the application...
start "" "%TARGET%\ElevatorMonitor.exe"
exit /b 0
