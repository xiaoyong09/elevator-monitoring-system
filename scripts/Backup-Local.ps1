$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
$opsConfig=Get-Content -LiteralPath (Join-Path $opsRoot '.local/development-accounts.json') -Raw | ConvertFrom-Json
$opsData=Join-Path $opsRoot '.local/postgres'
$opsMajor=(Get-Content -LiteralPath (Join-Path $opsData 'PG_VERSION') -Raw).Trim()
$opsBin="C:\Program Files\PostgreSQL\$opsMajor\bin"
$opsDestination=Join-Path $opsRoot ('.local/backups/'+(Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
New-Item -ItemType Directory -Path $opsDestination -Force | Out-Null
$env:PGPASSWORD=$opsConfig.databasePassword
try {
    & (Join-Path $opsBin 'pg_dump.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -Fc -f (Join-Path $opsDestination 'hotel_ops.dump') hotel_ops
    if($LASTEXITCODE -ne 0){throw 'Database backup failed'}
    $opsUploads=Join-Path $opsRoot '.local/uploads'
    if(Test-Path -LiteralPath $opsUploads){Copy-Item -LiteralPath $opsUploads -Destination (Join-Path $opsDestination 'uploads') -Recurse}
    Write-Host "Development backup saved to $opsDestination"
    Write-Host 'Database and photos are separate copies. Pause development writes for a consistent backup; this is not production PITR.'
}finally{Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue}
