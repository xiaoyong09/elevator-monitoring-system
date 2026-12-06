# Read-only verification of retained synthetic evidence under both supported session zones.
$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
$opsConfig=Get-Content (Join-Path $opsRoot '.local/development-accounts.json') -Raw | ConvertFrom-Json
$opsMajor=(Get-Content (Join-Path $opsRoot '.local/postgres/PG_VERSION') -Raw).Trim()
$opsPsql="C:/Program Files/PostgreSQL/$opsMajor/bin/psql.exe"
$env:PGPASSWORD=$opsConfig.databasePassword
try {
 $opsCount=& $opsPsql -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d hotel_ops -v ON_ERROR_STOP=1 -tAc "SELECT count(DISTINCT (absorbed_count_id IS NULL)) FROM material_omitted_reinstatements WHERE status='APPROVED'"
 if($LASTEXITCODE -ne 0 -or $opsCount.Trim() -ne '2'){throw 'Both direct and count-linked retained restoration facts are required.'}
 foreach($opsZone in @('Asia/Shanghai','UTC')) {
  foreach($opsFile in @('Omitted-Reinstatement-Integrity.sql','Omitted-Reversal-With-Reinstatements-Integrity.sql','Omitted-Posting-Integrity.sql','Counted-Omitted-Integrity.sql','Single-Count-Return-Integrity.sql','Counted-Return-Integrity.sql','Return-Followup-Integrity.sql','Service-Material-Integrity.sql')) {
   $opsSql="BEGIN READ ONLY; SET LOCAL TIME ZONE '$opsZone'; $(Get-Content (Join-Path $PSScriptRoot $opsFile) -Raw) COMMIT;"
   $opsResult=& $opsPsql -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d hotel_ops -v ON_ERROR_STOP=1 -qtAc $opsSql
   if($LASTEXITCODE -ne 0 -or $opsResult.Trim() -ne '0'){throw "Integrity failed: $opsFile $opsZone"}
   Write-Host "$opsZone $opsFile : 0 anomalies"
  }
 }
} finally {Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue}
