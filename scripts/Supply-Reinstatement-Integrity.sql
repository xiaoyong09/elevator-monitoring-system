SELECT
 (SELECT count(*) FROM cleaning_supply_reinstatements x JOIN cleaning_supply_placement_reversals r ON r.id=x.reversal_id
  JOIN cleaning_supply_receipt_lines l ON l.id=r.receipt_line_id JOIN stock_movements original ON original.id=l.stock_movement_id
  LEFT JOIN stock_movements m ON m.id=x.movement_id LEFT JOIN stock_counts n ON n.id=x.absorbed_count_id LEFT JOIN stock_counts original_count ON original_count.id=r.absorbed_count_id
  WHERE x.task_id<>r.task_id OR x.tenant_id<>r.tenant_id OR x.property_id<>r.property_id
   OR x.source_sha256<>encode(sha256(convert_to(x.source_content,'UTF8')),'hex')
   OR x.source_content::jsonb->>'reversalId' IS DISTINCT FROM r.id::text
   OR x.source_content::jsonb->>'reversalSha256' IS DISTINCT FROM r.source_sha256
   OR x.source_content::jsonb->>'originalMovementId' IS DISTINCT FROM original.id::text
   OR (SELECT count(*) FROM audit_events a WHERE a.object_id=x.id AND a.action='SUPPLY_REINSTATEMENT_REQUESTED' AND a.actor_id=x.requested_by AND a.details->>'sourceSha256'=x.source_sha256)<>1
   OR (x.status='APPROVED' AND (x.decided_by IN (x.requested_by,r.requested_by,r.decided_by,(x.source_content::jsonb->>'originalActorId')::uuid)
    OR x.decided_by IN (original_count.counter_id,original_count.approved_by)
    OR (x.absorbed_count_id IS NULL AND (m.id IS NULL OR m.kind<>'SUPPLY_REINSTATEMENT' OR m.quantity<>x.quantity OR m.item_id<>original.item_id
     OR m.actor_id<>x.decided_by OR m.from_location_id IS DISTINCT FROM original.from_location_id OR m.to_location_id IS NOT NULL
     OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price OR m.entered_unit IS DISTINCT FROM original.entered_unit OR m.entered_quantity<>x.quantity OR m.conversion_factor<>1))
    OR (x.absorbed_count_id IS NOT NULL AND (m.id IS NOT NULL OR n.status<>'APPROVED' OR n.item_id<>original.item_id OR n.location_id<>original.from_location_id
     OR n.counted_at<cleaning_supply_reinstatement_boundary(r.id) OR n.approved_at<cleaning_supply_reinstatement_boundary(r.id) OR x.decided_by IN (n.counter_id,n.approved_by)
     OR x.source_content::jsonb->'countBoundary'->>'id' IS DISTINCT FROM n.id::text))
    OR (SELECT count(*) FROM audit_events a WHERE a.object_id=x.id AND a.actor_id=x.decided_by AND a.action='SUPPLY_REINSTATEMENT_APPROVED' AND a.details->>'sourceSha256'=x.source_sha256 AND (a.details->>'reduceMissing')::integer=x.shortage_quantity)<>1)))
 +(SELECT count(*) FROM cleaning_supply_placement_reversals r WHERE r.status='APPROVED' AND (cleaning_supply_reversal_effective(r.id)<0 OR cleaning_supply_reversal_missing(r.id)<0 OR cleaning_supply_reversal_missing(r.id)>cleaning_supply_reversal_effective(r.id)))
 +(SELECT count(*) FROM cleaning_supply_receipt_lines l WHERE cleaning_supply_placed(l.id)<0 OR cleaning_supply_placed(l.id)>l.placed_quantity)
 +(SELECT count(*) FROM cleaning_supply_items p WHERE cleaning_supply_remaining(p.id)<0 OR cleaning_supply_missing(p.id)+cleaning_supply_initial_placed(p.id)>p.suggested_quantity)
 +(SELECT count(*) FROM stock_movements m WHERE m.kind='SUPPLY_REINSTATEMENT' AND NOT EXISTS(SELECT 1 FROM cleaning_supply_reinstatements x WHERE x.movement_id=m.id AND x.status='APPROVED'))
 +(SELECT count(*) FROM effective_consumption_movements m WHERE m.effective_quantity<0 OR m.effective_quantity>m.quantity);
