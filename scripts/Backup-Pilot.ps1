param([switch]$RestartAfterBackup)
. (Join-Path $PSScriptRoot 'Pilot-Common.ps1')
$opsConfig=Get-PilotConfiguration
$opsRunning=Get-PilotProcess
$opsPreviousRelease=if($opsRunning){(Get-Content (Join-Path $opsPilotDirectory 'process.json') -Raw | ConvertFrom-Json).releaseDirectory}else{$null}
if($opsRunning){& (Join-Path $PSScriptRoot 'Stop-Pilot.ps1')}
$opsDestination=Join-Path $opsPilotDirectory ('backups/'+(Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
New-Item -ItemType Directory -Path $opsDestination | Out-Null
try {
    $env:PGPASSWORD=$opsConfig.ownerPassword
    & (Join-Path $opsConfig.pgBin 'pg_dump.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U hotel_ops_owner -Fc -f (Join-Path $opsDestination 'database.dump') hotel_ops_pilot
    if($LASTEXITCODE -ne 0){throw 'Pilot database backup failed.'}
    Copy-Item -LiteralPath (Join-Path $opsPilotDirectory 'uploads') -Destination (Join-Path $opsDestination 'uploads') -Recurse
    $opsCounts=@{}
    foreach($opsTable in @('tenants','properties','app_users','tasks','findings','inspections','idempotency_records','stock_balances','stock_movements','media_assets','cleaning_check_photos','linen_review_photos','patrol_exception_photos','identity_audit','audit_events','outbox')){
        $opsCounts[$opsTable]=[long](Invoke-PilotSql $opsConfig ('SELECT count(*) FROM '+$opsTable))
    }
    if((Invoke-PilotSql $opsConfig "SELECT to_regclass('public.cleaning_receptions') IS NOT NULL").Trim() -eq 't'){
        foreach($opsTable in @('cleaning_receptions','cleaning_reception_permissions')){$opsCounts[$opsTable]=[long](Invoke-PilotSql $opsConfig ('SELECT count(*) FROM '+$opsTable))}
    }
    foreach($opsTable in @('material_return_reinstatements','cleaning_supply_reinstatements','cleaning_service_exceptions','material_correction_cases','cleaning_supply_receipts','cleaning_supply_placement_reversals','material_return_postings','material_omitted_postings','material_omitted_reversals','material_omitted_reinstatements','cleaning_service_routes','cleaning_service_contacts')){
        if((Invoke-PilotSql $opsConfig ("SELECT to_regclass('public."+$opsTable+"') IS NOT NULL")).Trim() -eq 't'){$opsCounts[$opsTable]=[long](Invoke-PilotSql $opsConfig ('SELECT count(*) FROM '+$opsTable))}
    }
    $opsFiles=@(Get-ChildItem -LiteralPath $opsDestination -Recurse -File | ForEach-Object {@{path=[IO.Path]::GetRelativePath($opsDestination,$_.FullName).Replace('\','/');bytes=$_.Length;sha256=(Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()}})
    @{schemaVersion=1;createdAt=[DateTime]::UtcNow.ToString('o');counts=$opsCounts;files=$opsFiles;applicationStopped=$true;releaseDirectory=$opsPreviousRelease} | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath (Join-Path $opsDestination 'backup.json') -Encoding utf8
    Write-Host "Consistent pilot backup: $opsDestination"
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    if($opsRunning -and $RestartAfterBackup){& (Join-Path $PSScriptRoot 'Start-Pilot.ps1') -ReleaseDirectory $opsPreviousRelease}
}
if(-not $RestartAfterBackup){Write-Host 'Pilot remains stopped. Restart after checking or copying this backup.'}
