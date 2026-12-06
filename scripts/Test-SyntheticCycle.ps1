param([ValidateRange(1,20)][int]$Cycles=3,[string]$OutputDirectory)
$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
if(-not $OutputDirectory){$OutputDirectory=Join-Path $opsRoot ('.local/synthetic-cycles/'+(Get-Date -Format 'yyyyMMdd-HHmmss'))}
if(Test-Path -LiteralPath $OutputDirectory){throw 'Choose a new output directory; previous evidence is retained.'}
New-Item -ItemType Directory -Path $OutputDirectory|Out-Null
. (Join-Path $PSScriptRoot 'Use-LocalEnvironment.ps1') -TestDatabase
$opsRuns=[Collections.Generic.List[object]]::new()
for($opsCycle=1;$opsCycle -le $Cycles;$opsCycle++){
    $opsLog=Join-Path $OutputDirectory ("cycle-$opsCycle.log")
    & (Join-Path $opsRoot '.tools/apache-maven-3.9.11/bin/mvn.cmd') -f (Join-Path $opsRoot 'backend/pom.xml') -B '-Dtest=OperationalReadinessIntegrationTest' test *> $opsLog
    $opsPassed=$LASTEXITCODE -eq 0
    $opsRuns.Add(@{cycle=$opsCycle;success=$opsPassed;log=[IO.Path]::GetFileName($opsLog)})
    $opsReport=@{schemaVersion=1;success=($opsPassed -and $opsCycle -eq $Cycles);lastCyclePassed=$opsPassed;scope='repeatable-synthetic-HTTP-database-regression-not-14-day-hotel-operation';completedCycles=$opsCycle;requestedCycles=$Cycles;runs=$opsRuns}
    $opsReport|ConvertTo-Json -Depth 6|Set-Content -LiteralPath (Join-Path $OutputDirectory 'result.json') -Encoding utf8
    if(-not $opsPassed){throw "Synthetic cycle $opsCycle failed; inspect its log."}
    Write-Host "Synthetic cycle $opsCycle/$Cycles passed."
}
