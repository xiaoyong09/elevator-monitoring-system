SELECT
 (SELECT count(*) FROM cleaning_supply_placement_reversals c
  JOIN cleaning_supply_receipt_lines l ON l.id=c.receipt_line_id JOIN stock_movements original ON original.id=l.stock_movement_id
  LEFT JOIN stock_counts n ON n.id=c.absorbed_count_id
  WHERE c.absorbed_quantity NOT IN (0,c.quantity)
   OR (c.absorbed_quantity>0 AND (n.id IS NULL OR n.item_id<>original.item_id OR n.location_id<>original.from_location_id
    OR n.status<>'APPROVED' OR n.approved_at<original.created_at
    OR c.source_content::jsonb->'countBoundary'->>'id' IS DISTINCT FROM n.id::text))
   OR (c.status='APPROVED' AND c.absorbed_quantity>0 AND (c.stock_movement_id IS NOT NULL OR c.decided_by IN (n.counter_id,n.approved_by))))
 +(SELECT count(*) FROM cleaning_service_exceptions e JOIN tasks t ON t.id=e.task_id
   WHERE e.tenant_id<>t.tenant_id OR e.property_id<>t.property_id OR t.category<>'CLEANING' OR length(btrim(e.reason))=0
    OR e.followup_at>=e.escalation_at OR (e.status='OPEN' AND EXISTS(SELECT 1 FROM tasks x WHERE x.property_id=e.property_id AND x.location_id=t.location_id AND x.category='CLEANING' AND x.status='CLOSED' AND x.closed_at>=e.created_at))
    OR (SELECT count(*) FROM audit_events a WHERE a.object_id=e.id AND a.action='CLEANING_SERVICE_EXCEPTION_REPORTED')<>1
    OR (e.status='RESOLVED' AND (SELECT count(*) FROM audit_events a WHERE a.object_id=e.id AND a.action='CLEANING_SERVICE_EXCEPTION_RESOLVED' AND a.actor_id=e.resolved_by)<>1))
 +(SELECT count(*) FROM material_correction_cases c WHERE c.source_sha256<>encode(sha256(convert_to(c.source_content,'UTF8')),'hex')
    OR c.source_content::jsonb->>'postingMode' IS DISTINCT FROM 'SHADOW_ONLY'
    OR c.source_content::jsonb->>'sourceId' IS DISTINCT FROM c.source_id::text
    OR (c.status='VERIFIED' AND (length(btrim(c.main_ledger_reference))=0 OR c.decided_by IN (c.requested_by,(c.source_content::jsonb->>'originalActorId')::uuid)))
    OR (SELECT count(*) FROM audit_events a WHERE a.object_id=c.id AND a.action='MATERIAL_CORRECTION_CASE_REQUESTED' AND a.details->>'sourceSha256'=c.source_sha256)<>1
    OR (c.status<>'REVIEW' AND (SELECT count(*) FROM audit_events a WHERE a.object_id=c.id AND a.action='MATERIAL_CORRECTION_CASE_'||c.status AND a.details->>'stockPosted'='false')<>1))
 +(SELECT count(*) FROM idempotency_records c WHERE c.operation ~ '^CLEANING_SUPPLY_(initial|supplement)_' AND c.response IS NOT NULL AND NOT EXISTS(
   SELECT 1 FROM cleaning_supply_receipts r WHERE r.id::text=c.response->>'id' AND r.tenant_id=c.tenant_id AND r.property_id=c.property_id AND r.actor_id=c.actor_id
    AND c.operation='CLEANING_SUPPLY_'||CASE WHEN r.kind='INITIAL' THEN 'initial' ELSE 'supplement' END||'_'||r.task_id::text))
 +(SELECT count(*) FROM idempotency_records WHERE state='CANCELLED' AND (response IS NOT NULL OR cancelled_at IS NULL));
