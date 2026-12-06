param([Parameter(Mandatory)][string]$ReleaseDirectory,[string]$BaseUrl='https://localhost:8443',[string]$StorageDirectory,[string]$BackupDirectory,[string]$ReportPath,[switch]$AllowLoopbackSelfSigned)
$ErrorActionPreference='Stop'
$opsUri=[Uri]$BaseUrl
if(-not $opsUri.IsAbsoluteUri -or $opsUri.Scheme -ne 'https' -or $opsUri.UserInfo -or $opsUri.Query -or $opsUri.Fragment -or $opsUri.AbsolutePath -ne '/'){throw 'Use an HTTPS origin without credentials, path, query or fragment.'}
if($AllowLoopbackSelfSigned -and -not $opsUri.IsLoopback){throw 'Certificate bypass is restricted to a loopback test origin.'}
$opsChecks=[Collections.Generic.List[object]]::new()
try {& (Join-Path $PSScriptRoot 'Test-Release.ps1') -ReleaseDirectory $ReleaseDirectory | Out-Null;$opsChecks.Add(@{name='release-integrity';success=$true})}catch{$opsChecks.Add(@{name='release-integrity';success=$false})}
foreach($opsProbe in @('liveness','readiness')){
    try {$opsOptions=@{Uri=$BaseUrl.TrimEnd('/')+'/actuator/health/'+$opsProbe;TimeoutSec=10;MaximumRedirection=0;NoProxy=$true};if($AllowLoopbackSelfSigned){$opsOptions.SkipCertificateCheck=$true};$opsResponse=Invoke-RestMethod @opsOptions;$opsChecks.Add(@{name=$opsProbe;success=$opsResponse.status -eq 'UP'})}catch{$opsChecks.Add(@{name=$opsProbe;success=$false})}
}
if($StorageDirectory){$opsFull=[IO.Path]::GetFullPath($StorageDirectory);$opsChecks.Add(@{name='private-storage-directory-exists';success=[IO.Path]::IsPathRooted($StorageDirectory) -and (Test-Path -LiteralPath $opsFull -PathType Container)})}
if($BackupDirectory){try{& (Join-Path $PSScriptRoot 'Test-BackupBundle.ps1') -BackupDirectory $BackupDirectory | Out-Null;$opsChecks.Add(@{name='backup-file-integrity';success=$true})}catch{$opsChecks.Add(@{name='backup-file-integrity';success=$false})}}
$opsResult=@{schemaVersion=1;checkedAt=[DateTime]::UtcNow.ToString('o');success=-not @($opsChecks|Where-Object {-not $_.success}).Count;checks=$opsChecks;certificateTrustValidated=-not $AllowLoopbackSelfSigned;scope='technical-preflight-only';stillRequired=@('hotel-approved-origin-and-phone-access','service-supervision-and-alert-receipt','independent-host-disaster-recovery-and-RPO-RTO','real-hotel-roles-data-and-business-acceptance')}
if($ReportPath){$opsResult|ConvertTo-Json -Depth 7|Set-Content -LiteralPath $ReportPath -Encoding utf8}
$opsResult|ConvertTo-Json -Depth 7
if(-not $opsResult.success){throw 'Technical preflight failed; inspect the report.'}
