-- Historical links remain valid after newer counts or personnel name changes.
SELECT count(*) FROM material_return_postings p
JOIN material_correction_cases c ON c.id=p.case_id
JOIN stock_movements original ON original.id=c.source_id
LEFT JOIN stock_counts debit ON debit.id=p.debit_count_id
LEFT JOIN stock_counts credit ON credit.id=p.credit_count_id
WHERE (p.posting_mode='DIRECT' AND p.source_content::jsonb ? 'countLinked') OR
 (p.posting_mode='COUNT_LINKED' AND (
  p.source_content::jsonb->>'countLinked' IS DISTINCT FROM 'true' OR p.source_content::jsonb->>'countLinkReady' IS DISTINCT FROM 'true'
  OR p.movement_id IS NOT NULL OR debit.id IS NULL OR credit.id IS NULL
  OR debit.tenant_id<>p.tenant_id OR debit.property_id<>p.property_id OR debit.item_id<>original.item_id OR debit.location_id<>original.to_location_id
  OR credit.tenant_id<>p.tenant_id OR credit.property_id<>p.property_id OR credit.item_id<>original.item_id OR credit.location_id<>original.from_location_id
  OR debit.status<>'APPROVED' OR credit.status<>'APPROVED' OR debit.counted_at<original.created_at OR credit.counted_at<original.created_at
  OR debit.approved_at<original.created_at OR credit.approved_at<original.created_at
  OR ((p.source_content::jsonb->'debitCount')-'counterName'-'approverName'-'countedAt'-'approvedAt') IS DISTINCT FROM (material_return_count_snapshot(debit.id)-'counterName'-'approverName'-'countedAt'-'approvedAt')
  OR ((p.source_content::jsonb->'creditCount')-'counterName'-'approverName'-'countedAt'-'approvedAt') IS DISTINCT FROM (material_return_count_snapshot(credit.id)-'counterName'-'approverName'-'countedAt'-'approvedAt')
  OR (p.source_content::jsonb->'debitCount'->>'countedAt')::timestamptz IS DISTINCT FROM debit.counted_at
  OR (p.source_content::jsonb->'debitCount'->>'approvedAt')::timestamptz IS DISTINCT FROM debit.approved_at
  OR (p.source_content::jsonb->'creditCount'->>'countedAt')::timestamptz IS DISTINCT FROM credit.counted_at
  OR (p.source_content::jsonb->'creditCount'->>'approvedAt')::timestamptz IS DISTINCT FROM credit.approved_at
  OR (p.status IN ('POSTED','REJECTED') AND p.decided_by IN (debit.counter_id,debit.approved_by,credit.counter_id,credit.approved_by))
  OR (p.status='POSTED' AND (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='MATERIAL_RETURN_POSTED'
    AND a.actor_id=p.decided_by AND a.details->>'sourceSha256'=p.source_sha256 AND a.details->>'movementId'='NONE'
    AND a.details->>'postingMode'='COUNT_LINKED' AND a.details->>'noStockAdjustment'='true'
    AND a.details->>'debitCountId'=debit.id::text AND a.details->>'creditCountId'=credit.id::text)<>1)
 ));
