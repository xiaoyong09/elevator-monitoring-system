$ErrorActionPreference='Stop'
$opsPilotRoot=Split-Path -Parent $PSScriptRoot
$opsPilotDirectory=Join-Path $opsPilotRoot '.local/pilot'

function Get-PilotConfiguration {
    $opsPath=Join-Path $opsPilotDirectory 'configuration.json'
    if(-not(Test-Path -LiteralPath $opsPath)){throw 'Run Initialize-Pilot.ps1 first.'}
    $opsConfig=Get-Content -LiteralPath $opsPath -Raw | ConvertFrom-Json
    if($opsConfig.databaseName -ne 'hotel_ops_pilot' -or $opsConfig.databasePort -eq 56439){throw 'Pilot isolation configuration is invalid.'}
    return $opsConfig
}
function Get-PilotRelease([string]$Directory){
    if(-not $Directory){
        if(Test-Path -LiteralPath (Join-Path $opsPilotRoot 'release.json')){$Directory=$opsPilotRoot}
        elseif(Test-Path -LiteralPath (Join-Path $opsPilotDirectory 'configuration.json')){$Directory=(Get-PilotConfiguration).releaseDirectory}
        else {$Directory=(Get-Content (Join-Path $opsPilotRoot '.local/releases/latest.json') -Raw | ConvertFrom-Json).directory}
    }
    & (Join-Path $PSScriptRoot 'Test-Release.ps1') -ReleaseDirectory $Directory | Out-Host
    return (Resolve-Path -LiteralPath $Directory).Path
}
function Set-PilotEnvironment($Configuration,[switch]$Owner){
    $env:OPS_DB_URL="jdbc:postgresql://127.0.0.1:$($Configuration.databasePort)/$($Configuration.databaseName)"
    $env:OPS_DB_USER=if($Owner){'hotel_ops_owner'}else{'hotel_ops_app'}
    $env:OPS_DB_PASSWORD=if($Owner){$Configuration.ownerPassword}else{$Configuration.databasePassword}
    $env:OPS_STORAGE=Join-Path $opsPilotDirectory 'uploads'
    $env:OPS_RUNTIME_DIRECTORY=Join-Path $opsPilotDirectory 'runtime'
    $env:OPS_TLS_KEYSTORE='file:'+(Join-Path $opsPilotDirectory 'localhost.p12').Replace('\','/')
    $env:OPS_TLS_PASSWORD=$Configuration.tlsPassword
    $env:OPS_PORT=[string]$Configuration.httpsPort
    $env:OPS_BIND_ADDRESS='127.0.0.1'
    $env:OPS_COOKIE_SECURE='true'
    $env:OPS_DEMO_PASSWORD=''
    $env:SPRING_FLYWAY_ENABLED=if($Owner){'true'}else{'false'}
    $env:JAVA_TOOL_OPTIONS='-Dfile.encoding=UTF-8'
}
function Get-PilotProcess {
    $opsPidPath=Join-Path $opsPilotDirectory 'process.json'
    if(-not(Test-Path -LiteralPath $opsPidPath)){return $null}
    $opsSaved=Get-Content -LiteralPath $opsPidPath -Raw | ConvertFrom-Json
    $opsProcess=Get-CimInstance Win32_Process -Filter "ProcessId=$([int]$opsSaved.pid)" -ErrorAction SilentlyContinue
    if(-not $opsProcess){return $null}
    if($opsProcess.Name -notmatch '^java(w)?\.exe$' -or -not $opsProcess.CommandLine.Contains($opsSaved.jar) -or $opsProcess.CreationDate.ToUniversalTime().Ticks -ne ([DateTime]$opsSaved.createdAt).ToUniversalTime().Ticks){throw 'Saved pilot PID belongs to a different process; refusing to control it.'}
    return $opsProcess
}
function Invoke-PilotSql($Configuration,[string]$Sql,[string]$Database='hotel_ops_pilot'){
    $env:PGPASSWORD=$Configuration.ownerPassword
    try {
        $opsResult=& (Join-Path $Configuration.pgBin 'psql.exe') -w -h 127.0.0.1 -p $Configuration.databasePort -U hotel_ops_owner -d $Database -v ON_ERROR_STOP=1 -tAc $Sql
        if($LASTEXITCODE -ne 0){throw 'Pilot database operation failed.'}
        return $opsResult
    } finally {Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue}
}
