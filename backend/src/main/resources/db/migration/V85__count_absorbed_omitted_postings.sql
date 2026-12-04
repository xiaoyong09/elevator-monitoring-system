-- COUNTED_CONSUME is a consumption fact absorbed by a prior count, not a stock deduction.
ALTER TABLE material_omitted_postings ADD COLUMN posting_mode text NOT NULL DEFAULT 'DIRECT' CHECK(posting_mode IN ('DIRECT','COUNT_LINKED'));
ALTER TABLE material_omitted_postings ADD COLUMN absorbed_count_id uuid REFERENCES stock_counts(id);
ALTER TABLE material_omitted_postings ADD CONSTRAINT omitted_count_mode CHECK((posting_mode='COUNT_LINKED')=(absorbed_count_id IS NOT NULL));
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_kind;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_path;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_kind CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME','RETURN','COUNT_GAIN','COUNT_LOSS','SUPPLY_REVERSAL','RETURN_REVERSAL','OMITTED_REVERSAL','COUNTED_CONSUME'));
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_path CHECK(
 (kind IN ('RECEIPT','COUNT_GAIN','SUPPLY_REVERSAL','OMITTED_REVERSAL') AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
 (kind IN ('CONSUME','COUNT_LOSS','COUNTED_CONSUME') AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
 (kind IN ('TRANSFER','RETURN','RETURN_REVERSAL') AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id));
CREATE FUNCTION material_omitted_latest_count(case_id uuid) RETURNS uuid LANGUAGE sql STABLE AS $$
 SELECT n.id FROM material_correction_cases c JOIN cleaning_supply_items p ON p.id=c.source_id
 JOIN cleaning_supply_plans s ON s.task_id=p.task_id JOIN stock_counts n ON n.tenant_id=c.tenant_id AND n.property_id=c.property_id AND n.item_id=p.item_id AND n.location_id=s.store_id
 WHERE c.id=case_id AND c.kind='OMITTED_PLACEMENT' AND c.status='VERIFIED' AND n.status='APPROVED' AND n.approved_at>=c.actual_at
 ORDER BY n.approved_at DESC,n.id DESC LIMIT 1;
$$;
CREATE FUNCTION material_omitted_source(case_id uuid,link_count boolean) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT CASE WHEN link_count THEN (material_omitted_source(case_id)::jsonb || jsonb_build_object('format','count-linked-omitted-posting-v1','countLinked',true,
  'countBoundary',material_return_count_snapshot(material_omitted_latest_count(case_id))))::text ELSE material_omitted_source(case_id) END;
$$;
CREATE OR REPLACE FUNCTION protect_material_omitted_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c material_correction_cases; source jsonb; actor uuid; n stock_counts;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Omitted posting facts are retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Omitted posting starts in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR
   ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.case_id,NEW.plan_item_id,NEW.task_id,NEW.quantity,NEW.source_content,NEW.source_sha256,NEW.reason,NEW.ledger_reference,NEW.requested_by,NEW.requested_at,NEW.posting_mode,NEW.absorbed_count_id)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.case_id,OLD.plan_item_id,OLD.task_id,OLD.quantity,OLD.source_content,OLD.source_sha256,OLD.reason,OLD.ledger_reference,OLD.requested_by,OLD.requested_at,OLD.posting_mode,OLD.absorbed_count_id)
  THEN RAISE EXCEPTION 'Original omitted posting and final decision are frozen'; END IF;
 END IF;
 actor=CASE WHEN TG_OP='INSERT' THEN NEW.requested_by ELSE NEW.decided_by END;
 IF NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id AND m.user_id=actor
  AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))
 THEN RAISE EXCEPTION 'Omitted stock posting needs current local manager or HQ'; END IF;
 SELECT * INTO c FROM material_correction_cases WHERE id=NEW.case_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id;
 source=NEW.source_content::jsonb;
 IF c.id IS NULL OR c.kind<>'OMITTED_PLACEMENT' OR c.status<>'VERIFIED' OR c.source_id<>NEW.plan_item_id OR c.quantity<>NEW.quantity
  OR source->>'caseId' IS DISTINCT FROM c.id::text OR source->>'caseSha256' IS DISTINCT FROM c.source_sha256
  OR source->>'planItemId' IS DISTINCT FROM NEW.plan_item_id::text OR source->>'taskId' IS DISTINCT FROM NEW.task_id::text
  OR (source->>'quantity')::numeric IS DISTINCT FROM NEW.quantity
 THEN RAISE EXCEPTION 'Omitted posting must bind exact verified original plan fact'; END IF;
 SELECT * INTO n FROM stock_counts WHERE id=NEW.absorbed_count_id;
 IF NEW.status IN ('POSTED','REJECTED') AND NEW.decided_by IN (NEW.requested_by,c.requested_by,c.decided_by,(source->>'originalActorId')::uuid,n.counter_id,n.approved_by)
 THEN RAISE EXCEPTION 'Original participants cannot decide omitted posting'; END IF;
 IF TG_OP='INSERT' OR NEW.status='POSTED' THEN
  IF source->>'taskStatus'='CANCELLED' OR (NEW.posting_mode='DIRECT' AND source->>'countBlocked' IS DISTINCT FROM 'false')
   OR source->>'itemEnabled' IS DISTINCT FROM 'true' OR source->>'storeEnabled' IS DISTINCT FROM 'true'
   OR c.actual_at<(source->>'planApprovedAt')::timestamptz OR c.actual_at>now()
   OR NEW.quantity>(source->>'remaining')::numeric OR (NEW.posting_mode='DIRECT' AND NEW.quantity>(source->>'balance')::numeric)
  THEN RAISE EXCEPTION 'Omitted posting requires original shortage, stock and no subsequent physical count'; END IF;
  IF NEW.posting_mode='COUNT_LINKED' AND (NEW.absorbed_count_id IS DISTINCT FROM material_omitted_latest_count(c.id)
   OR source->>'countLinked' IS DISTINCT FROM 'true' OR source->'countBoundary' IS DISTINCT FROM material_return_count_snapshot(n.id)
   OR n.id IS NULL OR n.counted_at IS NULL OR n.counted_at<c.actual_at OR n.status<>'APPROVED')
  THEN RAISE EXCEPTION 'Counted omitted placement needs explicit latest subsequent physical count'; END IF;
  -- Before posting stock is deducted; compare the remaining original facts separately at that point.
  IF TG_OP='INSERT' AND source IS DISTINCT FROM material_omitted_source(c.id,NEW.posting_mode='COUNT_LINKED')::jsonb
  THEN RAISE EXCEPTION 'Omitted posting source changed'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION validate_material_omitted_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p material_omitted_postings; source jsonb; m stock_movements; current_source jsonb; delta integer;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  SELECT * INTO p FROM material_omitted_postings WHERE movement_id=NEW.id AND status='POSTED';
  IF p.id IS NULL THEN IF NEW.kind='COUNTED_CONSUME' THEN RAISE EXCEPTION 'Counted placement must link one approved omitted fact'; END IF; RETURN NULL; END IF;
 ELSE
  IF NEW.status<>'POSTED' THEN RETURN NULL; END IF; p=NEW;
 END IF;
 source=p.source_content::jsonb;
 SELECT * INTO m FROM stock_movements WHERE id=p.movement_id;
 current_source=material_omitted_source(p.case_id,p.posting_mode='COUNT_LINKED')::jsonb;
 delta=CASE WHEN p.posting_mode='DIRECT' THEN 1 ELSE 0 END;
 IF m.id IS NULL OR m.kind<>(CASE WHEN p.posting_mode='DIRECT' THEN 'CONSUME' ELSE 'COUNTED_CONSUME' END) OR m.tenant_id<>p.tenant_id OR m.property_id<>p.property_id OR m.actor_id<>p.decided_by
  OR m.item_id::text IS DISTINCT FROM source->>'itemId' OR m.from_location_id::text IS DISTINCT FROM source->>'storeId' OR m.to_location_id IS NOT NULL
  OR m.quantity<>p.quantity OR m.entered_quantity<>p.quantity OR m.entered_unit IS DISTINCT FROM source->>'unit' OR m.conversion_factor<>1
  OR m.reference_unit_price IS DISTINCT FROM (source->>'referencePrice')::numeric OR m.source_movement_id IS NOT NULL
  OR cleaning_supply_remaining(p.plan_item_id)<0
  OR (current_source->>'balance')::numeric IS DISTINCT FROM (source->>'balance')::numeric-delta*p.quantity
  OR (current_source->>'balanceVersion')::integer IS DISTINCT FROM (source->>'balanceVersion')::integer+delta
  OR (current_source->>'remaining')::numeric IS DISTINCT FROM (source->>'remaining')::numeric-p.quantity
  OR (current_source->>'taskVersion')::integer IS DISTINCT FROM (source->>'taskVersion')::integer+1
  OR (current_source-'balance'-'balanceVersion'-'remaining'-'taskVersion'-'priorOmittedQuantity') IS DISTINCT FROM (source-'balance'-'balanceVersion'-'remaining'-'taskVersion'-'priorOmittedQuantity')
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.actor_id=p.decided_by AND a.action='MATERIAL_OMITTED_POSTED'
    AND a.details->>'sourceSha256'=p.source_sha256 AND a.details->>'movementId'=m.id::text AND a.details->>'actualAt'=source->>'actualAt' AND (p.posting_mode='DIRECT' OR (a.details->>'postingMode'='COUNT_LINKED' AND a.details->>'noStockDeduction'='true' AND a.details->>'absorbedCountId'=p.absorbed_count_id::text)))<>1
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.actor_id=p.decided_by AND a.action='STOCK_OMITTED_PLACEMENT'
    AND a.details->>'postingId'=p.id::text)<>1
 THEN RAISE EXCEPTION 'Omitted posting requires exact atomic stock, shortage, task version and immutable audit'; END IF;
 RETURN NULL;
END $$;
CREATE OR REPLACE VIEW effective_consumption_movements AS
 SELECT m.*,COALESCE(c.reversed_quantity,0) AS reversed_quantity,(m.quantity-COALESCE(c.reversed_quantity,0))::numeric(18,3) AS effective_quantity,
 COALESCE(c.correction_count,0) AS correction_count,COALESCE(c.corrections,'[]'::jsonb) AS corrections
 FROM stock_movements m LEFT JOIN LATERAL(
  SELECT sum(x.quantity) AS reversed_quantity,count(*) AS correction_count,jsonb_agg(x.evidence ORDER BY x.id) AS corrections FROM (
   SELECT c.id,c.quantity,jsonb_build_object('id',c.id,'quantity',c.quantity,'restoreMissing',c.restore_missing,'requestedBy',c.requested_by,'decidedBy',c.decided_by,'movementId',c.stock_movement_id) AS evidence
   FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_placement_reversals c ON c.receipt_line_id=l.id AND c.status='APPROVED' WHERE l.stock_movement_id=m.id
   UNION ALL
   SELECT r.id,r.quantity,jsonb_build_object('id',r.id,'quantity',r.quantity,'restoreMissing',r.quantity,'requestedBy',r.requested_by,'decidedBy',r.decided_by,'movementId',r.movement_id,'omittedPostingId',p.id,'absorbedCountId',r.absorbed_count_id)
   FROM material_omitted_postings p JOIN material_omitted_reversals r ON r.posting_id=p.id AND r.status='APPROVED' WHERE p.movement_id=m.id
  ) x
 ) c ON true WHERE m.kind IN ('CONSUME','COUNTED_CONSUME');
CREATE OR REPLACE FUNCTION material_omitted_reversal_count(posting uuid) RETURNS uuid LANGUAGE sql STABLE AS $$
 SELECT n.id FROM material_omitted_postings p JOIN stock_movements m ON m.id=p.movement_id
 JOIN stock_counts n ON n.tenant_id=p.tenant_id AND n.property_id=p.property_id AND n.item_id=m.item_id AND n.location_id=m.from_location_id
 WHERE p.id=posting AND p.status='POSTED' AND n.status='APPROVED' AND n.approved_at>=CASE WHEN p.posting_mode='COUNT_LINKED' THEN (p.source_content::jsonb->>'actualAt')::timestamptz ELSE m.created_at END
 ORDER BY n.approved_at DESC,n.id DESC LIMIT 1;
$$;
CREATE OR REPLACE FUNCTION material_omitted_reversal_source(posting uuid,link_count boolean) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('format','omitted-posting-reversal-v1','postingId',p.id,'postingSha256',p.source_sha256,'caseId',p.case_id,
  'originalRequesterId',p.requested_by,'originalApproverId',p.decided_by,'caseRequesterId',p.source_content::jsonb->>'caseRequesterId',
  'caseVerifierId',p.source_content::jsonb->>'caseVerifierId','originalActorId',p.source_content::jsonb->>'originalActorId',
  'taskId',p.task_id,'taskVersion',t.version,'taskStatus',t.status,'planItemId',p.plan_item_id,'roomName',room.name,
  'originalQuantity',p.quantity,'effectiveQuantity',material_omitted_effective(p.id),'originalMovementId',m.id,'originalRecordedAt',CASE WHEN p.posting_mode='COUNT_LINKED' THEN (p.source_content::jsonb->>'actualAt')::timestamptz ELSE m.created_at END,
  'itemId',m.item_id,'itemName',p.source_content::jsonb->>'itemName','unit',m.entered_unit,'referencePrice',m.reference_unit_price,
  'storeId',m.from_location_id,'storeName',loc.name,'itemEnabled',i.enabled,'storeEnabled',loc.enabled AND loc.kind='STORE',
  'balance',COALESCE(b.quantity,0),'balanceVersion',COALESCE(b.version,0),'remaining',cleaning_supply_remaining(p.plan_item_id),
  'holderId',cust.holder_id,'custodyVersion',COALESCE(cust.version,0),
  'countBlocked',material_omitted_reversal_count(p.id) IS NOT NULL,'linkCount',link_count,
  'countBoundary',CASE WHEN link_count THEN material_return_count_snapshot(material_omitted_reversal_count(p.id)) ELSE NULL END)::text
 FROM material_omitted_postings p JOIN tasks t ON t.id=p.task_id JOIN locations room ON room.id=t.location_id
 JOIN stock_movements m ON m.id=p.movement_id JOIN items i ON i.id=m.item_id JOIN locations loc ON loc.id=m.from_location_id
 LEFT JOIN stock_balances b ON b.item_id=m.item_id AND b.location_id=m.from_location_id
 LEFT JOIN material_cart_custodies cust ON cust.cart_id=m.from_location_id
 WHERE p.id=posting AND p.status='POSTED';
$$;

CREATE FUNCTION protect_counted_omitted_count() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (TG_TABLE_NAME='stock_counts' AND EXISTS(SELECT 1 FROM material_omitted_postings WHERE absorbed_count_id=OLD.id))
  OR (TG_TABLE_NAME='stock_movements' AND EXISTS(SELECT 1 FROM material_omitted_postings p JOIN stock_counts n ON n.id=p.absorbed_count_id WHERE n.movement_id=OLD.id))
 THEN RAISE EXCEPTION 'Count-absorbed omission retains original count and stock facts'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE TRIGGER counted_omitted_count_frozen BEFORE UPDATE OR DELETE ON stock_counts FOR EACH ROW EXECUTE FUNCTION protect_counted_omitted_count();
CREATE TRIGGER counted_omitted_count_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_counted_omitted_count();
