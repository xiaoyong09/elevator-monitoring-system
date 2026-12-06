param([Parameter(Mandatory)][string]$BackupDirectory,[Parameter(Mandatory)][string]$PgBin,[string]$DatabaseHost='127.0.0.1',[int]$DatabasePort=5432,[Parameter(Mandatory)][string]$DatabaseUser,[Parameter(Mandatory)][string]$ReportPath)
$ErrorActionPreference='Stop'
# Password comes from PGPASSWORD/pgpass, never from a command argument or a report.
& (Join-Path $PSScriptRoot 'Test-BackupBundle.ps1') -BackupDirectory $BackupDirectory | Out-Null
$opsBackup=(Resolve-Path -LiteralPath $BackupDirectory).Path
$opsManifest=Get-Content -LiteralPath (Join-Path $opsBackup 'backup.json') -Raw|ConvertFrom-Json
$opsScratch='hotel_ops_portable_restore_'+[Guid]::NewGuid().ToString('N')
$opsCreated=$false;$opsStarted=[DateTime]::UtcNow;$opsResult=$null
function Invoke-RestoreSql([string]$Sql,[string]$Database){
    $opsOut=& (Join-Path $PgBin 'psql.exe') -w -h $DatabaseHost -p $DatabasePort -U $DatabaseUser -d $Database -v ON_ERROR_STOP=1 -tAc $Sql 2>&1
    if($LASTEXITCODE -ne 0){throw 'Restore validation SQL failed.'};return ($opsOut -join "`n").Trim()
}
try {
    Invoke-RestoreSql ('CREATE DATABASE '+$opsScratch) 'postgres'|Out-Null;$opsCreated=$true
    & (Join-Path $PgBin 'pg_restore.exe') -w -h $DatabaseHost -p $DatabasePort -U $DatabaseUser --exit-on-error --no-owner --no-privileges -d $opsScratch (Join-Path $opsBackup 'database.dump') 2>&1|Out-Null
    if($LASTEXITCODE -ne 0){throw 'Restore into the new scratch database failed.'}
    foreach($opsTable in $opsManifest.counts.psobject.Properties){if($opsTable.Name -notmatch '^[a-z_]+$'){throw 'Invalid table name in backup manifest.'};if([long](Invoke-RestoreSql ('SELECT count(*) FROM '+$opsTable.Name) $opsScratch) -ne [long]$opsTable.Value){throw 'Restored table count differs.'}}
    if((Invoke-RestoreSql 'SELECT count(*) FROM stock_balances WHERE quantity<0' $opsScratch) -ne '0'){throw 'Restored stock integrity failed.'}
    foreach($opsSpec in @(@('material_return_posting_effective(uuid)','Return-Reinstatement-Integrity.sql'),@('cleaning_supply_reversal_effective(uuid)','Supply-Reinstatement-Integrity.sql'),@('material_omitted_reversal_effective(uuid)','Omitted-Reinstatement-Integrity.sql'),@('material_return_single_count_valid(uuid,uuid,text)','Single-Count-Return-Integrity.sql'),@('material_return_counts_ready(uuid)','Counted-Return-Integrity.sql'),@('material_omitted_latest_count(uuid)','Counted-Omitted-Integrity.sql'))){
        if((Invoke-RestoreSql ("SELECT to_regprocedure('"+$opsSpec[0]+"') IS NOT NULL") $opsScratch) -eq 't' -and (Invoke-RestoreSql (Get-Content -LiteralPath (Join-Path $PSScriptRoot $opsSpec[1]) -Raw) $opsScratch) -ne '0'){throw 'Restored correction evidence differs.'}
    }
    if((Invoke-RestoreSql "SELECT EXISTS(SELECT 1 FROM flyway_schema_history WHERE version='90' AND success)" $opsScratch) -eq 't' -and (Invoke-RestoreSql "SELECT EXISTS(SELECT 1 FROM pg_index i JOIN pg_class idx ON idx.oid=i.indexrelid JOIN pg_class t ON t.oid=i.indrelid WHERE idx.relname='supply_restoration_queue' AND t.relname='cleaning_supply_reinstatements' AND i.indisvalid AND i.indisready)" $opsScratch) -ne 't'){throw 'Restored restoration queue index differs.'}
    $opsPhotos=Invoke-RestoreSql "SELECT COALESCE(json_agg(p),'[]'::json)::text FROM (SELECT storage_key,size_bytes,sha256 FROM media_assets UNION ALL SELECT storage_key,size_bytes,sha256 FROM cleaning_check_photos UNION ALL SELECT storage_key,size_bytes,sha256 FROM linen_review_photos UNION ALL SELECT storage_key,size_bytes,sha256 FROM patrol_exception_photos) p" $opsScratch|ConvertFrom-Json
    $opsUploads=[IO.Path]::GetFullPath((Join-Path $opsBackup 'uploads'))
    foreach($opsPhoto in $opsPhotos){$opsPath=[IO.Path]::GetFullPath((Join-Path $opsUploads $opsPhoto.storage_key));if(-not $opsPath.StartsWith($opsUploads+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase) -or -not(Test-Path -LiteralPath $opsPath -PathType Leaf) -or (Get-Item -LiteralPath $opsPath).Length -ne $opsPhoto.size_bytes -or (Get-FileHash -LiteralPath $opsPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $opsPhoto.sha256){throw 'Restored photo reference differs.'}}
    $opsResult=@{schemaVersion=1;success=$true;scope='scratch-database-and-photo-integrity-not-full-service-disaster-recovery';host=$DatabaseHost;port=$DatabasePort;verifiedTables=@($opsManifest.counts.psobject.Properties).Count;verifiedPhotos=@($opsPhotos).Count;elapsedSeconds=([DateTime]::UtcNow-$opsStarted).TotalSeconds;checkedAt=[DateTime]::UtcNow.ToString('o')}
}catch{$opsResult=@{schemaVersion=1;success=$false;error=$_.Exception.Message};throw}finally{
    $opsCleanupError=$false
    if($opsCreated -and $opsScratch -match '^hotel_ops_portable_restore_[a-f0-9]{32}$'){try{Invoke-RestoreSql ('DROP DATABASE '+$opsScratch) 'postgres'|Out-Null}catch{$opsCleanupError=$true;if(-not $opsResult){$opsResult=@{schemaVersion=1}};$opsResult.success=$false;$opsResult.error='Scratch database cleanup failed; inspect the temporary restore database.'}}
    if($opsResult){$opsResult|ConvertTo-Json -Depth 5|Set-Content -LiteralPath $ReportPath -Encoding utf8}
    if($opsCleanupError){throw 'Portable restore scratch cleanup failed.'}
}
$opsResult|ConvertTo-Json -Depth 5
