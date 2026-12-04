SELECT
 (SELECT count(*) FROM material_omitted_postings p JOIN material_correction_cases c ON c.id=p.case_id
  JOIN cleaning_supply_items i ON i.id=p.plan_item_id JOIN cleaning_supply_plans config ON config.task_id=p.task_id
  LEFT JOIN stock_movements m ON m.id=p.movement_id
  WHERE p.tenant_id<>c.tenant_id OR p.property_id<>c.property_id OR c.kind<>'OMITTED_PLACEMENT' OR c.status<>'VERIFIED'
   OR c.source_id<>i.id OR i.task_id<>p.task_id OR c.quantity<>p.quantity
   OR p.source_sha256<>encode(sha256(convert_to(p.source_content,'UTF8')),'hex')
   OR p.source_content::jsonb->>'caseId' IS DISTINCT FROM c.id::text OR p.source_content::jsonb->>'caseSha256' IS DISTINCT FROM c.source_sha256
   OR p.source_content::jsonb->>'taskId' IS DISTINCT FROM p.task_id::text OR p.source_content::jsonb->>'planItemId' IS DISTINCT FROM i.id::text
   OR p.source_content::jsonb->>'itemId' IS DISTINCT FROM i.item_id::text OR p.source_content::jsonb->>'storeId' IS DISTINCT FROM config.store_id::text
   OR (p.source_content::jsonb->>'quantity')::numeric IS DISTINCT FROM p.quantity
   OR (p.source_content::jsonb->>'actualAt')::timestamptz IS DISTINCT FROM c.actual_at
   OR (p.status IN ('POSTED','REJECTED') AND p.decided_by IN (p.requested_by,c.requested_by,c.decided_by,(p.source_content::jsonb->>'originalActorId')::uuid))
   OR (p.status='POSTED' AND (
     m.id IS NULL OR m.kind<>CASE WHEN COALESCE(to_jsonb(p)->>'posting_mode','DIRECT')='COUNT_LINKED' THEN 'COUNTED_CONSUME' ELSE 'CONSUME' END OR m.tenant_id<>p.tenant_id OR m.property_id<>p.property_id OR m.actor_id<>p.decided_by
     OR m.item_id<>i.item_id OR m.from_location_id IS DISTINCT FROM config.store_id OR m.to_location_id IS NOT NULL
     OR m.quantity<>p.quantity OR m.entered_quantity<>p.quantity OR m.entered_unit IS DISTINCT FROM p.source_content::jsonb->>'unit'
     OR m.conversion_factor<>1 OR m.source_movement_id IS NOT NULL
     OR m.reference_unit_price IS DISTINCT FROM (p.source_content::jsonb->>'referencePrice')::numeric
     OR (COALESCE(to_jsonb(p)->>'posting_mode','DIRECT')='DIRECT' AND p.source_content::jsonb->>'countBlocked' IS DISTINCT FROM 'false')
     OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='MATERIAL_OMITTED_POSTED' AND a.actor_id=p.decided_by
       AND a.details->>'movementId'=m.id::text AND a.details->>'sourceSha256'=p.source_sha256 AND a.details->>'actualAt'=p.source_content::jsonb->>'actualAt')<>1
     OR (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.action='STOCK_OMITTED_PLACEMENT' AND a.actor_id=p.decided_by AND a.details->>'postingId'=p.id::text)<>1)))
 +(SELECT count(*) FROM cleaning_supply_items i WHERE cleaning_supply_remaining(i.id)<0)
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action IN ('MATERIAL_OMITTED_REQUESTED','MATERIAL_OMITTED_POSTED','MATERIAL_OMITTED_REJECTED','MATERIAL_OMITTED_CANCELLED','STOCK_OMITTED_PLACEMENT') GROUP BY tenant_id,property_id,object_id,action,details
   EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type IN ('MATERIAL_OMITTED_REQUESTED','MATERIAL_OMITTED_POSTED','MATERIAL_OMITTED_REJECTED','MATERIAL_OMITTED_CANCELLED','STOCK_OMITTED_PLACEMENT') GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events);
