param([Parameter(Mandatory)][string]$BackupDirectory,[string]$ReportPath)
$ErrorActionPreference='Stop'
$opsStarted=[DateTime]::UtcNow
$opsBackup=(Resolve-Path -LiteralPath $BackupDirectory).Path
$opsChecks=[Collections.Generic.List[object]]::new()
try {
    $opsManifest=Get-Content -LiteralPath (Join-Path $opsBackup 'backup.json') -Raw | ConvertFrom-Json
    if($opsManifest.schemaVersion -ne 1 -or -not $opsManifest.applicationStopped -or -not $opsManifest.files.Count){throw 'A completed, stopped-write backup manifest is required.'}
    $opsSeen=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach($opsFile in $opsManifest.files){
        if([string]::IsNullOrWhiteSpace($opsFile.path) -or [IO.Path]::IsPathRooted($opsFile.path) -or $opsFile.path.Contains(':') -or -not $opsSeen.Add($opsFile.path.Replace('\','/'))){throw 'Backup paths must be relative and unique.'}
        $opsPath=[IO.Path]::GetFullPath((Join-Path $opsBackup $opsFile.path))
        if(-not $opsPath.StartsWith($opsBackup+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)){throw 'Backup path escapes the bundle.'}
        $opsItem=Get-Item -LiteralPath $opsPath -Force
        $opsParent=$opsItem
        while($opsParent -and $opsParent.FullName -ne $opsBackup){if($opsParent.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Backup symbolic links or junctions are not permitted.'};$opsParent=$opsParent.Parent;if(-not $opsParent -and $opsItem -is [IO.FileInfo]){$opsParent=$opsItem.Directory;$opsItem=$opsParent}}
        $opsActual=Get-Item -LiteralPath $opsPath
        if($opsActual.PSIsContainer -or $opsActual.Length -ne [long]$opsFile.bytes -or $opsFile.sha256 -notmatch '^[a-f0-9]{64}$' -or (Get-FileHash -LiteralPath $opsPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $opsFile.sha256){throw 'Backup file bytes or hash differ from the manifest.'}
    }
    if(-not $opsSeen.Contains('database.dump') -or (Get-Item -LiteralPath (Join-Path $opsBackup 'database.dump')).Length -eq 0){throw 'Backup database dump is missing or empty.'}
    $opsChecks.Add(@{name='manifest-and-all-listed-files';success=$true;files=$opsManifest.files.Count})
    $opsResult=@{schemaVersion=1;success=$true;scope='offline-bundle-integrity-not-database-restore';checkedAt=[DateTime]::UtcNow.ToString('o');elapsedSeconds=([DateTime]::UtcNow-$opsStarted).TotalSeconds;checks=$opsChecks}
}catch{$opsResult=@{schemaVersion=1;success=$false;scope='offline-bundle-integrity-not-database-restore';error=$_.Exception.Message};if($ReportPath){$opsResult|ConvertTo-Json -Depth 6|Set-Content -LiteralPath $ReportPath -Encoding utf8};throw}
if($ReportPath){$opsResult|ConvertTo-Json -Depth 6|Set-Content -LiteralPath $ReportPath -Encoding utf8}
$opsResult|ConvertTo-Json -Depth 6
