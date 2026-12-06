param([string]$Destination)
$ErrorActionPreference='Stop'
$opsRoot=Split-Path -Parent $PSScriptRoot
Push-Location $opsRoot
try {
    $opsCommit=(& git rev-parse HEAD).Trim()
    if($LASTEXITCODE -ne 0){throw 'A committed source baseline is required.'}
    $opsDirty=& git status --porcelain --untracked-files=normal -- .github backend frontend scripts docs README.md .gitignore
    if($opsDirty){throw 'Release inputs contain uncommitted changes. Commit and review them before building.'}
    if(-not $env:OPS_DB_URL){. (Join-Path $PSScriptRoot 'Use-LocalEnvironment.ps1') -TestDatabase}
    if(-not $env:OPS_DB_URL.EndsWith('/hotel_ops_test')){throw 'Release verification requires the isolated hotel_ops_test database.'}
    $env:SPRING_PROFILES_ACTIVE='test'
    if(-not $Destination){$Destination=Join-Path $opsRoot ('.local/releases/'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'-'+$opsCommit.Substring(0,12))}
    $opsDestination=[IO.Path]::GetFullPath($Destination)
    if(Test-Path -LiteralPath $opsDestination){throw 'Release destination already exists; previous artifacts will not be overwritten.'}
    New-Item -ItemType Directory -Path $opsDestination | Out-Null
    # Build committed sources in a separate directory so npm ci cannot touch a running developer server.
    $opsSourceRoot=$opsRoot
    $opsBuildRoot=Join-Path $opsSourceRoot ('.local/builds/'+[Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $opsBuildRoot | Out-Null
    $opsArchive=Join-Path $opsBuildRoot 'source.zip'
    & git archive --format=zip --output=$opsArchive $opsCommit
    if($LASTEXITCODE -ne 0){throw 'Committed source export failed.'}
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($opsArchive,$opsBuildRoot,[Text.Encoding]::UTF8)
    $opsRoot=$opsBuildRoot
    Set-Location $opsRoot
    Push-Location (Join-Path $opsRoot 'frontend')
    try {
        & npm ci *> (Join-Path $opsDestination 'npm-ci.log')
        if($LASTEXITCODE -ne 0){throw 'npm ci failed.'}
        & npm run build *> (Join-Path $opsDestination 'frontend-build.log')
        if($LASTEXITCODE -ne 0){throw 'Frontend build failed.'}
        & npm audit --audit-level=high --json *> (Join-Path $opsDestination 'npm-audit.json')
        if($LASTEXITCODE -ne 0){throw 'Frontend dependency audit failed.'}
    } finally {Pop-Location}
    & (Join-Path $PSScriptRoot 'Bootstrap-Tools.ps1')
    $opsMaven=Join-Path $opsSourceRoot ('.tools/apache-maven-3.9.11/bin/'+$(if($IsWindows){'mvn.cmd'}else{'mvn'}))
    if(-not $IsWindows){& chmod u+x $opsMaven}
    & $opsMaven -B -f backend/pom.xml -Prelease "-Dops.revision=$opsCommit" clean verify *> (Join-Path $opsDestination 'backend-verify.log')
    if($LASTEXITCODE -ne 0){throw 'Backend verification failed; inspect backend-verify.log.'}
    Copy-Item -LiteralPath (Join-Path $opsRoot 'backend/target/operations-0.1.0-SNAPSHOT.jar') -Destination (Join-Path $opsDestination 'operations.jar')
    Copy-Item -LiteralPath (Join-Path $opsRoot 'backend/target/surefire-reports') -Destination (Join-Path $opsDestination 'test-reports') -Recurse
    New-Item -ItemType Directory -Path (Join-Path $opsDestination 'scripts') | Out-Null
    foreach($opsScript in @('Return-Reinstatement-Integrity.sql','Omitted-Reversal-With-Placement-Reinstatements-Integrity.sql','Supply-Reinstatement-Integrity.sql','Test-BackupBundle.ps1','Test-DeploymentReadiness.ps1','Test-PortableRestore.ps1','Pilot-Common.ps1','Initialize-Pilot.ps1','Start-Pilot.ps1','Stop-Pilot.ps1','Backup-Pilot.ps1','Test-PilotRestore.ps1','Test-Release.ps1','Service-Material-Integrity.sql','Return-Followup-Integrity.sql','Counted-Return-Integrity.sql','Single-Count-Return-Integrity.sql','Omitted-Posting-Integrity.sql','Omitted-Reversal-Integrity.sql','Omitted-Reversal-With-Reinstatements-Integrity.sql','Omitted-Reinstatement-Integrity.sql','Counted-Omitted-Integrity.sql')){
        Copy-Item -LiteralPath (Join-Path (Join-Path $opsRoot 'scripts') $opsScript) -Destination (Join-Path $opsDestination 'scripts')
    }
    Copy-Item -LiteralPath (Join-Path $opsRoot 'docs/首店试点部署与恢复手册.md') -Destination (Join-Path $opsDestination 'RUNBOOK.md')
    $opsMigrations=@(Get-ChildItem (Join-Path $opsRoot 'backend/src/main/resources/db/migration') -Filter '*.sql' | Sort-Object Name | ForEach-Object {@{file=$_.Name;sha256=(Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()}})
    $opsTests=@(Get-ChildItem (Join-Path $opsRoot 'backend/target/surefire-reports') -Filter 'TEST-*.xml' | ForEach-Object {[xml]$opsXml=Get-Content $_.FullName -Raw; @{suite=$opsXml.testsuite.name;tests=[int]$opsXml.testsuite.tests;failures=[int]$opsXml.testsuite.failures;errors=[int]$opsXml.testsuite.errors;skipped=[int]$opsXml.testsuite.skipped}})
    if(-not $opsTests.Count -or ($opsTests | Where-Object {$_.failures -or $_.errors -or $_.skipped})){throw 'Release requires executed, passing tests without skips.'}
    $opsFiles=@(Get-ChildItem -LiteralPath $opsDestination -Recurse -File | ForEach-Object {@{path=[IO.Path]::GetRelativePath($opsDestination,$_.FullName).Replace('\','/');sha256=(Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()}})
    $opsManifest=@{schemaVersion=1;sourceCommit=$opsCommit;createdAt=[DateTime]::UtcNow.ToString('o');version='0.1.0-pilot';tests=$opsTests;migrations=$opsMigrations;files=$opsFiles;frontendLockSha256=(Get-FileHash 'frontend/package-lock.json' -Algorithm SHA256).Hash.ToLowerInvariant();java=((& java -version 2>&1 | Select-Object -First 1).ToString());node=(& node --version);ciRun=$env:GITHUB_RUN_ID}
    $opsManifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $opsDestination 'release.json') -Encoding utf8
    & (Join-Path $PSScriptRoot 'Test-Release.ps1') -ReleaseDirectory $opsDestination
    @{directory=$opsDestination;sourceCommit=$opsCommit} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path (Split-Path $opsDestination) 'latest.json') -Encoding utf8
    Write-Host "Verified release: $opsDestination"
} finally {Pop-Location}
