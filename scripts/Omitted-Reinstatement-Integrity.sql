SELECT
 (SELECT count(*) FROM material_omitted_reinstatements x JOIN material_omitted_reversals r ON r.id=x.reversal_id JOIN material_omitted_postings p ON p.id=r.posting_id
 JOIN stock_movements original ON original.id=p.movement_id LEFT JOIN stock_movements m ON m.id=x.movement_id LEFT JOIN stock_counts n ON n.id=x.absorbed_count_id
 WHERE x.tenant_id<>r.tenant_id OR x.property_id<>r.property_id OR r.status<>'APPROVED'
  OR x.source_sha256<>encode(sha256(convert_to(x.source_content,'UTF8')),'hex')
  OR x.source_content::jsonb->>'reversalId' IS DISTINCT FROM r.id::text OR x.source_content::jsonb->>'reversalSha256' IS DISTINCT FROM r.source_sha256
  OR x.source_content::jsonb->>'postingId' IS DISTINCT FROM p.id::text OR x.source_content::jsonb->>'postingSha256' IS DISTINCT FROM p.source_sha256
  OR x.source_content::jsonb->>'originalMovementId' IS DISTINCT FROM original.id::text
  OR (x.source_content::jsonb->>'stockBoundaryAt')::timestamptz IS DISTINCT FROM material_omitted_reinstatement_boundary(r.id)
  OR x.source_content::jsonb->>'itemId' IS DISTINCT FROM original.item_id::text OR x.source_content::jsonb->>'storeId' IS DISTINCT FROM original.from_location_id::text
  OR (x.source_content::jsonb->>'referencePrice')::numeric IS DISTINCT FROM original.reference_unit_price OR x.source_content::jsonb->>'unit' IS DISTINCT FROM original.entered_unit
  OR (x.status IN ('APPROVED','REJECTED') AND (x.decided_by IN (x.requested_by,r.requested_by,r.decided_by,p.requested_by,p.decided_by,
   (p.source_content::jsonb->>'caseRequesterId')::uuid,(p.source_content::jsonb->>'caseVerifierId')::uuid,(p.source_content::jsonb->>'originalActorId')::uuid)
   OR EXISTS(SELECT 1 FROM stock_counts actors WHERE actors.id IN (x.absorbed_count_id,r.absorbed_count_id,p.absorbed_count_id) AND x.decided_by IN (actors.counter_id,actors.approved_by))))
  OR (x.absorbed_count_id IS NOT NULL AND (n.id IS NULL OR n.tenant_id<>x.tenant_id OR n.property_id<>x.property_id OR n.item_id<>original.item_id
   OR n.location_id<>original.from_location_id OR n.status<>'APPROVED' OR n.counted_at<material_omitted_reinstatement_boundary(r.id) OR n.approved_at<material_omitted_reinstatement_boundary(r.id)
   OR ((x.source_content::jsonb->'countBoundary')-'counterName'-'approverName'-'countedAt'-'approvedAt') IS DISTINCT FROM (material_return_count_snapshot(n.id)-'counterName'-'approverName'-'countedAt'-'approvedAt')
   OR (x.source_content::jsonb->'countBoundary'->>'countedAt')::timestamptz IS DISTINCT FROM n.counted_at OR (x.source_content::jsonb->'countBoundary'->>'approvedAt')::timestamptz IS DISTINCT FROM n.approved_at))
  OR (x.status='APPROVED' AND ((x.absorbed_count_id IS NULL AND (r.absorbed_count_id IS NOT NULL OR m.id IS NULL OR m.kind<>'OMITTED_REINSTATEMENT'
   OR m.tenant_id<>x.tenant_id OR m.property_id<>x.property_id OR m.actor_id<>x.decided_by OR m.item_id<>original.item_id OR m.from_location_id IS DISTINCT FROM original.from_location_id OR m.to_location_id IS NOT NULL
   OR m.quantity<>x.quantity OR m.entered_quantity<>x.quantity OR m.entered_unit IS DISTINCT FROM original.entered_unit OR m.conversion_factor<>1 OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price OR m.source_movement_id IS NOT NULL))
   OR (x.absorbed_count_id IS NOT NULL AND x.movement_id IS NOT NULL)
   OR (SELECT count(*) FROM audit_events a WHERE a.object_id=x.id AND a.action='MATERIAL_OMITTED_REINSTATEMENT_APPROVED' AND a.actor_id=x.decided_by AND a.details->>'sourceSha256'=x.source_sha256
    AND a.details->>'movementId'=COALESCE(m.id::text,'NONE') AND a.details->>'absorbedCountId'=COALESCE(n.id::text,'NONE') AND (a.details->>'reduceMissing')::integer=x.quantity)<>1
   OR (m.id IS NOT NULL AND (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.action='STOCK_OMITTED_REINSTATEMENT' AND a.actor_id=x.decided_by AND a.details->>'reinstatementId'=x.id::text)<>1))))
 +(SELECT count(*) FROM material_omitted_reversals r WHERE r.status='APPROVED' AND (material_omitted_reversal_effective(r.id)<0 OR material_omitted_reversal_effective(r.id)>r.quantity))
 +(SELECT count(*) FROM material_omitted_postings p WHERE p.status='POSTED' AND (material_omitted_effective(p.id)<0 OR material_omitted_effective(p.id)>p.quantity))
 +(SELECT count(*) FROM stock_movements m WHERE m.kind='OMITTED_REINSTATEMENT' AND (SELECT count(*) FROM material_omitted_reinstatements x WHERE x.movement_id=m.id AND x.status='APPROVED')<>1)
 +(SELECT count(*) FROM cleaning_jobs j CROSS JOIN LATERAL jsonb_array_elements(COALESCE(j.acceptance_snapshot->'omittedCorrectionReinstatements','[]'::jsonb)) saved
  WHERE NOT EXISTS(SELECT 1 FROM material_omitted_reinstatements x JOIN material_omitted_reversals r ON r.id=x.reversal_id JOIN material_omitted_postings p ON p.id=r.posting_id
   WHERE x.id=(saved->>'id')::uuid AND x.reversal_id=(saved->>'reversal_id')::uuid AND p.id=(saved->>'posting_id')::uuid AND p.task_id=j.task_id AND x.status='APPROVED' AND x.quantity=(saved->>'quantity')::integer
   AND x.source_sha256=saved->>'source_sha256' AND x.movement_id IS NOT DISTINCT FROM (saved->>'movement_id')::uuid AND x.absorbed_count_id IS NOT DISTINCT FROM (saved->>'absorbed_count_id')::uuid))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action IN ('MATERIAL_OMITTED_REINSTATEMENT_REQUESTED','MATERIAL_OMITTED_REINSTATEMENT_APPROVED','MATERIAL_OMITTED_REINSTATEMENT_REJECTED','MATERIAL_OMITTED_REINSTATEMENT_CANCELLED','STOCK_OMITTED_REINSTATEMENT') GROUP BY tenant_id,property_id,object_id,action,details
  EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type IN ('MATERIAL_OMITTED_REINSTATEMENT_REQUESTED','MATERIAL_OMITTED_REINSTATEMENT_APPROVED','MATERIAL_OMITTED_REINSTATEMENT_REJECTED','MATERIAL_OMITTED_REINSTATEMENT_CANCELLED','STOCK_OMITTED_REINSTATEMENT') GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events);
