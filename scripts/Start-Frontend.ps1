$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
Push-Location (Join-Path $opsRoot 'frontend')
try {
    if(-not(Test-Path -LiteralPath 'node_modules')){ & npm.cmd ci; if($LASTEXITCODE -ne 0){throw 'npm ci failed'} }
    & npm.cmd run dev
    exit $LASTEXITCODE
} finally {Pop-Location}
