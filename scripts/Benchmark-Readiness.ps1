param([string]$ReportPath)
$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
if(-not $ReportPath){$ReportPath=Join-Path $opsRoot '.local/readiness-capacity-benchmark.json'}
$opsReport=[IO.Path]::GetFullPath($ReportPath)
. (Join-Path $PSScriptRoot 'Use-LocalEnvironment.ps1') -TestDatabase
& (Join-Path $opsRoot '.tools/apache-maven-3.9.11/bin/mvn.cmd') -f (Join-Path $opsRoot 'backend/pom.xml') -B '-Dtest=ReadinessCapacityBenchmark' "-Dops.benchmark.report=$opsReport" test
if($LASTEXITCODE -ne 0){throw 'Capacity scenario failed; retain logs and inspect the benchmark report.'}
$opsResult=Get-Content -LiteralPath $opsReport -Raw|ConvertFrom-Json
if(-not $opsResult.success -or -not $opsResult.queries.targetMet -or -not $opsResult.taskWrites.targetMet){throw 'Measured capacity reference did not meet its stated targets; inspect the report.'}
Write-Host "Isolated capacity reference passed: $opsReport"
