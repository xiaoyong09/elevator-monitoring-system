CREATE TABLE material_return_postings (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,case_id uuid NOT NULL,
 source_content text NOT NULL,source_sha256 text NOT NULL,requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),ledger_reference text NOT NULL CHECK(length(btrim(ledger_reference)) BETWEEN 1 AND 200),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','POSTED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,movement_id uuid UNIQUE,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(case_id) REFERENCES material_correction_cases(id),FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id,movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK((status='REVIEW')=(decided_at IS NULL)),CHECK((status='REVIEW')=(decided_by IS NULL)),
 CHECK((status='POSTED')=(movement_id IS NOT NULL)),
 CHECK((status='REVIEW' AND version=0) OR (status<>'REVIEW' AND version=1 AND length(btrim(decision_note)) BETWEEN 1 AND 2000))
);
CREATE UNIQUE INDEX material_return_one_live_posting ON material_return_postings(case_id) WHERE status IN ('REVIEW','POSTED');
CREATE INDEX material_return_posting_history ON material_return_postings(property_id,requested_at DESC,id);
CREATE FUNCTION stock_return_effective(return_id uuid) RETURNS numeric LANGUAGE sql STABLE AS $$
 SELECT m.quantity-COALESCE((SELECT sum(c.quantity) FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id WHERE c.source_id=m.id AND p.status='POSTED'),0)
 FROM stock_movements m WHERE m.id=return_id AND m.kind='RETURN';
$$;
CREATE FUNCTION stock_transfer_returned(transfer_id uuid) RETURNS numeric LANGUAGE sql STABLE AS $$
 SELECT COALESCE(sum(stock_return_effective(m.id)),0) FROM stock_movements m WHERE m.source_movement_id=transfer_id AND m.kind='RETURN';
$$;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_kind;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_path;
ALTER TABLE stock_movements DROP CONSTRAINT stock_return_source;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_kind CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME','RETURN','COUNT_GAIN','COUNT_LOSS','SUPPLY_REVERSAL','RETURN_REVERSAL'));
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_path CHECK(
 (kind IN ('RECEIPT','COUNT_GAIN','SUPPLY_REVERSAL') AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
 (kind IN ('CONSUME','COUNT_LOSS') AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
 (kind IN ('TRANSFER','RETURN','RETURN_REVERSAL') AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id));
ALTER TABLE stock_movements ADD CONSTRAINT stock_return_source CHECK((kind IN ('RETURN','RETURN_REVERSAL'))=(source_movement_id IS NOT NULL));
CREATE FUNCTION protect_material_return_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c material_correction_cases; original stock_movements; snapshot jsonb;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Posting evidence is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Posting must start in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR
   ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.case_id,NEW.source_content,NEW.source_sha256,NEW.requested_by,NEW.requested_at,NEW.reason,NEW.ledger_reference)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.case_id,OLD.source_content,OLD.source_sha256,OLD.requested_by,OLD.requested_at,OLD.reason,OLD.ledger_reference)
  THEN RAISE EXCEPTION 'Original posting request and final result are frozen'; END IF;
 END IF;
 SELECT * INTO c FROM material_correction_cases WHERE id=NEW.case_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id;
 SELECT * INTO original FROM stock_movements WHERE id=c.source_id;
 snapshot=NEW.source_content::jsonb;
 IF c.id IS NULL OR c.kind<>'RETURN_FACT' OR c.status<>'VERIFIED' OR original.kind<>'RETURN'
  OR snapshot->>'caseId' IS DISTINCT FROM c.id::text OR snapshot->>'caseSha256' IS DISTINCT FROM c.source_sha256
  OR snapshot->>'returnId' IS DISTINCT FROM original.id::text OR (snapshot->>'quantity')::numeric IS DISTINCT FROM c.quantity
 THEN RAISE EXCEPTION 'Posting must bind a verified original return fact'; END IF;
 IF NEW.status IN ('POSTED','REJECTED') AND NEW.decided_by IN (NEW.requested_by,c.requested_by,c.decided_by,original.actor_id)
 THEN RAISE EXCEPTION 'Original participants cannot independently decide their posting'; END IF;
 IF TG_OP='INSERT' OR NEW.status='POSTED' THEN
  IF EXISTS(SELECT 1 FROM stock_counts n WHERE n.tenant_id=NEW.tenant_id AND n.property_id=NEW.property_id AND n.item_id=original.item_id AND n.location_id IN (original.from_location_id,original.to_location_id) AND n.status='APPROVED' AND n.approved_at>=original.created_at)
  THEN RAISE EXCEPTION 'Later approved count blocks direct original-return correction'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER material_return_posting_frozen BEFORE INSERT OR UPDATE OR DELETE ON material_return_postings FOR EACH ROW EXECUTE FUNCTION protect_material_return_posting();
CREATE FUNCTION validate_material_return_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p material_return_postings; c material_correction_cases; original stock_movements; m stock_movements;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  IF NEW.kind<>'RETURN_REVERSAL' THEN RETURN NULL; END IF;
  SELECT * INTO p FROM material_return_postings WHERE movement_id=NEW.id AND status='POSTED';
 ELSE
  IF NEW.status<>'POSTED' THEN RETURN NULL; END IF;
  p=NEW;
 END IF;
 SELECT * INTO c FROM material_correction_cases WHERE id=p.case_id;
 SELECT * INTO original FROM stock_movements WHERE id=c.source_id;
 SELECT * INTO m FROM stock_movements WHERE id=p.movement_id;
 IF p.id IS NULL OR m.id IS NULL OR m.kind<>'RETURN_REVERSAL' OR m.quantity<>c.quantity
  OR m.tenant_id<>p.tenant_id OR m.property_id<>p.property_id OR m.actor_id<>p.decided_by OR m.item_id<>original.item_id
  OR m.from_location_id IS DISTINCT FROM original.to_location_id OR m.to_location_id IS DISTINCT FROM original.from_location_id
  OR m.source_movement_id IS DISTINCT FROM original.id OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price
  OR m.entered_unit IS DISTINCT FROM p.source_content::jsonb->>'unit' OR stock_return_effective(original.id)<0
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='MATERIAL_RETURN_POSTED' AND a.actor_id=p.decided_by AND a.details->>'movementId'=m.id::text AND a.details->>'sourceSha256'=p.source_sha256)<>1
 THEN RAISE EXCEPTION 'Return posting needs exact original-path movement and immutable audit'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER material_return_posting_evidence AFTER INSERT OR UPDATE ON material_return_postings DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_material_return_posting();
CREATE CONSTRAINT TRIGGER material_return_movement_evidence AFTER INSERT ON stock_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_material_return_posting();
CREATE FUNCTION protect_return_posting_movements() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id JOIN stock_movements r ON r.id=c.source_id WHERE p.movement_id=OLD.id OR c.source_id=OLD.id OR r.source_movement_id=OLD.id)
 THEN RAISE EXCEPTION 'Return correction original and posting movements are retained'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE TRIGGER return_posting_movements_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_return_posting_movements();
CREATE FUNCTION guard_effective_transfer_returns() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE original stock_movements;
BEGIN
 IF NEW.kind='RETURN' THEN
  SELECT * INTO original FROM stock_movements WHERE id=NEW.source_movement_id;
  IF original.kind<>'TRANSFER' OR original.item_id<>NEW.item_id OR original.from_location_id IS DISTINCT FROM NEW.to_location_id OR original.to_location_id IS DISTINCT FROM NEW.from_location_id
   OR stock_transfer_returned(original.id)>original.quantity
  THEN RAISE EXCEPTION 'Effective original transfer return limit differs'; END IF;
 END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER effective_transfer_return_limit AFTER INSERT ON stock_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION guard_effective_transfer_returns();
