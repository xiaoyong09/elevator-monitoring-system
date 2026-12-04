# Read-only regression against retained synthetic development data, never the pilot configuration.
$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
$opsConfiguration=Get-Content (Join-Path $opsRoot '.local/development-accounts.json') -Raw | ConvertFrom-Json
$opsMajor=(Get-Content (Join-Path $opsRoot '.local/postgres/PG_VERSION') -Raw).Trim()
$opsPsql="C:/Program Files/PostgreSQL/$opsMajor/bin/psql.exe"
$opsIntegrity=Get-Content (Join-Path $PSScriptRoot 'Counted-Return-Integrity.sql') -Raw
$env:PGPASSWORD=$opsConfiguration.databasePassword
try {
    $opsFacts=& $opsPsql -w -h 127.0.0.1 -p $opsConfiguration.databasePort -U $opsConfiguration.databaseUser -d hotel_ops -v ON_ERROR_STOP=1 -tAc "SELECT count(*) FROM material_return_postings WHERE posting_mode='COUNT_LINKED'"
    if($LASTEXITCODE -ne 0 -or [long]$opsFacts -lt 1){throw 'Retained synthetic count-linked facts are required; do not accept an empty-table check.'}
    foreach($opsZone in @('Asia/Shanghai','UTC')){
        $opsSql="BEGIN READ ONLY; SET LOCAL TIME ZONE '$opsZone'; $opsIntegrity COMMIT;"
        $opsProblems=& $opsPsql -w -h 127.0.0.1 -p $opsConfiguration.databasePort -U $opsConfiguration.databaseUser -d hotel_ops -v ON_ERROR_STOP=1 -qtAc $opsSql
        if($LASTEXITCODE -ne 0 -or $opsProblems.Trim() -ne '0'){throw "Count linkage integrity differs with session timezone $opsZone"}
        Write-Host "Retained count linkage integrity verified in $opsZone without changing stored facts."
    }
} finally {Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue}
