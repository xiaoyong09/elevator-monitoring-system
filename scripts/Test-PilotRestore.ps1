param([string]$BackupDirectory)
. (Join-Path $PSScriptRoot 'Pilot-Common.ps1')
$opsConfig=Get-PilotConfiguration
if(-not $BackupDirectory){$BackupDirectory=(Get-ChildItem (Join-Path $opsPilotDirectory 'backups') -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName}
if(-not $BackupDirectory){throw 'A completed pilot backup is required.'}
$opsBackup=(Resolve-Path -LiteralPath $BackupDirectory).Path
$opsManifest=Get-Content (Join-Path $opsBackup 'backup.json') -Raw | ConvertFrom-Json
if($opsManifest.schemaVersion -ne 1 -or -not $opsManifest.applicationStopped -or -not($opsManifest.files | Where-Object {$_.path -eq 'database.dump'})){throw 'Invalid or incomplete backup manifest.'}
foreach($opsFile in $opsManifest.files){
    $opsPath=[IO.Path]::GetFullPath((Join-Path $opsBackup $opsFile.path))
    if(-not $opsPath.StartsWith($opsBackup+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)){throw 'Backup path escapes its directory.'}
    if(-not(Test-Path -LiteralPath $opsPath -PathType Leaf) -or (Get-Item -LiteralPath $opsPath).Length -ne $opsFile.bytes -or (Get-FileHash -LiteralPath $opsPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $opsFile.sha256){throw 'Backup file is missing or changed.'}
}
$opsScratch='hotel_ops_pilot_restore_'+[Guid]::NewGuid().ToString('N')
$opsStarted=[DateTime]::UtcNow
$opsCreated=$false
try {
    Invoke-PilotSql $opsConfig ('CREATE DATABASE '+$opsScratch) 'postgres' | Out-Null
    $opsCreated=$true
    $env:PGPASSWORD=$opsConfig.ownerPassword
    & (Join-Path $opsConfig.pgBin 'pg_restore.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U hotel_ops_owner --exit-on-error --no-owner -d $opsScratch (Join-Path $opsBackup 'database.dump')
    if($LASTEXITCODE -ne 0){throw 'Pilot scratch restore failed.'}
    foreach($opsTable in $opsManifest.counts.psobject.Properties){
        if($opsTable.Name -notmatch '^[a-z_]+$'){throw 'Invalid backup table name.'}
        $opsCount=[long](Invoke-PilotSql $opsConfig ('SELECT count(*) FROM '+$opsTable.Name) $opsScratch)
        if($opsCount -ne [long]$opsTable.Value){throw "Restored table count mismatch: $($opsTable.Name)"}
    }
    $opsProblems=Invoke-PilotSql $opsConfig "SELECT (SELECT count(*) FROM stock_balances WHERE quantity<0)+(SELECT count(*) FROM findings f LEFT JOIN tasks t ON t.tenant_id=f.tenant_id AND t.property_id=f.property_id AND t.id=f.task_id WHERE t.id IS NULL)+(SELECT count(*) FROM installation_bootstrap b LEFT JOIN tenant_administrators a ON a.tenant_id=b.tenant_id AND a.user_id=b.admin_id WHERE a.user_id IS NULL)" $opsScratch
    if($opsProblems.Trim() -ne '0'){throw 'Restored stock, task or initial identity integrity failed.'}
    if($opsManifest.counts.psobject.Properties.Name -contains 'cleaning_receptions'){
        $opsReceptionProblems=Invoke-PilotSql $opsConfig "SELECT count(*) FROM cleaning_receptions r JOIN cleaning_jobs j ON j.task_id=r.task_id LEFT JOIN cleaning_receptions p ON p.id=r.previous_id WHERE (r.source_snapshot->>'taskId')::uuid IS DISTINCT FROM r.task_id OR (r.source_snapshot->>'round')::integer IS DISTINCT FROM r.round_number OR j.acceptance_snapshot IS NULL OR (r.previous_id IS NOT NULL AND p.task_id IS DISTINCT FROM r.task_id) OR NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=r.id AND a.action='CLEANING_RECEPTION_RECORDED')" $opsScratch
        if($opsReceptionProblems.Trim() -ne '0'){throw 'Restored manual reception sources, predecessor chain or audit facts differ.'}
    }
    $opsOutcomeGuard=Invoke-PilotSql $opsConfig "SELECT EXISTS(SELECT 1 FROM flyway_schema_history WHERE version='70' AND success)" $opsScratch
    if($opsOutcomeGuard.Trim() -eq 't'){
        $opsOutcomeProblems=Invoke-PilotSql $opsConfig "SELECT count(*) FROM inspections i CROSS JOIN LATERAL jsonb_array_elements(i.results) r WHERE r->>'outcome' IN ('NOT_CHECKABLE','NOT_APPLICABLE') AND (i.status='ACCEPTED' OR i.patrol_item_id IS NOT NULL OR length(btrim(coalesce(r->>'reason','')))=0 OR (r->>'passed')::boolean IS DISTINCT FROM false)" $opsScratch
        if($opsOutcomeProblems.Trim() -ne '0'){throw 'Restored unperformed inspection outcomes were incorrectly accepted or lost their reasons.'}
    }
    $opsCommandProblems=Invoke-PilotSql $opsConfig "SELECT count(*) FROM idempotency_records c WHERE (c.state='CANCELLED' AND (c.response IS NOT NULL OR c.cancelled_at IS NULL)) OR (c.operation='INSPECTION_SUBMIT' AND c.response IS NOT NULL AND NOT EXISTS(SELECT 1 FROM inspections i WHERE i.tenant_id=c.tenant_id AND i.property_id=c.property_id AND i.id::text=c.response->>'id' AND i.inspector_id=c.actor_id)) OR (c.operation LIKE 'INSPECTION_REVIEW_%' AND c.response IS NOT NULL AND NOT EXISTS(SELECT 1 FROM inspections i WHERE i.tenant_id=c.tenant_id AND i.property_id=c.property_id AND c.operation='INSPECTION_REVIEW_'||i.id::text AND i.id::text=c.response->>'id' AND i.reviewed_by=c.actor_id AND i.status='ACCEPTED'))" $opsScratch
    if($opsCommandProblems.Trim() -ne '0'){throw 'Restored inspection receipts or cancellation markers differ from the original facts.'}
    if($opsManifest.counts.psobject.Properties.Name -contains 'material_correction_cases'){
        $opsServiceProblems=Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot 'Service-Material-Integrity.sql') -Raw) $opsScratch
        if($opsServiceProblems.Trim() -ne '0'){throw 'Restored service exceptions, counted supply corrections or shadow facts differ.'}
        Write-Host 'Service exceptions, counted corrections without double credit, supply receipts and shadow-only facts verified.'
    }
    if($opsManifest.counts.psobject.Properties.Name -contains 'material_return_postings'){
        $opsReturnFollowup=Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot 'Return-Followup-Integrity.sql') -Raw) $opsScratch
        if($opsReturnFollowup.Trim() -ne '0'){throw 'Restored return postings or service contact history differ.'}
        Write-Host 'Original-return postings, effective return limits, service contact and reassignment history verified.'
        if((Invoke-PilotSql $opsConfig "SELECT to_regprocedure('material_return_single_count_valid(uuid,uuid,text)') IS NOT NULL" $opsScratch).Trim() -eq 't'){
            $opsSingleReturn=Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot 'Single-Count-Return-Integrity.sql') -Raw) $opsScratch
            if($opsSingleReturn.Trim() -ne '0'){throw 'Restored single-count return correction evidence differs.'}
            Write-Host 'Single-count return correction retains the counted endpoint and exact other-endpoint adjustment.'
        }
        if((Invoke-PilotSql $opsConfig "SELECT to_regprocedure('material_return_counts_ready(uuid)') IS NOT NULL" $opsScratch).Trim() -eq 't'){
            $opsCountedReturn=Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot 'Counted-Return-Integrity.sql') -Raw) $opsScratch
            if($opsCountedReturn.Trim() -ne '0'){throw 'Restored two-sided counted return evidence differs.'}
            Write-Host 'Two-sided count-linked return facts verified without duplicate stock adjustments.'
        }
    }
    if($opsManifest.counts.psobject.Properties.Name -contains 'material_omitted_postings'){
        $opsOmittedProblems=Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot 'Omitted-Posting-Integrity.sql') -Raw) $opsScratch
        if($opsOmittedProblems.Trim() -ne '0'){throw 'Restored omitted stock postings, shortage or immutable audit differ.'}
        Write-Host 'Verified omitted placements retain exact stock and shortage linkage without rewriting original receipts.'
        if((Invoke-PilotSql $opsConfig "SELECT to_regprocedure('material_omitted_latest_count(uuid)') IS NOT NULL" $opsScratch).Trim() -eq 't'){
            $opsCountedOmitted=Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot 'Counted-Omitted-Integrity.sql') -Raw) $opsScratch
            if($opsCountedOmitted.Trim() -ne '0'){throw 'Restored count-absorbed omitted placement evidence differs.'}
            Write-Host 'Count-absorbed omitted placements retain original counts without repeated stock deduction.'
        }
    }
    if($opsManifest.counts.psobject.Properties.Name -contains 'material_omitted_reversals'){
        $opsHasReinstatements=(Invoke-PilotSql $opsConfig "SELECT to_regprocedure('material_omitted_reversal_effective(uuid)') IS NOT NULL" $opsScratch).Trim() -eq 't'
        $opsReversalIntegrity=if($opsHasReinstatements){'Omitted-Reversal-With-Reinstatements-Integrity.sql'}else{'Omitted-Reversal-Integrity.sql'}
    if((Invoke-PilotSql $opsConfig "SELECT to_regclass('public.cleaning_supply_reinstatements') IS NOT NULL" $opsScratch).Trim() -eq 't'){$opsReversalIntegrity='Omitted-Reversal-With-Placement-Reinstatements-Integrity.sql'}
        $opsOmittedReversalProblems=Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot $opsReversalIntegrity) -Raw) $opsScratch
        if($opsOmittedReversalProblems.Trim() -ne '0'){throw 'Restored omitted posting corrections or count-aware stock treatment differ.'}
        if($opsHasReinstatements){
            $opsReinstatementProblems=Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot 'Omitted-Reinstatement-Integrity.sql') -Raw) $opsScratch
            if($opsReinstatementProblems.Trim() -ne '0'){throw 'Restored omitted correction reinstatements differ.'}
            Write-Host 'Append-only omitted correction reinstatements, net quantities and original evidence verified.'
        }
        Write-Host 'Omitted posting corrections, restored shortages and count-aware stock adjustments verified.'
    }
    if((Invoke-PilotSql $opsConfig "SELECT to_regclass('public.cleaning_supply_reinstatements') IS NOT NULL" $opsScratch).Trim() -eq 't'){
        if((Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot 'Supply-Reinstatement-Integrity.sql') -Raw) $opsScratch).Trim() -ne '0'){throw 'Restored placement restorations differ.'}
        Write-Host 'Placement restorations retain net consumption, shortage, original evidence and count-aware stock.'
    }
    if((Invoke-PilotSql $opsConfig "SELECT EXISTS(SELECT 1 FROM flyway_schema_history WHERE version='90' AND success)" $opsScratch).Trim() -eq 't'){
        if((Invoke-PilotSql $opsConfig "SELECT EXISTS(SELECT 1 FROM pg_index i JOIN pg_class idx ON idx.oid=i.indexrelid JOIN pg_class t ON t.oid=i.indrelid WHERE idx.relname='supply_restoration_queue' AND t.relname='cleaning_supply_reinstatements' AND i.indisvalid AND i.indisready)" $opsScratch).Trim() -ne 't'){throw 'Restored restoration queue index is missing or invalid.'}
        Write-Host 'Restoration queue scope and ordering index retained.'
    }
    if((Invoke-PilotSql $opsConfig "SELECT to_regclass('public.material_return_reinstatements') IS NOT NULL" $opsScratch).Trim() -eq 't'){
        if((Invoke-PilotSql $opsConfig (Get-Content (Join-Path $PSScriptRoot 'Return-Reinstatement-Integrity.sql') -Raw) $opsScratch).Trim() -ne '0'){throw 'Restored return correction restorations differ.'}
        Write-Host 'Return restorations retain original per-endpoint stock, counts, transfer capacity and immutable evidence.'
    }
    $opsPhotoSql="SELECT COALESCE(json_agg(p),'[]'::json)::text FROM (SELECT storage_key,size_bytes,sha256 FROM media_assets UNION ALL SELECT storage_key,size_bytes,sha256 FROM cleaning_check_photos UNION ALL SELECT storage_key,size_bytes,sha256 FROM linen_review_photos UNION ALL SELECT storage_key,size_bytes,sha256 FROM patrol_exception_photos) p"
    $opsPhotos=(Invoke-PilotSql $opsConfig $opsPhotoSql $opsScratch) -join "`n" | ConvertFrom-Json
    $opsUploadRoot=[IO.Path]::GetFullPath((Join-Path $opsBackup 'uploads'))
    foreach($opsPhoto in $opsPhotos){
        $opsPath=[IO.Path]::GetFullPath((Join-Path $opsUploadRoot $opsPhoto.storage_key))
        if(-not $opsPath.StartsWith($opsUploadRoot+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)){throw 'Restored photo path escapes storage.'}
        if(-not(Test-Path -LiteralPath $opsPath -PathType Leaf) -or (Get-Item -LiteralPath $opsPath).Length -ne $opsPhoto.size_bytes -or (Get-FileHash -LiteralPath $opsPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $opsPhoto.sha256){throw 'Restored photo differs from its database evidence.'}
    }
    @{backup=$opsBackup;verifiedAt=[DateTime]::UtcNow.ToString('o');elapsedSeconds=([DateTime]::UtcNow-$opsStarted).TotalSeconds;tables=$opsManifest.counts;verifiedPhotoReferences=@($opsPhotos).Count;success=$true;scope='isolated-database-and-photo-integrity-only'} | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $opsBackup 'restore-result.json') -Encoding utf8
    Write-Host 'Pilot scratch restoration, table counts, business integrity and all referenced photos verified.'
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    if($opsCreated -and $opsScratch -match '^hotel_ops_pilot_restore_[a-f0-9]{32}$'){Invoke-PilotSql $opsConfig ('DROP DATABASE '+$opsScratch) 'postgres' | Out-Null}
}
