. (Join-Path $PSScriptRoot 'Pilot-Common.ps1')
$opsProcess=Get-PilotProcess
if($opsProcess){Stop-Process -Id $opsProcess.ProcessId;Wait-Process -Id $opsProcess.ProcessId -Timeout 15 -ErrorAction SilentlyContinue;Write-Host 'Pilot stopped; its PostgreSQL cluster remains running.'}
else {Write-Host 'Pilot is not running.'}
