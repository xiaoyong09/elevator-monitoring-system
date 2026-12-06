$ErrorActionPreference='Stop'
$opsOmittedReversalTable='f'
$opsRoot=Split-Path -Parent $PSScriptRoot
$opsBackupRoot=Join-Path $opsRoot '.local/backups'
$opsBackup=Get-ChildItem -LiteralPath $opsBackupRoot -Directory | Sort-Object Name -Descending | Select-Object -First 1
if(-not $opsBackup -or -not(Test-Path -LiteralPath (Join-Path $opsBackup.FullName 'hotel_ops.dump'))){throw 'Run Backup-Local.ps1 first.'}
$opsConfig=Get-Content -LiteralPath (Join-Path $opsRoot '.local/development-accounts.json') -Raw | ConvertFrom-Json
$opsMajor=(Get-Content -LiteralPath (Join-Path $opsRoot '.local/postgres/PG_VERSION') -Raw).Trim()
$opsBin="C:\Program Files\PostgreSQL\$opsMajor\bin"
$opsScratch='hotel_ops_restore_'+[Guid]::NewGuid().ToString('N')
$opsCreated=$false
$env:PGPASSWORD=$opsConfig.databasePassword
try {
    & (Join-Path $opsBin 'createdb.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser $opsScratch
    if($LASTEXITCODE -ne 0){throw 'Scratch database creation failed'}
    $opsCreated=$true
    & (Join-Path $opsBin 'pg_restore.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser --exit-on-error --no-owner -d $opsScratch (Join-Path $opsBackup.FullName 'hotel_ops.dump')
    if($LASTEXITCODE -ne 0){throw 'Restore failed'}
    $opsProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM stock_balances WHERE quantity<0)+(SELECT count(*) FROM findings f LEFT JOIN tasks t ON t.id=f.task_id AND t.tenant_id=f.tenant_id AND t.property_id=f.property_id WHERE t.id IS NULL)"
    if($LASTEXITCODE -ne 0 -or $opsProblems.Trim() -ne '0'){throw 'Restored business integrity checks failed'}
    $opsHasPlacementRestorations=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc "SELECT to_regclass('public.cleaning_supply_reinstatements') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restoration schema check failed'}
    if($opsHasPlacementRestorations.Trim() -eq 't'){
        $opsPlacementIntegrity=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc (Get-Content (Join-Path $PSScriptRoot 'Supply-Reinstatement-Integrity.sql') -Raw)
        if($LASTEXITCODE -ne 0 -or $opsPlacementIntegrity.Trim() -ne '0'){throw 'Restored placement restoration evidence differs'}
    }
    $opsRestorationQueueVersion=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc "SELECT EXISTS(SELECT 1 FROM flyway_schema_history WHERE version='90' AND success)"
    if($LASTEXITCODE -ne 0){throw 'Restoration queue migration check failed'}
    if($opsRestorationQueueVersion.Trim() -eq 't'){
        $opsQueueIndex=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc "SELECT EXISTS(SELECT 1 FROM pg_index i JOIN pg_class idx ON idx.oid=i.indexrelid JOIN pg_class t ON t.oid=i.indrelid WHERE idx.relname='supply_restoration_queue' AND t.relname='cleaning_supply_reinstatements' AND i.indisvalid AND i.indisready)"
        if($LASTEXITCODE -ne 0 -or $opsQueueIndex.Trim() -ne 't'){throw 'Restored restoration queue index differs'}
    }
    $opsHasReturnRestorations=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc "SELECT to_regclass('public.material_return_reinstatements') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Return restoration schema check failed'}
    if($opsHasReturnRestorations.Trim() -eq 't'){
        $opsReturnRestorationProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc (Get-Content (Join-Path $PSScriptRoot 'Return-Reinstatement-Integrity.sql') -Raw)
        if($LASTEXITCODE -ne 0 -or $opsReturnRestorationProblems.Trim() -ne '0'){throw 'Restored return restoration integrity differs'}
    }
    $opsMaintenanceProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM maintenance_occurrences o JOIN tasks t ON t.id=o.task_id AND t.tenant_id=o.tenant_id AND t.property_id=o.property_id WHERE t.category<>'MAINTENANCE' OR t.creation_executor<>'SYSTEM' OR t.created_by IS NOT NULL OR (o.plan_snapshot->>'asset_id')::uuid IS DISTINCT FROM t.asset_id OR (o.plan_snapshot->>'scheduled_at')::timestamptz IS DISTINCT FROM o.scheduled_at"
    if($LASTEXITCODE -ne 0 -or $opsMaintenanceProblems.Trim() -ne '0'){throw 'Restored maintenance source/period integrity checks failed'}
    $opsEffectiveReturnFunction=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regprocedure('stock_transfer_returned(uuid)') IS NOT NULL"
    $opsReturnLimitSql=if($opsEffectiveReturnFunction.Trim() -eq 't'){"SELECT count(*) FROM stock_movements o WHERE o.kind='TRANSFER' AND stock_transfer_returned(o.id)>o.quantity"}else{"SELECT count(*) FROM (SELECT o.id FROM stock_movements o JOIN stock_movements r ON r.source_movement_id=o.id GROUP BY o.id,o.quantity HAVING sum(r.quantity)>o.quantity) excessive"}
    $opsStockProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM stock_movements m WHERE m.entered_quantity IS NOT NULL AND (m.entered_unit IS NULL OR m.conversion_factor IS NULL OR m.quantity<>m.entered_quantity*m.conversion_factor))+(SELECT count(*) FROM stock_movements r JOIN stock_movements o ON o.id=r.source_movement_id WHERE r.kind='RETURN' AND (o.kind<>'TRANSFER' OR r.item_id<>o.item_id OR r.from_location_id<>o.to_location_id OR r.to_location_id<>o.from_location_id OR r.reference_unit_price<>o.reference_unit_price))+($opsReturnLimitSql)+(SELECT count(*) FROM stock_counts c LEFT JOIN stock_movements m ON m.id=c.movement_id WHERE c.status='APPROVED' AND (c.counter_id=c.approved_by OR c.approved_by IS NULL OR (c.counted_quantity=c.book_quantity AND c.movement_id IS NOT NULL) OR (c.counted_quantity<>c.book_quantity AND (m.id IS NULL OR m.item_id<>c.item_id OR m.quantity<>abs(c.counted_quantity-c.book_quantity) OR m.kind<>CASE WHEN c.counted_quantity>c.book_quantity THEN 'COUNT_GAIN' ELSE 'COUNT_LOSS' END))))"
    if($LASTEXITCODE -ne 0 -or $opsStockProblems.Trim() -ne '0'){throw 'Restored stock conversion/return/count integrity checks failed'}
    $opsHandoverProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM task_handovers h WHERE (h.snapshot->>'id')::uuid IS DISTINCT FROM h.task_id OR (h.snapshot->>'version')::integer IS DISTINCT FROM h.task_version OR (h.snapshot->>'assignee_id')::uuid IS DISTINCT FROM h.sender_id OR (h.status='ACCEPTED' AND (h.decided_by IS DISTINCT FROM h.recipient_id OR h.accepted_task_version IS DISTINCT FROM h.task_version+1 OR (SELECT count(*) FROM task_events e WHERE e.task_id=h.task_id AND e.tenant_id=h.tenant_id AND e.property_id=h.property_id AND e.action='SHIFT_HANDOVER' AND e.from_status=h.snapshot->>'status' AND e.to_status=e.from_status AND right(e.note,36)=h.id::text)<>1 OR (SELECT count(*) FROM outbox o WHERE o.object_id=h.task_id AND o.tenant_id=h.tenant_id AND o.property_id=h.property_id AND o.event_type='TASK_HANDOVER_ACCEPTED' AND o.payload->>'handoverId'=h.id::text AND (o.payload->>'version')::integer=h.accepted_task_version)<>1))"
    if($LASTEXITCODE -ne 0 -or $opsHandoverProblems.Trim() -ne '0'){throw 'Restored handover snapshot/acceptance/event integrity checks failed'}
    $opsSopProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM sop_acknowledgements a JOIN sop_versions v ON v.id=a.sop_id WHERE a.content_hash<>v.content_hash OR v.approved_by IS NULL OR v.effective_from>a.acknowledged_at OR (v.effective_until IS NOT NULL AND v.effective_until<=a.acknowledged_at))+(SELECT count(*) FROM sop_versions v WHERE v.approved_by IS NOT NULL AND (v.approved_by=v.updated_by OR (SELECT count(*) FROM outbox o WHERE o.tenant_id=v.tenant_id AND o.property_id=v.property_id AND o.object_id=v.id AND o.event_type='SOP_PUBLISHED' AND o.payload->>'contentHash'=v.content_hash)<>1))+(SELECT count(*) FROM sop_series s WHERE s.last_version IS DISTINCT FROM (SELECT max(v.version) FROM sop_versions v WHERE v.series_id=s.id))"
    if($LASTEXITCODE -ne 0 -or $opsSopProblems.Trim() -ne '0'){throw 'Restored SOP approval/version/acknowledgement integrity checks failed'}
    $opsPurchaseProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM purchase_requests p WHERE p.received_quantity<>(SELECT COALESCE(sum(r.quantity),0) FROM purchase_receipts r WHERE r.purchase_id=p.id) OR (p.approved_by IS NOT NULL AND (p.approved_by=p.requester_id OR p.received_quantity>p.approved_quantity)))+(SELECT count(*) FROM purchase_receipts r JOIN purchase_requests p ON p.id=r.purchase_id JOIN stock_movements m ON m.id=r.movement_id WHERE r.receiver_id=p.approved_by OR r.agreed_unit_price<>p.agreed_unit_price OR m.purchase_id IS DISTINCT FROM p.id OR m.kind<>'RECEIPT' OR m.quantity<>r.quantity OR m.item_id<>p.item_id OR m.to_location_id IS DISTINCT FROM p.location_id OR m.from_location_id IS NOT NULL OR m.actor_id<>r.receiver_id)+(SELECT count(*) FROM stock_movements m WHERE m.purchase_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM purchase_receipts r WHERE r.movement_id=m.id AND r.purchase_id=m.purchase_id))"
    if($LASTEXITCODE -ne 0 -or $opsPurchaseProblems.Trim() -ne '0'){throw 'Restored purchase approval/receipt/stock integrity checks failed'}
    $opsBillProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM purchase_bills b WHERE b.amount<>round(b.quantity*b.unit_price,2) OR (b.submitted_at IS NOT NULL AND b.quantity<>(SELECT COALESCE(sum(a.quantity),0) FROM purchase_bill_allocations a WHERE a.bill_id=b.id)) OR (b.confirmed_by IS NOT NULL AND (b.confirmed_by=b.created_by OR NOT b.evidence_verified OR EXISTS(SELECT 1 FROM purchase_bill_allocations a JOIN purchase_receipts r ON r.id=a.receipt_id WHERE a.bill_id=b.id AND r.receiver_id=b.confirmed_by))) OR (b.order_snapshot IS NOT NULL AND ((b.order_snapshot->>'purchaseId')::uuid IS DISTINCT FROM b.purchase_id OR (b.order_snapshot->>'agreedUnitPrice')::numeric IS DISTINCT FROM (SELECT p.agreed_unit_price FROM purchase_requests p WHERE p.id=b.purchase_id))))+(SELECT count(*) FROM purchase_bill_allocations a JOIN purchase_receipts r ON r.id=a.receipt_id WHERE a.purchase_id<>r.purchase_id OR a.quantity>r.quantity)+(SELECT count(*) FROM (SELECT a.receipt_id FROM purchase_bill_allocations a JOIN purchase_bills b ON b.id=a.bill_id JOIN purchase_receipts r ON r.id=a.receipt_id WHERE b.status IN ('SUBMITTED','DISPUTED','CONFIRMED') GROUP BY a.receipt_id,r.quantity HAVING sum(a.quantity)>r.quantity) overmatched)"
    if($LASTEXITCODE -ne 0 -or $opsBillProblems.Trim() -ne '0'){throw 'Restored bill matching/independent review/reservation integrity checks failed'}
    $opsLinenProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM linen_batches b WHERE b.accepted_quantity<>(SELECT COALESCE(sum(r.accepted_quantity),0) FROM linen_returns r WHERE r.batch_id=b.id) OR b.held_quantity<>(SELECT COALESCE(sum(r.held_quantity),0) FROM linen_returns r WHERE r.batch_id=b.id) OR b.accepted_quantity+b.held_quantity>b.sent_quantity OR (b.spec_snapshot->>'id')::uuid IS DISTINCT FROM b.spec_id OR (b.status IN ('CLOSE_REVIEW','SHORTAGE_CLOSED') AND b.closure_quantity IS DISTINCT FROM b.sent_quantity-b.accepted_quantity-b.held_quantity) OR (b.status='SHORTAGE_CLOSED' AND (b.closed_by=b.sent_by OR b.closed_by=b.closure_requested_by OR EXISTS(SELECT 1 FROM linen_returns r WHERE r.batch_id=b.id AND r.received_by=b.closed_by))) OR (SELECT count(*) FROM outbox o WHERE o.tenant_id=b.tenant_id AND o.property_id=b.property_id AND o.object_id=b.id AND o.event_type='LINEN_RETURNED')<>(SELECT count(*) FROM linen_returns r WHERE r.batch_id=b.id)"
    if($LASTEXITCODE -ne 0 -or $opsLinenProblems.Trim() -ne '0'){throw 'Restored linen dispatch/return/shortage review integrity checks failed'}
    $opsSerialSql=@"
SELECT
 (SELECT count(*) FROM linen_batches b WHERE b.sent_quantity::bigint<>b.tracked_quantity::bigint+b.untagged_quantity OR
    b.tracked_quantity<>(SELECT count(*) FROM linen_batch_assets a WHERE a.batch_id=b.id) OR
    (b.identification_mode='QUANTITY' AND b.tracked_quantity<>0) OR
    (b.identification_mode<>'QUANTITY' AND (b.tracked_quantity=0 OR b.untagged_quantity<(SELECT coalesce(sum(r.untagged_accepted::bigint+r.untagged_held),0) FROM linen_returns r WHERE r.batch_id=b.id))))
 +(SELECT count(*) FROM linen_returns r WHERE r.accepted_quantity::bigint<>r.tracked_accepted::bigint+r.untagged_accepted OR r.held_quantity::bigint<>r.tracked_held::bigint+r.untagged_held OR
    r.tracked_accepted<>(SELECT count(*) FROM linen_batch_assets a WHERE a.return_id=r.id AND a.receipt_status='ACCEPTED') OR
    r.tracked_held<>(SELECT count(*) FROM linen_batch_assets a WHERE a.return_id=r.id AND a.receipt_status='HELD'))
 +(SELECT count(*) FROM linen_batch_assets c JOIN linen_batches b ON b.id=c.batch_id JOIN linen_assets a ON a.id=c.asset_id WHERE
    c.tenant_id<>b.tenant_id OR c.property_id<>b.property_id OR c.tenant_id<>a.tenant_id OR c.property_id<>a.property_id OR a.spec_id<>b.spec_id OR a.asset_code<>c.asset_code OR
    NOT EXISTS(SELECT 1 FROM linen_nfc_tag_history h WHERE h.tenant_id=c.tenant_id AND h.property_id=c.property_id AND h.asset_id=c.asset_id AND h.uid=c.uid AND h.action='BOUND') OR
    (c.return_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM linen_returns r WHERE r.id=c.return_id AND r.tenant_id=c.tenant_id AND r.property_id=c.property_id AND r.batch_id=c.batch_id)))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,asset_id FROM linen_batch_assets WHERE shortage_release_id IS NULL AND (receipt_status='OUT' OR (receipt_status='HELD' AND quality_release_id IS NULL AND rewash_release_return_id IS NULL AND disposal_release_id IS NULL)) GROUP BY tenant_id,property_id,asset_id HAVING count(*)>1) duplicates)
 +(SELECT count(*) FROM linen_batches b WHERE b.identification_mode<>'QUANTITY' AND
    NOT EXISTS(SELECT 1 FROM audit_events e WHERE e.object_id=b.id AND e.tenant_id=b.tenant_id AND e.property_id=b.property_id AND e.action='LINEN_DISPATCHED' AND
      (e.details->>'trackedQuantity')::integer=b.tracked_quantity AND (e.details->>'untaggedQuantity')::integer=b.untagged_quantity AND (e.details->>'quantity')::integer=b.sent_quantity AND e.details->>'identificationMode'=b.identification_mode))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action IN ('LINEN_DISPATCHED','LINEN_RETURNED') GROUP BY tenant_id,property_id,object_id,action,details EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type IN ('LINEN_DISPATCHED','LINEN_RETURNED') GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_outbox)
 +(SELECT CASE WHEN count(*)=6 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN ('linen_batch_composition','linen_return_composition','linen_serial_fact_immutable','linen_serial_batch_totals','linen_serial_return_totals','linen_serial_member_totals') AND tgenabled='O')
"@
    $opsSerialProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsSerialSql
    if($LASTEXITCODE -ne 0 -or $opsSerialProblems.Trim() -ne '0'){throw 'Restored serial/mixed custody list, composition, references, immutable facts or audit checks failed'}
    Write-Host 'Serial/mixed linen retains original per-asset lists, separate untagged quantities, exact receipt components, one open custody per asset, immutable records and audit/outbox.'

    $opsSerialQualitySql=@"
SELECT
 (SELECT count(*) FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id
 JOIN linen_quality_lots q ON q.id=s.lot_id JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id
 WHERE r.tenant_id<>s.tenant_id OR r.property_id<>s.property_id OR r.batch_id<>s.batch_id OR r.lot_id<>s.lot_id OR r.quantity<>1 OR
 c.receipt_status<>'HELD' OR NOT linen_serial_source_matches(s.batch_id,s.asset_id,s.lot_id) OR
 (r.status='APPROVED' AND (c.quality_release_id IS DISTINCT FROM r.id OR r.decided_by=r.requested_by OR r.decided_by=q.receiver_id OR r.decided_by=(SELECT received_by FROM linen_returns WHERE id=c.return_id))) OR
 (r.status='REVIEW' AND (c.quality_release_id IS NOT NULL OR c.rewash_release_return_id IS NOT NULL OR c.active_rewash_id IS NOT NULL OR c.current_quality_lot_id IS DISTINCT FROM s.lot_id)) OR (r.status='CANCELLED' AND c.quality_release_id=r.id) OR
 (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action LIKE 'LINEN_QUALITY_RELEASE_%' AND a.details->>'assetId'=s.asset_id::text)<>r.version+1 OR
 (SELECT count(*) FROM outbox o WHERE o.object_id=r.id AND o.event_type LIKE 'LINEN_QUALITY_RELEASE_%' AND o.payload->>'assetId'=s.asset_id::text)<>r.version+1)
 +(SELECT count(*) FROM linen_batch_assets c WHERE c.quality_release_id IS NOT NULL AND NOT EXISTS(
 SELECT 1 FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id
 WHERE s.batch_id=c.batch_id AND s.asset_id=c.asset_id AND r.id=c.quality_release_id AND r.status='APPROVED'))
 +(SELECT count(*) FROM (SELECT s.batch_id,s.asset_id FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id WHERE r.status IN ('REVIEW','APPROVED') GROUP BY s.batch_id,s.asset_id HAVING count(*)>1) duplicates)
 +(SELECT count(*) FROM linen_serial_quality_releases s WHERE linen_quality_quantity_available(s.lot_id)<0)
 +(SELECT CASE WHEN count(*)=8 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN
 ('linen_serial_quality_identity','linen_serial_quality_decision','linen_serial_quality_binding','linen_serial_quality_result','linen_serial_quality_custody','linen_quality_release_pool','linen_quality_rewash_pool','linen_quality_disposal_pool') AND tgenabled='O')
"@
    $opsSerialQualityProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsSerialQualitySql
    if($LASTEXITCODE -ne 0 -or $opsSerialQualityProblems.Trim() -ne '0'){throw 'Restored serial quality identity, original receipt, independent decision, custody release or audit checks failed'}
    Write-Host 'Serial quality release preserves original held facts, independent approval, separate manual pool and exact custody/audit references.'

    $opsSerialRewashSql=@"
SELECT coalesce((SELECT sum(linen_serial_rewash_problems(b.id)) FROM linen_batches b WHERE b.identification_mode<>'QUANTITY'),0)
 +(SELECT count(*) FROM linen_rewashes r WHERE r.identification_mode='SERIALIZED' AND
  ((SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action IN ('LINEN_REWASH_SENT','LINEN_REWASH_RETURNED') AND a.details->>'identificationMode'='SERIALIZED')<>r.version+1 OR
   (SELECT count(*) FROM outbox o WHERE o.object_id=r.id AND o.event_type IN ('LINEN_REWASH_SENT','LINEN_REWASH_RETURNED') AND o.payload->>'identificationMode'='SERIALIZED')<>r.version+1 OR
   (SELECT count(*) FROM linen_rewash_returns t WHERE t.rewash_id=r.id)<>r.version))
 +(SELECT count(*) FROM (SELECT a.tenant_id,a.property_id,a.object_id,a.action,a.details,count(*) FROM audit_events a
 JOIN linen_rewashes r ON r.id=a.object_id AND r.identification_mode='SERIALIZED'
 GROUP BY a.tenant_id,a.property_id,a.object_id,a.action,a.details EXCEPT
 SELECT o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload,count(*) FROM outbox o
 JOIN linen_rewashes r ON r.id=o.object_id AND r.identification_mode='SERIALIZED'
 GROUP BY o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload) missing_outbox)
 +(SELECT CASE WHEN count(*)=7 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN
 ('linen_serial_rewash_member_immutable','linen_serial_rewash_dispatch_immutable','linen_serial_rewash_receipt_immutable',
  'linen_serial_rewash_members','linen_serial_rewash_batches','linen_serial_rewash_returns','linen_serial_rewash_custody') AND tgenabled='O')
"@
    $opsSerialRewashProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsSerialRewashSql
    if($LASTEXITCODE -ne 0 -or $opsSerialRewashProblems.Trim() -ne '0'){throw 'Restored serial rewash lists, repeated sources, split receipts, released custody, immutable facts or audit/outbox checks failed'}
    Write-Host 'Serial rewash retains each original list, repeated held source, partial receipts, exact recovery, custody state and matching audit/outbox.'

    $opsSerialDisposalSql=@"
SELECT coalesce((SELECT sum(linen_serial_disposal_problems(b.id)) FROM linen_batches b WHERE b.identification_mode<>'QUANTITY'),0)
 +(SELECT count(*) FROM linen_assets a WHERE a.disposed_by_disposal_id IS NOT NULL AND
   (a.asset_status<>'RETIRED' OR NOT EXISTS(SELECT 1 FROM linen_serial_disposals s JOIN linen_disposals d ON d.id=s.disposal_id
     JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id
     WHERE s.asset_id=a.id AND d.id=a.disposed_by_disposal_id AND d.status='DISPOSED' AND c.disposal_release_id=d.id)))
 +(SELECT count(*) FROM linen_serial_disposals s JOIN linen_disposals d ON d.id=s.disposal_id WHERE
   (SELECT count(*) FROM audit_events a WHERE a.object_id=d.id AND a.action LIKE 'LINEN_DISPOSAL_%' AND a.details->>'assetId'=s.asset_id::text)<>d.version+1 OR
   (SELECT count(*) FROM outbox o WHERE o.object_id=d.id AND o.event_type LIKE 'LINEN_DISPOSAL_%' AND o.payload->>'assetId'=s.asset_id::text)<>d.version+1)
 +(SELECT count(*) FROM (SELECT a.tenant_id,a.property_id,a.object_id,a.action,a.details,count(*) FROM audit_events a
   JOIN linen_serial_disposals s ON s.disposal_id=a.object_id GROUP BY a.tenant_id,a.property_id,a.object_id,a.action,a.details EXCEPT
   SELECT o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload,count(*) FROM outbox o
   JOIN linen_serial_disposals s ON s.disposal_id=o.object_id GROUP BY o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload) missing_outbox)
 +(SELECT CASE WHEN count(*)=8 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN
 ('linen_serial_disposal_identity','linen_serial_disposal_fact','linen_disposed_asset_terminal','linen_serial_disposal_binding',
  'linen_serial_disposal_result','linen_serial_disposal_custody','linen_serial_disposal_asset','linen_serial_disposal_quality') AND tgenabled='O')
"@
    $opsSerialDisposalProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsSerialDisposalSql
    if($LASTEXITCODE -ne 0 -or $opsSerialDisposalProblems.Trim() -ne '0'){throw 'Restored serial disposal identity, independent decision, actual execution, terminal asset, custody or audit/outbox checks failed'}
    Write-Host 'Serial disposal retains original held facts, independent approval, actual evidence, permanent retirement, exact custody and audit/outbox references.'

    $opsSerialShortageSql=@"
SELECT coalesce((SELECT sum(linen_serial_shortage_problems(b.id)) FROM linen_batches b WHERE b.identification_mode<>'QUANTITY'),0)
 +(SELECT count(*) FROM linen_assets a WHERE a.missing_by_shortage_id IS NOT NULL AND
   (a.asset_status<>'RETIRED' OR NOT EXISTS(SELECT 1 FROM linen_serial_shortages s JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id
     WHERE s.id=a.missing_by_shortage_id AND s.asset_id=a.id AND s.status IN ('APPROVED','FOUND') AND c.shortage_release_id=s.id)))
 +(SELECT count(*) FROM linen_serial_shortages s WHERE
   (s.status IN ('APPROVED','REJECTED','FOUND') AND (s.decided_by=s.requested_by OR s.decided_by=ANY(s.excluded_actor_ids))) OR
   (SELECT count(*) FROM audit_events a WHERE a.object_id=s.id AND a.action LIKE 'LINEN_SERIAL_SHORTAGE_%' AND a.details->>'assetId'=s.asset_id::text)<>s.version+1 OR
   (SELECT count(*) FROM outbox o WHERE o.object_id=s.id AND o.event_type LIKE 'LINEN_SERIAL_SHORTAGE_%' AND o.payload->>'assetId'=s.asset_id::text)<>s.version+1)
 +(SELECT count(*) FROM (SELECT a.tenant_id,a.property_id,a.object_id,a.action,a.details,count(*) FROM audit_events a
   JOIN linen_serial_shortages s ON s.id=a.object_id GROUP BY a.tenant_id,a.property_id,a.object_id,a.action,a.details EXCEPT
   SELECT o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload,count(*) FROM outbox o
   JOIN linen_serial_shortages s ON s.id=o.object_id GROUP BY o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload) missing_outbox)
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,asset_id FROM linen_serial_rewash_assets WHERE receipt_status='OUT' AND shortage_release_id IS NULL GROUP BY tenant_id,property_id,asset_id HAVING count(*)>1) duplicates)
 +(SELECT CASE WHEN count(*)=6 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN
 ('linen_serial_shortage_immutable','linen_missing_asset_guard','linen_serial_shortage_result','linen_serial_shortage_custody','linen_serial_shortage_rewash','linen_serial_shortage_asset') AND tgenabled='O')
"@
    $opsSerialShortageProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsSerialShortageSql
    if($LASTEXITCODE -ne 0 -or $opsSerialShortageProblems.Trim() -ne '0'){throw 'Restored serial shortage original unreceived facts, independent closure, missing isolation, found evidence or audit/outbox checks failed'}
    Write-Host 'Serial shortage retains original dispatch/rewash unreceived facts, independent exclusions, isolated asset, found evidence and matching audit/outbox.'

    $opsFoundAcceptanceSql=@"
SELECT coalesce((SELECT sum(linen_found_acceptance_problems(b.id)) FROM linen_batches b WHERE b.identification_mode<>'QUANTITY'),0)
 +(SELECT count(*) FROM linen_found_acceptances f JOIN linen_serial_shortages s ON s.id=f.shortage_id WHERE
   (f.status IN ('APPROVED','REJECTED') AND (f.decided_by=f.requested_by OR f.decided_by=s.found_by OR f.decided_by=ANY(f.excluded_actor_ids))) OR
   (SELECT count(*) FROM audit_events a WHERE a.object_id=f.id AND a.action LIKE 'LINEN_FOUND_ACCEPTANCE_%' AND a.details->>'assetId'=f.asset_id::text)<>f.version+1 OR
   (SELECT count(*) FROM outbox o WHERE o.object_id=f.id AND o.event_type LIKE 'LINEN_FOUND_ACCEPTANCE_%' AND o.payload->>'assetId'=f.asset_id::text)<>f.version+1)
 +(SELECT count(*) FROM (SELECT a.tenant_id,a.property_id,a.object_id,a.action,a.details,count(*) FROM audit_events a
   JOIN linen_found_acceptances f ON f.id=a.object_id GROUP BY a.tenant_id,a.property_id,a.object_id,a.action,a.details EXCEPT
   SELECT o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload,count(*) FROM outbox o
   JOIN linen_found_acceptances f ON f.id=o.object_id GROUP BY o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload) missing_outbox)
 +(SELECT count(*) FROM linen_assets a WHERE a.restored_by_acceptance_id IS NOT NULL AND NOT EXISTS(
   SELECT 1 FROM linen_found_acceptances f WHERE f.id=a.restored_by_acceptance_id AND f.asset_id=a.id AND f.status='APPROVED' AND f.outcome='RESTORE'))
 +(SELECT CASE WHEN count(*)=3 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN
 ('linen_found_acceptance_preserve','linen_found_acceptance_binding','linen_found_acceptance_asset') AND tgenabled='O')
"@
    $opsFoundAcceptanceProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsFoundAcceptanceSql
    if($LASTEXITCODE -ne 0 -or $opsFoundAcceptanceProblems.Trim() -ne '0'){throw 'Restored found physical acceptance, independent decisions, isolation/restore evidence or audit/outbox checks failed'}
    Write-Host 'Found acceptance retains original shortage/found evidence, physical inspection, independent isolation/restoration decisions, asset versions and matching audit/outbox.'

    $opsFoundTreatmentSql=@"
SELECT coalesce((SELECT sum(linen_found_treatment_problems(b.id)) FROM linen_batches b WHERE b.identification_mode<>'QUANTITY'),0)
 +(SELECT count(*) FROM linen_found_rewashes r WHERE
   (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action LIKE 'LINEN_FOUND_REWASH_%' AND a.details->>'assetId'=r.asset_id::text)<>r.version+1 OR
   (SELECT count(*) FROM outbox o WHERE o.object_id=r.id AND o.event_type LIKE 'LINEN_FOUND_REWASH_%' AND o.payload->>'assetId'=r.asset_id::text)<>r.version+1 OR
   (SELECT count(*) FROM linen_found_treatment_steps t WHERE t.rewash_id=r.id)<>r.version+1)
 +(SELECT count(*) FROM linen_found_disposals d WHERE
   (SELECT count(*) FROM audit_events a WHERE a.object_id=d.id AND a.action LIKE 'LINEN_FOUND_DISPOSAL_%' AND a.details->>'assetId'=d.asset_id::text)<>d.version+1 OR
   (SELECT count(*) FROM outbox o WHERE o.object_id=d.id AND o.event_type LIKE 'LINEN_FOUND_DISPOSAL_%' AND o.payload->>'assetId'=d.asset_id::text)<>d.version+1 OR
   (d.status IN ('APPROVED','REJECTED','DISPOSED') AND (d.decided_by=d.requested_by OR d.decided_by=ANY(d.excluded_actor_ids))) OR
   (d.status='DISPOSED' AND d.disposed_by=d.decided_by))
 +(SELECT count(*) FROM (SELECT a.tenant_id,a.property_id,a.object_id,a.action,a.details,count(*) FROM audit_events a
   WHERE a.action LIKE 'LINEN_FOUND_REWASH_%' OR a.action LIKE 'LINEN_FOUND_DISPOSAL_%'
   GROUP BY a.tenant_id,a.property_id,a.object_id,a.action,a.details EXCEPT
   SELECT o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload,count(*) FROM outbox o
   WHERE o.event_type LIKE 'LINEN_FOUND_REWASH_%' OR o.event_type LIKE 'LINEN_FOUND_DISPOSAL_%'
   GROUP BY o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload) missing_outbox)
 +(SELECT count(*) FROM linen_assets a WHERE a.disposed_by_found_disposal_id IS NOT NULL AND
   (a.asset_status<>'RETIRED' OR NOT EXISTS(SELECT 1 FROM linen_found_disposals d JOIN linen_found_treatment_steps t ON t.disposal_id=d.id
    WHERE d.id=a.disposed_by_found_disposal_id AND d.asset_id=a.id AND d.status='DISPOSED' AND t.id=a.found_treatment_step_id AND t.kind='DISPOSED')))
 +(SELECT CASE WHEN count(*)=9 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN
 ('linen_found_rewash_preserve','linen_found_disposal_preserve','linen_found_step_preserve','linen_found_treatment_asset_guard',
  'linen_found_treatment_acceptance_guard','linen_found_treatment_rewash','linen_found_treatment_disposal','linen_found_treatment_step','linen_found_treatment_asset') AND tgenabled='O')
"@
    $opsFoundTreatmentProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsFoundTreatmentSql
    if($LASTEXITCODE -ne 0 -or $opsFoundTreatmentProblems.Trim() -ne '0'){throw 'Restored found treatment physical rounds, isolation, independent disposal, terminal assets or audit/outbox checks failed'}
    Write-Host 'Found treatments retain original identity, physical rewash steps, isolated returns, independent disposal, permanent retirement and matching audit/outbox.'

    $opsAssetTraceIndexes=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND i.indisvalid AND i.indisready AND c.relname IN ('linen_trace_batch_asset','linen_trace_quality_asset','linen_trace_rewash_asset','linen_trace_disposal_asset','linen_trace_shortage_asset','linen_trace_found_acceptance_asset','linen_trace_found_rewash_asset','linen_trace_found_disposal_asset','linen_trace_asset_audit')"
    if($LASTEXITCODE -ne 0 -or $opsAssetTraceIndexes.Trim() -ne '9'){throw 'Restored asset trace source lookup indexes are missing or invalid'}
    Write-Host 'Asset trace retains all nine valid scoped source lookup indexes; source business facts are checked independently above.'

    $opsIdentityReviewSql=@"
SELECT
 (SELECT count(*) FROM linen_identity_reviews r WHERE
  r.source_sha256<>encode(sha256(convert_to(r.source_content,'UTF8')),'hex') OR
  (r.source_content::jsonb->>'lotId')::uuid<>r.lot_id OR (r.source_content::jsonb->>'batchId')::uuid<>r.batch_id OR
  (r.source_content::jsonb->>'availableQuantity')::bigint>=0 OR
  r.source_actor_ids IS DISTINCT FROM ARRAY(SELECT jsonb_array_elements_text(r.source_content::jsonb->'actors')::uuid) OR
  (r.status IN ('APPROVED','REJECTED','VOID') AND (r.decided_by=r.requested_by OR r.decided_by=ANY(r.source_actor_ids))) OR
  (r.status='VOID' AND (r.voided_by=r.requested_by OR r.voided_by=ANY(r.source_actor_ids))) OR
  (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action LIKE 'LINEN_IDENTITY_REVIEW_%' AND a.details->>'sourceSha256'=r.source_sha256)<>r.version+1 OR
  (SELECT count(*) FROM outbox o WHERE o.object_id=r.id AND o.event_type LIKE 'LINEN_IDENTITY_REVIEW_%' AND o.payload->>'sourceSha256'=r.source_sha256)<>r.version+1)
 +(SELECT count(*) FROM (SELECT a.tenant_id,a.property_id,a.object_id,a.action,a.details,count(*) FROM audit_events a
  JOIN linen_identity_reviews r ON r.id=a.object_id GROUP BY a.tenant_id,a.property_id,a.object_id,a.action,a.details EXCEPT
  SELECT o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload,count(*) FROM outbox o
  JOIN linen_identity_reviews r ON r.id=o.object_id GROUP BY o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload) missing_outbox)
 +(SELECT count(*) FROM (SELECT lot_id FROM linen_identity_reviews WHERE status='REVIEW' GROUP BY lot_id HAVING count(*)>1) duplicate_pending)
 +(SELECT CASE WHEN count(*)=1 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname='linen_identity_review_preserve' AND tgenabled='O')
 +(SELECT CASE WHEN count(*)=3 THEN 0 ELSE 1 END FROM pg_indexes WHERE schemaname='public' AND indexname IN ('linen_identity_review_pending','linen_identity_review_approved','linen_identity_review_history'));
"@
    $opsIdentityReviewProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsIdentityReviewSql
    if($LASTEXITCODE -ne 0 -or $opsIdentityReviewProblems.Trim() -ne '0'){throw 'Restored identity reviews lost frozen conflicting sources, independent decisions, immutable history or audit/outbox evidence'}
    Write-Host 'Identity reviews retain original conflicting source hashes, independent follow-up decisions, void history, uniqueness and matching audit/outbox; live source changes do not erase historical evidence.'

    $opsQualityReversalSql=@"
SELECT
 (SELECT count(*) FROM linen_quality_reversals c JOIN linen_quality_releases r ON r.id=c.release_id JOIN linen_identity_reviews i ON i.id=c.identity_review_id WHERE
  c.source_sha256<>encode(sha256(convert_to(c.source_content,'UTF8')),'hex') OR c.source_content<>i.source_content OR c.lot_id<>i.lot_id OR
  c.quantity<>(c.release_snapshot->>'quantity')::integer OR c.release_snapshot->>'status'<>'APPROVED' OR c.release_id<>(c.release_snapshot->>'id')::uuid OR
  c.batch_id<>r.batch_id OR c.lot_id<>r.lot_id OR EXISTS(SELECT 1 FROM linen_serial_quality_releases s WHERE s.release_id=r.id) OR
  (c.status IN ('APPROVED','REJECTED') AND (c.decided_by=c.requested_by OR c.decided_by=ANY(c.source_actor_ids))) OR
  (c.status='APPROVED' AND (r.status<>'REVERSED' OR r.reversed_by_correction_id IS DISTINCT FROM c.id OR r.version<>(c.release_snapshot->>'version')::integer+1 OR
   (to_jsonb(r)-ARRAY['status','version','reversed_by_correction_id','requested_at','decided_at']) IS DISTINCT FROM (c.release_snapshot-ARRAY['status','version','reversed_by_correction_id','requested_at','decided_at']) OR
   r.requested_at IS DISTINCT FROM (c.release_snapshot->>'requested_at')::timestamptz OR r.decided_at IS DISTINCT FROM (c.release_snapshot->>'decided_at')::timestamptz)) OR
  (SELECT count(*) FROM audit_events a WHERE a.object_id=c.id AND a.action LIKE 'LINEN_QUALITY_REVERSAL_%')<>c.version+1 OR
  (SELECT count(*) FROM outbox o WHERE o.object_id=c.id AND o.event_type LIKE 'LINEN_QUALITY_REVERSAL_%')<>c.version+1)
 +(SELECT count(*) FROM linen_quality_releases r WHERE r.status='REVERSED' AND (NOT EXISTS(SELECT 1 FROM linen_quality_reversals c WHERE c.id=r.reversed_by_correction_id AND c.release_id=r.id AND c.status='APPROVED') OR
  (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action='LINEN_QUALITY_RELEASE_REVERSED' AND (a.details->>'correctionId')::uuid=r.reversed_by_correction_id)<>1 OR
  (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action LIKE 'LINEN_QUALITY_RELEASE_%')<>r.version+1))
 +(SELECT count(*) FROM (SELECT a.tenant_id,a.property_id,a.object_id,a.action,a.details,count(*) FROM audit_events a WHERE a.action LIKE 'LINEN_QUALITY_REVERSAL_%' OR a.action='LINEN_QUALITY_RELEASE_REVERSED' GROUP BY a.tenant_id,a.property_id,a.object_id,a.action,a.details EXCEPT
  SELECT o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload,count(*) FROM outbox o WHERE o.event_type LIKE 'LINEN_QUALITY_REVERSAL_%' OR o.event_type='LINEN_QUALITY_RELEASE_REVERSED' GROUP BY o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload) missing_outbox)
 +(SELECT count(*) FROM (SELECT release_id FROM linen_quality_reversals WHERE status IN ('REVIEW','APPROVED') GROUP BY release_id HAVING count(*)>1) duplicates)
 +(SELECT CASE WHEN count(*)=4 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN ('linen_quality_reversal_preserve','linen_quantity_release_reversal_guard','linen_quality_reversal_link','linen_quality_reversal_original_link') AND tgenabled='O');
"@
    $opsQualityReversalProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsQualityReversalSql
    if($LASTEXITCODE -ne 0 -or $opsQualityReversalProblems.Trim() -ne '0'){throw 'Restored quantity quality reversals lost original approvals, exact frozen evidence, atomic links or audit/outbox history'}
    Write-Host 'Quantity quality reversals retain original full amounts and approvals, frozen correction evidence, independent decisions and exact atomic links; reversed records stay excluded from current effective pools.'

    $opsReviewPhotoSql=@"
SELECT
 (SELECT count(*) FROM linen_review_photos p LEFT JOIN linen_found_acceptances f ON f.id=p.found_acceptance_id LEFT JOIN linen_identity_reviews r ON r.id=p.identity_review_id WHERE
  p.uploaded_by IS DISTINCT FROM coalesce(f.requested_by,r.requested_by) OR
  (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='LINEN_REVIEW_PHOTO_UPLOADED' AND a.details->>'sha256'=p.sha256 AND (a.details->>'bytes')::bigint=p.size_bytes)<>1 OR
  (SELECT count(*) FROM outbox o WHERE o.object_id=p.id AND o.event_type='LINEN_REVIEW_PHOTO_UPLOADED' AND o.payload->>'sha256'=p.sha256 AND (o.payload->>'bytes')::bigint=p.size_bytes)<>1 OR
  (coalesce(f.status,r.status)<>'REVIEW' AND NOT EXISTS(SELECT 1 FROM linen_review_photo_seals s WHERE s.found_acceptance_id=p.found_acceptance_id OR s.identity_review_id=p.identity_review_id)))
 +(SELECT count(*) FROM linen_review_photo_seals s LEFT JOIN linen_found_acceptances f ON f.id=s.found_acceptance_id LEFT JOIN linen_identity_reviews r ON r.id=s.identity_review_id WHERE
  s.manifest_content IS DISTINCT FROM linen_review_photo_manifest(s.found_acceptance_id,s.identity_review_id) OR
  s.manifest_sha256<>encode(sha256(convert_to(s.manifest_content,'UTF8')),'hex') OR jsonb_array_length(s.manifest_content::jsonb)<>s.photo_count OR
  s.actor_id IS DISTINCT FROM CASE WHEN s.version=2 THEN r.voided_by ELSE coalesce(f.decided_by,r.decided_by) END OR
  (s.version=1 AND s.status IS DISTINCT FROM CASE WHEN r.status='VOID' THEN 'APPROVED' ELSE coalesce(f.status,r.status) END) OR
  (s.version=2 AND (s.status<>'VOID' OR r.status IS DISTINCT FROM 'VOID')))
 +(SELECT count(*) FROM (SELECT a.tenant_id,a.property_id,a.object_id,a.action,a.details,count(*) FROM audit_events a WHERE a.action='LINEN_REVIEW_PHOTO_UPLOADED' GROUP BY a.tenant_id,a.property_id,a.object_id,a.action,a.details EXCEPT
  SELECT o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload,count(*) FROM outbox o WHERE o.event_type='LINEN_REVIEW_PHOTO_UPLOADED' GROUP BY o.tenant_id,o.property_id,o.object_id,o.event_type,o.payload) missing_outbox)
 +(SELECT CASE WHEN count(*)=4 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN ('linen_review_photo_preserve','linen_found_photo_seal','linen_identity_photo_seal','linen_review_photo_seal_preserve') AND tgenabled='O');
"@
    $opsReviewPhotoProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsReviewPhotoSql
    if($LASTEXITCODE -ne 0 -or $opsReviewPhotoProblems.Trim() -ne '0'){throw 'Restored review photos lost original requester evidence, fixed final manifests, independent decisions or audit/outbox links'}
    Write-Host 'Review photos retain original uploader identity, immutable photo metadata, frozen decision manifests and matching audit/outbox records.'

    $opsRewashProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM linen_quality_lots q WHERE (q.source_return_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM linen_returns t WHERE t.id=q.source_return_id AND t.batch_id=q.batch_id AND t.held_quantity=q.quantity AND t.received_by=q.receiver_id)) OR (q.source_rewash_return_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM linen_rewash_returns t WHERE t.id=q.source_rewash_return_id AND t.batch_id=q.batch_id AND t.held_quantity=q.quantity AND t.received_by=q.receiver_id)) OR q.quantity<(SELECT COALESCE(sum(r.quantity),0) FROM linen_rewashes r WHERE r.lot_id=q.id)+(SELECT COALESCE(sum(a.quantity),0) FROM linen_quality_releases a WHERE a.lot_id=q.id AND a.status IN ('REVIEW','APPROVED'))+(SELECT COALESCE(sum(d.quantity),0) FROM linen_disposals d WHERE d.lot_id=q.id AND d.status IN ('REVIEW','APPROVED','DISPOSED')))+(SELECT count(*) FROM linen_rewashes r WHERE r.accepted_quantity<>(SELECT COALESCE(sum(t.accepted_quantity),0) FROM linen_rewash_returns t WHERE t.rewash_id=r.id) OR r.held_quantity<>(SELECT COALESCE(sum(t.held_quantity),0) FROM linen_rewash_returns t WHERE t.rewash_id=r.id))+(SELECT count(*) FROM linen_quality_releases a JOIN linen_quality_lots q ON q.id=a.lot_id WHERE a.status='APPROVED' AND (a.decided_by=a.requested_by OR a.decided_by=q.receiver_id))+(SELECT count(*) FROM linen_batches b WHERE b.held_quantity<(SELECT COALESCE(sum(r.accepted_quantity),0) FROM linen_rewashes r WHERE r.batch_id=b.id)+(SELECT COALESCE(sum(a.quantity),0) FROM linen_quality_releases a WHERE a.batch_id=b.id AND a.status='APPROVED')+(SELECT COALESCE(sum(d.quantity),0) FROM linen_disposals d WHERE d.batch_id=b.id AND d.status='DISPOSED'))+(SELECT count(*) FROM linen_returns r WHERE r.held_quantity>0 AND NOT EXISTS(SELECT 1 FROM linen_quality_lots q WHERE q.source_return_id=r.id))+(SELECT count(*) FROM linen_rewash_returns r WHERE r.held_quantity>0 AND NOT EXISTS(SELECT 1 FROM linen_quality_lots q WHERE q.source_rewash_return_id=r.id))"
    if($LASTEXITCODE -ne 0 -or $opsRewashProblems.Trim() -ne '0'){throw 'Restored linen quality allocation/rewash/release integrity checks failed'}
    $opsDisposalProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM linen_disposals d JOIN linen_quality_lots q ON q.id=d.lot_id WHERE (d.status IN ('APPROVED','DISPOSED','REJECTED') AND (d.decided_by=d.requested_by OR d.decided_by=q.receiver_id)) OR (d.status='DISPOSED' AND (d.disposed_by=d.decided_by OR d.disposal_date<(d.decided_at AT TIME ZONE 'Asia/Shanghai')::date OR d.disposal_date>(d.recorded_at AT TIME ZONE 'Asia/Shanghai')::date OR length(trim(d.reference))=0 OR length(trim(d.witness))=0 OR length(trim(d.evidence))=0 OR (SELECT count(*) FROM outbox o WHERE o.object_id=d.id AND o.tenant_id=d.tenant_id AND o.property_id=d.property_id AND o.event_type='LINEN_DISPOSAL_DISPOSED' AND (o.payload->>'quantity')::integer=d.quantity AND o.payload->>'reference'=d.reference)<>1)) OR (SELECT count(*) FROM audit_events a WHERE a.object_id=d.id AND a.tenant_id=d.tenant_id AND a.property_id=d.property_id)<>d.version+1 OR (SELECT count(*) FROM outbox o WHERE o.object_id=d.id AND o.tenant_id=d.tenant_id AND o.property_id=d.property_id)<>d.version+1"
    if($LASTEXITCODE -ne 0 -or $opsDisposalProblems.Trim() -ne '0'){throw 'Restored linen disposal independent review/execution/evidence/event integrity checks failed'}
    $opsLaundryBillingProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM linen_charge_terms t JOIN linen_batches p ON p.id=t.batch_id WHERE (t.status='APPROVED' AND (t.decided_by=t.created_by OR t.decided_by=p.sent_by)) OR (SELECT count(*) FROM audit_events a WHERE a.object_id=t.id AND a.tenant_id=t.tenant_id AND a.property_id=t.property_id)<>t.version+1 OR (SELECT count(*) FROM outbox o WHERE o.object_id=t.id AND o.tenant_id=t.tenant_id AND o.property_id=t.property_id)<>t.version+1)+(SELECT count(*) FROM linen_bills b JOIN linen_charge_terms t ON t.id=b.terms_id WHERE t.status<>'APPROVED' OR b.amount<>round(b.quantity*b.unit_price,2) OR (b.submitted_at IS NOT NULL AND b.quantity<>(SELECT COALESCE(sum(a.quantity),0) FROM linen_bill_allocations a WHERE a.bill_id=b.id)) OR (b.confirmed_by IS NOT NULL AND (b.confirmed_by=b.created_by OR NOT b.evidence_verified OR EXISTS(SELECT 1 FROM linen_bill_allocations a JOIN linen_returns r ON r.id=a.receipt_id WHERE a.bill_id=b.id AND r.received_by=b.confirmed_by))) OR (b.order_snapshot IS NOT NULL AND ((b.order_snapshot->>'batchId')::uuid IS DISTINCT FROM b.batch_id OR (b.order_snapshot->>'termsId')::uuid IS DISTINCT FROM b.terms_id OR (b.order_snapshot->>'agreedUnitPrice')::numeric IS DISTINCT FROM t.unit_price OR b.order_snapshot->>'basis' IS DISTINCT FROM 'ORIGINAL_ACCEPTED')) OR (SELECT count(*) FROM audit_events a WHERE a.object_id=b.id AND a.tenant_id=b.tenant_id AND a.property_id=b.property_id)<>b.version+1 OR (SELECT count(*) FROM outbox o WHERE o.object_id=b.id AND o.tenant_id=b.tenant_id AND o.property_id=b.property_id)<>b.version+1)+(SELECT count(*) FROM linen_bill_allocations a JOIN linen_returns r ON r.id=a.receipt_id WHERE a.batch_id<>r.batch_id OR a.quantity>r.accepted_quantity)+(SELECT count(*) FROM (SELECT a.receipt_id FROM linen_bill_allocations a JOIN linen_bills b ON b.id=a.bill_id JOIN linen_returns r ON r.id=a.receipt_id WHERE b.status IN ('SUBMITTED','DISPUTED','CONFIRMED') GROUP BY a.receipt_id,r.accepted_quantity HAVING sum(a.quantity)>r.accepted_quantity) overbilled)"
    if($LASTEXITCODE -ne 0 -or $opsLaundryBillingProblems.Trim() -ne '0'){throw 'Restored laundry approved terms/original accepted allocation/independent billing review integrity checks failed'}
    $opsLinenReportProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM audit_events a WHERE a.action='LINEN_REPORT_EXPORTED' AND (a.details->>'metricVersion' IS DISTINCT FROM 'linen-cohort-v1' OR a.details->>'dateBasis' IS DISTINCT FROM 'ORIGINAL_SENT_DATE' OR a.details->>'stateBasis' IS DISTINCT FROM 'CURRENT_AT_GENERATION' OR (a.details->>'rows')::integer<0 OR (SELECT count(*) FROM outbox o WHERE o.tenant_id=a.tenant_id AND o.property_id=a.property_id AND o.object_id=a.object_id AND o.event_type=a.action AND o.payload=a.details)<>1))+(SELECT count(*) FROM outbox o WHERE o.event_type='LINEN_REPORT_EXPORTED' AND NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.tenant_id=o.tenant_id AND a.property_id=o.property_id AND a.object_id=o.object_id AND a.action=o.event_type AND a.details=o.payload))+(4-(SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND indexname IN ('linen_reporting_cohort','linen_reporting_releases','linen_reporting_disposals','linen_reporting_bills')))"
    if($LASTEXITCODE -ne 0 -or $opsLinenReportProblems.Trim() -ne '0'){throw 'Restored linen report version/cohort/export audit/index checks failed'}
    $opsGroupMappingProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM linen_spec_mappings m WHERE (m.status IN ('ACTIVE','REJECTED','RETIRED') AND m.decided_by=m.requested_by) OR (m.status='RETIRED' AND (m.retired_by=m.requested_by OR m.retired_at<m.decided_at)) OR (SELECT count(*) FROM audit_events a WHERE a.tenant_id=m.tenant_id AND a.property_id=m.property_id AND a.object_id=m.id)<>m.version+1 OR (SELECT count(*) FROM outbox o WHERE o.tenant_id=m.tenant_id AND o.property_id=m.property_id AND o.object_id=m.id)<>m.version+1)+(SELECT count(*) FROM (SELECT spec_id FROM linen_spec_mappings WHERE status IN ('REVIEW','ACTIVE') GROUP BY spec_id HAVING count(*)>1) duplicate_current)+(SELECT count(*) FROM linen_group_specs g WHERE g.unit<>U&'\4EF6' OR (SELECT count(*) FROM audit_events a WHERE a.tenant_id=g.tenant_id AND a.object_id=g.id)<>g.version+1 OR (SELECT count(*) FROM outbox o WHERE o.tenant_id=g.tenant_id AND o.object_id=g.id)<>g.version+1)+(SELECT count(*) FROM audit_events a WHERE a.action IN ('LINEN_SPEC_MAPPING_ACTIVE','LINEN_SPEC_MAPPING_REJECTED','LINEN_SPEC_MAPPING_CANCELLED','LINEN_SPEC_MAPPING_RETIRED') AND (a.details->>'classificationBasis' IS DISTINCT FROM 'CURRENT_APPROVED_MAPPING' OR NOT (a.details->>'originalBatchesUnchanged')::boolean))"
    if($LASTEXITCODE -ne 0 -or $opsGroupMappingProblems.Trim() -ne '0'){throw 'Restored group linen catalog/independent mapping/current uniqueness/audit history checks failed'}
    $opsGroupSnapshotProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM linen_group_snapshots s WHERE s.payload_sha256<>encode(sha256(convert_to(s.payload,'UTF8')),'hex') OR s.csv_sha256<>encode(sha256(convert_to(s.csv_content,'UTF8')),'hex') OR s.payload::jsonb->>'snapshotId' IS DISTINCT FROM s.id::text OR s.payload::jsonb->>'snapshotVersion' IS DISTINCT FROM 'linen-group-snapshot-v1' OR s.payload::jsonb->>'stateBasis' IS DISTINCT FROM 'SAVED_AT_GENERATION' OR s.payload::jsonb->>'classificationBasis' IS DISTINCT FROM 'SAVED_APPROVED_MAPPING' OR jsonb_array_length(s.payload::jsonb->'batches')<>s.batch_count OR jsonb_array_length(s.payload::jsonb->'properties')<>s.property_count OR (SELECT count(*) FROM linen_group_snapshot_properties p WHERE p.snapshot_id=s.id)<>s.property_count OR (SELECT count(*) FROM audit_events a WHERE a.object_id=s.id AND a.tenant_id=s.tenant_id AND a.action='LINEN_GROUP_SNAPSHOT_CREATED')<>s.property_count OR (SELECT COALESCE(sum((g->>'batch_count')::bigint),0) FROM jsonb_array_elements(s.payload::jsonb->'groups') g)<>s.batch_count OR (SELECT COALESCE(sum((g->>'sent_quantity')::bigint),0) FROM jsonb_array_elements(s.payload::jsonb->'groups') g)<>(SELECT COALESCE(sum((b->>'sent_quantity')::bigint),0) FROM jsonb_array_elements(s.payload::jsonb->'batches') b))+(SELECT count(*) FROM linen_group_snapshots s CROSS JOIN LATERAL jsonb_array_elements(s.payload::jsonb->'batches') b WHERE (b->>'received_quantity')::bigint<>(b->>'accepted_quantity')::bigint+(b->>'held_quantity')::bigint OR (b->>'unresolved_quality_quantity')::bigint<>(b->>'held_quantity')::bigint-(b->>'quality_recovered_quantity')::bigint-(b->>'disposed_quantity')::bigint OR NOT (s.payload::jsonb->'sources' ? (b->>'id')) OR ((b->>'mapping_id') IS NULL)<>((b->>'group_spec_id') IS NULL) OR NOT EXISTS(SELECT 1 FROM linen_group_snapshot_properties sp WHERE sp.snapshot_id=s.id AND sp.property_id=(b->>'property_id')::uuid) OR (b->>'accepted_quantity')::bigint<>(SELECT COALESCE(sum((r->>'accepted_quantity')::bigint),0) FROM jsonb_array_elements(s.payload::jsonb->'sources'->(b->>'id')->'returns') r) OR (b->>'held_quantity')::bigint<>(SELECT COALESCE(sum((r->>'held_quantity')::bigint),0) FROM jsonb_array_elements(s.payload::jsonb->'sources'->(b->>'id')->'returns') r) OR (b->>'quality_recovered_quantity')::bigint<>(SELECT COALESCE(sum((r->>'accepted_quantity')::bigint),0) FROM jsonb_array_elements(s.payload::jsonb->'sources'->(b->>'id')->'rewashReturns') r)+(SELECT COALESCE(sum((r->>'quantity')::bigint),0) FROM jsonb_array_elements(s.payload::jsonb->'sources'->(b->>'id')->'qualityReleases') r WHERE r->>'status'='APPROVED') OR (b->>'disposed_quantity')::bigint<>(SELECT COALESCE(sum((r->>'quantity')::bigint),0) FROM jsonb_array_elements(s.payload::jsonb->'sources'->(b->>'id')->'disposals') r WHERE r->>'status'='DISPOSED'))+(SELECT count(*) FROM audit_events a JOIN linen_group_snapshots s ON s.id=a.object_id AND s.tenant_id=a.tenant_id WHERE a.action IN ('LINEN_GROUP_SNAPSHOT_CREATED','LINEN_GROUP_SNAPSHOT_DOWNLOADED') AND (a.details->>'payloadSha256' IS DISTINCT FROM s.payload_sha256 OR a.details->>'csvSha256' IS DISTINCT FROM s.csv_sha256 OR (SELECT count(*) FROM outbox o WHERE o.tenant_id=a.tenant_id AND o.property_id=a.property_id AND o.object_id=a.object_id AND o.event_type=a.action AND o.payload=a.details)<>(SELECT count(*) FROM audit_events same WHERE same.tenant_id=a.tenant_id AND same.property_id=a.property_id AND same.object_id=a.object_id AND same.action=a.action AND same.details=a.details)))+(2-(SELECT count(*) FROM pg_trigger WHERE tgname IN ('linen_group_snapshot_immutable','linen_group_snapshot_scope_immutable') AND tgenabled='O'))"
    if($LASTEXITCODE -ne 0 -or $opsGroupSnapshotProblems.Trim() -ne '0'){throw 'Restored saved group snapshot byte hashes/count conservation/frozen classification/audit/immutability checks failed'}
    $opsSnapshotReviewProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM linen_snapshot_reviews v JOIN linen_group_snapshots s ON s.id=v.snapshot_id WHERE v.requested_by<>s.created_by OR v.reviewer_id=v.requested_by OR v.payload_sha256<>s.payload_sha256 OR v.csv_sha256<>s.csv_sha256 OR (v.status IN ('APPROVED','REJECTED') AND v.decided_by<>v.reviewer_id) OR (SELECT count(*) FROM audit_events a WHERE a.tenant_id=v.tenant_id AND a.object_id=v.id)<>(v.version+1)*s.property_count OR (SELECT count(*) FROM outbox o WHERE o.tenant_id=v.tenant_id AND o.object_id=v.id)<>(v.version+1)*s.property_count)+(SELECT count(*) FROM linen_snapshot_shares g JOIN linen_snapshot_reviews v ON v.id=g.review_id JOIN linen_group_snapshots s ON s.id=g.snapshot_id WHERE v.status<>'APPROVED' OR v.snapshot_id<>g.snapshot_id OR g.granted_by<>s.created_by OR g.recipient_id=g.granted_by OR g.expires_at<=g.granted_at OR (g.status='REVOKED' AND g.revoked_by<>g.granted_by) OR (SELECT count(*) FROM audit_events a WHERE a.tenant_id=g.tenant_id AND a.object_id=g.id)<>(g.version+1)*s.property_count OR (SELECT count(*) FROM outbox o WHERE o.tenant_id=g.tenant_id AND o.object_id=g.id)<>(g.version+1)*s.property_count)+(SELECT count(*) FROM (SELECT snapshot_id FROM linen_snapshot_reviews WHERE status IN ('REVIEW','APPROVED') GROUP BY snapshot_id HAVING count(*)>1) duplicate_review)+(SELECT count(*) FROM audit_events a WHERE a.action LIKE 'LINEN_SNAPSHOT_REVIEW_%' OR a.action LIKE 'LINEN_SNAPSHOT_SHARE_%')-(SELECT count(*) FROM outbox o WHERE o.event_type LIKE 'LINEN_SNAPSHOT_REVIEW_%' OR o.event_type LIKE 'LINEN_SNAPSHOT_SHARE_%')"
    if($LASTEXITCODE -ne 0 -or $opsSnapshotReviewProblems.Trim() -ne '0'){throw 'Restored snapshot review hash/independent actor/share ownership/deadline/audit checks failed'}
    $opsCertificateProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM linen_snapshot_review_exports e JOIN linen_snapshot_reviews r ON r.id=e.review_id JOIN linen_group_snapshots s ON s.id=e.snapshot_id WHERE r.tenant_id<>e.tenant_id OR r.snapshot_id<>e.snapshot_id OR r.status='REVIEW' OR e.payload_sha256<>encode(sha256(convert_to(e.payload,'UTF8')),'hex') OR e.html_sha256<>encode(sha256(convert_to(e.html_content,'UTF8')),'hex') OR e.payload::jsonb->>'certificateVersion' IS DISTINCT FROM 'linen-review-certificate-v1' OR e.payload::jsonb->>'certificateId' IS DISTINCT FROM e.id::text OR e.payload::jsonb->>'snapshotId' IS DISTINCT FROM s.id::text OR e.payload::jsonb->>'reviewId' IS DISTINCT FROM r.id::text OR e.payload::jsonb->>'status' IS DISTINCT FROM r.status OR (e.payload::jsonb->>'reviewVersion')::integer IS DISTINCT FROM r.version OR e.payload::jsonb->>'reviewerId' IS DISTINCT FROM r.reviewer_id::text OR e.payload::jsonb->>'decidedBy' IS DISTINCT FROM r.decided_by::text OR e.payload::jsonb->>'decisionNote' IS DISTINCT FROM r.decision_note OR e.payload::jsonb->>'originalPayloadSha256' IS DISTINCT FROM s.payload_sha256 OR e.payload::jsonb->>'originalCsvSha256' IS DISTINCT FROM s.csv_sha256 OR e.payload::jsonb->'properties' IS DISTINCT FROM s.payload::jsonb->'properties' OR (SELECT count(*) FROM audit_events a WHERE a.object_id=e.id AND a.action='LINEN_REVIEW_CERTIFICATE_CREATED')<>s.property_count OR EXISTS(SELECT 1 FROM linen_group_snapshot_properties p WHERE p.snapshot_id=s.id AND NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=e.id AND a.property_id=p.property_id AND a.action='LINEN_REVIEW_CERTIFICATE_DOWNLOADED')))+(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action AS kind,details AS data,count(*) AS n FROM audit_events WHERE action LIKE 'LINEN_REVIEW_CERTIFICATE_%' GROUP BY tenant_id,property_id,object_id,action,details EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'LINEN_REVIEW_CERTIFICATE_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events)+(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'LINEN_REVIEW_CERTIFICATE_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'LINEN_REVIEW_CERTIFICATE_%') THEN 0 ELSE 1 END)+(SELECT CASE WHEN count(*)=2 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgrelid='linen_snapshot_review_exports'::regclass AND tgname IN ('linen_review_export_immutable','linen_review_export_binding') AND tgenabled='O')"
    if($LASTEXITCODE -ne 0 -or $opsCertificateProblems.Trim() -ne '0'){throw 'Restored review certificate bytes/hash/terminal decision/scope/audit checks failed'}
    Write-Host 'Review certificates retain immutable JSON/HTML, original snapshot hashes, terminal decision, full store scope and matching download audit/outbox.'
    $opsDenominatorProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM operating_denominators d WHERE d.metric_version<>'operating-day-v1' OR d.business_date>=(d.requested_at AT TIME ZONE 'Asia/Shanghai')::date OR d.occupied_room_nights>d.available_rooms OR d.available_rooms>d.room_capacity OR d.cleaned_rooms>d.room_capacity OR (d.status IN ('APPROVED','REJECTED','VOID') AND d.decided_by=d.requested_by) OR (d.status='VOID' AND d.voided_by=d.requested_by) OR (SELECT count(*) FROM audit_events a WHERE a.tenant_id=d.tenant_id AND a.property_id=d.property_id AND a.object_id=d.id AND a.action LIKE 'OPERATING_DENOMINATOR_%')<>d.version+1 OR NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=d.id AND a.action='OPERATING_DENOMINATOR_REQUESTED' AND a.actor_id=d.requested_by AND a.details->>'businessDate'=d.business_date::text AND (a.details->>'roomCapacity')::integer=d.room_capacity AND (a.details->>'availableRooms')::integer=d.available_rooms AND (a.details->>'occupiedRoomNights')::integer=d.occupied_room_nights AND (a.details->>'cleanedRooms')::integer=d.cleaned_rooms AND a.details->>'sourceReference'=d.source_reference AND a.details->>'note'=d.request_note))+(SELECT count(*) FROM (SELECT tenant_id,property_id,business_date FROM operating_denominators WHERE status IN ('REVIEW','APPROVED') GROUP BY tenant_id,property_id,business_date HAVING count(*)>1) duplicates)+(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'OPERATING_DENOMINATOR_%' GROUP BY tenant_id,property_id,object_id,action,details EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'OPERATING_DENOMINATOR_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events)+(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'OPERATING_DENOMINATOR_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'OPERATING_DENOMINATOR_%') THEN 0 ELSE 1 END)+(SELECT CASE WHEN count(*)=1 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgrelid='operating_denominators'::regclass AND tgname='operating_denominator_preserve' AND tgenabled='O')"
    if($LASTEXITCODE -ne 0 -or $opsDenominatorProblems.Trim() -ne '0'){throw 'Restored operating denominator capacity/date/independent review/original evidence/audit checks failed'}
    Write-Host 'Daily operating denominators retain frozen capacity and source evidence, closed Shanghai dates, independent approvals/voids, unique current days and audit/outbox.'
    $opsGroupPriceProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM group_reference_prices p WHERE p.unit_price<0 OR p.basis<>'CNY_TAX_INCLUSIVE_EX_FREIGHT_PER_BASE_UNIT' OR (p.status IN ('APPROVED','REJECTED','RETIRED') AND p.decided_by=p.requested_by) OR (p.status='RETIRED' AND p.retired_by=p.requested_by) OR NOT EXISTS(SELECT 1 FROM group_reference_price_items m WHERE m.price_id=p.id AND m.property_id=p.anchor_property_id) OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action LIKE 'GROUP_REFERENCE_PRICE_%')<>(p.version+1)*(SELECT count(DISTINCT property_id) FROM group_reference_price_items WHERE price_id=p.id))+(SELECT count(*) FROM group_reference_price_items m JOIN group_reference_prices p ON p.id=m.price_id WHERE p.tenant_id<>m.tenant_id OR p.status<>m.status OR m.item_snapshot->>'unit' IS DISTINCT FROM p.unit OR m.item_snapshot->>'id' IS DISTINCT FROM m.item_id::text OR m.item_snapshot->>'propertyId' IS DISTINCT FROM m.property_id::text)+(SELECT count(*) FROM (SELECT tenant_id,item_id FROM group_reference_price_items WHERE status IN ('REVIEW','APPROVED') GROUP BY tenant_id,item_id HAVING count(*)>1) duplicates)+(SELECT count(*) FROM group_reference_prices p WHERE EXISTS(SELECT 1 FROM group_reference_price_items m WHERE m.price_id=p.id AND NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=p.id AND a.property_id=m.property_id AND a.action='GROUP_REFERENCE_PRICE_REQUESTED' AND a.actor_id=p.requested_by AND a.details->>'unitPrice'=p.unit_price::text AND a.details->>'sourceReference'=p.source_reference AND a.details->>'definition'=p.definition AND EXISTS(SELECT 1 FROM jsonb_array_elements(a.details->'localItems') j WHERE j->>'item_id'=m.item_id::text AND (j->>'item_snapshot')::jsonb=m.item_snapshot))))+(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'GROUP_REFERENCE_PRICE_%' GROUP BY tenant_id,property_id,object_id,action,details EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'GROUP_REFERENCE_PRICE_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events)+(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'GROUP_REFERENCE_PRICE_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'GROUP_REFERENCE_PRICE_%') THEN 0 ELSE 1 END)+(SELECT CASE WHEN count(*)=2 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN ('group_reference_price_preserve','group_reference_price_item_preserve') AND tgenabled='O')"
    if($LASTEXITCODE -ne 0 -or $opsGroupPriceProblems.Trim() -ne '0'){throw 'Restored group reference price original evidence/members/independent review/current uniqueness/audit checks failed'}
    Write-Host 'Group reference prices retain original decimal price and member snapshots, independent decisions, unique current membership and per-store audit/outbox.'
    $opsConsumptionReviewProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM consumption_period_reviews r WHERE r.metric_version<>'consumption-completeness-v1' OR r.source_sha256<>encode(sha256(convert_to(r.source_content,'UTF8')),'hex') OR r.source_count<>jsonb_array_length(r.source_content::jsonb) OR r.source_count>2000 OR (r.source_count=0 AND NOT r.confirmed_zero) OR r.end_date-r.start_date>30 OR r.end_date>=(r.requested_at AT TIME ZONE 'Asia/Shanghai')::date OR (r.status IN ('APPROVED','REJECTED','VOID') AND (r.decided_by=r.requested_by OR EXISTS(SELECT 1 FROM jsonb_array_elements(r.source_content::jsonb) j WHERE j->>'actorId'=r.decided_by::text OR EXISTS(SELECT 1 FROM jsonb_array_elements(COALESCE(j->'corrections','[]'::jsonb)) c WHERE c->>'requestedBy'=r.decided_by::text OR c->>'decidedBy'=r.decided_by::text)))) OR (r.status='VOID' AND (r.voided_by=r.requested_by OR EXISTS(SELECT 1 FROM jsonb_array_elements(r.source_content::jsonb) j WHERE j->>'actorId'=r.voided_by::text OR EXISTS(SELECT 1 FROM jsonb_array_elements(COALESCE(j->'corrections','[]'::jsonb)) c WHERE c->>'requestedBy'=r.voided_by::text OR c->>'decidedBy'=r.voided_by::text)))) OR (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.tenant_id=r.tenant_id AND a.property_id=r.property_id AND a.action LIKE 'CONSUMPTION_REVIEW_%')<>r.version+1 OR NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=r.id AND a.action='CONSUMPTION_REVIEW_REQUESTED' AND a.actor_id=r.requested_by AND a.details->>'sourceSha256'=r.source_sha256 AND (a.details->>'sourceCount')::integer=r.source_count AND a.details->>'scopeDescription'=r.scope_description AND a.details->>'sourceReference'=r.source_reference AND a.details->>'start'=r.start_date::text AND a.details->>'end'=r.end_date::text))+(SELECT count(*) FROM (SELECT tenant_id,property_id,start_date,end_date FROM consumption_period_reviews WHERE status IN ('REVIEW','APPROVED') GROUP BY tenant_id,property_id,start_date,end_date HAVING count(*)>1) duplicate_periods)+(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'CONSUMPTION_REVIEW_%' GROUP BY tenant_id,property_id,object_id,action,details EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'CONSUMPTION_REVIEW_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events)+(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'CONSUMPTION_REVIEW_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'CONSUMPTION_REVIEW_%') THEN 0 ELSE 1 END)+(SELECT CASE WHEN count(*)=1 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgrelid='consumption_period_reviews'::regclass AND tgname='consumption_review_preserve' AND tgenabled='O')"
    if($LASTEXITCODE -ne 0 -or $opsConsumptionReviewProblems.Trim() -ne '0'){throw 'Restored consumption review source hash/closed period/independent actors/original evidence/audit checks failed'}
    Write-Host 'Consumption period reviews retain original source bytes/hash, declared scope, independent decisions, unique current periods and matching audit/outbox; later source changes do not overwrite history.'
    $opsComparisonScopeProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM comparison_scopes s WHERE s.evidence_sha256<>encode(sha256(convert_to(s.evidence_payload,'UTF8')),'hex') OR s.property_count<>jsonb_array_length(s.evidence_payload::jsonb->'properties') OR s.property_count<>(SELECT count(*) FROM comparison_scope_members m WHERE m.scope_id=s.id) OR NOT EXISTS(SELECT 1 FROM comparison_scope_members m WHERE m.scope_id=s.id AND m.property_id=s.anchor_property_id) OR (s.status IN ('APPROVED','REJECTED','RETIRED') AND s.decided_by=s.requested_by) OR (s.status='RETIRED' AND s.retired_by=s.requested_by) OR (SELECT count(*) FROM audit_events a WHERE a.object_id=s.id AND a.action LIKE 'COMPARISON_SCOPE_%')<>(s.version+1)*s.property_count)+(SELECT count(*) FROM comparison_scope_members m JOIN comparison_scopes s ON s.id=m.scope_id WHERE m.tenant_id<>s.tenant_id OR m.start_date<>s.start_date OR m.end_date<>s.end_date OR m.status<>s.status OR NOT EXISTS(SELECT 1 FROM jsonb_array_elements(s.evidence_payload::jsonb->'properties') p WHERE p->>'propertyId'=m.property_id::text) OR NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=s.id AND a.property_id=m.property_id AND a.action='COMPARISON_SCOPE_REQUESTED' AND a.actor_id=s.requested_by AND a.details->>'evidenceSha256'=s.evidence_sha256 AND a.details->'localProfile'->>'property_id'=m.property_id::text AND a.details->'localProfile'->>'room_type_mix'=m.room_type_mix AND a.details->'localProfile'->>'service_standard'=m.service_standard AND a.details->'localProfile'->>'operating_conditions'=m.operating_conditions AND a.details->'localProfile'->>'exclusions'=m.exclusions AND a.details->'localProfile'->>'evidence_reference'=m.evidence_reference))+(SELECT count(*) FROM comparison_scopes s CROSS JOIN LATERAL jsonb_array_elements(s.evidence_payload::jsonb->'properties') p WHERE NOT EXISTS(SELECT 1 FROM consumption_period_reviews r WHERE r.id=(p->>'consumptionReviewId')::uuid AND r.tenant_id=s.tenant_id AND r.property_id=(p->>'propertyId')::uuid AND r.start_date=s.start_date AND r.end_date=s.end_date AND r.source_sha256=p->>'consumptionSourceSha256') OR EXISTS(SELECT 1 FROM jsonb_array_elements(p->'denominatorRecords') d WHERE NOT EXISTS(SELECT 1 FROM operating_denominators v WHERE v.id=(d->>'id')::uuid AND v.tenant_id=s.tenant_id AND v.property_id=(p->>'propertyId')::uuid AND v.business_date::text=d->>'day' AND v.occupied_room_nights=(d->>'occupied_room_nights')::integer)) OR EXISTS(SELECT 1 FROM jsonb_array_elements(p->'groupPriceItems') g WHERE NOT EXISTS(SELECT 1 FROM group_reference_prices v JOIN group_reference_price_items i ON i.price_id=v.id WHERE v.id=(g->>'price_id')::uuid AND v.tenant_id=s.tenant_id AND i.item_id=(g->>'item_id')::uuid AND i.property_id=(p->>'propertyId')::uuid AND v.unit_price=(g->>'unit_price')::numeric)))+(SELECT count(*) FROM (SELECT tenant_id,property_id,start_date,end_date FROM comparison_scope_members WHERE status IN ('REVIEW','APPROVED') GROUP BY tenant_id,property_id,start_date,end_date HAVING count(*)>1) duplicates)+(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'COMPARISON_SCOPE_%' GROUP BY tenant_id,property_id,object_id,action,details EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'COMPARISON_SCOPE_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events)+(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'COMPARISON_SCOPE_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'COMPARISON_SCOPE_%') THEN 0 ELSE 1 END)+(SELECT CASE WHEN count(*)=2 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN ('comparison_scope_preserve','comparison_scope_member_preserve') AND tgenabled='O')"
    if($LASTEXITCODE -ne 0 -or $opsComparisonScopeProblems.Trim() -ne '0'){throw 'Restored comparison scope evidence/hash/profiles/independent decisions/source references/audit checks failed'}
    Write-Host 'Comparison scopes retain fixed per-store profiles, denominator/source/price evidence and hashes, independent decisions, member history and per-store audit/outbox.'
    $opsComparisonArchiveProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM comparison_archives a JOIN comparison_scopes s ON s.id=a.scope_id WHERE s.tenant_id<>a.tenant_id OR a.scope_version<>1 OR a.evidence_sha256<>s.evidence_sha256 OR a.payload_sha256<>encode(sha256(convert_to(a.payload,'UTF8')),'hex') OR a.html_sha256<>encode(sha256(convert_to(a.html_content,'UTF8')),'hex') OR a.payload::jsonb->>'archiveVersion' IS DISTINCT FROM 'comparison-archive-v1' OR a.payload::jsonb->>'archiveId' IS DISTINCT FROM a.id::text OR a.payload::jsonb->>'scopeId' IS DISTINCT FROM s.id::text OR a.payload::jsonb->>'originalScopeEvidence' IS DISTINCT FROM s.evidence_payload OR a.payload::jsonb->>'scopeEvidenceSha256' IS DISTINCT FROM s.evidence_sha256 OR a.payload::jsonb->>'createdBy' IS DISTINCT FROM a.created_by::text OR a.payload::jsonb->>'note' IS DISTINCT FROM a.note OR a.payload::jsonb->>'savedScopeStatus' IS DISTINCT FROM 'APPROVED' OR a.payload::jsonb->>'savedInputState' IS DISTINCT FROM 'APPROVED_CURRENT' OR a.payload::jsonb->'scope'->>'decidedBy' IS DISTINCT FROM s.decided_by::text OR a.payload::jsonb->'scope'->>'decisionNote' IS DISTINCT FROM s.decision_note OR jsonb_array_length(a.payload::jsonb->'comparisonRows')<>s.property_count OR (SELECT count(*) FROM audit_events e WHERE e.object_id=a.id AND e.action='COMPARISON_ARCHIVE_CREATED')<>s.property_count)+(SELECT count(*) FROM comparison_archives a CROSS JOIN LATERAL jsonb_array_elements(a.payload::jsonb->'comparisonRows') p WHERE NOT EXISTS(SELECT 1 FROM comparison_scope_members m WHERE m.scope_id=a.scope_id AND m.property_id=(p->>'propertyId')::uuid) OR NOT EXISTS(SELECT 1 FROM consumption_period_reviews r WHERE r.id=(p->'consumptionReview'->>'id')::uuid AND r.tenant_id=a.tenant_id AND r.property_id=(p->>'propertyId')::uuid AND r.source_content=p->'consumptionReview'->>'originalSourceContent' AND r.source_sha256=p->'consumptionReview'->>'sourceSha256') OR EXISTS(SELECT 1 FROM jsonb_array_elements(p->'denominatorEvidence') d WHERE NOT EXISTS(SELECT 1 FROM operating_denominators r WHERE r.id=(d->>'id')::uuid AND r.tenant_id=a.tenant_id AND r.property_id=(p->>'propertyId')::uuid AND r.source_reference=d->>'source_reference' AND r.occupied_room_nights=(d->>'occupied_room_nights')::integer)) OR EXISTS(SELECT 1 FROM jsonb_array_elements(p->'groupPriceEvidence') g WHERE NOT EXISTS(SELECT 1 FROM group_reference_prices r WHERE r.id=(g->>'id')::uuid AND r.tenant_id=a.tenant_id AND r.unit_price=(g->>'unit_price')::numeric AND r.source_reference=g->>'source_reference')))+(SELECT count(*) FROM comparison_archives a CROSS JOIN LATERAL jsonb_array_elements(a.payload::jsonb->'profiles') p WHERE NOT EXISTS(SELECT 1 FROM comparison_scope_members m WHERE m.scope_id=a.scope_id AND m.property_id=(p->>'property_id')::uuid AND m.room_type_mix=p->>'room_type_mix' AND m.service_standard=p->>'service_standard' AND m.operating_conditions=p->>'operating_conditions' AND m.exclusions=p->>'exclusions' AND m.evidence_reference=p->>'evidence_reference'))+(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'COMPARISON_ARCHIVE_%' GROUP BY tenant_id,property_id,object_id,action,details EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'COMPARISON_ARCHIVE_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events)+(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'COMPARISON_ARCHIVE_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'COMPARISON_ARCHIVE_%') THEN 0 ELSE 1 END)+(SELECT CASE WHEN count(*)=2 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgrelid='comparison_archives'::regclass AND tgname IN ('comparison_archive_immutable','comparison_archive_binding') AND tgenabled='O')"
    if($LASTEXITCODE -ne 0 -or $opsComparisonArchiveProblems.Trim() -ne '0'){throw 'Restored comparison archive raw files/hash/scope/profile/source/decision/audit checks failed'}
    Write-Host 'Comparison archives retain immutable JSON/HTML bytes and hashes, approved saved-time scope state, complete profile/source/denominator/price evidence and matching audit/outbox.'
    $opsLinenNfcProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM linen_assets a JOIN linen_specs s ON s.tenant_id=a.tenant_id AND s.property_id=a.property_id AND s.id=a.spec_id WHERE a.spec_snapshot->>'id' IS DISTINCT FROM s.id::text OR a.spec_snapshot->>'code' IS DISTINCT FROM s.code OR a.spec_snapshot->>'name' IS DISTINCT FROM s.name)+(SELECT count(*) FROM linen_nfc_tags t LEFT JOIN linen_assets a ON a.tenant_id=t.tenant_id AND a.property_id=t.property_id AND a.id=t.asset_id WHERE (t.tag_status='BOUND' AND (a.id IS NULL OR t.asset_id IS NULL OR t.bound_by IS NULL OR t.bound_at IS NULL)) OR (t.tag_status='UNBOUND' AND t.asset_id IS NOT NULL))+(SELECT count(*) FROM linen_nfc_tag_history h WHERE NOT EXISTS(SELECT 1 FROM linen_nfc_tags t WHERE t.tenant_id=h.tenant_id AND t.property_id=h.property_id AND t.id=h.tag_id AND t.uid=h.uid) OR (h.action='BOUND' AND h.asset_id IS NULL))+(SELECT CASE WHEN count(*)=1 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgrelid='linen_nfc_tag_history'::regclass AND tgname='linen_nfc_history_immutable' AND tgenabled='O')"
    if($LASTEXITCODE -ne 0 -or $opsLinenNfcProblems.Trim() -ne '0'){throw 'Restored linen NFC asset/tag binding/history/trigger checks failed'}
    Write-Host 'Linen single-item assets retain specification snapshots, normalized UID bindings, immutable bind/unbind history and active history trigger.'
    $opsNfcHistorySql=@"
WITH history_events AS (
 SELECT tenant_id,property_id,asset_id AS object_id,actor_id,'LINEN_ASSET_TAG_'||action AS action,
        tag_id::text AS tag_id,uid,note,count(*) AS copies
 FROM linen_nfc_tag_history GROUP BY tenant_id,property_id,asset_id,actor_id,action,tag_id,uid,note
), audit_bindings AS (
 SELECT tenant_id,property_id,object_id,actor_id,action,details->>'tagId' AS tag_id,details->>'uid' AS uid,details->>'note' AS note,count(*) AS copies
 FROM audit_events WHERE action IN ('LINEN_ASSET_TAG_BOUND','LINEN_ASSET_TAG_UNBOUND')
 GROUP BY tenant_id,property_id,object_id,actor_id,action,details->>'tagId',details->>'uid',details->>'note'
)
SELECT (SELECT count(*) FROM (SELECT * FROM history_events EXCEPT SELECT * FROM audit_bindings) missing_audit)
     + (SELECT count(*) FROM (SELECT * FROM audit_bindings EXCEPT SELECT * FROM history_events) missing_history)
     + (SELECT count(*) FROM (
         SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'LINEN_ASSET_%' GROUP BY tenant_id,property_id,object_id,action,details
         EXCEPT
         SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'LINEN_ASSET_%' GROUP BY tenant_id,property_id,object_id,event_type,payload
       ) missing_outbox)
     + (SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'LINEN_ASSET_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'LINEN_ASSET_%') THEN 0 ELSE 1 END)
"@
    $opsNfcHistoryEventProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsNfcHistorySql
    if($LASTEXITCODE -ne 0 -or $opsNfcHistoryEventProblems.Trim() -ne '0'){throw 'Restored NFC history/audit/outbox facts do not match'}
    Write-Host 'Each saved NFC bind/unbind history event matches its asset, account, UID, note and audit; all asset events retain matching Outbox records.'

    $opsRecognitionSql=@"
SELECT
 (SELECT count(*) FROM linen_identity_recognitions c JOIN linen_nfc_tag_history h ON h.id=c.binding_history_id JOIN linen_returns r ON r.id=c.receipt_id WHERE
  c.source_sha256<>encode(sha256(convert_to(c.source_content,'UTF8')),'hex') OR
  c.source_content::jsonb->>'schemaVersion' IS DISTINCT FROM 'linen-historical-recognition-v1' OR
  c.source_content::jsonb->>'receiptId' IS DISTINCT FROM c.receipt_id::text OR c.source_content::jsonb->>'batchId' IS DISTINCT FROM c.batch_id::text OR
  c.source_content::jsonb->>'assetId' IS DISTINCT FROM c.asset_id::text OR c.source_content::jsonb->>'uid' IS DISTINCT FROM c.uid OR
  c.source_content::jsonb->>'bindingHistoryId' IS DISTINCT FROM h.id::text OR c.source_actor_ids IS DISTINCT FROM ARRAY(SELECT jsonb_array_elements_text(c.source_content::jsonb->'actors')::uuid) OR
  h.tenant_id<>c.tenant_id OR h.property_id<>c.property_id OR h.asset_id<>c.asset_id OR h.uid<>c.uid OR h.action<>'BOUND' OR h.created_at>r.received_at OR
  (c.status IN ('APPROVED','REJECTED','VOID') AND (c.decided_by=c.requested_by OR c.decided_by=ANY(c.source_actor_ids))) OR
  (c.status='VOID' AND (c.voided_by=c.requested_by OR c.voided_by=ANY(c.source_actor_ids))) OR
  (c.status='CANCELLED' AND c.decided_by<>c.requested_by) OR
  (SELECT count(*) FROM audit_events a WHERE a.object_id=c.id AND a.action LIKE 'LINEN_RECOGNITION_%')<>c.version+1 OR
  NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=c.id AND a.tenant_id=c.tenant_id AND a.property_id=c.property_id AND a.actor_id=c.requested_by AND a.action='LINEN_RECOGNITION_REQUESTED'
   AND a.details->>'receiptId'=c.receipt_id::text AND a.details->>'assetId'=c.asset_id::text AND a.details->>'sourceSha256'=c.source_sha256 AND a.details->>'reference'=c.reference) OR
  (c.status<>'REVIEW' AND NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=c.id AND a.actor_id=c.decided_by AND a.action='LINEN_RECOGNITION_'||CASE WHEN c.status='VOID' THEN 'APPROVED' ELSE c.status END AND a.details->>'note'=c.decision_note)) OR
  (c.status='VOID' AND NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=c.id AND a.actor_id=c.voided_by AND a.action='LINEN_RECOGNITION_VOID' AND a.details->>'note'=c.void_note)))
 +(SELECT count(*) FROM (SELECT receipt_id FROM linen_identity_recognitions WHERE status IN ('REVIEW','APPROVED') GROUP BY receipt_id HAVING count(*)>(SELECT untagged_accepted FROM linen_returns WHERE id=receipt_id)) excess)
 +(SELECT count(*) FROM (SELECT batch_id,asset_id FROM linen_identity_recognitions WHERE status IN ('REVIEW','APPROVED') GROUP BY batch_id,asset_id HAVING count(*)>1) duplicates)
 +(SELECT count(*) FROM linen_identity_recognitions c JOIN linen_batch_assets a ON a.batch_id=c.batch_id AND a.asset_id=c.asset_id WHERE c.status IN ('REVIEW','APPROVED'))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'LINEN_RECOGNITION_%' GROUP BY tenant_id,property_id,object_id,action,details
  EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'LINEN_RECOGNITION_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events)
 +(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'LINEN_RECOGNITION_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'LINEN_RECOGNITION_%') THEN 0 ELSE 1 END)
 +(SELECT CASE WHEN count(*)=4 THEN 0 ELSE 1 END FROM pg_trigger WHERE tgname IN ('linen_recognition_preserve','linen_recognition_capacity','linen_recognition_receipt_capacity','linen_recognition_original_piece') AND tgenabled='O')
"@
    $opsRecognitionProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsRecognitionSql
    if($LASTEXITCODE -ne 0 -or $opsRecognitionProblems.Trim() -ne '0'){throw 'Restored historical recognition source/hash/binding/independent decision/void/capacity/audit checks failed'}
    Write-Host 'Historical identity recognitions retain original receipt-time binding evidence, source hashes, independent approval/void history, reserved accepted-untagged capacity and matching audit/outbox.'

    $opsKeys=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc 'SELECT storage_key FROM media_assets'
    if($LASTEXITCODE -ne 0){throw 'Restored photo query failed'}
    $opsPhotosRoot=[IO.Path]::GetFullPath((Join-Path $opsBackup.FullName 'uploads'))
    foreach($opsKey in $opsKeys){
        if(-not $opsKey.Trim()){continue}
        $opsPhoto=[IO.Path]::GetFullPath((Join-Path $opsPhotosRoot $opsKey.Trim()))
        if(-not $opsPhoto.StartsWith($opsPhotosRoot+[IO.Path]::DirectorySeparatorChar) -or -not(Test-Path -LiteralPath $opsPhoto)){throw 'Restored database references a missing photo backup'}
    }
    $opsReviewPhotoRows=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT json_build_object('key',storage_key,'sha256',sha256,'bytes',size_bytes)::text FROM linen_review_photos"
    if($LASTEXITCODE -ne 0){throw 'Restored review photo file query failed'}
    foreach($opsReviewPhotoRow in $opsReviewPhotoRows){
        if(-not $opsReviewPhotoRow.Trim()){continue}
        $opsReviewPhoto=$opsReviewPhotoRow | ConvertFrom-Json
        $opsReviewPhotoFile=[IO.Path]::GetFullPath((Join-Path $opsPhotosRoot $opsReviewPhoto.key))
        if(-not $opsReviewPhotoFile.StartsWith($opsPhotosRoot+[IO.Path]::DirectorySeparatorChar) -or -not(Test-Path -LiteralPath $opsReviewPhotoFile)){throw 'Restored review photo file is missing or outside the backup'}
        if((Get-Item -LiteralPath $opsReviewPhotoFile).Length -ne $opsReviewPhoto.bytes -or (Get-FileHash -LiteralPath $opsReviewPhotoFile -Algorithm SHA256).Hash.ToLowerInvariant() -ne $opsReviewPhoto.sha256){throw 'Restored review photo bytes differ from frozen evidence'}
    }
    $opsCleaningTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.cleaning_jobs') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored cleaning schema discovery failed'}
    if($opsCleaningTable.Trim() -eq 't'){
        $opsCleaningSql=@"
SELECT
 (SELECT count(*) FROM cleaning_jobs j JOIN tasks t ON t.id=j.task_id WHERE
  j.tenant_id<>t.tenant_id OR j.property_id<>t.property_id OR j.location_id<>t.location_id OR t.category<>'CLEANING'
  OR j.active<>(t.status NOT IN ('CLOSED','CANCELLED'))
  OR (j.started_at IS NOT NULL AND j.started_by IS DISTINCT FROM t.assignee_id)
  OR (t.status='CLOSED' AND (j.acceptance_snapshot IS NULL OR
    (j.acceptance_snapshot->>'round')::integer<>j.round_number OR
    (j.acceptance_snapshot->>'reviewerId')::uuid IN (j.started_by,t.submitted_by) OR
    jsonb_array_length(j.acceptance_snapshot->'checks')<>2)))
 +(SELECT count(*) FROM inspections i JOIN cleaning_jobs j ON j.task_id=i.cleaning_task_id WHERE
   i.tenant_id<>j.tenant_id OR i.property_id<>j.property_id OR i.location_id<>j.location_id OR i.cleaning_round>j.round_number)
 +(SELECT count(*) FROM cleaning_jobs j WHERE (SELECT count(*) FROM audit_events a WHERE a.object_id=j.task_id AND a.action='CLEANING_CONFIGURED')<>1
   OR (SELECT count(*) FROM outbox o WHERE o.object_id=j.task_id AND o.event_type='CLEANING_CONFIGURED')<>1)
 +(SELECT CASE WHEN count(*)=3 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN
   ('cleaning_definition_frozen','cleaning_worker_changed','cleaning_inspection_link_frozen'));
"@
        # Three custom triggers protect the job definition, worker changes and linked inspection evidence.
        $opsCleaningProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsCleaningSql
        if($LASTEXITCODE -ne 0 -or $opsCleaningProblems.Trim() -ne '0'){throw 'Restored cleaning rounds, inspection links, independent acceptance or audit evidence are inconsistent'}
        Write-Host 'Cleaning jobs retain their source, round, independent check/acceptance evidence, audit/outbox records and three protection triggers.'
    }
    $opsCleaningPhotosTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.cleaning_check_photos') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored cleaning photo schema discovery failed'}
    if($opsCleaningPhotosTable.Trim() -eq 't'){
        $opsCleaningPhotosSql=@"
SELECT
 (SELECT count(*) FROM cleaning_check_photos p JOIN cleaning_jobs j ON j.task_id=p.task_id
  WHERE p.tenant_id<>j.tenant_id OR p.property_id<>j.property_id OR p.round_number>j.round_number)
 +(SELECT count(*) FROM cleaning_check_photo_links l JOIN cleaning_check_photos p ON p.id=l.photo_id JOIN inspections i ON i.id=l.inspection_id
  WHERE l.tenant_id<>p.tenant_id OR l.property_id<>p.property_id OR l.tenant_id<>i.tenant_id OR l.property_id<>i.property_id
  OR p.task_id<>i.cleaning_task_id OR p.round_number<>i.cleaning_round OR p.mode<>i.mode OR p.uploaded_by<>i.inspector_id OR p.item_key<>l.item_key)
 +(SELECT count(*) FROM inspections i CROSS JOIN LATERAL jsonb_array_elements(i.template_snapshot->'items') q
  WHERE i.cleaning_task_id IS NOT NULL AND COALESCE((q->>'photoRequired')::boolean,false)
  AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(i.results) r WHERE r->>'key'=q->>'key' AND r->>'outcome' IN ('NOT_CHECKABLE','NOT_APPLICABLE'))
  AND NOT EXISTS(SELECT 1 FROM cleaning_check_photo_links l WHERE l.inspection_id=i.id AND l.item_key=q->>'key'))
 +(SELECT count(*) FROM cleaning_jobs j CROSS JOIN LATERAL jsonb_array_elements(j.acceptance_snapshot->'checks') c
   CROSS JOIN LATERAL jsonb_array_elements(c->'photos') p
   WHERE NOT EXISTS(SELECT 1 FROM cleaning_check_photo_links l JOIN cleaning_check_photos actual ON actual.id=l.photo_id
    WHERE l.inspection_id=(c->>'id')::uuid AND actual.id=(p->>'id')::uuid AND actual.sha256=p->>'sha256'
    AND actual.size_bytes=(p->>'size_bytes')::bigint AND actual.round_number=(p->>'round_number')::integer))
 +(SELECT count(*) FROM cleaning_check_photos p WHERE
   (SELECT count(*) FROM audit_events a WHERE a.object_id=p.task_id AND a.action='CLEANING_ITEM_PHOTO_UPLOADED' AND a.details->>'photoId'=p.id::text)<>1
   OR (SELECT count(*) FROM outbox o WHERE o.object_id=p.task_id AND o.event_type='CLEANING_ITEM_PHOTO_UPLOADED' AND o.payload->>'photoId'=p.id::text)<>1)
 +(SELECT CASE WHEN count(*)=3 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN
   ('cleaning_photo_frozen','cleaning_photo_link_frozen','cleaning_required_photos'));
"@
        $opsCleaningPhotoProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsCleaningPhotosSql
        if($LASTEXITCODE -ne 0 -or $opsCleaningPhotoProblems.Trim() -ne '0'){throw 'Restored cleaning item photo links, required evidence, snapshots or audit facts are inconsistent'}
        $opsCleaningPhotoRows=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT json_build_object('key',storage_key,'sha256',sha256,'bytes',size_bytes)::text FROM cleaning_check_photos"
        if($LASTEXITCODE -ne 0){throw 'Restored cleaning photo file query failed'}
        foreach($opsCleaningPhotoRow in $opsCleaningPhotoRows){
            if(-not $opsCleaningPhotoRow.Trim()){continue}
            $opsCleaningPhoto=$opsCleaningPhotoRow | ConvertFrom-Json
            $opsCleaningPhotoFile=[IO.Path]::GetFullPath((Join-Path $opsPhotosRoot $opsCleaningPhoto.key))
            if(-not $opsCleaningPhotoFile.StartsWith($opsPhotosRoot+[IO.Path]::DirectorySeparatorChar) -or -not(Test-Path -LiteralPath $opsCleaningPhotoFile)){throw 'Restored cleaning photo is missing or outside backup'}
            if((Get-Item -LiteralPath $opsCleaningPhotoFile).Length -ne $opsCleaningPhoto.bytes -or (Get-FileHash -LiteralPath $opsCleaningPhotoFile -Algorithm SHA256).Hash.ToLowerInvariant() -ne $opsCleaningPhoto.sha256){throw 'Restored cleaning photo differs from saved original evidence'}
        }
        Write-Host 'Cleaning item photos retain exact file hashes, current and historical item/round links, final acceptance snapshots and three photo-protection triggers.'
    }
    $opsPatrolTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.patrol_plans') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored patrol schema discovery failed'}
    if($opsPatrolTable.Trim() -eq 't'){
        $opsPatrolSql=@"
SELECT
 (SELECT count(*) FROM patrol_plans p WHERE
  (SELECT count(*) FROM patrol_items x WHERE x.plan_id=p.id)=0
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='PATROL_PLAN_CREATED'
   AND (a.details->>'expected')::integer=(SELECT count(*) FROM patrol_items x WHERE x.plan_id=p.id))<>1
  OR (p.approved_by IS NOT NULL AND (p.approved_by=p.created_by OR p.approved_at>=p.due_at))
  OR (p.template_snapshot->>'id')::uuid<>p.template_id)
 +(SELECT count(*) FROM patrol_items x WHERE x.version<>(SELECT count(*) FROM patrol_item_events e WHERE e.item_id=x.id AND e.action='REASSIGNED')
   OR x.location_id<>(x.location_snapshot->>'id')::uuid)
 +(SELECT count(*) FROM inspections i JOIN patrol_items x ON x.id=i.patrol_item_id JOIN patrol_plans p ON p.id=x.plan_id
  WHERE i.tenant_id<>p.tenant_id OR i.property_id<>p.property_id OR i.location_id<>x.location_id OR i.inspector_id<>x.assignee_id
  OR i.template_id<>p.template_id OR i.template_version<>(p.template_snapshot->>'version')::integer OR i.mode<>p.mode
  OR i.created_at<p.starts_at OR i.created_at<p.approved_at OR i.reviewed_by=i.inspector_id
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=x.id AND a.action='PATROL_INSPECTION_SUBMITTED' AND a.details->>'inspectionId'=i.id::text)<>1)
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'PATROL_%' GROUP BY tenant_id,property_id,object_id,action,details
   EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'PATROL_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_patrol_events)
 +(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'PATROL_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'PATROL_%') THEN 0 ELSE 1 END)
 +(SELECT CASE WHEN count(*)=4 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN
   ('patrol_plan_frozen','patrol_item_frozen','patrol_event_frozen','patrol_inspection_frozen'));
"@
        $opsPatrolProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsPatrolSql
        if($LASTEXITCODE -ne 0 -or $opsPatrolProblems.Trim() -ne '0'){throw 'Restored patrol expected points, approval/deadline, assignment events, independent inspection or audit facts are inconsistent'}
        Write-Host 'Patrol plans retain approved expected scope, original deadlines, assignment histories, independent check/review records, audit/outbox and four protection triggers.'
    }
    $opsPatrolReminderTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.patrol_reminders') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored patrol reminder schema discovery failed'}
    if($opsPatrolReminderTable.Trim() -eq 't'){
        $opsPatrolReminderSql=@"
SELECT
 (SELECT count(*) FROM patrol_reminders r JOIN patrol_items x ON x.id=r.item_id JOIN patrol_plans p ON p.id=x.plan_id JOIN outbox o ON o.id=r.outbox_id
  WHERE r.tenant_id<>x.tenant_id OR r.property_id<>x.property_id OR r.due_at<>p.due_at OR r.item_version>x.version
  OR o.object_id<>x.id OR o.event_type<>'PATROL_OVERDUE_REMINDER' OR o.payload->>'reminderId'<>r.id::text
  OR (r.source_snapshot->>'itemId')::uuid<>r.item_id OR (r.source_snapshot->>'recipientId')::uuid<>r.recipient_id
  OR (r.source_snapshot->>'level')::integer<>r.level OR (r.source_snapshot->>'itemVersion')::integer<>r.item_version
  OR (r.source_snapshot->>'policyVersion')::integer<>r.policy_version
  OR (r.source_snapshot->>'dueAt')::timestamptz<>r.due_at
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=r.item_id AND a.action='PATROL_OVERDUE_REMINDER' AND a.details->>'reminderId'=r.id::text)<>1)
 +(SELECT count(*) FROM patrol_notifications n JOIN patrol_reminders r ON r.id=n.reminder_id JOIN outbox o ON o.id=r.outbox_id
  WHERE n.tenant_id<>r.tenant_id OR n.property_id<>r.property_id OR n.recipient_id<>r.recipient_id OR o.status<>'LOCAL_READY'
  OR (n.acknowledged_at IS NOT NULL AND (n.read_at IS NULL OR (SELECT count(*) FROM patrol_reminder_receipts q WHERE q.notification_id=n.id AND q.action='ACKNOWLEDGED')<>1)))
 +(SELECT count(*) FROM patrol_reminder_receipts q JOIN patrol_notifications n ON n.id=q.notification_id
  WHERE q.tenant_id<>n.tenant_id OR q.property_id<>n.property_id OR q.actor_id<>n.recipient_id OR n.acknowledged_at IS NULL
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=q.id AND a.action='PATROL_REMINDER_'||q.action AND a.details->>'notificationId'=n.id::text AND a.details->>'note'=q.note)<>1)
 +(SELECT count(*) FROM (SELECT item_id,item_version,policy_version,level,count(*) FROM patrol_reminders GROUP BY item_id,item_version,policy_version,level HAVING count(*)>1) duplicates)
 +(SELECT CASE WHEN count(*)=4 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN
  ('patrol_reminder_frozen','patrol_receipt_frozen','patrol_notification_frozen','patrol_receipt_actor'));
"@
        $opsPatrolReminderProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsPatrolReminderSql
        if($LASTEXITCODE -ne 0 -or $opsPatrolReminderProblems.Trim() -ne '0'){throw 'Restored patrol reminder source/version/recipient, delivery, acknowledgement or handling history are inconsistent'}
        Write-Host 'Patrol reminders retain original deadline/version/recipient snapshots, unique levels, delivery attempts, recipient-only acknowledgements/follow-up and four protection triggers.'
    }
    $opsPatrolExceptionTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.patrol_exceptions') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored patrol exception schema discovery failed'}
    if($opsPatrolExceptionTable.Trim() -eq 't'){
        $opsPatrolExceptionSql=@"
SELECT
 (SELECT count(*) FROM patrol_exceptions e JOIN patrol_items x ON x.id=e.item_id JOIN patrol_plans p ON p.id=x.plan_id
  WHERE e.tenant_id<>x.tenant_id OR e.property_id<>x.property_id OR e.item_version>x.version
  OR (e.source_snapshot->>'itemId')::uuid<>e.item_id OR (e.source_snapshot->>'itemVersion')::integer<>e.item_version
  OR (e.source_snapshot->>'assigneeId')::uuid<>e.requested_by OR (e.source_snapshot->>'planId')::uuid<>p.id
  OR (e.source_snapshot->>'dueAt')::timestamptz<>p.due_at OR e.source_snapshot->'template'<>p.template_snapshot
  OR (e.status IN ('CONFIRMED','RETURNED') AND (e.decided_by=e.requested_by OR e.version<>2))
  OR (e.status='REVIEW' AND e.version<>1) OR (e.status='DRAFT' AND e.version<>0)
  OR (e.submitted_at IS NOT NULL AND (e.photo_manifest<>patrol_exception_photo_manifest(e.id)
   OR e.evidence_sha256<>encode(sha256(convert_to(e.photo_manifest,'UTF8')),'hex')
   OR (e.photo_manifest='[]' AND length(btrim(e.no_photo_reason))=0)))
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=e.id AND a.action='PATROL_EXCEPTION_CREATED')<>1
  OR (e.submitted_at IS NOT NULL AND (SELECT count(*) FROM audit_events a WHERE a.object_id=e.id AND a.action='PATROL_EXCEPTION_SUBMITTED' AND a.details->>'manifestSha256'=e.evidence_sha256)<>1)
  OR (e.decided_at IS NOT NULL AND (SELECT count(*) FROM audit_events a WHERE a.object_id=e.id AND a.action='PATROL_EXCEPTION_'||e.status AND a.actor_id=e.decided_by AND a.details->>'note'=e.decision_note)<>1))
 +(SELECT count(*) FROM patrol_exception_photos q JOIN patrol_exceptions e ON e.id=q.exception_id
  WHERE q.tenant_id<>e.tenant_id OR q.property_id<>e.property_id OR q.uploaded_by<>e.requested_by
  OR (SELECT count(*) FROM patrol_exception_photos all_photos WHERE all_photos.exception_id=e.id)>6
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=e.id AND a.action='PATROL_EXCEPTION_PHOTO_UPLOADED' AND a.details->>'photoId'=q.id::text AND a.details->>'sha256'=q.sha256)<>1)
 +(SELECT CASE WHEN count(*)=2 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('patrol_exception_frozen','patrol_exception_photo_frozen'));
"@
        $opsPatrolExceptionProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsPatrolExceptionSql
        if($LASTEXITCODE -ne 0 -or $opsPatrolExceptionProblems.Trim() -ne '0'){throw 'Restored patrol exception source, evidence manifest or independent decisions are inconsistent'}
        $opsPatrolExceptionPhotos=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT json_build_object('key',storage_key,'sha256',sha256,'bytes',size_bytes)::text FROM patrol_exception_photos"
        if($LASTEXITCODE -ne 0){throw 'Restored patrol exception photo query failed'}
        foreach($opsPatrolExceptionPhotoRow in $opsPatrolExceptionPhotos){
            if(-not $opsPatrolExceptionPhotoRow.Trim()){continue}
            $opsPatrolExceptionPhoto=$opsPatrolExceptionPhotoRow | ConvertFrom-Json
            $opsPatrolExceptionPhotoFile=[IO.Path]::GetFullPath((Join-Path $opsPhotosRoot $opsPatrolExceptionPhoto.key))
            if(-not $opsPatrolExceptionPhotoFile.StartsWith($opsPhotosRoot+[IO.Path]::DirectorySeparatorChar) -or -not(Test-Path -LiteralPath $opsPatrolExceptionPhotoFile)){throw 'Restored patrol exception photo is missing or outside backup'}
            if((Get-Item -LiteralPath $opsPatrolExceptionPhotoFile).Length -ne $opsPatrolExceptionPhoto.bytes -or (Get-FileHash -LiteralPath $opsPatrolExceptionPhotoFile -Algorithm SHA256).Hash.ToLowerInvariant() -ne $opsPatrolExceptionPhoto.sha256){throw 'Restored patrol exception photo differs from original submitted evidence'}
        }
        Write-Host 'Patrol exceptions retain frozen source/deadline, supporting photo bytes/hashes, submitted manifests, independent decisions, separate actual checks and two protection triggers.'
    }
    $opsSummaryTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.patrol_summaries') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored patrol summary schema discovery failed'}
    if($opsSummaryTable.Trim() -eq 't'){
        $opsSummarySql=@"
SELECT
 (SELECT count(*) FROM patrol_summaries a JOIN patrol_plans p ON p.id=a.plan_id
  WHERE a.tenant_id<>p.tenant_id OR a.property_id<>p.property_id
  OR a.source_sha256<>encode(sha256(convert_to(a.source_content,'UTF8')),'hex')
  OR (a.source_content::jsonb->>'planId')::uuid<>a.plan_id OR (a.source_content::jsonb->>'asOf')::timestamptz<>a.as_of
  OR (a.source_content::jsonb->>'dueAt')::timestamptz<>p.due_at
  OR (SELECT count(*) FROM audit_events j WHERE j.object_id=a.id AND j.action='PATROL_SUMMARY_PREPARED' AND j.details->>'sourceSha256'=a.source_sha256)<>1
  OR (a.started_at IS NOT NULL AND (SELECT count(*) FROM audit_events j WHERE j.object_id=a.id AND j.action='PATROL_SUMMARY_STARTED')<>1)
  OR (a.original_text IS NOT NULL AND (SELECT count(*) FROM audit_events j WHERE j.object_id=a.id AND j.action='PATROL_SUMMARY_GENERATED' AND j.details->>'sourceSha256'=a.source_sha256 AND j.details->>'mode'=a.result_mode)<>1)
  OR (a.status IN ('CONFIRMED','DISCARDED') AND (SELECT count(*) FROM audit_events j WHERE j.object_id=a.id AND j.action='PATROL_SUMMARY_'||a.status AND j.actor_id=a.created_by)<>1)
  OR (a.selected_source_ids IS NOT NULL AND (jsonb_array_length(a.selected_source_ids)>10 OR EXISTS(
   SELECT 1 FROM jsonb_array_elements_text(a.selected_source_ids) selected WHERE NOT EXISTS(
    SELECT 1 FROM jsonb_array_elements(a.source_content::jsonb->'points') point WHERE point->>'id'=selected))))
  OR (a.selected_source_ids IS NOT NULL AND jsonb_array_length(a.selected_source_ids)<>(SELECT count(DISTINCT value) FROM jsonb_array_elements_text(a.selected_source_ids))))
 +(SELECT CASE WHEN count(*)=1 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname='patrol_summary_frozen');
"@
        $opsSummaryProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsSummarySql
        if($LASTEXITCODE -ne 0 -or $opsSummaryProblems.Trim() -ne '0'){throw 'Restored patrol summary source hashes, citations, attempts or human decisions are inconsistent'}
        Write-Host 'Patrol summaries retain original source bytes/hash/deadline, bounded unique citations, single generation attempts, human corrections, audit/outbox and immutable history.'
    }
    $opsRoomSupplyTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.cleaning_supply_plans') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored room supply schema discovery failed'}
    if($opsRoomSupplyTable.Trim() -eq 't'){
        $opsMissingFunction=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regprocedure('public.cleaning_supply_missing(uuid)') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Restored supply missing calculation discovery failed'}
        $opsMissingLimit="COALESCE((SELECT l.missing_quantity FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p.id AND r.kind='INITIAL'),0)"
        if($opsMissingFunction.Trim() -eq 't'){$opsMissingLimit='cleaning_supply_missing(p.id)'}
        $opsPlacedFunction=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regprocedure('public.cleaning_supply_placed(uuid)') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Restored effective placement calculation discovery failed'}
        $opsSupplemented="COALESCE((SELECT sum(l.placed_quantity) FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p.id AND r.kind='SUPPLEMENT'),0)"
        if($opsPlacedFunction.Trim() -eq 't'){$opsSupplemented="COALESCE((SELECT sum(cleaning_supply_placed(l.id)) FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p.id AND r.kind='SUPPLEMENT'),0)"}
        $opsRoomSupplySql=@"
SELECT
 (SELECT count(*) FROM cleaning_supply_plans c JOIN cleaning_jobs j ON j.task_id=c.task_id JOIN locations s ON s.id=c.store_id
  WHERE c.tenant_id<>j.tenant_id OR c.property_id<>j.property_id OR c.cleaning_type<>j.cleaning_type OR s.kind<>'STORE'
  OR (SELECT count(*) FROM cleaning_supply_items p WHERE p.task_id=c.task_id) NOT BETWEEN 1 AND 20
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=c.task_id AND a.action='CLEANING_SUPPLY_APPROVED' AND a.actor_id=c.approved_by AND a.details->>'storeId'=c.store_id::text)<>1)
 +(SELECT count(*) FROM cleaning_supply_receipts r JOIN cleaning_jobs j ON j.task_id=r.task_id
  WHERE r.tenant_id<>j.tenant_id OR r.property_id<>j.property_id OR r.round_number>j.round_number
  OR (r.kind='INITIAL' AND (SELECT count(*) FROM cleaning_supply_receipt_lines l WHERE l.receipt_id=r.id)<>(SELECT count(*) FROM cleaning_supply_items p WHERE p.task_id=r.task_id))
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=r.task_id AND a.actor_id=r.actor_id AND a.action=CASE WHEN r.kind='INITIAL' THEN 'CLEANING_SUPPLY_RECORDED' ELSE 'CLEANING_SUPPLY_SUPPLEMENTED' END AND a.details->>'receiptId'=r.id::text)<>1)
 +(SELECT count(*) FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id JOIN cleaning_supply_items p ON p.id=l.plan_item_id JOIN cleaning_supply_plans c ON c.task_id=r.task_id LEFT JOIN stock_movements m ON m.id=l.stock_movement_id
  WHERE l.tenant_id<>p.tenant_id OR l.property_id<>p.property_id OR r.task_id<>p.task_id
  OR (r.kind='INITIAL' AND l.placed_quantity+l.missing_quantity>p.suggested_quantity)
  OR (r.kind='SUPPLEMENT' AND (l.missing_quantity<>0 OR l.placed_quantity=0))
  OR (l.stock_movement_id IS NOT NULL AND (m.kind<>'CONSUME' OR m.item_id<>p.item_id OR m.from_location_id<>c.store_id OR m.quantity<>l.placed_quantity OR m.actor_id<>r.actor_id
   OR (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.action='STOCK_CONSUME' AND a.details->>'supplyReceiptId'=r.id::text AND a.details->>'purpose'='ROOM_PLACEMENT_NOT_GUEST_USAGE')<>1)))
 +(SELECT count(*) FROM cleaning_supply_items p WHERE
  $opsSupplemented>
  $opsMissingLimit)
 +(SELECT count(*) FROM cleaning_jobs j CROSS JOIN LATERAL jsonb_array_elements(j.acceptance_snapshot->'supplyReceipts') saved
  WHERE NOT EXISTS(SELECT 1 FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id JOIN cleaning_supply_items p ON p.id=l.plan_item_id
   WHERE r.task_id=j.task_id AND r.id=(saved->>'id')::uuid AND l.plan_item_id=(saved->>'plan_item_id')::uuid
   AND l.placed_quantity=(saved->>'placed_quantity')::integer AND l.missing_quantity=(saved->>'missing_quantity')::integer AND r.actor_id=(saved->>'actor_id')::uuid
   AND l.stock_movement_id IS NOT DISTINCT FROM (saved->>'stock_movement_id')::uuid))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'CLEANING_SUPPLY_%' GROUP BY tenant_id,property_id,object_id,action,details
   EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'CLEANING_SUPPLY_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_supply_events)
 +(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'CLEANING_SUPPLY_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'CLEANING_SUPPLY_%') THEN 0 ELSE 1 END)
 +(SELECT CASE WHEN count(*)=12 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN
  ('cleaning_supply_plan_frozen','cleaning_supply_item_frozen','cleaning_supply_receipt_frozen','cleaning_supply_line_frozen','cleaning_supply_receipt_integrity','cleaning_supply_header_integrity','cleaning_supply_actor',
   'cleaning_supply_definition_integrity','cleaning_supply_item_sealed','cleaning_supply_line_sealed','cleaning_supply_stock_frozen','cleaning_supply_acceptance'));
"@
        $opsRoomSupplyProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsRoomSupplySql
        if($LASTEXITCODE -ne 0 -or $opsRoomSupplyProblems.Trim() -ne '0'){throw 'Restored room supply approval, exact stock movements, original shortages, acceptance snapshots or audit facts are inconsistent'}
        Write-Host 'Room supplies retain approved source/item limits, exact multi-item stock deductions, original missing and bounded supplements, frozen cleaning acceptance, audit/outbox and twelve protection triggers.'
    }
    $opsSupplyStandardTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.supply_standards') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored reusable supply standard schema discovery failed'}
    if($opsSupplyStandardTable.Trim() -eq 't'){
        $opsSupplyStandardSql=@"
SELECT
 (SELECT count(*) FROM supply_standards v JOIN supply_standard_series s ON s.id=v.series_id
  WHERE v.tenant_id<>s.tenant_id OR v.property_id<>s.property_id
  OR v.content_sha256<>encode(sha256(convert_to(v.content,'UTF8')),'hex')
  OR v.content::jsonb->'items'<>v.items OR v.content::jsonb->'roomType'<>v.room_type_snapshot
  OR (v.content::jsonb->>'version')::integer<>v.version OR v.content::jsonb->>'cleaningType'<>s.cleaning_type
  OR (v.room_type_snapshot->>'id')::uuid<>s.room_type_id OR v.content::jsonb->>'title'<>v.title
  OR (v.published_by IS NOT NULL AND v.published_by=v.created_by)
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=v.id AND a.action='SUPPLY_STANDARD_DRAFTED' AND a.details->>'contentSha256'=v.content_sha256)<>1
  OR (v.published_at IS NOT NULL AND (SELECT count(*) FROM audit_events a WHERE a.object_id=v.id AND a.action='SUPPLY_STANDARD_PUBLISHED' AND a.actor_id=v.published_by)<>1))
 +(SELECT count(*) FROM supply_standard_series s WHERE s.last_version<>(SELECT max(v.version) FROM supply_standards v WHERE v.series_id=s.id)
  OR (SELECT count(*) FROM supply_standards v WHERE v.series_id=s.id AND v.state='PUBLISHED')>1
  OR (SELECT count(*) FROM supply_standards v WHERE v.series_id=s.id AND v.state='DRAFT')>1)
 +(SELECT count(*) FROM room_type_assignments a JOIN locations l ON l.id=a.location_id
  WHERE l.kind<>'ROOM' OR a.version<>(SELECT count(*) FROM audit_events j WHERE j.object_id=a.location_id AND j.action='SUPPLY_ROOM_TYPE_ASSIGNED'))
 +(SELECT count(*) FROM cleaning_supply_standard_sources source JOIN supply_standards v ON v.id=source.standard_id
  JOIN supply_standard_series s ON s.id=v.series_id JOIN cleaning_supply_plans c ON c.task_id=source.task_id JOIN tasks t ON t.id=c.task_id
  JOIN room_type_assignments a ON a.location_id=t.location_id
  WHERE source.tenant_id<>v.tenant_id OR source.property_id<>v.property_id OR source.standard_content<>v.content OR source.standard_sha256<>v.content_sha256
  OR source.room_type_id<>s.room_type_id OR source.assignment_version>a.version OR s.cleaning_type<>c.cleaning_type
  OR source.applied_by<>c.approved_by OR v.published_at IS NULL
  OR jsonb_array_length(v.items)<>(SELECT count(*) FROM cleaning_supply_items p WHERE p.task_id=source.task_id)
  OR EXISTS(SELECT 1 FROM jsonb_array_elements(v.items) item WHERE NOT EXISTS(SELECT 1 FROM cleaning_supply_items p WHERE p.task_id=source.task_id
    AND p.item_id=(item->>'itemId')::uuid AND p.item_code=item->>'itemCode' AND p.item_name=item->>'itemName' AND p.unit=item->>'unit'
    AND p.suggested_quantity=(item->>'suggestedQuantity')::integer AND p.required_for_acceptance=(item->>'requiredForAcceptance')::boolean))
  OR (SELECT count(*) FROM audit_events j WHERE j.object_id=source.task_id AND j.action='SUPPLY_STANDARD_APPLIED' AND j.details->>'batchId'=source.batch_id::text AND j.details->>'standardSha256'=source.standard_sha256)<>1)
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'SUPPLY_%' GROUP BY tenant_id,property_id,object_id,action,details
  EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'SUPPLY_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_supply_standard_events)
 +(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'SUPPLY_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'SUPPLY_%') THEN 0 ELSE 1 END)
 +(SELECT CASE WHEN count(*)=5 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN
  ('room_type_frozen','room_assignment_guard','supply_standard_frozen','supply_standard_source_frozen','supply_standard_source_guard'));
"@
        $opsSupplyStandardProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsSupplyStandardSql
        if($LASTEXITCODE -ne 0 -or $opsSupplyStandardProblems.Trim() -ne '0'){throw 'Restored room types, independently published standard versions, exact applied task sources or audit facts are inconsistent'}
        Write-Host 'Reusable supply standards retain room assignment versions, independent publication, original content hashes, exact frozen task item sets, batch provenance, audit/outbox and five protection triggers.'
    }
    $opsMaterialTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.material_handovers') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored material handover schema discovery failed'}
    if($opsMaterialTable.Trim() -eq 't'){
        $opsMaterialSql=@"
SELECT
 (SELECT count(*) FROM material_handovers h WHERE h.source_sha256<>encode(sha256(convert_to(h.source_content,'UTF8')),'hex')
  OR h.source_content::jsonb->>'kind'<>h.kind OR (h.source_content::jsonb->>'cartId')::uuid<>h.cart_id
  OR (h.source_content::jsonb->>'recipientId')::uuid<>h.recipient_id
  OR (h.status IN ('ACCEPTED','DECLINED') AND h.decided_by IS DISTINCT FROM h.recipient_id)
  OR (h.status<>'PENDING' AND (h.decided_at IS NULL OR length(btrim(h.decision_note)) NOT BETWEEN 1 AND 2000 OR h.version<>1))
  OR (h.status='ACCEPTED' AND h.kind='ISSUE' AND jsonb_array_length(h.stock_movement_ids)<>jsonb_array_length(h.source_content::jsonb->'items'))
  OR (h.kind<>'ISSUE' AND COALESCE(jsonb_array_length(h.stock_movement_ids),0)<>0)
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=h.id AND a.action='MATERIAL_HANDOVER_PROPOSED' AND a.actor_id=h.requested_by AND a.details->>'sourceSha256'=h.source_sha256)<>1
  OR (h.status<>'PENDING' AND (SELECT count(*) FROM audit_events a WHERE a.object_id=h.id AND a.action='MATERIAL_HANDOVER_'||h.status AND a.actor_id=h.decided_by AND a.details->>'sourceSha256'=h.source_sha256)<>1))
 +(SELECT count(*) FROM material_handovers h CROSS JOIN LATERAL jsonb_array_elements(h.source_content::jsonb->'items') line
  WHERE h.kind='ISSUE' AND h.status='ACCEPTED' AND
   (SELECT count(*) FROM jsonb_array_elements_text(h.stock_movement_ids) saved JOIN stock_movements m ON m.id=saved::uuid
    WHERE m.item_id=(line->>'itemId')::uuid AND m.quantity=(line->>'quantity')::numeric AND m.kind='TRANSFER'
    AND m.from_location_id=h.source_store_id AND m.to_location_id=h.cart_id AND m.actor_id=h.recipient_id
    AND m.tenant_id=h.tenant_id AND m.property_id=h.property_id)<>1)
 +(SELECT count(*) FROM material_cart_custodies c LEFT JOIN material_handovers h ON h.id=c.last_handover_id
  WHERE (c.holder_id IS NULL AND (c.version<>0 OR c.last_handover_id IS NOT NULL))
  OR (c.holder_id IS NOT NULL AND (h.id IS NULL OR h.status<>'ACCEPTED' OR h.kind NOT IN ('ISSUE','CART_TRANSFER')
   OR h.cart_id<>c.cart_id OR h.recipient_id<>c.holder_id OR h.tenant_id<>c.tenant_id OR h.property_id<>c.property_id
   OR c.version<>(SELECT count(*) FROM material_handovers saved WHERE saved.cart_id=c.cart_id AND saved.status='ACCEPTED' AND saved.kind IN ('ISSUE','CART_TRANSFER')))))
 +(SELECT count(*) FROM material_supply_responsibilities c JOIN material_handovers h ON h.id=c.last_handover_id JOIN tasks t ON t.id=c.task_id
  WHERE h.status<>'ACCEPTED' OR h.kind<>'SUPPLY_TRANSFER' OR h.task_id<>c.task_id OR h.recipient_id<>c.responsible_id
  OR h.tenant_id<>c.tenant_id OR h.property_id<>c.property_id OR t.status<>'CLOSED'
  OR c.version<>(SELECT count(*) FROM material_handovers saved WHERE saved.task_id=c.task_id AND saved.status='ACCEPTED' AND saved.kind='SUPPLY_TRANSFER'))
 +(SELECT count(*) FROM cleaning_supply_receipts r JOIN material_handovers h ON h.id=r.delegation_id JOIN cleaning_jobs j ON j.task_id=r.task_id
  WHERE r.kind<>'SUPPLEMENT' OR h.kind<>'SUPPLY_TRANSFER' OR h.status<>'ACCEPTED' OR h.task_id<>r.task_id
  OR h.recipient_id<>r.actor_id OR h.tenant_id<>r.tenant_id OR h.property_id<>r.property_id OR r.round_number<>j.round_number OR r.created_at<h.decided_at)
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'MATERIAL_HANDOVER_%' GROUP BY tenant_id,property_id,object_id,action,details
  EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'MATERIAL_HANDOVER_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_material_events)
 +(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'MATERIAL_HANDOVER_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'MATERIAL_HANDOVER_%') THEN 0 ELSE 1 END)
 +(SELECT CASE WHEN count(*)=4 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN
 ('material_handover_frozen','material_cart_responsibility','material_supply_responsibility','material_issue_stock_frozen'));
"@
        $opsMaterialProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsMaterialSql
        if($LASTEXITCODE -ne 0 -or $opsMaterialProblems.Trim() -ne '0'){throw 'Restored material source, recipient decisions, exact stock transfers, responsibility or delegated supplement evidence is inconsistent'}
        Write-Host 'Material handovers retain source hashes, recipient decisions, exact transfer movements, responsibility versions, original delegated supplements, audit/outbox and four protection triggers.'
    }
    $opsCartReconcileTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.material_reconciliations') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored cart reconciliation schema discovery failed'}
    if($opsCartReconcileTable.Trim() -eq 't'){
        $opsCartReconcileSql=@"
SELECT
 (SELECT count(*) FROM material_reconciliations r WHERE r.source_sha256<>encode(sha256(convert_to(r.source_content,'UTF8')),'hex')
  OR (r.source_content::jsonb->>'cartId')::uuid<>r.cart_id
  OR jsonb_array_length(r.counts)<>jsonb_array_length(r.source_content::jsonb->'balances')
  OR (r.status IN ('APPROVED','REJECTED') AND r.submitted_by=r.decided_by)
  OR (r.status='APPROVED' AND (jsonb_array_length(r.counts)<>jsonb_array_length(r.count_results) OR jsonb_array_length(r.returns)<>jsonb_array_length(r.return_results)))
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action='MATERIAL_RECONCILIATION_SUBMITTED' AND a.actor_id=r.submitted_by AND a.details->>'sourceSha256'=r.source_sha256)<>1
  OR (r.status<>'REVIEW' AND (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action='MATERIAL_RECONCILIATION_'||r.status AND a.actor_id=r.decided_by AND a.details->>'sourceSha256'=r.source_sha256)<>1))
 +(SELECT count(*) FROM material_reconciliations r CROSS JOIN LATERAL jsonb_array_elements(r.counts) line WHERE
  NOT EXISTS(SELECT 1 FROM jsonb_array_elements(r.source_content::jsonb->'balances') b WHERE b->>'item_id'=line->>'itemId')
  OR (r.status='APPROVED' AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(r.count_results) result JOIN stock_counts c ON c.id=(result->>'countId')::uuid
    JOIN LATERAL(SELECT b FROM jsonb_array_elements(r.source_content::jsonb->'balances') b WHERE b->>'item_id'=line->>'itemId') original ON true
    WHERE c.status='APPROVED' AND c.item_id=(line->>'itemId')::uuid AND c.location_id=r.cart_id AND c.tenant_id=r.tenant_id AND c.property_id=r.property_id
    AND c.counter_id=r.submitted_by AND c.approved_by=r.decided_by AND c.counted_quantity=(line->>'quantity')::numeric
    AND c.book_quantity=(original.b->>'quantity')::numeric AND c.book_version=(original.b->>'version')::integer
    AND c.count_note IS NOT DISTINCT FROM line->>'note' AND c.counted_quantity-c.book_quantity=(result->>'difference')::numeric
    AND COALESCE(c.movement_id::text,'NONE')=result->>'movementId')))
 +(SELECT count(*) FROM material_reconciliations r CROSS JOIN LATERAL jsonb_array_elements(r.returns) line WHERE
  NOT EXISTS(SELECT 1 FROM jsonb_array_elements(r.source_content::jsonb->'returnSources') origin WHERE origin->>'id'=line->>'sourceMovementId' AND (line->>'quantity')::numeric<=(origin->>'remaining')::numeric)
  OR (r.status='APPROVED' AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(r.return_results) result JOIN stock_movements m ON m.id=(result->>'movementId')::uuid
    JOIN stock_movements original ON original.id=m.source_movement_id
    WHERE result->>'sourceMovementId'=line->>'sourceMovementId' AND m.kind='RETURN' AND m.source_movement_id=(line->>'sourceMovementId')::uuid
    AND m.tenant_id=r.tenant_id AND m.property_id=r.property_id AND m.actor_id=r.decided_by AND m.from_location_id=r.cart_id
    AND m.to_location_id=original.from_location_id AND m.item_id=original.item_id AND m.quantity=(line->>'quantity')::numeric AND m.quantity=(result->>'quantity')::numeric)))
 +(SELECT count(*) FROM material_reconciliations r CROSS JOIN LATERAL jsonb_array_elements(r.counts) line WHERE (line->>'quantity')::numeric<
   (SELECT COALESCE(sum((ret->>'quantity')::numeric),0) FROM jsonb_array_elements(r.returns) ret
    JOIN LATERAL(SELECT origin FROM jsonb_array_elements(r.source_content::jsonb->'returnSources') origin WHERE origin->>'id'=ret->>'sourceMovementId') source ON true
    WHERE source.origin->>'item_id'=line->>'itemId'))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'MATERIAL_RECONCILIATION_%' GROUP BY tenant_id,property_id,object_id,action,details
  EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'MATERIAL_RECONCILIATION_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_cart_reconcile_events)
 +(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'MATERIAL_RECONCILIATION_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'MATERIAL_RECONCILIATION_%') THEN 0 ELSE 1 END)
 +(SELECT CASE WHEN count(*)=4 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN
 ('material_reconciliation_frozen','material_reconciliation_count_frozen','material_reconciliation_stock_frozen','material_reconciliation_evidence'));
"@
        $opsCartReconcileProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsCartReconcileSql
        if($LASTEXITCODE -ne 0 -or $opsCartReconcileProblems.Trim() -ne '0'){throw 'Restored cart physical counts, independent adjustments, original unused returns or frozen source evidence is inconsistent'}
        Write-Host 'Cart reconciliations retain exact original balances, independent physical counts and differences, bounded unused returns, source hashes, audit/outbox and four protection triggers.'
        $opsCartCoverageTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.material_reconciliation_coverage') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Restored cart reconciliation coverage discovery failed'}
        if($opsCartCoverageTable.Trim() -eq 't'){
            $opsCartCoverageSql=@"
SELECT
 (SELECT count(*) FROM material_reconciliation_coverage c JOIN material_reconciliations r ON r.id=c.report_id JOIN stock_movements m ON m.id=c.movement_id
  WHERE r.status<>'APPROVED' OR c.tenant_id<>r.tenant_id OR c.property_id<>r.property_id OR c.cart_id<>r.cart_id
  OR m.tenant_id<>c.tenant_id OR m.property_id<>c.property_id OR (m.from_location_id IS DISTINCT FROM c.cart_id AND m.to_location_id IS DISTINCT FROM c.cart_id)
  OR NOT(EXISTS(SELECT 1 FROM jsonb_array_elements(r.source_content::jsonb->'movements') saved WHERE saved->>'id'=c.movement_id::text)
    OR EXISTS(SELECT 1 FROM jsonb_array_elements(r.count_results||r.return_results) saved WHERE saved->>'movementId'=c.movement_id::text)))
 +(SELECT count(*) FROM material_reconciliations r CROSS JOIN LATERAL jsonb_array_elements(r.source_content::jsonb->'movements') saved WHERE r.status='APPROVED'
  AND NOT EXISTS(SELECT 1 FROM material_reconciliation_coverage c WHERE c.cart_id=r.cart_id AND c.movement_id=(saved->>'id')::uuid))
 +(SELECT count(*) FROM material_reconciliations r CROSS JOIN LATERAL jsonb_array_elements(r.count_results||r.return_results) saved WHERE r.status='APPROVED' AND saved->>'movementId'<>'NONE'
  AND NOT EXISTS(SELECT 1 FROM material_reconciliation_coverage c WHERE c.cart_id=r.cart_id AND c.movement_id=(saved->>'movementId')::uuid))
 +(SELECT CASE WHEN count(*)=2 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('material_reconciliation_coverage_frozen','material_reconciled_stock_frozen'));
"@
            $opsCartCoverageProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsCartCoverageSql
            if($LASTEXITCODE -ne 0 -or $opsCartCoverageProblems.Trim() -ne '0'){throw 'Restored cart reconciliation source coverage is inconsistent'}
            Write-Host 'Cart reconciliation movement identity coverage is complete and retained; late transaction timestamps cannot omit uncovered stock facts.'
        }
    }
    $opsMissingCorrectionTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.cleaning_supply_missing_corrections') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored supply missing correction schema discovery failed'}
    if($opsMissingCorrectionTable.Trim() -eq 't'){
        $opsMissingCorrectionSql=@"
SELECT
 (SELECT count(*) FROM cleaning_supply_missing_corrections c JOIN cleaning_supply_items p ON p.id=c.plan_item_id
  JOIN cleaning_supply_receipt_lines l ON l.plan_item_id=p.id JOIN cleaning_supply_receipts r ON r.id=l.receipt_id AND r.kind='INITIAL'
  WHERE c.source_sha256<>encode(sha256(convert_to(c.source_content,'UTF8')),'hex') OR c.task_id<>p.task_id OR c.tenant_id<>p.tenant_id OR c.property_id<>p.property_id
  OR (c.source_content::jsonb->>'taskId')::uuid<>c.task_id OR (c.source_content::jsonb->>'planItemId')::uuid<>p.id
  OR (c.source_content::jsonb->>'initialReceiptId')::uuid<>r.id OR (c.source_content::jsonb->>'initialActorId')::uuid<>r.actor_id
  OR (c.source_content::jsonb->>'initialPlaced')::integer<>l.placed_quantity OR (c.source_content::jsonb->>'originalMissing')::integer<>l.missing_quantity
  OR c.missing_quantity>p.suggested_quantity-COALESCE((c.source_content::jsonb->>'effectiveInitialPlaced')::integer,l.placed_quantity)
  OR (c.status IN ('APPROVED','REJECTED') AND (c.decided_by=c.requested_by OR c.decided_by=r.actor_id))
  OR (c.status='APPROVED' AND c.applied_revision<>(c.source_content::jsonb->>'revision')::integer+1)
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=c.id AND a.action='SUPPLY_MISSING_CORRECTION_REQUESTED' AND a.actor_id=c.requested_by AND a.details->>'sourceSha256'=c.source_sha256)<>1
  OR (c.status<>'REVIEW' AND (SELECT count(*) FROM audit_events a WHERE a.object_id=c.id AND a.action='SUPPLY_MISSING_CORRECTION_'||c.status AND a.actor_id=c.decided_by AND a.details->>'sourceSha256'=c.source_sha256)<>1))
 +(SELECT count(*) FROM cleaning_supply_items p WHERE cleaning_supply_remaining(p.id)<0 OR cleaning_supply_missing(p.id)>p.suggested_quantity)
 +(SELECT count(*) FROM (SELECT plan_item_id FROM cleaning_supply_missing_corrections WHERE status='APPROVED' GROUP BY plan_item_id HAVING max(applied_revision)<>count(*)) gaps)
 +(SELECT count(*) FROM cleaning_jobs j CROSS JOIN LATERAL jsonb_array_elements(j.acceptance_snapshot->'missingCorrections') saved WHERE NOT EXISTS(
  SELECT 1 FROM cleaning_supply_missing_corrections c WHERE c.id=(saved->>'id')::uuid AND c.task_id=j.task_id AND c.status='APPROVED'
   AND c.missing_quantity=(saved->>'missing_quantity')::integer AND c.source_sha256=saved->>'source_sha256' AND c.applied_revision=(saved->>'applied_revision')::integer
   AND c.requested_by=(saved->>'requested_by')::uuid AND c.decided_by=(saved->>'decided_by')::uuid))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'SUPPLY_MISSING_CORRECTION_%' GROUP BY tenant_id,property_id,object_id,action,details
  EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'SUPPLY_MISSING_CORRECTION_%' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_correction_events)
 +(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'SUPPLY_MISSING_CORRECTION_%')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'SUPPLY_MISSING_CORRECTION_%') THEN 0 ELSE 1 END)
 +(SELECT CASE WHEN count(*)=2 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('supply_missing_correction_frozen','supply_missing_correction_evidence'));
"@
        $opsMissingCorrectionProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsMissingCorrectionSql
        if($LASTEXITCODE -ne 0 -or $opsMissingCorrectionProblems.Trim() -ne '0'){throw 'Restored supply missing corrections, independent revisions or original acceptance evidence is inconsistent'}
        Write-Host 'Supply missing corrections retain original receipts, independently approved revisions, effective shortage limits, frozen acceptance provenance and audit/outbox.'
    }
    $opsRecheckColumn=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='material_reconciliations' AND column_name='source_report_id')"
    if($LASTEXITCODE -ne 0){throw 'Restored material recheck source discovery failed'}
    if($opsRecheckColumn.Trim() -eq 't'){
        $opsRecheckProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT (SELECT count(*) FROM material_reconciliations c JOIN material_reconciliations original ON original.id=c.source_report_id WHERE original.status<>'APPROVED' OR c.id=original.id OR c.tenant_id<>original.tenant_id OR c.property_id<>original.property_id OR c.cart_id<>original.cart_id OR c.source_content::jsonb->'recheckOf'->>'id' IS DISTINCT FROM original.id::text OR c.source_content::jsonb->'recheckOf'->>'sourceSha256' IS DISTINCT FROM original.source_sha256 OR (c.status IN ('APPROVED','REJECTED') AND c.decided_by IN (original.submitted_by,original.decided_by)))+(SELECT CASE WHEN count(*)=1 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname='material_recheck_frozen')"
        if($LASTEXITCODE -ne 0 -or $opsRecheckProblems.Trim() -ne '0'){throw 'Restored linked cart rechecks or original actor exclusions are inconsistent'}
        Write-Host 'Linked physical cart rechecks retain original approved report hashes, original decisions and independent reviewer exclusions.'
    }
    $opsPlacementTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.cleaning_supply_placement_reversals') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored placement reversal schema discovery failed'}
    if($opsPlacementTable.Trim() -eq 't'){
        $opsPlacementSql=@"
SELECT
 (SELECT count(*) FROM cleaning_supply_placement_reversals c JOIN cleaning_supply_receipt_lines l ON l.id=c.receipt_line_id
  JOIN cleaning_supply_receipts r ON r.id=l.receipt_id JOIN stock_movements original ON original.id=l.stock_movement_id
  LEFT JOIN stock_movements m ON m.id=c.stock_movement_id
  WHERE c.tenant_id<>r.tenant_id OR c.property_id<>r.property_id OR c.task_id<>r.task_id
  OR c.source_sha256<>encode(sha256(convert_to(c.source_content,'UTF8')),'hex')
  OR (c.source_content::jsonb->>'receiptLineId')::uuid<>l.id OR (c.source_content::jsonb->>'taskId')::uuid<>r.task_id
  OR (c.source_content::jsonb->>'originalMovementId')::uuid<>original.id OR (c.source_content::jsonb->>'originalQuantity')::integer<>l.placed_quantity
  OR c.quantity>(c.source_content::jsonb->>'effectiveQuantity')::integer OR (r.kind='SUPPLEMENT' AND c.restore_missing<>0)
  OR (c.status IN ('APPROVED','REJECTED') AND c.decided_by IN (c.requested_by,r.actor_id))
  OR (c.status='APPROVED' AND COALESCE((to_jsonb(c)->>'absorbed_quantity')::integer,0)=0 AND (m.id IS NULL OR m.kind<>'SUPPLY_REVERSAL' OR m.quantity<>c.quantity OR m.item_id<>original.item_id
    OR m.tenant_id<>c.tenant_id OR m.property_id<>c.property_id OR m.actor_id<>c.decided_by OR m.from_location_id IS NOT NULL
    OR m.to_location_id IS DISTINCT FROM original.from_location_id OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price
    OR m.entered_unit IS DISTINCT FROM original.entered_unit OR c.missing_base_revision<>(c.source_content::jsonb->>'missingRevision')::integer
    OR (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.action='STOCK_SUPPLY_REVERSAL' AND a.details->>'correctionId'=c.id::text AND a.details->>'originalMovementId'=original.id::text)<>1))
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=c.id AND a.action='SUPPLY_PLACEMENT_REVERSAL_REQUESTED' AND a.actor_id=c.requested_by AND a.details->>'sourceSha256'=c.source_sha256)<>1
  OR (c.status<>'REVIEW' AND (SELECT count(*) FROM audit_events a WHERE a.object_id=c.id AND a.action='SUPPLY_PLACEMENT_REVERSAL_'||c.status AND a.actor_id=c.decided_by AND a.details->>'sourceSha256'=c.source_sha256)<>1))
 +(SELECT count(*) FROM stock_movements m WHERE m.kind='SUPPLY_REVERSAL' AND (SELECT count(*) FROM cleaning_supply_placement_reversals c WHERE c.stock_movement_id=m.id AND c.status='APPROVED')<>1)
 +(SELECT count(*) FROM cleaning_supply_receipt_lines l WHERE cleaning_supply_placed(l.id)<0 OR cleaning_supply_placed(l.id)>l.placed_quantity)
 +(SELECT count(*) FROM cleaning_supply_items p WHERE cleaning_supply_remaining(p.id)<0 OR cleaning_supply_initial_placed(p.id)+cleaning_supply_missing(p.id)>p.suggested_quantity)
 +(SELECT count(*) FROM effective_consumption_movements m WHERE m.effective_quantity<0 OR m.effective_quantity<>m.quantity-m.reversed_quantity
  OR m.reversed_quantity<>COALESCE((SELECT sum(c.quantity) FROM cleaning_supply_placement_reversals c JOIN cleaning_supply_receipt_lines l ON l.id=c.receipt_line_id WHERE l.stock_movement_id=m.id AND c.status='APPROVED'),0))
 +(SELECT CASE WHEN (SELECT count(*) FROM effective_consumption_movements)=(SELECT count(*) FROM stock_movements WHERE kind IN ('CONSUME','COUNTED_CONSUME')) THEN 0 ELSE 1 END)
 +(SELECT count(*) FROM cleaning_jobs j CROSS JOIN LATERAL jsonb_array_elements(j.acceptance_snapshot->'placementReversals') saved WHERE NOT EXISTS(
  SELECT 1 FROM cleaning_supply_placement_reversals c WHERE c.id=(saved->>'id')::uuid AND c.task_id=j.task_id AND c.status='APPROVED'
   AND c.receipt_line_id=(saved->>'receipt_line_id')::uuid AND c.quantity=(saved->>'quantity')::integer AND c.restore_missing=(saved->>'restore_missing')::integer
   AND c.source_sha256=saved->>'source_sha256' AND c.stock_movement_id IS NOT DISTINCT FROM (saved->>'stock_movement_id')::uuid))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action IN ('SUPPLY_PLACEMENT_REVERSAL_REQUESTED','SUPPLY_PLACEMENT_REVERSAL_APPROVED','SUPPLY_PLACEMENT_REVERSAL_REJECTED','SUPPLY_PLACEMENT_REVERSAL_CANCELLED','STOCK_SUPPLY_REVERSAL') GROUP BY tenant_id,property_id,object_id,action,details
  EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type IN ('SUPPLY_PLACEMENT_REVERSAL_REQUESTED','SUPPLY_PLACEMENT_REVERSAL_APPROVED','SUPPLY_PLACEMENT_REVERSAL_REJECTED','SUPPLY_PLACEMENT_REVERSAL_CANCELLED','STOCK_SUPPLY_REVERSAL') GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_placement_events)
 +(SELECT CASE WHEN (SELECT count(*) FROM audit_events WHERE action LIKE 'SUPPLY_PLACEMENT_REVERSAL_%' OR action='STOCK_SUPPLY_REVERSAL')=(SELECT count(*) FROM outbox WHERE event_type LIKE 'SUPPLY_PLACEMENT_REVERSAL_%' OR event_type='STOCK_SUPPLY_REVERSAL') THEN 0 ELSE 1 END)
 +(SELECT CASE WHEN count(*)=4 THEN 0 ELSE 1 END FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('supply_placement_reversal_frozen','supply_reversal_stock_integrity','supply_reversal_evidence','supply_reversal_stock_frozen'));
"@
        $opsOmittedReversalTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.material_omitted_reversals') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Could not detect restored omitted correction support'}
        if($opsOmittedReversalTable.Trim() -eq 't'){
            $opsPlacementSql=$opsPlacementSql.Replace("OR m.reversed_quantity<>COALESCE((SELECT sum(c.quantity)","OR m.reversed_quantity<>COALESCE((SELECT sum(r.quantity) FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.movement_id=m.id AND r.status='APPROVED'),0)+COALESCE((SELECT sum(c.quantity)")
        }
        $opsHasReinstatements=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regprocedure('material_omitted_reversal_effective(uuid)') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Cannot detect effective corrections for placement integrity'}
        if($opsHasReinstatements.Trim() -eq 't'){$opsPlacementSql=$opsPlacementSql.Replace('sum(r.quantity) FROM material_omitted_reversals','sum(material_omitted_reversal_effective(r.id)) FROM material_omitted_reversals')}
        if($opsHasPlacementRestorations.Trim() -eq 't'){$opsPlacementSql=$opsPlacementSql.Replace('sum(c.quantity) FROM cleaning_supply_placement_reversals','sum(cleaning_supply_reversal_effective(c.id)) FROM cleaning_supply_placement_reversals')}
        $opsPlacementProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsPlacementSql
        if($LASTEXITCODE -ne 0 -or $opsPlacementProblems.Trim() -ne '0'){throw 'Restored placement reversals, original-store credits, effective shortages or original-period consumption evidence is inconsistent'}
        Write-Host 'Placement reversals retain immutable originals, independent approval, exact original-store/reference-price credits, effective shortages, net consumption, frozen acceptance and audit/outbox.'
        $opsPlacementCountBoundary=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regprocedure('public.cleaning_supply_reversal_counted(uuid)') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Restored reversal count boundary discovery failed'}
        if($opsPlacementCountBoundary.Trim() -eq 't'){
            $opsPlacementCountGuard=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname='supply_reversal_count_boundary' AND tgenabled='O'"
            if($LASTEXITCODE -ne 0 -or $opsPlacementCountGuard.Trim() -ne '1'){throw 'Restored reversal physical-count boundary is not protected'}
            Write-Host 'Later approved physical counts block direct stock reversal until the count and original error are reconciled.'
        }
    }
    $opsCorrectionQueueVersion=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT EXISTS(SELECT 1 FROM flyway_schema_history WHERE version='64' AND success)"
    if($LASTEXITCODE -ne 0){throw 'Restored correction queue migration discovery failed'}
    if($opsCorrectionQueueVersion.Trim() -eq 't'){
        $opsCorrectionQueueIndexes=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM pg_index i JOIN pg_class idx ON idx.oid=i.indexrelid JOIN pg_class tbl ON tbl.oid=i.indrelid WHERE i.indisvalid AND i.indisready AND ((idx.relname='supply_missing_queue' AND tbl.relname='cleaning_supply_missing_corrections') OR (idx.relname='supply_placement_queue' AND tbl.relname='cleaning_supply_placement_reversals'))"
        if($LASTEXITCODE -ne 0 -or $opsCorrectionQueueIndexes.Trim() -ne '2'){throw 'Restored correction queue lookup indexes are incomplete'}
        Write-Host 'Cross-task correction queue retains both store/status/history lookup indexes and the original immutable correction ledgers.'
    }
    $opsReceptionVersion=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.cleaning_receptions') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Restored reception schema discovery failed'}
    if($opsReceptionVersion.Trim() -eq 't'){
        $opsReceptionProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM cleaning_receptions r JOIN cleaning_jobs j ON j.task_id=r.task_id LEFT JOIN cleaning_receptions p ON p.id=r.previous_id WHERE (r.source_snapshot->>'taskId')::uuid IS DISTINCT FROM r.task_id OR (r.source_snapshot->>'round')::integer IS DISTINCT FROM r.round_number OR j.acceptance_snapshot IS NULL OR (r.previous_id IS NOT NULL AND p.task_id IS DISTINCT FROM r.task_id) OR NOT EXISTS(SELECT 1 FROM audit_events a WHERE a.object_id=r.id AND a.action='CLEANING_RECEPTION_RECORDED') OR NOT EXISTS(SELECT 1 FROM outbox o WHERE o.object_id=r.id AND o.event_type='CLEANING_RECEPTION_RECORDED')"
        if($LASTEXITCODE -ne 0 -or $opsReceptionProblems.Trim() -ne '0'){throw 'Restored manual reception source, chain, audit or outbox facts differ'}
        $opsReceptionTrigger=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM pg_trigger WHERE tgname='cleaning_reception_frozen' AND NOT tgisinternal AND tgenabled='O'"
        if($LASTEXITCODE -ne 0 -or $opsReceptionTrigger.Trim() -ne '1'){throw 'Restored reception history immutability trigger is missing'}
        $opsReceptionTextVersion=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT EXISTS(SELECT 1 FROM flyway_schema_history WHERE version='68' AND success)"
        if($LASTEXITCODE -ne 0){throw 'Restored reception source-text version discovery failed'}
        if($opsReceptionTextVersion.Trim() -eq 't'){
            $opsReceptionTextProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM cleaning_receptions WHERE source_text IS NOT NULL AND (source_snapshot IS DISTINCT FROM source_text::jsonb OR source_sha256 IS DISTINCT FROM encode(sha256(convert_to(source_text,'UTF8')),'hex'))"
            if($LASTEXITCODE -ne 0 -or $opsReceptionTextProblems.Trim() -ne '0'){throw 'Restored reception original source text/hash differs'}
        }
        Write-Host 'Manual reception sources, original rounds, predecessor chains, audit/outbox and immutable history remain consistent.'
    }
    $opsOutcomeGuard=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT EXISTS(SELECT 1 FROM flyway_schema_history WHERE version='70' AND success)"
    if($LASTEXITCODE -ne 0){throw 'Restored inspection outcome version discovery failed'}
    if($opsOutcomeGuard.Trim() -eq 't'){
        $opsOutcomeProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM inspections i CROSS JOIN LATERAL jsonb_array_elements(i.results) r WHERE r->>'outcome' IN ('NOT_CHECKABLE','NOT_APPLICABLE') AND (i.status='ACCEPTED' OR i.patrol_item_id IS NOT NULL OR length(btrim(coalesce(r->>'reason','')))=0 OR (r->>'passed')::boolean IS DISTINCT FROM false)"
        if($LASTEXITCODE -ne 0 -or $opsOutcomeProblems.Trim() -ne '0'){throw 'Restored inspection exceptions lost reasons or became accepted/covered'}
        $opsOutcomeTriggers=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT count(*) FROM pg_trigger WHERE tgname='inspection_outcomes_valid' AND tgenabled='O' AND NOT tgisinternal"
        if($LASTEXITCODE -ne 0 -or $opsOutcomeTriggers.Trim() -ne '1'){throw 'Restored inspection outcome guard is missing'}
        Write-Host 'Unperformed inspection outcomes retain reasons, non-pass markers and acceptance/coverage blocking.'
    }
    Write-Host 'Every review photo backup matches its saved byte length and SHA-256; final manifest evidence remains readable after recovery.'
    Write-Host 'Development backup restored into a separate scratch database. No negative stock, orphan findings, or missing photo files found.'
    Write-Host 'Maintenance periods retain their task, SYSTEM creator, equipment and original scheduled-time snapshot.'
    Write-Host 'Stock unit snapshots, linked return limits and independently approved count differences are consistent.'
    Write-Host 'Shift handover snapshots retain original workers; each acceptance has one matching unchanged-state task event and outbox record.'
    Write-Host 'SOP versions retain independent approvals, publication hashes and exact-version acknowledgement history.'
    Write-Host 'Purchase approved limits, independent receipt actors, agreed prices and linked stock movements are consistent.'
    Write-Host 'Purchase bills retain exact arithmetic, original order terms, independent reviews and non-overlapping receipt reservations.'
    Write-Host 'Linen dispatch snapshots, split accepted/held returns and independently reviewed shortages remain consistent.'
    Write-Host 'Linen held sources, rewash allocations, repeat returns and independent quality recoveries remain consistent.'
    Write-Host 'Linen write-off reservations, independent approvals, actual disposal evidence and audit/outbox facts remain consistent.'
    Write-Host 'Laundry approved prices, original accepted-only invoice matching, exact amounts, independent review and audit/outbox facts remain consistent.'
    Write-Host 'Linen report cohort indexes and export metric/date/state versions retain matching audit/outbox records.'
    Write-Host 'Group linen definitions, unique current mappings and independent approval/retirement histories retain matching audit/outbox records.'
    Write-Host 'Saved group snapshot bytes, hashes, count conservation, frozen classification, access scope and immutable history remain consistent.'
    $opsServiceTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.material_correction_cases') IS NOT NULL"
    if($opsServiceTable.Trim() -eq 't'){
        $opsServiceSql=Get-Content (Join-Path $PSScriptRoot 'Service-Material-Integrity.sql') -Raw
        $opsServiceProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsServiceSql
        if($LASTEXITCODE -ne 0 -or $opsServiceProblems.Trim() -ne '0'){throw 'Restored service exceptions, counted corrections or shadow facts differ'}
        Write-Host 'Service exceptions, counted corrections without double credit, supply receipts and shadow-only facts verified.'
    }
    $opsReturnPostingTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.material_return_postings') IS NOT NULL"
    if($opsReturnPostingTable.Trim() -eq 't'){
        $opsReturnFollowupSql=Get-Content (Join-Path $PSScriptRoot 'Return-Followup-Integrity.sql') -Raw
        $opsReturnFollowupProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsReturnFollowupSql
        if($LASTEXITCODE -ne 0 -or $opsReturnFollowupProblems.Trim() -ne '0'){throw 'Restored original-return postings or service contact evidence differ'}
        Write-Host 'Original-return postings, effective return limits, service contact and reassignment history verified.'
        $opsSingleReturnFunction=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regprocedure('material_return_single_count_valid(uuid,uuid,text)') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Could not detect single-count return correction support'}
        if($opsSingleReturnFunction.Trim() -eq 't'){
            $opsSingleSql=Get-Content (Join-Path $PSScriptRoot 'Single-Count-Return-Integrity.sql') -Raw
            $opsSingleProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc $opsSingleSql
            if($LASTEXITCODE -ne 0 -or $opsSingleProblems.Trim() -ne '0'){throw 'Restored single-count return correction evidence differs'}
            Write-Host 'Single-count return correction retains original count and endpoint-specific stock treatment.'
        }
        $opsCountedReturnFunction=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regprocedure('material_return_counts_ready(uuid)') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Could not detect restored count-linked return support'}
        if($opsCountedReturnFunction.Trim() -eq 't'){
            $opsCountedReturnSql=Get-Content (Join-Path $PSScriptRoot 'Counted-Return-Integrity.sql') -Raw
            $opsCountedReturnProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc $opsCountedReturnSql
            if($LASTEXITCODE -ne 0 -or $opsCountedReturnProblems.Trim() -ne '0'){throw 'Restored two-sided counted return facts differ'}
            Write-Host 'Two-sided count-linked return facts verified without duplicate stock adjustments.'
        }
    }
    $opsOmittedTable=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regclass('public.material_omitted_postings') IS NOT NULL"
    if($LASTEXITCODE -ne 0){throw 'Could not detect omitted posting table'}
    if($opsOmittedTable.Trim() -eq 't'){
        $opsOmittedSql=Get-Content (Join-Path $PSScriptRoot 'Omitted-Posting-Integrity.sql') -Raw
        $opsOmittedProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc $opsOmittedSql
        if($LASTEXITCODE -ne 0 -or $opsOmittedProblems.Trim() -ne '0'){throw 'Restored omitted stock posting or shortage evidence differs'}
        Write-Host 'Verified omitted placements retain exact stock and shortage linkage without rewriting original receipts.'
        $opsCountedOmittedFunction=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regprocedure('material_omitted_latest_count(uuid)') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Could not detect restored counted omitted support'}
        if($opsCountedOmittedFunction.Trim() -eq 't'){
            $opsCountedOmittedSql=Get-Content (Join-Path $PSScriptRoot 'Counted-Omitted-Integrity.sql') -Raw
            $opsCountedOmittedProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc $opsCountedOmittedSql
            if($LASTEXITCODE -ne 0 -or $opsCountedOmittedProblems.Trim() -ne '0'){throw 'Restored count-absorbed omitted facts differ'}
            Write-Host 'Count-absorbed omitted placements retain original counts without repeated stock deduction.'
        }
    }
    if($opsOmittedReversalTable.Trim() -eq 't'){
        $opsReinstatementSupport=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -tAc "SELECT to_regprocedure('material_omitted_reversal_effective(uuid)') IS NOT NULL"
        if($LASTEXITCODE -ne 0){throw 'Cannot detect reinstatement support'}
        $opsReversalIntegrity=if($opsReinstatementSupport.Trim() -eq 't'){'Omitted-Reversal-With-Reinstatements-Integrity.sql'}else{'Omitted-Reversal-Integrity.sql'}
        if($opsHasPlacementRestorations.Trim() -eq 't'){$opsReversalIntegrity='Omitted-Reversal-With-Placement-Reinstatements-Integrity.sql'}
        $opsOmittedReversalSql=Get-Content (Join-Path $PSScriptRoot $opsReversalIntegrity) -Raw
        $opsOmittedReversalProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc $opsOmittedReversalSql
        if($LASTEXITCODE -ne 0 -or $opsOmittedReversalProblems.Trim() -ne '0'){throw 'Restored omitted posting correction evidence differs'}
        if($opsReinstatementSupport.Trim() -eq 't'){
            $opsReinstatementSql=Get-Content (Join-Path $PSScriptRoot 'Omitted-Reinstatement-Integrity.sql') -Raw
            $opsReinstatementProblems=& (Join-Path $opsBin 'psql.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser -d $opsScratch -v ON_ERROR_STOP=1 -tAc $opsReinstatementSql
            if($LASTEXITCODE -ne 0 -or $opsReinstatementProblems.Trim() -ne '0'){throw 'Restored omitted correction reinstatements differ'}
            Write-Host 'Append-only omitted correction reinstatements, net quantities and original evidence verified.'
        }
        Write-Host 'Omitted posting corrections, restored shortages and count-aware stock adjustments verified.'
    }
    Write-Host 'Independent snapshot reviews remain bound to original hashes; named sharing retains approved review, owner, deadline and audit history.'
}finally{
    # Never drop the source or test database; this name is generated in this invocation only.
    if($opsCreated -and $opsScratch -match '^hotel_ops_restore_[a-f0-9]{32}$'){
        & (Join-Path $opsBin 'dropdb.exe') -w -h 127.0.0.1 -p $opsConfig.databasePort -U $opsConfig.databaseUser $opsScratch
        if($LASTEXITCODE -ne 0){Write-Warning "Scratch cleanup failed: $opsScratch"}
    }
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}
