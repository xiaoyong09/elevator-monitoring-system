-- Historical append-only evidence. Newer counts do not invalidate saved original decisions.
SELECT
 (SELECT count(*) FROM material_return_reinstatements x JOIN material_return_postings p ON p.id=x.posting_id
  JOIN material_correction_cases c ON c.id=p.case_id JOIN stock_movements original ON original.id=c.source_id
  LEFT JOIN stock_movements m ON m.id=x.movement_id
  WHERE x.tenant_id<>p.tenant_id OR x.property_id<>p.property_id OR p.status<>'POSTED'
   OR x.source_sha256<>encode(sha256(convert_to(x.source_content,'UTF8')),'hex')
   OR x.source_content::jsonb->>'postingId' IS DISTINCT FROM p.id::text OR x.source_content::jsonb->>'postingSha256' IS DISTINCT FROM p.source_sha256
   OR x.source_content::jsonb->>'returnId' IS DISTINCT FROM original.id::text
   OR NOT material_return_reinstatement_ready(x.source_content::jsonb,x.quantity)
   OR (SELECT count(*) FROM audit_events a WHERE a.object_id=x.id AND a.actor_id=x.requested_by AND a.action='MATERIAL_RETURN_REINSTATEMENT_REQUESTED' AND a.details->>'sourceSha256'=x.source_sha256)<>1
   OR (x.status IN ('APPROVED','REJECTED') AND NOT material_return_reinstatement_independent(x.source_content::jsonb,x.requested_by,x.decided_by))
   OR (x.status='APPROVED' AND (
    ((x.receiving_count_id IS NULL OR x.sending_count_id IS NULL) IS DISTINCT FROM (m.id IS NOT NULL))
    OR (m.id IS NOT NULL AND (m.kind<>'RETURN_REINSTATEMENT' OR m.tenant_id<>x.tenant_id OR m.property_id<>x.property_id OR m.actor_id<>x.decided_by
     OR m.quantity<>x.quantity OR m.entered_quantity<>x.quantity OR m.conversion_factor<>1 OR m.item_id<>original.item_id
     OR m.source_movement_id IS DISTINCT FROM original.id OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price
     OR m.entered_unit IS DISTINCT FROM p.source_content::jsonb->>'unit'
     OR m.to_location_id IS DISTINCT FROM CASE WHEN x.receiving_count_id IS NULL THEN original.to_location_id ELSE NULL END
     OR m.from_location_id IS DISTINCT FROM CASE WHEN x.sending_count_id IS NULL THEN original.from_location_id ELSE NULL END
     OR (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.actor_id=x.decided_by AND a.action='STOCK_RETURN_REINSTATEMENT' AND a.details->>'reinstatementId'=x.id::text)<>1))
    OR (SELECT count(*) FROM audit_events a WHERE a.object_id=x.id AND a.actor_id=x.decided_by AND a.action='MATERIAL_RETURN_REINSTATEMENT_APPROVED' AND a.details->>'sourceSha256'=x.source_sha256 AND a.details->>'movementId'=COALESCE(m.id::text,'NONE'))<>1)))
 +(SELECT count(*) FROM material_return_reinstatements x CROSS JOIN LATERAL (VALUES (true,x.receiving_count_id,'receivingCount'),(false,x.sending_count_id,'sendingCount')) side(receiving,count_id,key)
  LEFT JOIN stock_counts n ON n.id=side.count_id
  WHERE (x.source_content::jsonb->side.key->>'id')::uuid IS DISTINCT FROM side.count_id
   OR (side.count_id IS NOT NULL AND (n.id IS NULL OR n.tenant_id<>x.tenant_id OR n.property_id<>x.property_id OR n.status<>'APPROVED'
    OR n.item_id::text IS DISTINCT FROM x.source_content::jsonb->>'itemId'
    OR n.location_id::text IS DISTINCT FROM x.source_content::jsonb->>CASE WHEN side.receiving THEN 'receivingLocationId' ELSE 'sendingLocationId' END
    OR n.counted_at<material_return_reinstatement_boundary(x.posting_id,side.receiving) OR n.approved_at<material_return_reinstatement_boundary(x.posting_id,side.receiving)
    OR (x.source_content::jsonb->side.key->>'countedAt')::timestamptz IS DISTINCT FROM n.counted_at
    OR (x.source_content::jsonb->side.key->>'approvedAt')::timestamptz IS DISTINCT FROM n.approved_at
    OR ((x.source_content::jsonb->side.key)-ARRAY['counterName','approverName','countedAt','approvedAt']) IS DISTINCT FROM (material_return_count_snapshot(n.id)-ARRAY['counterName','approverName','countedAt','approvedAt']))))
 +(SELECT count(*) FROM material_return_postings p WHERE p.status='POSTED' AND material_return_posting_effective(p.id)<0)
 +(SELECT count(*) FROM stock_movements m WHERE (m.kind='RETURN' AND (stock_return_effective(m.id)<0 OR stock_return_effective(m.id)>m.quantity)) OR (m.kind='TRANSFER' AND stock_transfer_returned(m.id)>m.quantity))
 +(SELECT count(*) FROM stock_movements m WHERE m.kind='RETURN_REINSTATEMENT' AND NOT EXISTS(SELECT 1 FROM material_return_reinstatements x WHERE x.movement_id=m.id AND x.status='APPROVED'))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action LIKE 'MATERIAL_RETURN_REINSTATEMENT_%' OR action='STOCK_RETURN_REINSTATEMENT' GROUP BY tenant_id,property_id,object_id,action,details
   EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type LIKE 'MATERIAL_RETURN_REINSTATEMENT_%' OR event_type='STOCK_RETURN_REINSTATEMENT' GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_outbox);
