-- Historical evidence: newer counts and renamed personnel do not invalidate old snapshots.
SELECT
 (SELECT count(*) FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id
 JOIN stock_movements original ON original.id=c.source_id LEFT JOIN stock_counts n ON n.id=p.single_count_id
 LEFT JOIN stock_movements m ON m.id=p.movement_id
 WHERE p.posting_mode='SINGLE_COUNT' AND (
  p.source_content::jsonb->>'singleCountLinked' IS DISTINCT FROM 'true'
  OR p.source_content::jsonb->>'singleCountReady' IS DISTINCT FROM 'true'
  OR p.source_content::jsonb->>'singleCountSide' IS DISTINCT FROM p.single_count_side
  OR n.id IS NULL OR n.tenant_id<>p.tenant_id OR n.property_id<>p.property_id OR n.item_id<>original.item_id
  OR n.location_id IS DISTINCT FROM CASE WHEN p.single_count_side='DEBIT' THEN original.to_location_id ELSE original.from_location_id END
  OR n.status<>'APPROVED' OR n.counted_at<original.created_at OR n.approved_at<original.created_at
  OR ((p.source_content::jsonb->'singleCount')-'counterName'-'approverName'-'countedAt'-'approvedAt') IS DISTINCT FROM (material_return_count_snapshot(n.id)-'counterName'-'approverName'-'countedAt'-'approvedAt')
  OR (p.source_content::jsonb->'singleCount'->>'countedAt')::timestamptz IS DISTINCT FROM n.counted_at
  OR (p.source_content::jsonb->'singleCount'->>'approvedAt')::timestamptz IS DISTINCT FROM n.approved_at
  OR (p.status IN ('POSTED','REJECTED') AND p.decided_by IN (n.counter_id,n.approved_by))
  OR (p.status='POSTED' AND (m.id IS NULL OR m.kind<>'RETURN_REVERSAL_SINGLE' OR m.quantity<>c.quantity
   OR m.tenant_id<>p.tenant_id OR m.property_id<>p.property_id OR m.actor_id<>p.decided_by OR m.item_id<>original.item_id
   OR m.source_movement_id IS DISTINCT FROM original.id OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price
   OR m.entered_unit IS DISTINCT FROM p.source_content::jsonb->>'unit' OR m.entered_quantity IS DISTINCT FROM c.quantity OR m.conversion_factor IS DISTINCT FROM 1
   OR (p.single_count_side='DEBIT' AND (m.from_location_id IS NOT NULL OR m.to_location_id IS DISTINCT FROM original.from_location_id))
   OR (p.single_count_side='CREDIT' AND (m.from_location_id IS DISTINCT FROM original.to_location_id OR m.to_location_id IS NOT NULL))
   OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='MATERIAL_RETURN_POSTED' AND a.actor_id=p.decided_by
    AND a.details->>'sourceSha256'=p.source_sha256 AND a.details->>'movementId'=m.id::text AND a.details->>'postingMode'='SINGLE_COUNT'
    AND a.details->>'singleCountId'=n.id::text AND a.details->>'singleCountSide'=p.single_count_side AND a.details->>'preservedCountedSide'='true')<>1
   OR (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.actor_id=p.decided_by AND a.action='STOCK_RETURN_REVERSAL_SINGLE'
    AND a.details->>'postingId'=p.id::text AND a.details->>'countedSide'=p.single_count_side AND a.details->>'doesNotChangeCountedSide'='true')<>1))))
 +(SELECT count(*) FROM stock_movements m WHERE m.kind='RETURN_REVERSAL_SINGLE' AND (SELECT count(*) FROM material_return_postings p WHERE p.status='POSTED' AND p.posting_mode='SINGLE_COUNT' AND p.movement_id=m.id)<>1);
