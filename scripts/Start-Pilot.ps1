param([string]$ReleaseDirectory)
. (Join-Path $PSScriptRoot 'Pilot-Common.ps1')
$opsConfig=Get-PilotConfiguration
if(Get-PilotProcess){throw 'Pilot is already running.'}
$opsRelease=Get-PilotRelease $ReleaseDirectory
if(Get-NetTCPConnection -State Listen -LocalPort $opsConfig.httpsPort -ErrorAction SilentlyContinue){throw 'Pilot HTTPS port is occupied.'}
Set-PilotEnvironment $opsConfig
$env:SPRING_PROFILES_ACTIVE='pilot'
$opsJar=Join-Path $opsRelease 'operations.jar'
$opsProcess=Start-Process -FilePath (Get-Command java).Source -ArgumentList @('-jar',('"'+$opsJar+'"')) -WorkingDirectory $opsPilotDirectory -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $opsPilotDirectory 'console.log') -RedirectStandardError (Join-Path $opsPilotDirectory 'console-error.log')
$opsCim=Get-CimInstance Win32_Process -Filter "ProcessId=$($opsProcess.Id)"
@{pid=$opsProcess.Id;jar=$opsJar;createdAt=$opsCim.CreationDate.ToUniversalTime().ToString('o');releaseDirectory=$opsRelease} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $opsPilotDirectory 'process.json') -Encoding utf8
$opsDeadline=[DateTime]::UtcNow.AddSeconds(45)
do {
    if($opsProcess.HasExited){throw 'Pilot exited; inspect .local/pilot/runtime/application.log.'}
    try {
        $opsResponse=Invoke-WebRequest "https://127.0.0.1:$($opsConfig.httpsPort)/actuator/health/readiness" -SkipCertificateCheck -NoProxy -TimeoutSec 2
        $opsHealthText=if($opsResponse.Content -is [byte[]]){[Text.Encoding]::UTF8.GetString($opsResponse.Content)}else{[string]$opsResponse.Content}
        $opsHealth=$opsHealthText | ConvertFrom-Json
        if($opsHealth.status -eq 'UP'){Write-Host "Pilot ready at https://localhost:$($opsConfig.httpsPort) (PID $($opsProcess.Id)).";return}
    }catch{$opsLastHealthError=$_.Exception.Message}
    Start-Sleep -Milliseconds 500
}while([DateTime]::UtcNow -lt $opsDeadline)
throw "Pilot startup readiness timed out: $opsLastHealthError; inspect logs before retrying."
