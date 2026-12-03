ALTER TABLE cleaning_supply_receipt_lines ADD CONSTRAINT supply_line_scope UNIQUE(tenant_id,property_id,id);
CREATE TABLE cleaning_supply_placement_reversals (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,task_id uuid NOT NULL,receipt_line_id uuid NOT NULL,
 quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000),restore_missing integer NOT NULL CHECK(restore_missing BETWEEN 0 AND 1000 AND restore_missing<=quantity),
 source_content text NOT NULL,source_sha256 text NOT NULL,
 reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),evidence text NOT NULL CHECK(length(btrim(evidence)) BETWEEN 1 AND 2000),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,stock_movement_id uuid UNIQUE,missing_base_revision integer,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_supply_plans(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,property_id,receipt_line_id) REFERENCES cleaning_supply_receipt_lines(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id,stock_movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK((status='REVIEW')=(decided_at IS NULL)),CHECK((decided_at IS NULL)=(decided_by IS NULL)),
 CHECK((status='APPROVED')=(stock_movement_id IS NOT NULL)),CHECK((status='APPROVED')=(missing_base_revision IS NOT NULL)),
 CHECK((status='REVIEW' AND version=0) OR (status<>'REVIEW' AND version=1)),
 CHECK(status NOT IN ('APPROVED','REJECTED') OR requested_by<>decided_by)
);
CREATE UNIQUE INDEX supply_placement_pending ON cleaning_supply_placement_reversals(receipt_line_id) WHERE status='REVIEW';
CREATE INDEX supply_placement_history ON cleaning_supply_placement_reversals(task_id,requested_at DESC,id);
CREATE INDEX supply_placement_effective ON cleaning_supply_placement_reversals(receipt_line_id) WHERE status='APPROVED';
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_kind;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_path;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_kind CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME','RETURN','COUNT_GAIN','COUNT_LOSS','SUPPLY_REVERSAL'));
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_path CHECK(
 (kind IN ('RECEIPT','COUNT_GAIN','SUPPLY_REVERSAL') AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
 (kind IN ('CONSUME','COUNT_LOSS') AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
 (kind IN ('TRANSFER','RETURN') AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id));
CREATE FUNCTION cleaning_supply_placed(line_id uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT l.placed_quantity-COALESCE((SELECT sum(c.quantity) FROM cleaning_supply_placement_reversals c WHERE c.receipt_line_id=l.id AND c.status='APPROVED'),0)
 FROM cleaning_supply_receipt_lines l WHERE l.id=line_id;
$$;
CREATE FUNCTION cleaning_supply_initial_placed(p uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT COALESCE((SELECT cleaning_supply_placed(l.id) FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p AND r.kind='INITIAL'),0);
$$;
CREATE OR REPLACE FUNCTION cleaning_supply_missing(p uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT COALESCE((SELECT missing_quantity FROM cleaning_supply_missing_corrections WHERE plan_item_id=p AND status='APPROVED' ORDER BY applied_revision DESC LIMIT 1),
  (SELECT l.missing_quantity FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p AND r.kind='INITIAL'),0)::bigint
 +COALESCE((SELECT sum(c.restore_missing) FROM cleaning_supply_placement_reversals c JOIN cleaning_supply_receipt_lines l ON l.id=c.receipt_line_id
   WHERE l.plan_item_id=p AND c.status='APPROVED' AND c.missing_base_revision>=COALESCE((SELECT max(applied_revision) FROM cleaning_supply_missing_corrections WHERE plan_item_id=p AND status='APPROVED'),0)),0);
$$;
CREATE OR REPLACE FUNCTION cleaning_supply_remaining(p uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT cleaning_supply_missing(p)-COALESCE((SELECT sum(cleaning_supply_placed(l.id)) FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p AND r.kind='SUPPLEMENT'),0);
$$;
CREATE FUNCTION cleaning_supply_placement_source(line_id uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('format','supply-placement-reversal-v1','taskId',t.id,'taskVersion',t.version,'status',t.status,'round',j.round_number,
  'responsibleId',CASE WHEN t.status='CLOSED' THEN COALESCE(d.responsible_id,t.assignee_id) ELSE t.assignee_id END,
  'receiptLineId',l.id,'receiptId',r.id,'receiptKind',r.kind,'receiptRound',r.round_number,'originalActorId',r.actor_id,
  'originalQuantity',l.placed_quantity,'effectiveQuantity',cleaning_supply_placed(l.id),'originalMovementId',l.stock_movement_id,
  'originalRecordedAt',m.created_at,'itemId',p.item_id,'itemName',p.item_name,'unit',p.unit,'storeId',s.store_id,
  'storeName',loc.name,'storeEnabled',loc.enabled,'itemEnabled',i.enabled,'holderId',cust.holder_id,'custodyVersion',COALESCE(cust.version,0),
  'currentMissing',cleaning_supply_missing(p.id),'remaining',cleaning_supply_remaining(p.id),'effectiveInitialPlaced',cleaning_supply_initial_placed(p.id),'approvedLimit',p.suggested_quantity,
  'missingRevision',COALESCE((SELECT max(applied_revision) FROM cleaning_supply_missing_corrections WHERE plan_item_id=p.id AND status='APPROVED'),0),
  'reversals',COALESCE((SELECT jsonb_agg(c.id ORDER BY c.id) FROM cleaning_supply_placement_reversals c JOIN cleaning_supply_receipt_lines a ON a.id=c.receipt_line_id WHERE a.plan_item_id=p.id AND c.status='APPROVED'),'[]'::jsonb))::text
 FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id JOIN tasks t ON t.id=r.task_id
 JOIN cleaning_jobs j ON j.task_id=t.id JOIN cleaning_supply_items p ON p.id=l.plan_item_id JOIN cleaning_supply_plans s ON s.task_id=t.id
 JOIN stock_movements m ON m.id=l.stock_movement_id JOIN items i ON i.id=p.item_id JOIN locations loc ON loc.id=s.store_id
 LEFT JOIN material_cart_custodies cust ON cust.cart_id=s.store_id LEFT JOIN material_supply_responsibilities d ON d.task_id=t.id WHERE l.id=line_id;
$$;
CREATE VIEW effective_consumption_movements AS
 SELECT m.*,COALESCE(c.reversed_quantity,0) AS reversed_quantity,(m.quantity-COALESCE(c.reversed_quantity,0))::numeric(18,3) AS effective_quantity,
 COALESCE(c.correction_count,0) AS correction_count,COALESCE(c.corrections,'[]'::jsonb) AS corrections
 FROM stock_movements m LEFT JOIN LATERAL(
  SELECT sum(c.quantity) AS reversed_quantity,count(*) AS correction_count,
   jsonb_agg(jsonb_build_object('id',c.id,'quantity',c.quantity,'restoreMissing',c.restore_missing,'requestedBy',c.requested_by,'decidedBy',c.decided_by,'movementId',c.stock_movement_id) ORDER BY c.id) AS corrections
  FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_placement_reversals c ON c.receipt_line_id=l.id AND c.status='APPROVED' WHERE l.stock_movement_id=m.id
 ) c ON true WHERE m.kind='CONSUME';
CREATE FUNCTION protect_supply_placement_reversal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE source jsonb;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Placement reversal history is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' THEN RAISE EXCEPTION 'Placement reversal starts in review'; END IF;
 ELSE
  IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.task_id,NEW.receipt_line_id,NEW.quantity,NEW.restore_missing,NEW.source_content,NEW.source_sha256,NEW.reason,NEW.evidence,NEW.requested_by,NEW.requested_at)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.task_id,OLD.receipt_line_id,OLD.quantity,OLD.restore_missing,OLD.source_content,OLD.source_sha256,OLD.reason,OLD.evidence,OLD.requested_by,OLD.requested_at)
   OR OLD.status<>'REVIEW' OR NEW.status='REVIEW' THEN RAISE EXCEPTION 'Placement reversal source and final decision are frozen'; END IF;
 END IF;
 source=NEW.source_content::jsonb;
 IF (source->>'taskId')::uuid IS DISTINCT FROM NEW.task_id OR (source->>'receiptLineId')::uuid IS DISTINCT FROM NEW.receipt_line_id
  OR NOT EXISTS(SELECT 1 FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.id=NEW.receipt_line_id AND r.task_id=NEW.task_id)
 THEN RAISE EXCEPTION 'Placement reversal original scope differs'; END IF;
 IF TG_OP='INSERT' OR NEW.status='APPROVED' THEN
  IF NEW.source_content IS DISTINCT FROM cleaning_supply_placement_source(NEW.receipt_line_id) OR source->>'status'='CANCELLED'
   OR NEW.quantity>(source->>'effectiveQuantity')::integer OR NOT(source->>'storeEnabled')::boolean OR NOT(source->>'itemEnabled')::boolean
   OR (source->>'receiptKind'='SUPPLEMENT' AND NEW.restore_missing<>0)
  THEN RAISE EXCEPTION 'Placement reversal source changed or amount is invalid'; END IF;
 END IF;
 IF NEW.status IN ('APPROVED','REJECTED') AND NEW.decided_by IN (NEW.requested_by,(source->>'originalActorId')::uuid)
 THEN RAISE EXCEPTION 'Original recorder and requester cannot decide placement reversal'; END IF;
 IF NEW.status='APPROVED' AND NEW.missing_base_revision IS DISTINCT FROM (source->>'missingRevision')::integer
 THEN RAISE EXCEPTION 'Placement reversal missing revision differs'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER supply_placement_reversal_frozen BEFORE INSERT OR UPDATE OR DELETE ON cleaning_supply_placement_reversals FOR EACH ROW EXECUTE FUNCTION protect_supply_placement_reversal();
CREATE FUNCTION validate_supply_reversal_stock() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c cleaning_supply_placement_reversals; m stock_movements; original stock_movements; plan_item uuid;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  IF NEW.kind<>'SUPPLY_REVERSAL' THEN RETURN NULL; END IF;
  SELECT * INTO c FROM cleaning_supply_placement_reversals WHERE stock_movement_id=NEW.id AND status='APPROVED';
 ELSE
  IF NEW.status<>'APPROVED' THEN RETURN NULL; END IF;
  c=NEW;
 END IF;
 SELECT * INTO m FROM stock_movements WHERE id=c.stock_movement_id;
 SELECT original_stock.* INTO original FROM cleaning_supply_receipt_lines l JOIN stock_movements original_stock ON original_stock.id=l.stock_movement_id WHERE l.id=c.receipt_line_id;
 SELECT plan_item_id INTO plan_item FROM cleaning_supply_receipt_lines WHERE id=c.receipt_line_id;
 IF c.id IS NULL OR m.id IS NULL OR m.kind<>'SUPPLY_REVERSAL' OR m.quantity<>c.quantity OR m.tenant_id<>c.tenant_id OR m.property_id<>c.property_id
  OR m.actor_id<>c.decided_by OR m.item_id<>original.item_id OR m.to_location_id IS DISTINCT FROM original.from_location_id OR m.from_location_id IS NOT NULL
  OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price OR m.entered_unit IS DISTINCT FROM original.entered_unit
  OR cleaning_supply_placed(c.receipt_line_id)<0 OR cleaning_supply_remaining(plan_item)<0
  OR cleaning_supply_missing(plan_item)+cleaning_supply_initial_placed(plan_item)>(SELECT suggested_quantity FROM cleaning_supply_items WHERE id=plan_item)
  OR (SELECT count(*) FROM audit_events WHERE object_id=c.id AND action='SUPPLY_PLACEMENT_REVERSAL_APPROVED' AND actor_id=c.decided_by AND details->>'sourceSha256'=c.source_sha256)<>1
 THEN RAISE EXCEPTION 'Approved placement reversal needs exact original stock, valid effective quantities and audit'; END IF;
 RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER supply_reversal_stock_integrity AFTER INSERT ON stock_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_supply_reversal_stock();
CREATE CONSTRAINT TRIGGER supply_reversal_evidence AFTER INSERT OR UPDATE ON cleaning_supply_placement_reversals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_supply_reversal_stock();
CREATE FUNCTION protect_supply_reversal_movement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM cleaning_supply_placement_reversals WHERE stock_movement_id=OLD.id) THEN RAISE EXCEPTION 'Approved placement reversal stock fact is retained'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END;
$$;
CREATE TRIGGER supply_reversal_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_supply_reversal_movement();

CREATE OR REPLACE FUNCTION cleaning_supply_missing_source(p uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('format','supply-missing-correction-v1','taskId',t.id,'taskVersion',t.version,'status',t.status,'round',j.round_number,
  'responsibleId',CASE WHEN t.status='CLOSED' THEN COALESCE(d.responsible_id,t.assignee_id) ELSE t.assignee_id END,
  'planItemId',i.id,'itemName',i.item_name,'unit',i.unit,'requiredForAcceptance',i.required_for_acceptance,'approvedLimit',i.suggested_quantity,
  'initialReceiptId',r.id,'initialActorId',r.actor_id,'initialPlaced',l.placed_quantity,'effectiveInitialPlaced',cleaning_supply_initial_placed(i.id),'originalMissing',l.missing_quantity,
  'currentMissing',cleaning_supply_missing(i.id),'remaining',cleaning_supply_remaining(i.id),
  'placementReversals',COALESCE((SELECT jsonb_agg(c.id ORDER BY c.id) FROM cleaning_supply_placement_reversals c JOIN cleaning_supply_receipt_lines a ON a.id=c.receipt_line_id WHERE a.plan_item_id=i.id AND c.status='APPROVED'),'[]'::jsonb),'revision',COALESCE((SELECT max(applied_revision) FROM cleaning_supply_missing_corrections WHERE plan_item_id=i.id AND status='APPROVED'),0),
  'supplements',COALESCE((SELECT jsonb_agg(jsonb_build_object('receiptId',s.id,'quantity',a.placed_quantity,'effectiveQuantity',cleaning_supply_placed(a.id),'actorId',s.actor_id) ORDER BY s.id)
    FROM cleaning_supply_receipt_lines a JOIN cleaning_supply_receipts s ON s.id=a.receipt_id WHERE a.plan_item_id=i.id AND s.kind='SUPPLEMENT'),'[]'::jsonb))::text
 FROM cleaning_supply_items i JOIN tasks t ON t.id=i.task_id JOIN cleaning_jobs j ON j.task_id=t.id
 JOIN cleaning_supply_receipt_lines l ON l.plan_item_id=i.id JOIN cleaning_supply_receipts r ON r.id=l.receipt_id AND r.kind='INITIAL'
 LEFT JOIN material_supply_responsibilities d ON d.task_id=t.id WHERE i.id=p;
$$;
CREATE OR REPLACE FUNCTION protect_supply_missing_correction() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE source jsonb; cap integer; supplemented bigint;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Missing correction history is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Missing correction starts in review'; END IF;
 ELSE
  IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.task_id,NEW.plan_item_id,NEW.missing_quantity,NEW.source_content,NEW.source_sha256,NEW.reason,NEW.evidence,NEW.requested_by,NEW.requested_at)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.task_id,OLD.plan_item_id,OLD.missing_quantity,OLD.source_content,OLD.source_sha256,OLD.reason,OLD.evidence,OLD.requested_by,OLD.requested_at)
   OR OLD.status<>'REVIEW' OR NEW.status='REVIEW' THEN RAISE EXCEPTION 'Original correction and final decision are frozen'; END IF;
 END IF;
 source=NEW.source_content::jsonb;
 IF (source->>'taskId')::uuid IS DISTINCT FROM NEW.task_id OR (source->>'planItemId')::uuid IS DISTINCT FROM NEW.plan_item_id
  OR NOT EXISTS(SELECT 1 FROM cleaning_supply_items WHERE id=NEW.plan_item_id AND task_id=NEW.task_id)
 THEN RAISE EXCEPTION 'Missing correction must match original task and line'; END IF;
 IF TG_OP='INSERT' OR NEW.status='APPROVED' THEN
  IF NEW.source_content IS DISTINCT FROM cleaning_supply_missing_source(NEW.plan_item_id) OR source->>'status'='CANCELLED'
  THEN RAISE EXCEPTION 'Missing correction source changed'; END IF;
  cap=(source->>'approvedLimit')::integer-(source->>'effectiveInitialPlaced')::integer;
  supplemented=cleaning_supply_missing(NEW.plan_item_id)-cleaning_supply_remaining(NEW.plan_item_id);
  IF NEW.missing_quantity>cap OR NEW.missing_quantity<supplemented OR NEW.missing_quantity=(source->>'currentMissing')::integer
  THEN RAISE EXCEPTION 'Corrected missing cannot erase actual supplements or exceed original approved allowance'; END IF;
 END IF;
 IF NEW.status IN ('APPROVED','REJECTED') AND (NEW.decided_by=NEW.requested_by OR NEW.decided_by=(source->>'initialActorId')::uuid)
 THEN RAISE EXCEPTION 'Original recorder and requester cannot decide missing correction'; END IF;
 IF NEW.status='APPROVED' AND NEW.applied_revision<>(source->>'revision')::integer+1 THEN RAISE EXCEPTION 'Correction revision must advance'; END IF;
 RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION guard_room_supply_acceptance() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.status='CLOSED' AND OLD.status IS DISTINCT FROM NEW.status AND NEW.category='CLEANING'
  AND EXISTS(SELECT 1 FROM cleaning_supply_plans WHERE task_id=NEW.id) THEN
  IF NOT EXISTS(SELECT 1 FROM cleaning_supply_receipts WHERE task_id=NEW.id AND kind='INITIAL')
   OR EXISTS(SELECT 1 FROM cleaning_supply_items p WHERE p.task_id=NEW.id AND p.required_for_acceptance AND cleaning_supply_remaining(p.id)>0)
   OR EXISTS(SELECT 1 FROM cleaning_supply_missing_corrections WHERE task_id=NEW.id AND status='REVIEW')
   OR EXISTS(SELECT 1 FROM cleaning_supply_placement_reversals WHERE task_id=NEW.id AND status='REVIEW')
  THEN RAISE EXCEPTION 'Required supply shortage or pending missing correction remains open'; END IF;
 END IF;
 RETURN NEW;
END;
$$;


CREATE OR REPLACE FUNCTION preserve_consumption_review() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE actor uuid;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Consumption review history cannot be deleted'; END IF;
 IF (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) IS DISTINCT FROM
    (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) THEN
   RAISE EXCEPTION 'Original consumption evidence cannot be overwritten';
 END IF;
 IF NOT ((OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') AND NEW.version=1) OR
   (OLD.status='APPROVED' AND NEW.status='VOID' AND NEW.version=2 AND NEW.decided_by=OLD.decided_by AND NEW.decided_at=OLD.decided_at AND NEW.decision_note=OLD.decision_note)) THEN
   RAISE EXCEPTION 'Invalid consumption review transition';
 END IF;
 IF NEW.status IN ('APPROVED','REJECTED','VOID') THEN
   actor:=CASE WHEN NEW.status='VOID' THEN NEW.voided_by ELSE NEW.decided_by END;
   IF EXISTS(SELECT 1 FROM jsonb_array_elements(OLD.source_content::jsonb) r WHERE r->>'actorId'=actor::text OR EXISTS(SELECT 1 FROM jsonb_array_elements(COALESCE(r->'corrections','[]'::jsonb)) c WHERE c->>'requestedBy'=actor::text OR c->>'decidedBy'=actor::text)) THEN
     RAISE EXCEPTION 'Consumption recorder cannot decide their own evidence';
   END IF;
 END IF;
 RETURN NEW;
END;
$$;
