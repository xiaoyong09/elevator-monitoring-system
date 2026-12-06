-- Restore only an excessive approved recording-error reversal; never invent a new delivery.
CREATE TABLE cleaning_supply_reinstatements (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,task_id uuid NOT NULL,
 reversal_id uuid NOT NULL REFERENCES cleaning_supply_placement_reversals(id),
 quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000),shortage_quantity integer NOT NULL CHECK(shortage_quantity BETWEEN 0 AND quantity),
 source_content text NOT NULL,source_sha256 text NOT NULL CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),evidence text NOT NULL CHECK(length(btrim(evidence)) BETWEEN 1 AND 2000),
 ledger_reference text NOT NULL CHECK(length(btrim(ledger_reference)) BETWEEN 1 AND 200),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,movement_id uuid UNIQUE,absorbed_count_id uuid REFERENCES stock_counts(id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id,movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 CHECK((status='REVIEW')=(decided_by IS NULL)),CHECK((status='REVIEW')=(decided_at IS NULL)),
 CHECK((status='APPROVED' AND absorbed_count_id IS NULL)=(movement_id IS NOT NULL)),
 CHECK((status='REVIEW' AND version=0) OR (status<>'REVIEW' AND version=1 AND length(btrim(decision_note)) BETWEEN 1 AND 2000))
);
CREATE UNIQUE INDEX supply_reinstatement_pending ON cleaning_supply_reinstatements(reversal_id) WHERE status='REVIEW';
CREATE INDEX supply_reinstatement_history ON cleaning_supply_reinstatements(task_id,requested_at DESC,id DESC);

CREATE FUNCTION cleaning_supply_reversal_effective(reversal uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT r.quantity-COALESCE((SELECT sum(x.quantity) FROM cleaning_supply_reinstatements x WHERE x.reversal_id=r.id AND x.status='APPROVED'),0)
 FROM cleaning_supply_placement_reversals r WHERE r.id=reversal AND r.status='APPROVED';
$$;
CREATE FUNCTION cleaning_supply_reversal_missing(reversal uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT r.restore_missing-COALESCE((SELECT sum(x.shortage_quantity) FROM cleaning_supply_reinstatements x WHERE x.reversal_id=r.id AND x.status='APPROVED' AND x.source_content::jsonb->>'receiptKind'='INITIAL'),0)
 FROM cleaning_supply_placement_reversals r WHERE r.id=reversal AND r.status='APPROVED';
$$;
CREATE OR REPLACE FUNCTION cleaning_supply_placed(line_id uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT l.placed_quantity-COALESCE((SELECT sum(cleaning_supply_reversal_effective(c.id)) FROM cleaning_supply_placement_reversals c WHERE c.receipt_line_id=l.id AND c.status='APPROVED'),0)
 FROM cleaning_supply_receipt_lines l WHERE l.id=line_id;
$$;
CREATE OR REPLACE FUNCTION cleaning_supply_missing(p uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT COALESCE((SELECT missing_quantity FROM cleaning_supply_missing_corrections WHERE plan_item_id=p AND status='APPROVED' ORDER BY applied_revision DESC LIMIT 1),
  (SELECT l.missing_quantity FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p AND r.kind='INITIAL'),0)::bigint
 +COALESCE((SELECT sum(cleaning_supply_reversal_missing(c.id)) FROM cleaning_supply_placement_reversals c JOIN cleaning_supply_receipt_lines l ON l.id=c.receipt_line_id
   WHERE l.plan_item_id=p AND c.status='APPROVED' AND c.missing_base_revision>=COALESCE((SELECT max(applied_revision) FROM cleaning_supply_missing_corrections WHERE plan_item_id=p AND status='APPROVED'),0)),0);
$$;
-- Include restoration identity even if later operations return quantities to an earlier value.
ALTER FUNCTION cleaning_supply_placement_source(uuid) RENAME TO cleaning_supply_placement_source_v88;
CREATE FUNCTION cleaning_supply_placement_source(line_id uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT (cleaning_supply_placement_source_v88(line_id)::jsonb || CASE WHEN EXISTS(SELECT 1 FROM cleaning_supply_reinstatements x JOIN cleaning_supply_placement_reversals r ON r.id=x.reversal_id WHERE r.receipt_line_id=line_id AND x.status='APPROVED')
 THEN jsonb_build_object('restorationWatermark',(SELECT jsonb_agg(x.id ORDER BY x.id) FROM cleaning_supply_reinstatements x JOIN cleaning_supply_placement_reversals r ON r.id=x.reversal_id WHERE r.receipt_line_id=line_id AND x.status='APPROVED')) ELSE '{}'::jsonb END)::text;
$$;
CREATE FUNCTION cleaning_supply_reinstatement_boundary(reversal uuid) RETURNS timestamptz LANGUAGE sql STABLE AS $$
 SELECT COALESCE(credit.created_at,original.created_at) FROM cleaning_supply_placement_reversals r JOIN cleaning_supply_receipt_lines l ON l.id=r.receipt_line_id
 JOIN stock_movements original ON original.id=l.stock_movement_id LEFT JOIN stock_movements credit ON credit.id=r.stock_movement_id WHERE r.id=reversal AND r.status='APPROVED';
$$;
CREATE FUNCTION cleaning_supply_reinstatement_count(reversal uuid) RETURNS uuid LANGUAGE sql STABLE AS $$
 SELECT n.id FROM cleaning_supply_placement_reversals r JOIN cleaning_supply_receipt_lines l ON l.id=r.receipt_line_id JOIN stock_movements m ON m.id=l.stock_movement_id
 JOIN stock_counts n ON n.tenant_id=r.tenant_id AND n.property_id=r.property_id AND n.item_id=m.item_id AND n.location_id=m.from_location_id
 WHERE r.id=reversal AND r.status='APPROVED' AND n.status='APPROVED' AND n.approved_at>=cleaning_supply_reinstatement_boundary(r.id) ORDER BY n.approved_at DESC,n.id DESC LIMIT 1;
$$;
CREATE FUNCTION cleaning_supply_reinstatement_source(reversal uuid,link_count boolean) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT (cleaning_supply_placement_source(r.receipt_line_id)::jsonb || jsonb_build_object(
 'format','supply-placement-reinstatement-v1','reversalId',r.id,'reversalSha256',r.source_sha256,'reversalQuantity',r.quantity,
 'reversalRestoreMissing',r.restore_missing,'reversalEffective',cleaning_supply_reversal_effective(r.id),'reversalMissing',cleaning_supply_reversal_missing(r.id),
 'reversalRequesterId',r.requested_by,'reversalApproverId',r.decided_by,'reversalReason',r.reason,'reversalEvidence',r.evidence,'reversalApprovedAt',r.decided_at,
 'reversalMissingRevision',r.missing_base_revision,'reversalMovementId',r.stock_movement_id,'reversalCount',material_return_count_snapshot(r.absorbed_count_id),
 'planItemId',l.plan_item_id,'referencePrice',m.reference_unit_price,'balance',b.quantity,'balanceVersion',b.version,
 'stockBoundaryAt',cleaning_supply_reinstatement_boundary(r.id),'countBlocked',cleaning_supply_reinstatement_count(r.id) IS NOT NULL,
 'linkCount',link_count,'countBoundary',CASE WHEN link_count THEN material_return_count_snapshot(cleaning_supply_reinstatement_count(r.id)) ELSE NULL END))::text
 FROM cleaning_supply_placement_reversals r JOIN cleaning_supply_receipt_lines l ON l.id=r.receipt_line_id JOIN stock_movements m ON m.id=l.stock_movement_id
 JOIN stock_balances b ON b.item_id=m.item_id AND b.location_id=m.from_location_id WHERE r.id=reversal AND r.status='APPROVED';
$$;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_kind;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_path;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_kind CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME','RETURN','COUNT_GAIN','COUNT_LOSS','SUPPLY_REVERSAL','RETURN_REVERSAL','OMITTED_REVERSAL','COUNTED_CONSUME','RETURN_REVERSAL_SINGLE','OMITTED_REINSTATEMENT','SUPPLY_REINSTATEMENT'));
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_path CHECK(
 (kind IN ('RECEIPT','COUNT_GAIN','SUPPLY_REVERSAL','OMITTED_REVERSAL') AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
 (kind IN ('CONSUME','COUNT_LOSS','COUNTED_CONSUME','OMITTED_REINSTATEMENT','SUPPLY_REINSTATEMENT') AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
 (kind IN ('TRANSFER','RETURN','RETURN_REVERSAL') AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id) OR
 (kind='RETURN_REVERSAL_SINGLE' AND ((from_location_id IS NULL AND to_location_id IS NOT NULL) OR (from_location_id IS NOT NULL AND to_location_id IS NULL))));

CREATE FUNCTION protect_supply_reinstatement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r cleaning_supply_placement_reversals; s jsonb; actor uuid; n stock_counts;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Supply reinstatement evidence is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Restoration starts in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','movement_id']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','movement_id'])
  THEN RAISE EXCEPTION 'Original restoration and final decision are frozen'; END IF;
 END IF;
 actor=CASE WHEN TG_OP='INSERT' THEN NEW.requested_by ELSE NEW.decided_by END;
 IF NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id AND m.user_id=actor AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))
 THEN RAISE EXCEPTION 'Restoration requires current local manager or HQ'; END IF;
 SELECT * INTO r FROM cleaning_supply_placement_reversals WHERE id=NEW.reversal_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id AND task_id=NEW.task_id AND status='APPROVED' FOR UPDATE;
 s=NEW.source_content::jsonb;
 IF r.id IS NULL OR s->>'reversalId' IS DISTINCT FROM r.id::text OR s->>'reversalSha256' IS DISTINCT FROM r.source_sha256 OR s->>'taskId' IS DISTINCT FROM NEW.task_id::text
 THEN RAISE EXCEPTION 'Restoration binds an original approved reversal'; END IF;
 IF NEW.status IN ('APPROVED','REJECTED') AND (NEW.decided_by IN (NEW.requested_by,r.requested_by,r.decided_by,(s->>'originalActorId')::uuid)
  OR EXISTS(SELECT 1 FROM stock_counts c WHERE c.id IN (NEW.absorbed_count_id,r.absorbed_count_id) AND NEW.decided_by IN (c.counter_id,c.approved_by)))
 THEN RAISE EXCEPTION 'Original participants cannot decide restoration'; END IF;
 IF TG_OP='INSERT' OR NEW.status='APPROVED' THEN
  SELECT * INTO n FROM stock_counts WHERE id=NEW.absorbed_count_id;
  IF s->>'status'='CANCELLED' OR s->>'itemEnabled' IS DISTINCT FROM 'true' OR s->>'storeEnabled' IS DISTINCT FROM 'true'
   OR NEW.quantity>(s->>'reversalEffective')::numeric OR NEW.shortage_quantity>(s->>'remaining')::numeric
   OR (s->>'receiptKind'='SUPPLEMENT' AND NEW.shortage_quantity<>NEW.quantity)
   OR (s->>'receiptKind'='INITIAL' AND (NEW.shortage_quantity>(s->>'reversalMissing')::numeric OR NEW.quantity-NEW.shortage_quantity>(s->>'reversalEffective')::numeric-(s->>'reversalMissing')::numeric
    OR ((s->>'reversalRestoreMissing')::numeric>0 AND s->>'missingRevision' IS DISTINCT FROM s->>'reversalMissingRevision')
    OR (s->>'currentMissing')::numeric-NEW.shortage_quantity+(s->>'effectiveInitialPlaced')::numeric+NEW.quantity>(s->>'approvedLimit')::numeric))
   OR NEW.absorbed_count_id IS DISTINCT FROM cleaning_supply_reinstatement_count(r.id)
   OR (NEW.absorbed_count_id IS NULL AND (s->>'linkCount' IS DISTINCT FROM 'false' OR r.absorbed_count_id IS NOT NULL OR NEW.quantity>(s->>'balance')::numeric))
   OR (NEW.absorbed_count_id IS NOT NULL AND (s->>'linkCount' IS DISTINCT FROM 'true' OR n.counted_at IS NULL OR n.counted_at<cleaning_supply_reinstatement_boundary(r.id) OR s->'countBoundary' IS DISTINCT FROM material_return_count_snapshot(n.id)))
  THEN RAISE EXCEPTION 'Restoration requires exact original residual quantity, shortage, revision and physical count'; END IF;
  IF TG_OP='INSERT' AND (s IS DISTINCT FROM cleaning_supply_reinstatement_source(r.id,NEW.absorbed_count_id IS NOT NULL)::jsonb
    OR EXISTS(SELECT 1 FROM cleaning_supply_placement_reversals c WHERE c.receipt_line_id=r.receipt_line_id AND c.status='REVIEW'))
  THEN RAISE EXCEPTION 'Restoration source changed or another reversal is pending'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER supply_reinstatement_frozen BEFORE INSERT OR UPDATE OR DELETE ON cleaning_supply_reinstatements FOR EACH ROW EXECUTE FUNCTION protect_supply_reinstatement();
CREATE FUNCTION validate_supply_reinstatement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE x cleaning_supply_reinstatements; s jsonb; current_source jsonb; m stock_movements; delta integer; missing_delta integer;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  IF NEW.kind<>'SUPPLY_REINSTATEMENT' THEN RETURN NULL; END IF;
  SELECT * INTO x FROM cleaning_supply_reinstatements WHERE movement_id=NEW.id AND status='APPROVED';
 ELSE IF NEW.status<>'APPROVED' THEN RETURN NULL; END IF; x=NEW; END IF;
 IF x.id IS NULL THEN RAISE EXCEPTION 'Restoration movement requires approved evidence'; END IF;
 s=x.source_content::jsonb;current_source=cleaning_supply_reinstatement_source(x.reversal_id,x.absorbed_count_id IS NOT NULL)::jsonb;
 SELECT * INTO m FROM stock_movements WHERE id=x.movement_id;
 delta=CASE WHEN x.absorbed_count_id IS NULL THEN 1 ELSE 0 END;missing_delta=CASE WHEN s->>'receiptKind'='INITIAL' THEN x.shortage_quantity ELSE 0 END;
 IF (x.absorbed_count_id IS NULL AND (m.id IS NULL OR m.kind<>'SUPPLY_REINSTATEMENT' OR m.tenant_id<>x.tenant_id OR m.property_id<>x.property_id OR m.actor_id<>x.decided_by
   OR m.quantity<>x.quantity OR m.entered_quantity<>x.quantity OR m.entered_unit IS DISTINCT FROM s->>'unit' OR m.conversion_factor<>1
   OR m.item_id::text IS DISTINCT FROM s->>'itemId' OR m.from_location_id::text IS DISTINCT FROM s->>'storeId' OR m.to_location_id IS NOT NULL OR m.source_movement_id IS NOT NULL
   OR m.reference_unit_price IS DISTINCT FROM (s->>'referencePrice')::numeric))
  OR (x.absorbed_count_id IS NOT NULL AND x.movement_id IS NOT NULL)
  OR (current_source->>'reversalEffective')::numeric IS DISTINCT FROM (s->>'reversalEffective')::numeric-x.quantity
  OR (current_source->>'reversalMissing')::numeric IS DISTINCT FROM (s->>'reversalMissing')::numeric-missing_delta
  OR (current_source->>'effectiveQuantity')::numeric IS DISTINCT FROM (s->>'effectiveQuantity')::numeric+x.quantity
  OR (current_source->>'effectiveInitialPlaced')::numeric IS DISTINCT FROM ((s->>'effectiveInitialPlaced')::numeric+CASE WHEN s->>'receiptKind'='INITIAL' THEN x.quantity ELSE 0 END)
  OR (current_source->>'currentMissing')::numeric IS DISTINCT FROM (s->>'currentMissing')::numeric-missing_delta
  OR (current_source->>'remaining')::numeric IS DISTINCT FROM (s->>'remaining')::numeric-x.shortage_quantity
  OR (current_source->>'balance')::numeric IS DISTINCT FROM (s->>'balance')::numeric-delta*x.quantity
  OR (current_source->>'balanceVersion')::integer IS DISTINCT FROM (s->>'balanceVersion')::integer+delta
  OR (current_source->>'taskVersion')::integer IS DISTINCT FROM (s->>'taskVersion')::integer+1
  OR (current_source-ARRAY['reversalEffective','reversalMissing','effectiveQuantity','effectiveInitialPlaced','currentMissing','remaining','balance','balanceVersion','taskVersion','restorationWatermark']) IS DISTINCT FROM (s-ARRAY['reversalEffective','reversalMissing','effectiveQuantity','effectiveInitialPlaced','currentMissing','remaining','balance','balanceVersion','taskVersion','restorationWatermark'])
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=x.id AND a.action='SUPPLY_REINSTATEMENT_APPROVED' AND a.actor_id=x.decided_by AND a.details->>'sourceSha256'=x.source_sha256 AND a.details->>'movementId'=COALESCE(m.id::text,'NONE') AND (a.details->>'reduceMissing')::integer=x.shortage_quantity)<>1
  OR (m.id IS NOT NULL AND (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.action='STOCK_SUPPLY_REINSTATEMENT' AND a.actor_id=x.decided_by AND a.details->>'reinstatementId'=x.id::text)<>1)
 THEN RAISE EXCEPTION 'Restoration needs exact atomic stock, effective placement, shortage and immutable audit'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER supply_reinstatement_evidence AFTER INSERT OR UPDATE ON cleaning_supply_reinstatements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_supply_reinstatement();
CREATE CONSTRAINT TRIGGER supply_reinstatement_stock_evidence AFTER INSERT ON stock_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_supply_reinstatement();
CREATE FUNCTION protect_supply_reinstatement_facts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (TG_TABLE_NAME='stock_counts' AND EXISTS(SELECT 1 FROM cleaning_supply_reinstatements WHERE absorbed_count_id=OLD.id))
  OR (TG_TABLE_NAME='stock_movements' AND EXISTS(SELECT 1 FROM cleaning_supply_reinstatements x LEFT JOIN stock_counts n ON n.id=x.absorbed_count_id WHERE x.movement_id=OLD.id OR n.movement_id=OLD.id))
 THEN RAISE EXCEPTION 'Restoration stock and count facts are frozen'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;RETURN NEW;
END $$;
CREATE TRIGGER supply_reinstatement_count_frozen BEFORE UPDATE OR DELETE ON stock_counts FOR EACH ROW EXECUTE FUNCTION protect_supply_reinstatement_facts();
CREATE TRIGGER supply_reinstatement_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_supply_reinstatement_facts();
CREATE FUNCTION guard_pending_supply_reinstatement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_TABLE_NAME='tasks' THEN
  IF NEW.status='CLOSED' AND OLD.status IS DISTINCT FROM NEW.status AND EXISTS(SELECT 1 FROM cleaning_supply_reinstatements WHERE task_id=NEW.id AND status='REVIEW') THEN RAISE EXCEPTION 'Pending placement restoration blocks acceptance'; END IF;
 ELSE
  IF TG_OP='INSERT' AND EXISTS(SELECT 1 FROM cleaning_supply_reinstatements x JOIN cleaning_supply_placement_reversals r ON r.id=x.reversal_id WHERE r.receipt_line_id=NEW.receipt_line_id AND x.status='REVIEW') THEN RAISE EXCEPTION 'Pending restoration blocks another reversal'; END IF;
 END IF;RETURN NEW;
END $$;
CREATE TRIGGER supply_reinstatement_acceptance BEFORE UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION guard_pending_supply_reinstatement();
CREATE TRIGGER supply_reinstatement_reversal_guard BEFORE INSERT ON cleaning_supply_placement_reversals FOR EACH ROW EXECUTE FUNCTION guard_pending_supply_reinstatement();

CREATE OR REPLACE VIEW effective_consumption_movements AS
 SELECT m.*,COALESCE(c.reversed_quantity,0) AS reversed_quantity,(m.quantity-COALESCE(c.reversed_quantity,0))::numeric(18,3) AS effective_quantity,
 COALESCE(c.correction_count,0) AS correction_count,COALESCE(c.corrections,'[]'::jsonb) AS corrections
 FROM stock_movements m LEFT JOIN LATERAL(
  SELECT sum(x.quantity) AS reversed_quantity,count(*) AS correction_count,jsonb_agg(x.evidence ORDER BY x.id) AS corrections FROM (
   SELECT c.id,cleaning_supply_reversal_effective(c.id)::integer AS quantity,jsonb_build_object('id',c.id,'quantity',c.quantity,'restoreMissing',c.restore_missing,'requestedBy',c.requested_by,'decidedBy',c.decided_by,'movementId',c.stock_movement_id)
    || CASE WHEN EXISTS(SELECT 1 FROM cleaning_supply_reinstatements z WHERE z.reversal_id=c.id AND z.status='APPROVED') THEN jsonb_build_object('effectiveQuantity',cleaning_supply_reversal_effective(c.id),'effectiveRestoreMissing',cleaning_supply_reversal_missing(c.id),'placementReinstatements',(SELECT jsonb_agg(jsonb_build_object('id',z.id,'quantity',z.quantity,'reduceMissing',z.shortage_quantity,'requestedBy',z.requested_by,'decidedBy',z.decided_by,'sourceSha256',z.source_sha256,'movementId',z.movement_id,'absorbedCountId',z.absorbed_count_id) ORDER BY z.id) FROM cleaning_supply_reinstatements z WHERE z.reversal_id=c.id AND z.status='APPROVED')) ELSE '{}'::jsonb END AS evidence
   FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_placement_reversals c ON c.receipt_line_id=l.id AND c.status='APPROVED' WHERE l.stock_movement_id=m.id
   UNION ALL
   SELECT r.id,material_omitted_reversal_effective(r.id)::integer,jsonb_build_object('id',r.id,'quantity',r.quantity,'restoreMissing',r.quantity,'requestedBy',r.requested_by,'decidedBy',r.decided_by,'movementId',r.movement_id,'omittedPostingId',p.id,'absorbedCountId',r.absorbed_count_id)||CASE WHEN EXISTS(SELECT 1 FROM material_omitted_reinstatements z WHERE z.reversal_id=r.id AND z.status='APPROVED') THEN jsonb_build_object('effectiveQuantity',material_omitted_reversal_effective(r.id),'reinstatements',(SELECT jsonb_agg(jsonb_build_object('id',z.id,'quantity',z.quantity,'sourceSha256',z.source_sha256,'movementId',z.movement_id,'absorbedCountId',z.absorbed_count_id) ORDER BY z.id) FROM material_omitted_reinstatements z WHERE z.reversal_id=r.id AND z.status='APPROVED')) ELSE '{}'::jsonb END
   FROM material_omitted_postings p JOIN material_omitted_reversals r ON r.posting_id=p.id AND r.status='APPROVED' WHERE p.movement_id=m.id
  ) x
 ) c ON true WHERE m.kind IN ('CONSUME','COUNTED_CONSUME');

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
   IF EXISTS(SELECT 1 FROM jsonb_array_elements(OLD.source_content::jsonb) r WHERE r->>'actorId'=actor::text OR EXISTS(SELECT 1 FROM jsonb_array_elements(COALESCE(r->'corrections','[]'::jsonb)) c WHERE c->>'requestedBy'=actor::text OR c->>'decidedBy'=actor::text OR EXISTS(SELECT 1 FROM jsonb_array_elements(COALESCE(c->'placementReinstatements','[]'::jsonb)) x WHERE x->>'requestedBy'=actor::text OR x->>'decidedBy'=actor::text))) THEN
     RAISE EXCEPTION 'Consumption recorder cannot decide their own evidence';
   END IF;
 END IF;
 RETURN NEW;
END;
$$;
