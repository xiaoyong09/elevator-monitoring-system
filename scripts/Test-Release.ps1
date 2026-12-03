param([Parameter(Mandatory)][string]$ReleaseDirectory)
$ErrorActionPreference='Stop'
$opsDirectory=(Resolve-Path -LiteralPath $ReleaseDirectory).Path
$opsManifest=Get-Content -LiteralPath (Join-Path $opsDirectory 'release.json') -Raw | ConvertFrom-Json
if($opsManifest.schemaVersion -ne 1 -or $opsManifest.sourceCommit -notmatch '^[0-9a-f]{40}$' -or -not $opsManifest.files.Count){throw 'Invalid release manifest.'}
foreach($opsFile in $opsManifest.files){
    $opsPath=[IO.Path]::GetFullPath((Join-Path $opsDirectory $opsFile.path))
    if(-not $opsPath.StartsWith($opsDirectory+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)){throw 'Release manifest path escapes the package.'}
    if(-not(Test-Path -LiteralPath $opsPath -PathType Leaf) -or (Get-FileHash -LiteralPath $opsPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $opsFile.sha256){throw "Release file missing or changed: $($opsFile.path)"}
}
if(-not($opsManifest.files | Where-Object {$_.path -eq 'operations.jar'})){throw 'Release manifest does not include the application.'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$opsJar=[IO.Compression.ZipFile]::OpenRead((Join-Path $opsDirectory 'operations.jar'))
try {
    foreach($opsEntry in @('BOOT-INF/classes/static/index.html','BOOT-INF/classes/application-pilot.yml','BOOT-INF/classes/application-bootstrap.yml')){
        if(-not $opsJar.GetEntry($opsEntry)){throw "Required packaged resource missing: $opsEntry"}
    }
    foreach($opsMigration in $opsManifest.migrations){
        $opsEntry=$opsJar.GetEntry('BOOT-INF/classes/db/migration/'+$opsMigration.file)
        if(-not $opsEntry){throw 'Packaged migration is missing.'}
        $opsStream=$opsEntry.Open();$opsHasher=[Security.Cryptography.SHA256]::Create()
        try{$opsHash=[Convert]::ToHexString($opsHasher.ComputeHash($opsStream)).ToLowerInvariant()}finally{$opsStream.Dispose();$opsHasher.Dispose()}
        if($opsHash -ne $opsMigration.sha256){throw 'Packaged migration does not match the manifest.'}
    }
} finally {$opsJar.Dispose()}
Write-Host "Release hashes and packaged resources verified: $($opsManifest.sourceCommit)"
