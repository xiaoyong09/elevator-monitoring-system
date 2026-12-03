param([switch]$TestDatabase)
$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
$opsConfig=Get-Content -LiteralPath (Join-Path $opsRoot '.local/development-accounts.json') -Raw | ConvertFrom-Json
$opsDatabase=if($TestDatabase){'hotel_ops_test'}else{'hotel_ops'}
$env:OPS_DB_URL="jdbc:postgresql://127.0.0.1:$($opsConfig.databasePort)/$opsDatabase"
$env:OPS_DB_USER=$opsConfig.databaseUser
$env:OPS_DB_PASSWORD=$opsConfig.databasePassword
$env:OPS_DEMO_PASSWORD=$opsConfig.developmentPassword
$env:OPS_STORAGE=Join-Path $opsRoot '.local/uploads'
$env:SPRING_PROFILES_ACTIVE=if($TestDatabase){'test'}else{'dev'}
$env:OPS_COOKIE_SECURE='false'
$env:JAVA_TOOL_OPTIONS='-Dfile.encoding=UTF-8'
