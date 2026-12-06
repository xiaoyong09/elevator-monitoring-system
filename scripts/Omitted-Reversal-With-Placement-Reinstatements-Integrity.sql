SELECT
 (SELECT count(*) FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id
  JOIN stock_movements original ON original.id=p.movement_id LEFT JOIN stock_movements m ON m.id=r.movement_id
  LEFT JOIN stock_counts n ON n.id=r.absorbed_count_id
  WHERE r.tenant_id<>p.tenant_id OR r.property_id<>p.property_id OR p.status<>'POSTED'
   OR r.source_sha256<>encode(sha256(convert_to(r.source_content,'UTF8')),'hex')
   OR r.source_content::jsonb->>'postingId' IS DISTINCT FROM p.id::text OR r.source_content::jsonb->>'postingSha256' IS DISTINCT FROM p.source_sha256
   OR r.source_content::jsonb->>'originalMovementId' IS DISTINCT FROM original.id::text
   OR (r.status IN ('APPROVED','REJECTED') AND r.decided_by IN (r.requested_by,p.requested_by,p.decided_by,
    (p.source_content::jsonb->>'caseRequesterId')::uuid,(p.source_content::jsonb->>'caseVerifierId')::uuid,(p.source_content::jsonb->>'originalActorId')::uuid,n.counter_id,n.approved_by))
   OR (r.absorbed_count_id IS NOT NULL AND (n.id IS NULL OR n.tenant_id<>p.tenant_id OR n.property_id<>p.property_id OR n.item_id<>original.item_id
    OR n.location_id<>original.from_location_id OR n.status<>'APPROVED' OR n.counted_at<CASE WHEN COALESCE(to_jsonb(p)->>'posting_mode','DIRECT')='COUNT_LINKED' THEN (p.source_content::jsonb->>'actualAt')::timestamptz ELSE original.created_at END OR n.approved_at<CASE WHEN COALESCE(to_jsonb(p)->>'posting_mode','DIRECT')='COUNT_LINKED' THEN (p.source_content::jsonb->>'actualAt')::timestamptz ELSE original.created_at END
    OR ((r.source_content::jsonb->'countBoundary')-'counterName'-'approverName'-'countedAt'-'approvedAt') IS DISTINCT FROM (material_return_count_snapshot(n.id)-'counterName'-'approverName'-'countedAt'-'approvedAt')
    OR (r.source_content::jsonb->'countBoundary'->>'countedAt')::timestamptz IS DISTINCT FROM n.counted_at
    OR (r.source_content::jsonb->'countBoundary'->>'approvedAt')::timestamptz IS DISTINCT FROM n.approved_at))
   OR (r.status='APPROVED' AND (
    (r.absorbed_count_id IS NULL AND (m.id IS NULL OR m.kind<>'OMITTED_REVERSAL' OR m.tenant_id<>r.tenant_id OR m.property_id<>r.property_id
     OR m.actor_id<>r.decided_by OR m.item_id<>original.item_id OR m.to_location_id IS DISTINCT FROM original.from_location_id OR m.from_location_id IS NOT NULL
     OR m.quantity<>r.quantity OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price OR m.entered_unit IS DISTINCT FROM original.entered_unit
     OR m.entered_quantity<>r.quantity OR m.conversion_factor<>1 OR m.source_movement_id IS NOT NULL))
    OR (r.absorbed_count_id IS NOT NULL AND r.movement_id IS NOT NULL)
    OR (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action='MATERIAL_OMITTED_REVERSAL_APPROVED' AND a.actor_id=r.decided_by
      AND a.details->>'sourceSha256'=r.source_sha256 AND a.details->>'movementId'=COALESCE(m.id::text,'NONE')
      AND a.details->>'absorbedCountId'=COALESCE(n.id::text,'NONE') AND (a.details->>'restoreMissing')::integer=r.quantity)<>1
    OR (r.movement_id IS NOT NULL AND (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.action='STOCK_OMITTED_REVERSAL' AND a.actor_id=r.decided_by AND a.details->>'correctionId'=r.id::text)<>1))))
 +(SELECT count(*) FROM material_omitted_postings p WHERE p.status='POSTED' AND material_omitted_effective(p.id)<0)
 +(SELECT count(*) FROM stock_movements m WHERE m.kind='OMITTED_REVERSAL' AND (SELECT count(*) FROM material_omitted_reversals r WHERE r.movement_id=m.id AND r.status='APPROVED')<>1)
 +(SELECT count(*) FROM effective_consumption_movements m WHERE m.effective_quantity<0 OR m.effective_quantity<>m.quantity-m.reversed_quantity
   OR m.reversed_quantity<>COALESCE((SELECT sum(cleaning_supply_reversal_effective(c.id)) FROM cleaning_supply_placement_reversals c JOIN cleaning_supply_receipt_lines l ON l.id=c.receipt_line_id WHERE l.stock_movement_id=m.id AND c.status='APPROVED'),0)
     +COALESCE((SELECT sum(material_omitted_reversal_effective(r.id)) FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.movement_id=m.id AND r.status='APPROVED'),0))
 +(SELECT count(*) FROM cleaning_jobs j CROSS JOIN LATERAL jsonb_array_elements(COALESCE(j.acceptance_snapshot->'omittedPostings','[]'::jsonb)) saved
   WHERE NOT EXISTS(SELECT 1 FROM material_omitted_postings p WHERE p.id=(saved->>'id')::uuid AND p.task_id=j.task_id AND p.status='POSTED'
    AND p.source_sha256=saved->>'source_sha256' AND p.quantity=(saved->>'quantity')::integer AND p.movement_id=(saved->>'movement_id')::uuid
    AND (NOT saved ? 'posting_mode' OR (to_jsonb(p)->>'posting_mode'=saved->>'posting_mode' AND to_jsonb(p)->>'absorbed_count_id' IS NOT DISTINCT FROM saved->>'absorbed_count_id')))
    OR (saved->>'effective_quantity')::numeric IS DISTINCT FROM (saved->>'quantity')::numeric-COALESCE((SELECT sum((r->>'quantity')::numeric)
      FROM jsonb_array_elements(COALESCE(j.acceptance_snapshot->'omittedPostingReversals','[]'::jsonb)) r WHERE r->>'posting_id'=saved->>'id'),0)+COALESCE((SELECT sum((x->>'quantity')::numeric) FROM jsonb_array_elements(COALESCE(j.acceptance_snapshot->'omittedCorrectionReinstatements','[]'::jsonb)) x WHERE x->>'posting_id'=saved->>'id'),0))
 +(SELECT count(*) FROM cleaning_jobs j CROSS JOIN LATERAL jsonb_array_elements(COALESCE(j.acceptance_snapshot->'omittedPostingReversals','[]'::jsonb)) saved
   WHERE NOT EXISTS(SELECT 1 FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id
    WHERE r.id=(saved->>'id')::uuid AND r.posting_id=(saved->>'posting_id')::uuid AND p.task_id=j.task_id AND r.status='APPROVED'
      AND r.quantity=(saved->>'quantity')::integer AND r.source_sha256=saved->>'source_sha256'
      AND r.movement_id IS NOT DISTINCT FROM (saved->>'movement_id')::uuid AND r.absorbed_count_id IS NOT DISTINCT FROM (saved->>'absorbed_count_id')::uuid))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action IN ('MATERIAL_OMITTED_REVERSAL_REQUESTED','MATERIAL_OMITTED_REVERSAL_APPROVED','MATERIAL_OMITTED_REVERSAL_REJECTED','MATERIAL_OMITTED_REVERSAL_CANCELLED','STOCK_OMITTED_REVERSAL') GROUP BY tenant_id,property_id,object_id,action,details
   EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type IN ('MATERIAL_OMITTED_REVERSAL_REQUESTED','MATERIAL_OMITTED_REVERSAL_APPROVED','MATERIAL_OMITTED_REVERSAL_REJECTED','MATERIAL_OMITTED_REVERSAL_CANCELLED','STOCK_OMITTED_REVERSAL') GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events);
