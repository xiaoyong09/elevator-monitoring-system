SELECT
 (SELECT count(*) FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id
  JOIN stock_movements original ON original.id=c.source_id LEFT JOIN stock_movements m ON m.id=p.movement_id
  WHERE p.tenant_id<>c.tenant_id OR p.property_id<>c.property_id OR c.kind<>'RETURN_FACT' OR c.status<>'VERIFIED'
   OR p.source_sha256<>encode(sha256(convert_to(p.source_content,'UTF8')),'hex')
   OR p.source_content::jsonb->>'caseId' IS DISTINCT FROM c.id::text OR p.source_content::jsonb->>'caseSha256' IS DISTINCT FROM c.source_sha256
   OR (p.source_content::jsonb->>'quantity')::numeric IS DISTINCT FROM c.quantity
   OR p.source_content::jsonb->>'returnId' IS DISTINCT FROM original.id::text
   OR (p.status IN ('POSTED','REJECTED') AND p.decided_by IN (p.requested_by,c.requested_by,c.decided_by,original.actor_id))
   OR (p.status='POSTED' AND p.source_content::jsonb->>'countLinked' IS DISTINCT FROM 'true' AND p.source_content::jsonb->>'singleCountLinked' IS DISTINCT FROM 'true' AND (m.id IS NULL OR m.kind<>'RETURN_REVERSAL' OR m.quantity<>c.quantity OR m.tenant_id<>p.tenant_id OR m.property_id<>p.property_id
    OR m.actor_id<>p.decided_by OR m.item_id<>original.item_id OR m.from_location_id IS DISTINCT FROM original.to_location_id OR m.to_location_id IS DISTINCT FROM original.from_location_id
    OR m.source_movement_id IS DISTINCT FROM original.id OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price
    OR m.entered_unit IS DISTINCT FROM p.source_content::jsonb->>'unit'
    OR p.source_content::jsonb->>'countBlocked' IS DISTINCT FROM 'false'
    OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='MATERIAL_RETURN_POSTED' AND a.actor_id=p.decided_by AND a.details->>'movementId'=m.id::text AND a.details->>'sourceSha256'=p.source_sha256)<>1)))
 +(SELECT count(*) FROM stock_movements m WHERE m.kind='RETURN_REVERSAL' AND (SELECT count(*) FROM material_return_postings p WHERE p.status='POSTED' AND p.movement_id=m.id)<>1)
 +(SELECT count(*) FROM stock_movements m WHERE (m.kind='TRANSFER' AND stock_transfer_returned(m.id)>m.quantity) OR (m.kind='RETURN' AND stock_return_effective(m.id)<0))
 +(SELECT count(*) FROM cleaning_service_contacts c JOIN cleaning_service_exceptions e ON e.id=c.exception_id
   WHERE c.tenant_id<>e.tenant_id OR c.property_id<>e.property_id OR c.actual_at<e.created_at
    OR c.evidence_sha256<>encode(sha256(convert_to(c.before_content||chr(10)||c.after_content,'UTF8')),'hex')
    OR (c.before_content::jsonb->>'routeVersion')::integer<>c.route_version-1 OR (c.after_content::jsonb->>'routeVersion')::integer<>c.route_version
    OR (SELECT count(*) FROM audit_events a WHERE a.object_id=c.id AND a.action='CLEANING_SERVICE_FOLLOWUP_RECORDED' AND a.actor_id=c.actor_id AND a.details->>'evidenceSha256'=c.evidence_sha256 AND a.details->>'doesNotResolve'='true')<>1)
 +(SELECT count(*) FROM cleaning_service_routes r WHERE r.version<>(SELECT count(*) FROM cleaning_service_contacts c WHERE c.exception_id=r.exception_id)
   OR NOT EXISTS(SELECT 1 FROM cleaning_service_contacts c WHERE c.exception_id=r.exception_id AND c.route_version=r.version
    AND c.after_content::jsonb->>'responsibleId'=r.responsible_id::text AND c.after_content::jsonb->>'escalationId'=r.escalation_id::text
    AND (c.after_content::jsonb->>'followupAt')::timestamptz=r.followup_at AND (c.after_content::jsonb->>'escalationAt')::timestamptz=r.escalation_at))
 +(SELECT count(*) FROM (SELECT tenant_id,property_id,object_id,action,details,count(*) FROM audit_events WHERE action IN ('MATERIAL_RETURN_POST_REQUESTED','MATERIAL_RETURN_POSTED','MATERIAL_RETURN_REJECTED','MATERIAL_RETURN_CANCELLED','STOCK_RETURN_REVERSAL','STOCK_RETURN_REVERSAL_SINGLE','CLEANING_SERVICE_FOLLOWUP_RECORDED') GROUP BY tenant_id,property_id,object_id,action,details
   EXCEPT SELECT tenant_id,property_id,object_id,event_type,payload,count(*) FROM outbox WHERE event_type IN ('MATERIAL_RETURN_POST_REQUESTED','MATERIAL_RETURN_POSTED','MATERIAL_RETURN_REJECTED','MATERIAL_RETURN_CANCELLED','STOCK_RETURN_REVERSAL','STOCK_RETURN_REVERSAL_SINGLE','CLEANING_SERVICE_FOLLOWUP_RECORDED') GROUP BY tenant_id,property_id,object_id,event_type,payload) missing_events);
