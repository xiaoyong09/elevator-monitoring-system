$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
$opsFixture=Join-Path $opsRoot ('.local/readiness-tool-tests/'+[Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $opsFixture|Out-Null
$opsDump=Join-Path $opsFixture 'database.dump';[IO.File]::WriteAllText($opsDump,'synthetic test bytes, not a database')
$opsManifest=@{schemaVersion=1;applicationStopped=$true;files=@(@{path='database.dump';bytes=(Get-Item $opsDump).Length;sha256=(Get-FileHash $opsDump -Algorithm SHA256).Hash.ToLowerInvariant()})}
function Save-Fixture {$opsManifest|ConvertTo-Json -Depth 5|Set-Content -LiteralPath (Join-Path $opsFixture 'backup.json') -Encoding utf8}
function Must-Reject([scriptblock]$Action){$opsRejected=$false;try{& $Action|Out-Null}catch{$opsRejected=$true};if(-not $opsRejected){throw 'Expected invalid input to be rejected.'}}
Save-Fixture
& (Join-Path $PSScriptRoot 'Test-BackupBundle.ps1') -BackupDirectory $opsFixture|Out-Null
[IO.File]::AppendAllText($opsDump,'tampered');Must-Reject {& (Join-Path $PSScriptRoot 'Test-BackupBundle.ps1') -BackupDirectory $opsFixture}
$opsManifest.files[0].path='../outside';Save-Fixture;Must-Reject {& (Join-Path $PSScriptRoot 'Test-BackupBundle.ps1') -BackupDirectory $opsFixture}
$opsManifest.files[0].path=$opsDump;Save-Fixture;Must-Reject {& (Join-Path $PSScriptRoot 'Test-BackupBundle.ps1') -BackupDirectory $opsFixture}
[IO.File]::WriteAllText($opsDump,'synthetic test bytes, not a database')
$opsManifest.files[0].path='database.dump';$opsManifest.files+=@{path='database.dump';bytes=0;sha256='0'*64};Save-Fixture;Must-Reject {& (Join-Path $PSScriptRoot 'Test-BackupBundle.ps1') -BackupDirectory $opsFixture}
Must-Reject {& (Join-Path $PSScriptRoot 'Test-DeploymentReadiness.ps1') -ReleaseDirectory $opsFixture -BaseUrl 'https://example.com' -AllowLoopbackSelfSigned}
Must-Reject {& (Join-Path $PSScriptRoot 'Test-DeploymentReadiness.ps1') -ReleaseDirectory $opsFixture -BaseUrl 'https://localhost?token=secret'}
@{success=$true;checks=7;scope='synthetic-file-and-origin-validation'}|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $opsFixture 'result.json') -Encoding utf8
Write-Host "7 readiness tool checks passed: $opsFixture"
