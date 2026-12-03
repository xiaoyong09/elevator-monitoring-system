$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
$opsTools=Join-Path $opsRoot '.tools'
$opsVersion='3.9.11'
$opsMaven=Join-Path $opsTools "apache-maven-$opsVersion/bin/mvn.cmd"
if(Test-Path -LiteralPath $opsMaven){Write-Host 'Project Maven already available.'; return}
New-Item -ItemType Directory -Path $opsTools -Force | Out-Null
$opsArchive=Join-Path $opsTools "apache-maven-$opsVersion-bin.zip"
$opsExpected='03e2d65d4483a3396980629f260e25cac0d8b6f7f2791e4dc20bc83f9514db8d0f05b0479e699a5f34679250c49c8e52e961262ded468a20de0be254d8207076'
Invoke-WebRequest "https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/$opsVersion/apache-maven-$opsVersion-bin.zip" -OutFile $opsArchive
if((Get-FileHash -LiteralPath $opsArchive -Algorithm SHA512).Hash.ToLowerInvariant() -ne $opsExpected){throw 'Maven SHA512 mismatch; extraction refused.'}
Expand-Archive -LiteralPath $opsArchive -DestinationPath $opsTools -Force
Write-Host "Project Maven $opsVersion ready."
