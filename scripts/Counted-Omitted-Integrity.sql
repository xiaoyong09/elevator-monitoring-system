SELECT
 (SELECT count(*) FROM material_omitted_postings p JOIN material_correction_cases c ON c.id=p.case_id
  LEFT JOIN stock_movements m ON m.id=p.movement_id LEFT JOIN stock_counts n ON n.id=p.absorbed_count_id
  WHERE (p.posting_mode='DIRECT' AND (p.absorbed_count_id IS NOT NULL OR p.source_content::jsonb ? 'countLinked'))
   OR (p.posting_mode='COUNT_LINKED' AND (
    n.id IS NULL OR n.tenant_id<>p.tenant_id OR n.property_id<>p.property_id OR n.item_id::text IS DISTINCT FROM p.source_content::jsonb->>'itemId'
    OR n.location_id::text IS DISTINCT FROM p.source_content::jsonb->>'storeId' OR n.status<>'APPROVED' OR n.counted_at<c.actual_at OR n.approved_at<c.actual_at
    OR p.source_content::jsonb->>'countLinked' IS DISTINCT FROM 'true'
    OR ((p.source_content::jsonb->'countBoundary')-'counterName'-'approverName'-'countedAt'-'approvedAt') IS DISTINCT FROM (material_return_count_snapshot(n.id)-'counterName'-'approverName'-'countedAt'-'approvedAt')
    OR (p.source_content::jsonb->'countBoundary'->>'countedAt')::timestamptz IS DISTINCT FROM n.counted_at
    OR (p.source_content::jsonb->'countBoundary'->>'approvedAt')::timestamptz IS DISTINCT FROM n.approved_at
    OR (p.status IN ('POSTED','REJECTED') AND p.decided_by IN (n.counter_id,n.approved_by))
    OR (p.status='POSTED' AND (m.kind<>'COUNTED_CONSUME'
     OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='MATERIAL_OMITTED_POSTED' AND a.actor_id=p.decided_by
       AND a.details->>'sourceSha256'=p.source_sha256 AND a.details->>'postingMode'='COUNT_LINKED'
       AND a.details->>'noStockDeduction'='true' AND a.details->>'absorbedCountId'=n.id::text AND a.details->>'movementId'=m.id::text)<>1)))))
 +(SELECT count(*) FROM stock_movements m WHERE m.kind='COUNTED_CONSUME' AND (SELECT count(*) FROM material_omitted_postings p WHERE p.movement_id=m.id AND p.status='POSTED' AND p.posting_mode='COUNT_LINKED')<>1);
