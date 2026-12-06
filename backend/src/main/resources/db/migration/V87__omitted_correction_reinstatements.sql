-- Append-only restoration of an approved omitted-placement correction that was itself excessive.
CREATE TABLE material_omitted_reinstatements (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,reversal_id uuid NOT NULL REFERENCES material_omitted_reversals(id),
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
CREATE UNIQUE INDEX omitted_reinstatement_pending ON material_omitted_reinstatements(reversal_id) WHERE status='REVIEW';
CREATE INDEX omitted_reinstatement_history ON material_omitted_reinstatements(reversal_id,requested_at DESC,id);

CREATE FUNCTION material_omitted_reversal_effective(reversal uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT r.quantity-COALESCE((SELECT sum(x.quantity) FROM material_omitted_reinstatements x WHERE x.reversal_id=r.id AND x.status='APPROVED'),0)
 FROM material_omitted_reversals r WHERE r.id=reversal AND r.status='APPROVED';
$$;
CREATE OR REPLACE FUNCTION material_omitted_effective(posting uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT p.quantity-COALESCE((SELECT sum(material_omitted_reversal_effective(r.id)) FROM material_omitted_reversals r WHERE r.posting_id=p.id AND r.status='APPROVED'),0)
 FROM material_omitted_postings p WHERE p.id=posting AND p.status='POSTED';
$$;
CREATE FUNCTION material_omitted_reinstatement_boundary(reversal uuid) RETURNS timestamptz LANGUAGE sql STABLE AS $$
 SELECT CASE WHEN r.absorbed_count_id IS NULL THEN m.created_at ELSE (r.source_content::jsonb->>'originalRecordedAt')::timestamptz END
 FROM material_omitted_reversals r LEFT JOIN stock_movements m ON m.id=r.movement_id WHERE r.id=reversal AND r.status='APPROVED';
$$;
CREATE FUNCTION material_omitted_reinstatement_count(reversal uuid) RETURNS uuid LANGUAGE sql STABLE AS $$
 SELECT n.id FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id JOIN stock_movements m ON m.id=p.movement_id
 JOIN stock_counts n ON n.tenant_id=r.tenant_id AND n.property_id=r.property_id AND n.item_id=m.item_id AND n.location_id=m.from_location_id
 WHERE r.id=reversal AND r.status='APPROVED' AND n.status='APPROVED' AND n.approved_at>=material_omitted_reinstatement_boundary(r.id)
 ORDER BY n.approved_at DESC,n.id DESC LIMIT 1;
$$;
CREATE FUNCTION material_omitted_reinstatement_source(reversal uuid,link_count boolean) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT (material_omitted_reversal_source(r.posting_id,false)::jsonb || jsonb_build_object(
 'format','omitted-reinstatement-v1','reversalId',r.id,'reversalSha256',r.source_sha256,'reversalQuantity',r.quantity,
 'reversalEffective',material_omitted_reversal_effective(r.id),'reversalRequesterId',r.requested_by,'reversalApproverId',r.decided_by,
 'reversalReason',r.reason,'reversalEvidence',r.evidence,'reversalLedgerReference',r.ledger_reference,'reversalApprovedAt',r.decided_at,
 'postingCount',material_return_count_snapshot((SELECT absorbed_count_id FROM material_omitted_postings WHERE id=r.posting_id)),
 'reversalCount',material_return_count_snapshot(r.absorbed_count_id),'reversalMovementId',r.movement_id,
 'stockBoundaryAt',material_omitted_reinstatement_boundary(r.id),'countBlocked',material_omitted_reinstatement_count(r.id) IS NOT NULL,
 'linkCount',link_count,'countBoundary',CASE WHEN link_count THEN material_return_count_snapshot(material_omitted_reinstatement_count(r.id)) ELSE NULL END))::text
 FROM material_omitted_reversals r WHERE r.id=reversal AND r.status='APPROVED';
$$;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_kind;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_path;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_kind CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME','RETURN','COUNT_GAIN','COUNT_LOSS','SUPPLY_REVERSAL','RETURN_REVERSAL','OMITTED_REVERSAL','COUNTED_CONSUME','RETURN_REVERSAL_SINGLE','OMITTED_REINSTATEMENT'));
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_path CHECK(
 (kind IN ('RECEIPT','COUNT_GAIN','SUPPLY_REVERSAL','OMITTED_REVERSAL') AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
 (kind IN ('CONSUME','COUNT_LOSS','COUNTED_CONSUME','OMITTED_REINSTATEMENT') AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
 (kind IN ('TRANSFER','RETURN','RETURN_REVERSAL') AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id) OR
 (kind='RETURN_REVERSAL_SINGLE' AND ((from_location_id IS NULL AND to_location_id IS NOT NULL) OR (from_location_id IS NOT NULL AND to_location_id IS NULL))));

CREATE FUNCTION protect_material_omitted_reinstatement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r material_omitted_reversals; p material_omitted_postings; source jsonb; actor uuid; n stock_counts;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Reinstatement evidence is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Reinstatement starts in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR
   ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.reversal_id,NEW.quantity,NEW.source_content,NEW.source_sha256,NEW.reason,NEW.evidence,NEW.ledger_reference,NEW.requested_by,NEW.requested_at,NEW.absorbed_count_id)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.reversal_id,OLD.quantity,OLD.source_content,OLD.source_sha256,OLD.reason,OLD.evidence,OLD.ledger_reference,OLD.requested_by,OLD.requested_at,OLD.absorbed_count_id)
  THEN RAISE EXCEPTION 'Original reinstatement and final result are frozen'; END IF;
 END IF;
 actor=CASE WHEN TG_OP='INSERT' THEN NEW.requested_by ELSE NEW.decided_by END;
 IF NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id AND m.user_id=actor AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))
 THEN RAISE EXCEPTION 'Reinstatement requires current local manager or HQ'; END IF;
 SELECT * INTO r FROM material_omitted_reversals WHERE id=NEW.reversal_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id AND status='APPROVED';
 SELECT * INTO p FROM material_omitted_postings WHERE id=r.posting_id FOR UPDATE;
 source=NEW.source_content::jsonb;
 IF r.id IS NULL OR source->>'reversalId' IS DISTINCT FROM r.id::text OR source->>'reversalSha256' IS DISTINCT FROM r.source_sha256 OR source->>'postingId' IS DISTINCT FROM p.id::text
 THEN RAISE EXCEPTION 'Reinstatement must bind one original approved correction'; END IF;
 IF NEW.status IN ('APPROVED','REJECTED') AND (NEW.decided_by IN (NEW.requested_by,r.requested_by,r.decided_by,p.requested_by,p.decided_by,
  (p.source_content::jsonb->>'caseRequesterId')::uuid,(p.source_content::jsonb->>'caseVerifierId')::uuid,(p.source_content::jsonb->>'originalActorId')::uuid)
  OR EXISTS(SELECT 1 FROM stock_counts c WHERE c.id IN (NEW.absorbed_count_id,r.absorbed_count_id,p.absorbed_count_id) AND NEW.decided_by IN (c.counter_id,c.approved_by)))
 THEN RAISE EXCEPTION 'All original facts, corrections and count participants must be excluded'; END IF;
 IF TG_OP='INSERT' OR NEW.status='APPROVED' THEN
  SELECT * INTO n FROM stock_counts WHERE id=NEW.absorbed_count_id;
  IF source->>'taskStatus'='CANCELLED' OR source->>'itemEnabled' IS DISTINCT FROM 'true' OR source->>'storeEnabled' IS DISTINCT FROM 'true'
   OR NEW.quantity>(source->>'reversalEffective')::numeric OR NEW.quantity>(source->>'remaining')::numeric
   OR (NEW.absorbed_count_id IS NULL AND (source->>'linkCount' IS DISTINCT FROM 'false' OR NEW.quantity>(source->>'balance')::numeric OR r.absorbed_count_id IS NOT NULL))
   OR NEW.absorbed_count_id IS DISTINCT FROM material_omitted_reinstatement_count(r.id)
   OR (NEW.absorbed_count_id IS NOT NULL AND (source->>'linkCount' IS DISTINCT FROM 'true' OR n.counted_at IS NULL OR n.counted_at<material_omitted_reinstatement_boundary(r.id) OR source->'countBoundary' IS DISTINCT FROM material_return_count_snapshot(n.id)))
  THEN RAISE EXCEPTION 'Reinstatement needs original residual correction, shortage and exact count-aware stock'; END IF;
  IF TG_OP='INSERT' AND (source IS DISTINCT FROM material_omitted_reinstatement_source(r.id,NEW.absorbed_count_id IS NOT NULL)::jsonb
   OR EXISTS(SELECT 1 FROM material_omitted_reversals other WHERE other.posting_id=r.posting_id AND other.status='REVIEW')
   OR EXISTS(SELECT 1 FROM material_omitted_reinstatements other JOIN material_omitted_reversals previous ON previous.id=other.reversal_id WHERE previous.posting_id=r.posting_id AND other.status='REVIEW'))
  THEN RAISE EXCEPTION 'Reinstatement source changed or original correction is pending'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER omitted_reinstatement_frozen BEFORE INSERT OR UPDATE OR DELETE ON material_omitted_reinstatements FOR EACH ROW EXECUTE FUNCTION protect_material_omitted_reinstatement();
CREATE FUNCTION validate_material_omitted_reinstatement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE x material_omitted_reinstatements; r material_omitted_reversals; source jsonb; current_source jsonb; m stock_movements; delta integer;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  IF NEW.kind<>'OMITTED_REINSTATEMENT' THEN RETURN NULL; END IF;
  SELECT * INTO x FROM material_omitted_reinstatements WHERE movement_id=NEW.id AND status='APPROVED';
 ELSE
  IF NEW.status<>'APPROVED' THEN RETURN NULL; END IF; x=NEW;
 END IF;
 IF x.id IS NULL THEN RAISE EXCEPTION 'Reinstatement movement must have approved evidence'; END IF;
 SELECT * INTO r FROM material_omitted_reversals WHERE id=x.reversal_id;
 SELECT * INTO m FROM stock_movements WHERE id=x.movement_id;
 source=x.source_content::jsonb;current_source=material_omitted_reinstatement_source(r.id,x.absorbed_count_id IS NOT NULL)::jsonb;
 delta=CASE WHEN x.absorbed_count_id IS NULL THEN 1 ELSE 0 END;
 IF material_omitted_reversal_effective(r.id)<0 OR cleaning_supply_remaining((source->>'planItemId')::uuid)<0
  OR (x.absorbed_count_id IS NULL AND (m.id IS NULL OR m.kind<>'OMITTED_REINSTATEMENT' OR m.tenant_id<>x.tenant_id OR m.property_id<>x.property_id OR m.actor_id<>x.decided_by
   OR m.quantity<>x.quantity OR m.entered_quantity<>x.quantity OR m.entered_unit IS DISTINCT FROM source->>'unit' OR m.conversion_factor<>1
   OR m.item_id::text IS DISTINCT FROM source->>'itemId' OR m.from_location_id::text IS DISTINCT FROM source->>'storeId' OR m.to_location_id IS NOT NULL
   OR m.reference_unit_price IS DISTINCT FROM (source->>'referencePrice')::numeric OR m.source_movement_id IS NOT NULL))
  OR (x.absorbed_count_id IS NOT NULL AND x.movement_id IS NOT NULL)
  OR (current_source->>'reversalEffective')::numeric IS DISTINCT FROM (source->>'reversalEffective')::numeric-x.quantity
  OR (current_source->>'effectiveQuantity')::numeric IS DISTINCT FROM (source->>'effectiveQuantity')::numeric+x.quantity
  OR (current_source->>'remaining')::numeric IS DISTINCT FROM (source->>'remaining')::numeric-x.quantity
  OR (current_source->>'balance')::numeric IS DISTINCT FROM (source->>'balance')::numeric-delta*x.quantity
  OR (current_source->>'balanceVersion')::integer IS DISTINCT FROM (source->>'balanceVersion')::integer+delta
  OR (current_source->>'taskVersion')::integer IS DISTINCT FROM (source->>'taskVersion')::integer+1
  OR (current_source-'reversalEffective'-'effectiveQuantity'-'remaining'-'balance'-'balanceVersion'-'taskVersion') IS DISTINCT FROM (source-'reversalEffective'-'effectiveQuantity'-'remaining'-'balance'-'balanceVersion'-'taskVersion')
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=x.id AND a.action='MATERIAL_OMITTED_REINSTATEMENT_APPROVED' AND a.actor_id=x.decided_by AND a.details->>'sourceSha256'=x.source_sha256 AND a.details->>'movementId'=COALESCE(m.id::text,'NONE') AND a.details->>'absorbedCountId'=COALESCE(x.absorbed_count_id::text,'NONE') AND (a.details->>'reduceMissing')::integer=x.quantity)<>1
  OR (x.movement_id IS NOT NULL AND (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.action='STOCK_OMITTED_REINSTATEMENT' AND a.actor_id=x.decided_by AND a.details->>'reinstatementId'=x.id::text)<>1)
 THEN RAISE EXCEPTION 'Reinstatement needs exact atomic quantity, shortage, count-aware stock and immutable audit'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER omitted_reinstatement_evidence AFTER INSERT OR UPDATE ON material_omitted_reinstatements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_material_omitted_reinstatement();
CREATE CONSTRAINT TRIGGER omitted_reinstatement_stock_evidence AFTER INSERT ON stock_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_material_omitted_reinstatement();
CREATE FUNCTION protect_omitted_reinstatement_counts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (TG_TABLE_NAME='stock_counts' AND EXISTS(SELECT 1 FROM material_omitted_reinstatements WHERE absorbed_count_id=OLD.id))
  OR (TG_TABLE_NAME='stock_movements' AND EXISTS(SELECT 1 FROM material_omitted_reinstatements x LEFT JOIN stock_counts n ON n.id=x.absorbed_count_id WHERE x.movement_id=OLD.id OR n.movement_id=OLD.id))
 THEN RAISE EXCEPTION 'Reinstatement stock and linked counts are retained'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE TRIGGER omitted_reinstatement_count_frozen BEFORE UPDATE OR DELETE ON stock_counts FOR EACH ROW EXECUTE FUNCTION protect_omitted_reinstatement_counts();
CREATE TRIGGER omitted_reinstatement_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_omitted_reinstatement_counts();
CREATE FUNCTION guard_pending_omitted_reinstatement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_TABLE_NAME='tasks' THEN
  IF NEW.status='CLOSED' AND OLD.status IS DISTINCT FROM NEW.status AND EXISTS(SELECT 1 FROM material_omitted_reinstatements x JOIN material_omitted_reversals r ON r.id=x.reversal_id JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=NEW.id AND x.status='REVIEW')
  THEN RAISE EXCEPTION 'Pending reinstatement blocks cleaning acceptance'; END IF;
 ELSE
  PERFORM id FROM material_omitted_postings WHERE id=NEW.posting_id FOR UPDATE;
  IF TG_OP='INSERT' AND EXISTS(SELECT 1 FROM material_omitted_reinstatements x JOIN material_omitted_reversals r ON r.id=x.reversal_id WHERE r.posting_id=NEW.posting_id AND x.status='REVIEW')
  THEN RAISE EXCEPTION 'Pending reinstatement blocks another correction'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER omitted_reinstatement_acceptance BEFORE UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION guard_pending_omitted_reinstatement();
CREATE TRIGGER omitted_reinstatement_correction_guard BEFORE INSERT ON material_omitted_reversals FOR EACH ROW EXECUTE FUNCTION guard_pending_omitted_reinstatement();
CREATE OR REPLACE VIEW effective_consumption_movements AS
 SELECT m.*,COALESCE(c.reversed_quantity,0) AS reversed_quantity,(m.quantity-COALESCE(c.reversed_quantity,0))::numeric(18,3) AS effective_quantity,
 COALESCE(c.correction_count,0) AS correction_count,COALESCE(c.corrections,'[]'::jsonb) AS corrections
 FROM stock_movements m LEFT JOIN LATERAL(
  SELECT sum(x.quantity) AS reversed_quantity,count(*) AS correction_count,jsonb_agg(x.evidence ORDER BY x.id) AS corrections FROM (
   SELECT c.id,c.quantity,jsonb_build_object('id',c.id,'quantity',c.quantity,'restoreMissing',c.restore_missing,'requestedBy',c.requested_by,'decidedBy',c.decided_by,'movementId',c.stock_movement_id) AS evidence
   FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_placement_reversals c ON c.receipt_line_id=l.id AND c.status='APPROVED' WHERE l.stock_movement_id=m.id
   UNION ALL
   SELECT r.id,material_omitted_reversal_effective(r.id)::integer,jsonb_build_object('id',r.id,'quantity',r.quantity,'restoreMissing',r.quantity,'requestedBy',r.requested_by,'decidedBy',r.decided_by,'movementId',r.movement_id,'omittedPostingId',p.id,'absorbedCountId',r.absorbed_count_id)||CASE WHEN EXISTS(SELECT 1 FROM material_omitted_reinstatements z WHERE z.reversal_id=r.id AND z.status='APPROVED') THEN jsonb_build_object('effectiveQuantity',material_omitted_reversal_effective(r.id),'reinstatements',(SELECT jsonb_agg(jsonb_build_object('id',z.id,'quantity',z.quantity,'sourceSha256',z.source_sha256,'movementId',z.movement_id,'absorbedCountId',z.absorbed_count_id) ORDER BY z.id) FROM material_omitted_reinstatements z WHERE z.reversal_id=r.id AND z.status='APPROVED')) ELSE '{}'::jsonb END
   FROM material_omitted_postings p JOIN material_omitted_reversals r ON r.posting_id=p.id AND r.status='APPROVED' WHERE p.movement_id=m.id
  ) x
 ) c ON true WHERE m.kind IN ('CONSUME','COUNTED_CONSUME');
