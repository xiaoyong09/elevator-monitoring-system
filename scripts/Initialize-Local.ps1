param([int]$DatabasePort = 0)
$ErrorActionPreference = 'Stop'
$opsRoot = Split-Path -Parent $PSScriptRoot
$opsLocal = Join-Path $opsRoot '.local'
New-Item -ItemType Directory -Path $opsLocal -Force | Out-Null
$opsPgBin = @('C:\Program Files\PostgreSQL\18\bin','C:\Program Files\PostgreSQL\17\bin') | Where-Object { Test-Path (Join-Path $_ 'initdb.exe') } | Select-Object -First 1
if (-not $opsPgBin) { throw 'PostgreSQL 17/18 binaries are required. Install PostgreSQL or use compose.yaml.' }
$opsCredentialsPath = Join-Path $opsLocal 'development-accounts.json'
if (Test-Path -LiteralPath $opsCredentialsPath) {
    $opsCredentials = Get-Content -LiteralPath $opsCredentialsPath -Raw | ConvertFrom-Json
    if ($DatabasePort -eq 0) { $DatabasePort = $opsCredentials.databasePort }
    if ($opsCredentials.databasePort -ne $DatabasePort) { throw 'Existing project database uses a different port.' }
} else {
    if ($DatabasePort -eq 0) { $DatabasePort = 56439 }
    $opsCredentials = [pscustomobject]@{
        databasePort = $DatabasePort
        databaseUser = 'hotel_ops'
        databasePassword = 'Db_' + [Guid]::NewGuid().ToString('N')
        developmentPassword = 'Dev_' + [Guid]::NewGuid().ToString('N')
        accounts = @('manager','supervisor','cleaner','engineer','stock','outsider')
    }
    $opsCredentials | ConvertTo-Json | Set-Content -LiteralPath $opsCredentialsPath -Encoding utf8
}
$opsPgData = Join-Path $opsLocal 'postgres'
if(Test-Path -LiteralPath (Join-Path $opsPgData 'PG_VERSION')){
    $opsMajor=(Get-Content -LiteralPath (Join-Path $opsPgData 'PG_VERSION') -Raw).Trim()
    $opsPgBin="C:\Program Files\PostgreSQL\$opsMajor\bin"
    if(-not(Test-Path -LiteralPath (Join-Path $opsPgBin 'pg_ctl.exe'))){throw 'Matching PostgreSQL major-version binaries are missing.'}
}
if (-not (Test-Path -LiteralPath (Join-Path $opsPgData 'PG_VERSION'))) {
    $opsListener = Get-NetTCPConnection -State Listen -LocalPort $DatabasePort -ErrorAction SilentlyContinue
    if ($opsListener) { throw "Port $DatabasePort is already occupied; refusing to use another database." }
    $opsPwFile = Join-Path $opsLocal 'init-password.tmp'
    try {
        Set-Content -LiteralPath $opsPwFile -Value $opsCredentials.databasePassword -Encoding ascii
        & (Join-Path $opsPgBin 'initdb.exe') -D $opsPgData -U 'hotel_ops' -A 'scram-sha-256' --encoding=UTF8 --locale=C --pwfile=$opsPwFile | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'initdb failed' }
    } finally { if (Test-Path -LiteralPath $opsPwFile) { Remove-Item -LiteralPath $opsPwFile } }
}
& (Join-Path $opsPgBin 'pg_ctl.exe') -D $opsPgData status *> $null
if ($LASTEXITCODE -ne 0) {
    # Redirect the helper handles so the detached database does not keep the caller's output pipe open.
    $opsPgArgs = '-D "' + $opsPgData + '" -l "' + (Join-Path $opsLocal 'postgres.log') + '" -o "-p ' + $DatabasePort + ' -h 127.0.0.1" -w start'
    # Start-Process -Wait waits for the entire tree, including the long-running database.
    # Wait only for pg_ctl itself; its -w option already waits for database readiness.
    $opsStart = Start-Process -FilePath (Join-Path $opsPgBin 'pg_ctl.exe') -ArgumentList $opsPgArgs -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $opsLocal 'pg-start.out.log') -RedirectStandardError (Join-Path $opsLocal 'pg-start.err.log')
    if (-not $opsStart.WaitForExit(30000)) { throw 'PostgreSQL startup helper timed out; inspect .local/postgres.log.' }
    if ($opsStart.ExitCode -ne 0) { throw 'Project PostgreSQL startup failed' }
}
$env:PGPASSWORD = $opsCredentials.databasePassword
try {
    foreach ($opsDatabase in @('hotel_ops','hotel_ops_test')) {
        $opsExists = & (Join-Path $opsPgBin 'psql.exe') -w -h 127.0.0.1 -p $DatabasePort -U hotel_ops -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$opsDatabase'"
        if ($LASTEXITCODE -ne 0) { throw 'Database authentication failed' }
        if ($opsExists -ne '1') {
            & (Join-Path $opsPgBin 'createdb.exe') -w -h 127.0.0.1 -p $DatabasePort -U hotel_ops $opsDatabase
            if ($LASTEXITCODE -ne 0) { throw 'Database creation failed' }
        }
    }
} finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
Write-Host "Isolated project PostgreSQL ready on 127.0.0.1:$DatabasePort"
Write-Host 'Development accounts are in .local/development-accounts.json (never commit this file).'
