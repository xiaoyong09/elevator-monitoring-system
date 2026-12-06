param(
    [Parameter(Mandatory = $true)]
    [string]$CurrentDir,
    [switch]$WarnOnly
)

$ErrorActionPreference = "Stop"

$appName = "ElevatorMonitor"
$appExeName = "ElevatorMonitor.exe"
$productName = "电梯监控系统"
$skipEnvName = "ELEVATOR_MONITOR_SKIP_UPGRADE_GUARD"

function Normalize-PathText {
    param([string]$PathText)

    if ([string]::IsNullOrWhiteSpace($PathText)) {
        return ""
    }

    try {
        return ([System.IO.Path]::GetFullPath($PathText)).TrimEnd([char[]]@("\", "/")).ToLowerInvariant()
    } catch {
        return $PathText.Trim().TrimEnd([char[]]@("\", "/")).ToLowerInvariant()
    }
}

if ($env:ELEVATOR_MONITOR_SKIP_UPGRADE_GUARD -eq "1") {
    exit 0
}

if ($env:LOCALAPPDATA) {
    $stateRoot = Join-Path $env:LOCALAPPDATA $appName
} else {
    $stateRoot = Join-Path $HOME ".$appName"
}
$markerPath = Join-Path $stateRoot "current_install.json"

if (-not (Test-Path -LiteralPath $markerPath)) {
    exit 0
}

try {
    $marker = Get-Content -Raw -Encoding UTF8 -LiteralPath $markerPath | ConvertFrom-Json
} catch {
    exit 0
}

$expectedDir = [string]$marker.install_dir
$expectedExe = [string]$marker.exe_path
if ([string]::IsNullOrWhiteSpace($expectedExe) -and -not [string]::IsNullOrWhiteSpace($expectedDir)) {
    $expectedExe = Join-Path $expectedDir $appExeName
}

if (-not [string]::IsNullOrWhiteSpace($expectedDir)) {
    if (Test-Path -LiteralPath $expectedDir) {
        if ((Normalize-PathText $CurrentDir) -ne (Normalize-PathText $expectedDir)) {
            Write-Host "[WARN] 检测到当前启动目录与最新安装记录不一致。"
            Write-Host "[INFO] 当前启动目录: $CurrentDir"
            Write-Host "[INFO] 最新安装目录: $expectedDir"
            Write-Host "[INFO] 安装记录: $markerPath"
            Write-Host "[FIX] 如需使用安装版，请双击桌面 '$productName' 快捷方式，或直接运行:"
            Write-Host "      $expectedExe"
            Write-Host "[INFO] 本次将继续启动当前目录，便于绿色版或临时联调包运行。"
        }
    } else {
        Write-Host "[WARN] 安装记录指向的目录不存在，桌面图标可能需要修复。"
        Write-Host "[INFO] 安装记录目录: $expectedDir"
        Write-Host "[INFO] 安装记录: $markerPath"
        Write-Host "[FIX] 请重新运行安装包，安装器会刷新安装目录和桌面快捷方式。"
    }
}

if (-not [string]::IsNullOrWhiteSpace($expectedExe)) {
    try {
        $desktop = [Environment]::GetFolderPath("Desktop")
        $shortcutPath = Join-Path $desktop "$productName.lnk"
        if (Test-Path -LiteralPath $shortcutPath) {
            $shell = New-Object -ComObject WScript.Shell
            $shortcut = $shell.CreateShortcut($shortcutPath)
            $target = [string]$shortcut.TargetPath
            if (-not [string]::IsNullOrWhiteSpace($target)) {
                if ((Normalize-PathText $target) -ne (Normalize-PathText $expectedExe)) {
                    Write-Host "[WARN] 桌面快捷方式可能仍指向旧版本。"
                    Write-Host "[INFO] 快捷方式: $shortcutPath"
                    Write-Host "[INFO] 当前指向: $target"
                    Write-Host "[INFO] 应该指向: $expectedExe"
                    Write-Host "[FIX] 请重新运行安装包，或删除旧桌面图标后使用最新安装目录中的 $appExeName。"
                }
            }
        }
    } catch {
    }
}

exit 0
