param([string]$ReleaseDirectory,[int]$DatabasePort=56449,[int]$HttpsPort=8443,[string]$TenantName='首店试点组织（待实施核对）',[string]$StoreName='首店试点门店（空白）',[string]$StoreCode='PILOT-01',[int]$RoomCount=1,[string]$Administrator='pilot.admin')
. (Join-Path $PSScriptRoot 'Pilot-Common.ps1')
if(-not $IsWindows){throw 'This local pilot launcher requires Windows and PostgreSQL 17/18 binaries.'}
$opsRelease=Get-PilotRelease $ReleaseDirectory
if(Get-PilotProcess){throw 'Stop the pilot before initialization or migration.'}
if($DatabasePort -eq 56439 -or $DatabasePort -lt 1024 -or $DatabasePort -gt 65535 -or $HttpsPort -lt 1024 -or $HttpsPort -gt 65535 -or $DatabasePort -eq $HttpsPort){throw 'Use separate valid pilot ports.'}
New-Item -ItemType Directory -Path $opsPilotDirectory -Force | Out-Null
$opsIdentity=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $opsPilotDirectory /inheritance:r /grant:r "*$($opsIdentity):(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' *> (Join-Path $opsPilotDirectory 'permissions.log')
if($LASTEXITCODE -ne 0){throw 'Could not protect the local pilot credentials directory.'}
$opsConfigPath=Join-Path $opsPilotDirectory 'configuration.json'
if(Test-Path -LiteralPath $opsConfigPath){
    $opsConfig=Get-PilotConfiguration
    if($opsConfig.databasePort -ne $DatabasePort -or $opsConfig.httpsPort -ne $HttpsPort){throw 'Existing pilot ports differ; configuration will not be silently changed.'}
    if($opsConfig.tenantName -ne $TenantName -or $opsConfig.storeName -ne $StoreName -or $opsConfig.storeCode -ne $StoreCode -or $opsConfig.roomCount -ne $RoomCount -or $opsConfig.administrator -ne $Administrator){throw 'Existing initialization identity differs; configuration will not be overwritten.'}
} else {
    $opsPgBin=@('C:/Program Files/PostgreSQL/18/bin','C:/Program Files/PostgreSQL/17/bin') | Where-Object {Test-Path (Join-Path $_ 'initdb.exe')} | Select-Object -First 1
    if(-not $opsPgBin){throw 'PostgreSQL 17/18 binaries are required.'}
    if(Get-NetTCPConnection -State Listen -LocalPort $DatabasePort -ErrorAction SilentlyContinue){throw 'Pilot database port is occupied; no existing database will be used.'}
    $opsConfig=[pscustomobject]@{databasePort=$DatabasePort;httpsPort=$HttpsPort;databaseName='hotel_ops_pilot';pgBin=$opsPgBin;ownerPassword='Owner_'+[Guid]::NewGuid().ToString('N');databasePassword='App_'+[Guid]::NewGuid().ToString('N');temporaryPassword='Initial_'+[Guid]::NewGuid().ToString('N');tlsPassword='Tls_'+[Guid]::NewGuid().ToString('N');tenantName=$TenantName;storeName=$StoreName;storeCode=$StoreCode;roomCount=$RoomCount;administrator=$Administrator;releaseDirectory=$opsRelease}
    $opsConfig | ConvertTo-Json | Set-Content -LiteralPath $opsConfigPath -Encoding utf8
}
foreach($opsDirectory in @('uploads','runtime')){New-Item -ItemType Directory -Path (Join-Path $opsPilotDirectory $opsDirectory) -Force | Out-Null}
$opsData=Join-Path $opsPilotDirectory 'postgres'
if(-not(Test-Path -LiteralPath (Join-Path $opsData 'PG_VERSION'))){
    $opsPasswordFile=Join-Path $opsPilotDirectory 'init-password.tmp'
    try {
        Set-Content -LiteralPath $opsPasswordFile -Value $opsConfig.ownerPassword -Encoding ascii
        & (Join-Path $opsConfig.pgBin 'initdb.exe') -D $opsData -U hotel_ops_owner -A scram-sha-256 --encoding=UTF8 --locale=C --pwfile=$opsPasswordFile *> (Join-Path $opsPilotDirectory 'initdb.log')
        if($LASTEXITCODE -ne 0){throw 'Pilot initdb failed.'}
    } finally {Remove-Item -LiteralPath $opsPasswordFile -ErrorAction SilentlyContinue}
}
$opsMajor=(Get-Content (Join-Path $opsData 'PG_VERSION') -Raw).Trim()
if(-not $opsConfig.pgBin.Replace('\','/').Contains('/'+$opsMajor+'/bin')){throw 'Pilot PostgreSQL major version does not match its binaries.'}
& (Join-Path $opsConfig.pgBin 'pg_ctl.exe') -D $opsData status *> $null
if($LASTEXITCODE -ne 0){
    $opsArguments='-D "'+$opsData+'" -l "'+(Join-Path $opsPilotDirectory 'postgres.log')+'" -o "-p '+$DatabasePort+' -h 127.0.0.1" -w start'
    $opsStart=Start-Process -FilePath (Join-Path $opsConfig.pgBin 'pg_ctl.exe') -ArgumentList $opsArguments -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $opsPilotDirectory 'pg-start.out.log') -RedirectStandardError (Join-Path $opsPilotDirectory 'pg-start.err.log')
    if(-not $opsStart.WaitForExit(30000) -or $opsStart.ExitCode -ne 0){throw 'Pilot PostgreSQL failed to start.'}
}
if((Invoke-PilotSql $opsConfig "SELECT 1 FROM pg_database WHERE datname='hotel_ops_pilot'" 'postgres') -ne '1'){Invoke-PilotSql $opsConfig 'CREATE DATABASE hotel_ops_pilot' 'postgres' | Out-Null}
Set-PilotEnvironment $opsConfig -Owner
$env:SPRING_PROFILES_ACTIVE='bootstrap'
$env:OPS_INITIAL_TENANT=$TenantName;$env:OPS_INITIAL_STORE=$StoreName;$env:OPS_INITIAL_STORE_CODE=$StoreCode;$env:OPS_INITIAL_ROOMS=[string]$RoomCount
$env:OPS_INITIAL_USERNAME=$Administrator;$env:OPS_INITIAL_DISPLAY_NAME='首店组织管理员';$env:OPS_INITIAL_PASSWORD=$opsConfig.temporaryPassword
try {
    & java -jar (Join-Path $opsRelease 'operations.jar') *> (Join-Path $opsPilotDirectory 'bootstrap.log')
    if($LASTEXITCODE -ne 0){throw 'Initial installation or migration failed; inspect .local/pilot/bootstrap.log.'}
} finally {Get-ChildItem Env:OPS_INITIAL_* | Remove-Item}
$opsRoleExists=Invoke-PilotSql $opsConfig "SELECT 1 FROM pg_roles WHERE rolname='hotel_ops_app'" 'postgres'
if($opsRoleExists -ne '1'){Invoke-PilotSql $opsConfig ("CREATE ROLE hotel_ops_app LOGIN PASSWORD '"+$opsConfig.databasePassword+"'") 'postgres' | Out-Null}
$opsGrants=@'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE hotel_ops_pilot TO hotel_ops_app;
GRANT USAGE ON SCHEMA public TO hotel_ops_app;
DO $$ DECLARE t record; BEGIN
 FOR t IN SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('flyway_schema_history','installation_bootstrap') LOOP
  EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON TABLE public.%I TO hotel_ops_app',t.tablename);
 END LOOP;
 FOR t IN SELECT viewname FROM pg_views WHERE schemaname='public' LOOP
  EXECUTE format('GRANT SELECT ON TABLE public.%I TO hotel_ops_app',t.viewname);
 END LOOP;
END $$;
GRANT SELECT ON flyway_schema_history,installation_bootstrap TO hotel_ops_app;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO hotel_ops_app;
'@
Invoke-PilotSql $opsConfig $opsGrants | Out-Null
if(-not(Test-Path -LiteralPath (Join-Path $opsPilotDirectory 'localhost.p12'))){
    & keytool -genkeypair -alias hotel-pilot -keyalg RSA -keysize 3072 -storetype PKCS12 -keystore (Join-Path $opsPilotDirectory 'localhost.p12') -storepass:env OPS_TLS_PASSWORD -validity 365 -ext 'SAN=dns:localhost,ip:127.0.0.1' -dname 'CN=localhost' *> (Join-Path $opsPilotDirectory 'certificate.log')
    if($LASTEXITCODE -ne 0){throw 'Local HTTPS certificate generation failed.'}
}
$opsConfig.releaseDirectory=$opsRelease
$opsConfig | ConvertTo-Json | Set-Content -LiteralPath $opsConfigPath -Encoding utf8
Write-Host "Isolated empty pilot initialized: https://localhost:$HttpsPort; database 127.0.0.1:$DatabasePort."
Write-Host 'Local certificate is for loopback testing. Use a trusted certificate and approved hostname for hotel deployment.'
Write-Host 'Initial credentials are stored only in .local/pilot/configuration.json; first login requires a password change.'
