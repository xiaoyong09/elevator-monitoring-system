CREATE TABLE material_omitted_reversals (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,posting_id uuid NOT NULL REFERENCES material_omitted_postings(id),
 quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000),source_content text NOT NULL,source_sha256 text NOT NULL,
 reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),evidence text NOT NULL CHECK(length(btrim(evidence)) BETWEEN 1 AND 2000),
 ledger_reference text NOT NULL CHECK(length(btrim(ledger_reference)) BETWEEN 1 AND 200),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,movement_id uuid UNIQUE,absorbed_count_id uuid REFERENCES stock_counts(id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,property_id,movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK((status='REVIEW')=(decided_by IS NULL)),CHECK((status='REVIEW')=(decided_at IS NULL)),
 CHECK((status='APPROVED' AND absorbed_count_id IS NULL)=(movement_id IS NOT NULL)),
 CHECK((status='REVIEW' AND version=0) OR (status<>'REVIEW' AND version=1 AND length(btrim(decision_note)) BETWEEN 1 AND 2000))
);
CREATE UNIQUE INDEX omitted_reversal_pending ON material_omitted_reversals(posting_id) WHERE status='REVIEW';
CREATE INDEX omitted_reversal_history ON material_omitted_reversals(posting_id,requested_at DESC,id);
CREATE FUNCTION material_omitted_effective(posting uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT p.quantity-COALESCE((SELECT sum(quantity) FROM material_omitted_reversals r WHERE r.posting_id=p.id AND r.status='APPROVED'),0)
 FROM material_omitted_postings p WHERE p.id=posting AND p.status='POSTED';
$$;
CREATE OR REPLACE FUNCTION cleaning_supply_omitted(p uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT COALESCE(sum(material_omitted_effective(id)),0)::bigint FROM material_omitted_postings WHERE plan_item_id=p AND status='POSTED';
$$;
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
 ) c ON true WHERE m.kind='CONSUME';
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_kind;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_path;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_kind CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME','RETURN','COUNT_GAIN','COUNT_LOSS','SUPPLY_REVERSAL','RETURN_REVERSAL','OMITTED_REVERSAL'));
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_path CHECK(
 (kind IN ('RECEIPT','COUNT_GAIN','SUPPLY_REVERSAL','OMITTED_REVERSAL') AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
 (kind IN ('CONSUME','COUNT_LOSS') AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
 (kind IN ('TRANSFER','RETURN','RETURN_REVERSAL') AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id));

CREATE FUNCTION material_omitted_reversal_count(posting uuid) RETURNS uuid LANGUAGE sql STABLE AS $$
 SELECT n.id FROM material_omitted_postings p JOIN stock_movements m ON m.id=p.movement_id
 JOIN stock_counts n ON n.tenant_id=p.tenant_id AND n.property_id=p.property_id AND n.item_id=m.item_id AND n.location_id=m.from_location_id
 WHERE p.id=posting AND p.status='POSTED' AND n.status='APPROVED' AND n.approved_at>=m.created_at
 ORDER BY n.approved_at DESC,n.id DESC LIMIT 1;
$$;
CREATE FUNCTION material_omitted_reversal_source(posting uuid,link_count boolean) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('format','omitted-posting-reversal-v1','postingId',p.id,'postingSha256',p.source_sha256,'caseId',p.case_id,
  'originalRequesterId',p.requested_by,'originalApproverId',p.decided_by,'caseRequesterId',p.source_content::jsonb->>'caseRequesterId',
  'caseVerifierId',p.source_content::jsonb->>'caseVerifierId','originalActorId',p.source_content::jsonb->>'originalActorId',
  'taskId',p.task_id,'taskVersion',t.version,'taskStatus',t.status,'planItemId',p.plan_item_id,'roomName',room.name,
  'originalQuantity',p.quantity,'effectiveQuantity',material_omitted_effective(p.id),'originalMovementId',m.id,'originalRecordedAt',m.created_at,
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

CREATE FUNCTION protect_material_omitted_reversal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p material_omitted_postings; source jsonb; actor uuid; n stock_counts;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Omitted correction facts are retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Correction must start in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR
   ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.posting_id,NEW.quantity,NEW.source_content,NEW.source_sha256,NEW.reason,NEW.evidence,NEW.ledger_reference,NEW.requested_by,NEW.requested_at,NEW.absorbed_count_id)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.posting_id,OLD.quantity,OLD.source_content,OLD.source_sha256,OLD.reason,OLD.evidence,OLD.ledger_reference,OLD.requested_by,OLD.requested_at,OLD.absorbed_count_id)
  THEN RAISE EXCEPTION 'Original correction, count linkage and final decision are frozen'; END IF;
 END IF;
 actor=CASE WHEN TG_OP='INSERT' THEN NEW.requested_by ELSE NEW.decided_by END;
 IF NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id AND m.user_id=actor
  AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))
 THEN RAISE EXCEPTION 'Omitted correction requires current local manager or HQ'; END IF;
 SELECT * INTO p FROM material_omitted_postings WHERE id=NEW.posting_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id AND status='POSTED';
 source=NEW.source_content::jsonb;
 IF p.id IS NULL OR source->>'postingId' IS DISTINCT FROM p.id::text OR source->>'postingSha256' IS DISTINCT FROM p.source_sha256
 THEN RAISE EXCEPTION 'Correction must bind original posted omission'; END IF;
 SELECT * INTO n FROM stock_counts WHERE id=NEW.absorbed_count_id;
 IF NEW.status IN ('APPROVED','REJECTED') AND NEW.decided_by IN (NEW.requested_by,p.requested_by,p.decided_by,
  (p.source_content::jsonb->>'caseRequesterId')::uuid,(p.source_content::jsonb->>'caseVerifierId')::uuid,(p.source_content::jsonb->>'originalActorId')::uuid,n.counter_id,n.approved_by)
 THEN RAISE EXCEPTION 'Original participants and count actors cannot independently decide their correction'; END IF;
 IF TG_OP='INSERT' OR NEW.status='APPROVED' THEN
  IF source->>'taskStatus'='CANCELLED' OR source->>'itemEnabled' IS DISTINCT FROM 'true' OR source->>'storeEnabled' IS DISTINCT FROM 'true'
   OR NEW.quantity>(source->>'effectiveQuantity')::numeric
   OR NEW.absorbed_count_id IS DISTINCT FROM material_omitted_reversal_count(p.id)
   OR (NEW.absorbed_count_id IS NOT NULL AND (source->>'linkCount' IS DISTINCT FROM 'true'
    OR n.counted_at IS NULL OR n.counted_at<(source->>'originalRecordedAt')::timestamptz OR source->'countBoundary' IS DISTINCT FROM material_return_count_snapshot(n.id)))
   OR (NEW.absorbed_count_id IS NULL AND source->>'linkCount' IS DISTINCT FROM 'false')
  THEN RAISE EXCEPTION 'Correction requires effective quantity and explicit latest subsequent physical count'; END IF;
  IF TG_OP='INSERT' AND source IS DISTINCT FROM material_omitted_reversal_source(p.id,NEW.absorbed_count_id IS NOT NULL)::jsonb
  THEN RAISE EXCEPTION 'Original correction source changed'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER omitted_reversal_frozen BEFORE INSERT OR UPDATE OR DELETE ON material_omitted_reversals FOR EACH ROW EXECUTE FUNCTION protect_material_omitted_reversal();

CREATE FUNCTION validate_material_omitted_reversal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r material_omitted_reversals; p material_omitted_postings; source jsonb; current_source jsonb; m stock_movements; delta integer;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  IF NEW.kind<>'OMITTED_REVERSAL' THEN RETURN NULL; END IF;
  SELECT * INTO r FROM material_omitted_reversals WHERE movement_id=NEW.id AND status='APPROVED';
 ELSE
  IF NEW.status<>'APPROVED' THEN RETURN NULL; END IF; r=NEW;
 END IF;
 IF r.id IS NULL THEN RAISE EXCEPTION 'Correction stock movement must have approved original correction'; END IF;
 SELECT * INTO p FROM material_omitted_postings WHERE id=r.posting_id;
 SELECT * INTO m FROM stock_movements WHERE id=r.movement_id;
 source=r.source_content::jsonb;current_source=material_omitted_reversal_source(p.id,r.absorbed_count_id IS NOT NULL)::jsonb;
 delta=CASE WHEN r.absorbed_count_id IS NULL THEN 1 ELSE 0 END;
 IF material_omitted_effective(p.id)<0 OR (r.absorbed_count_id IS NULL AND (m.id IS NULL OR m.kind<>'OMITTED_REVERSAL'
   OR m.tenant_id<>r.tenant_id OR m.property_id<>r.property_id OR m.actor_id<>r.decided_by OR m.quantity<>r.quantity
   OR m.item_id::text IS DISTINCT FROM source->>'itemId' OR m.from_location_id IS NOT NULL OR m.to_location_id::text IS DISTINCT FROM source->>'storeId'
   OR m.entered_quantity<>r.quantity OR m.entered_unit IS DISTINCT FROM source->>'unit' OR m.conversion_factor<>1
   OR m.reference_unit_price IS DISTINCT FROM (source->>'referencePrice')::numeric OR m.source_movement_id IS NOT NULL))
  OR (r.absorbed_count_id IS NOT NULL AND r.movement_id IS NOT NULL)
  OR (current_source->>'effectiveQuantity')::numeric IS DISTINCT FROM (source->>'effectiveQuantity')::numeric-r.quantity
  OR (current_source->>'remaining')::numeric IS DISTINCT FROM (source->>'remaining')::numeric+r.quantity
  OR (current_source->>'balance')::numeric IS DISTINCT FROM (source->>'balance')::numeric+delta*r.quantity
  OR (current_source->>'balanceVersion')::integer IS DISTINCT FROM (source->>'balanceVersion')::integer+delta
  OR (current_source->>'taskVersion')::integer IS DISTINCT FROM (source->>'taskVersion')::integer+1
  OR (current_source-'effectiveQuantity'-'remaining'-'balance'-'balanceVersion'-'taskVersion') IS DISTINCT FROM (source-'effectiveQuantity'-'remaining'-'balance'-'balanceVersion'-'taskVersion')
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=r.id AND a.action='MATERIAL_OMITTED_REVERSAL_APPROVED' AND a.actor_id=r.decided_by
   AND a.details->>'sourceSha256'=r.source_sha256 AND a.details->>'movementId'=COALESCE(m.id::text,'NONE')
   AND a.details->>'absorbedCountId'=COALESCE(r.absorbed_count_id::text,'NONE'))<>1
  OR (r.movement_id IS NOT NULL AND (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.action='STOCK_OMITTED_REVERSAL' AND a.actor_id=r.decided_by AND a.details->>'correctionId'=r.id::text)<>1)
 THEN RAISE EXCEPTION 'Correction needs exact atomic effective quantities, count-aware stock and audit'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER omitted_reversal_evidence AFTER INSERT OR UPDATE ON material_omitted_reversals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_material_omitted_reversal();
CREATE CONSTRAINT TRIGGER omitted_reversal_stock_evidence AFTER INSERT ON stock_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_material_omitted_reversal();
CREATE FUNCTION protect_omitted_reversal_linked_facts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (TG_TABLE_NAME='stock_counts' AND EXISTS(SELECT 1 FROM material_omitted_reversals WHERE absorbed_count_id=OLD.id))
  OR (TG_TABLE_NAME='stock_movements' AND EXISTS(SELECT 1 FROM material_omitted_reversals r LEFT JOIN stock_counts n ON n.id=r.absorbed_count_id WHERE r.movement_id=OLD.id OR n.movement_id=OLD.id))
 THEN RAISE EXCEPTION 'Correction stock movements and linked count facts are retained'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE TRIGGER omitted_reversal_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_omitted_reversal_linked_facts();
CREATE TRIGGER omitted_reversal_count_frozen BEFORE UPDATE OR DELETE ON stock_counts FOR EACH ROW EXECUTE FUNCTION protect_omitted_reversal_linked_facts();
