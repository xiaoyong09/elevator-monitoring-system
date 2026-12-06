# Read-only verification of retained synthetic evidence under both supported session zones.
$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
$opsConfig=Get-Content (Join-Path $opsRoot '.local/development-accounts.json') -Raw | ConvertFrom-Json
$opsMajor=(Get-Content (Join-Path $opsRoot '.local/postgres/PG_VERSION') -Raw).Trim()
$opsPsql="C:/Program Files/PostgreSQL/$opsMajor/bin/psql.exe"
$env:PGPASSWORD=$opsConfig.databasePassword
try {
 $opsCount=& $opsPsql -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d hotel_ops -v ON_ERROR_STOP=1 -tAc "SELECT count(DISTINCT single_count_side) FROM material_return_postings WHERE posting_mode='SINGLE_COUNT' AND status='POSTED'"
 if($LASTEXITCODE -ne 0 -or $opsCount.Trim() -ne '2'){throw 'Both retained synthetic single-count directions are required.'}
 foreach($opsZone in @('Asia/Shanghai','UTC')) {
  $opsRestorationSupport=& $opsPsql -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d hotel_ops -tAc "SELECT to_regprocedure('material_omitted_reversal_effective(uuid)') IS NOT NULL"
  if($LASTEXITCODE -ne 0){throw 'Cannot detect effective omitted corrections'}
  $opsReversalIntegrity=if($opsRestorationSupport.Trim() -eq 't'){'Omitted-Reversal-With-Reinstatements-Integrity.sql'}else{'Omitted-Reversal-Integrity.sql'}
  foreach($opsFile in @('Single-Count-Return-Integrity.sql','Counted-Return-Integrity.sql','Return-Followup-Integrity.sql','Counted-Omitted-Integrity.sql',$opsReversalIntegrity,'Omitted-Posting-Integrity.sql')) {
   $opsSql="BEGIN READ ONLY; SET LOCAL TIME ZONE '$opsZone'; $(Get-Content (Join-Path $PSScriptRoot $opsFile) -Raw) COMMIT;"
   $opsResult=& $opsPsql -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d hotel_ops -v ON_ERROR_STOP=1 -qtAc $opsSql
   if($LASTEXITCODE -ne 0 -or $opsResult.Trim() -ne '0'){throw "Integrity failed: $opsFile $opsZone"}
   Write-Host "$opsZone $opsFile : 0 anomalies"
  }
 }
} finally {Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue}
