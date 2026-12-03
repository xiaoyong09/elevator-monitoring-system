$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot 'Bootstrap-Tools.ps1')
. (Join-Path $PSScriptRoot 'Use-LocalEnvironment.ps1') -TestDatabase
& (Join-Path $opsRoot '.tools/apache-maven-3.9.11/bin/mvn.cmd') -f (Join-Path $opsRoot 'backend/pom.xml') -B test
exit $LASTEXITCODE
