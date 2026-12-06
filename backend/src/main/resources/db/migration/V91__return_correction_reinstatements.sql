-- Append a restoration of an excessive original return correction. Never a new physical return.
CREATE TABLE material_return_reinstatements (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,
 posting_id uuid NOT NULL REFERENCES material_return_postings(id),quantity numeric(18,3) NOT NULL CHECK(quantity>0),
 source_content text NOT NULL,source_sha256 text NOT NULL CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),evidence text NOT NULL CHECK(length(btrim(evidence)) BETWEEN 1 AND 2000),
 ledger_reference text NOT NULL CHECK(length(btrim(ledger_reference)) BETWEEN 1 AND 200),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,movement_id uuid UNIQUE,
 receiving_count_id uuid REFERENCES stock_counts(id),sending_count_id uuid REFERENCES stock_counts(id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id,movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 CHECK((status='REVIEW')=(decided_by IS NULL)),CHECK((status='REVIEW')=(decided_at IS NULL)),
 CHECK((status='REVIEW' AND version=0) OR (status<>'REVIEW' AND version=1 AND length(btrim(decision_note)) BETWEEN 1 AND 2000)),
 CHECK(status='APPROVED' OR movement_id IS NULL)
);
CREATE UNIQUE INDEX return_reinstatement_pending ON material_return_reinstatements(posting_id) WHERE status='REVIEW';
CREATE INDEX return_reinstatement_history ON material_return_reinstatements(tenant_id,property_id,requested_at DESC,id);
CREATE FUNCTION material_return_posting_effective(posting uuid) RETURNS numeric LANGUAGE sql STABLE AS $$
 SELECT c.quantity-COALESCE((SELECT sum(x.quantity) FROM material_return_reinstatements x WHERE x.posting_id=p.id AND x.status='APPROVED'),0)
 FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id WHERE p.id=posting AND p.status='POSTED';
$$;
CREATE OR REPLACE FUNCTION stock_return_effective(return_id uuid) RETURNS numeric LANGUAGE sql STABLE AS $$
 SELECT m.quantity-COALESCE((SELECT sum(material_return_posting_effective(p.id)) FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id WHERE c.source_id=m.id AND p.status='POSTED'),0)
 FROM stock_movements m WHERE m.id=return_id AND m.kind='RETURN';
$$;
-- receiving=true is original return receiving location A; sending=false is work cart B.
CREATE FUNCTION material_return_reinstatement_changed(posting uuid,receiving boolean) RETURNS boolean LANGUAGE sql STABLE AS $$
 SELECT p.posting_mode='DIRECT' OR (p.posting_mode='SINGLE_COUNT' AND p.single_count_side=CASE WHEN receiving THEN 'CREDIT' ELSE 'DEBIT' END)
 FROM material_return_postings p WHERE p.id=posting AND p.status='POSTED';
$$;
CREATE FUNCTION material_return_reinstatement_boundary(posting uuid,receiving boolean) RETURNS timestamptz LANGUAGE sql STABLE AS $$
 SELECT CASE WHEN material_return_reinstatement_changed(p.id,receiving) THEN correction.created_at ELSE original.created_at END
 FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id JOIN stock_movements original ON original.id=c.source_id
 LEFT JOIN stock_movements correction ON correction.id=p.movement_id WHERE p.id=posting AND p.status='POSTED';
$$;
CREATE FUNCTION material_return_reinstatement_count(posting uuid,receiving boolean) RETURNS uuid LANGUAGE sql STABLE AS $$
 SELECT n.id FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id JOIN stock_movements original ON original.id=c.source_id
 JOIN stock_counts n ON n.tenant_id=p.tenant_id AND n.property_id=p.property_id AND n.item_id=original.item_id
 AND n.location_id=CASE WHEN receiving THEN original.to_location_id ELSE original.from_location_id END
 WHERE p.id=posting AND p.status='POSTED' AND n.status='APPROVED' AND n.approved_at>=material_return_reinstatement_boundary(p.id,receiving)
 ORDER BY n.approved_at DESC,n.id DESC LIMIT 1;
$$;
CREATE FUNCTION material_return_reinstatement_source(posting uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('format','return-reinstatement-v1','postingId',p.id,'postingSha256',p.source_sha256,
 'postingMode',p.posting_mode,'postingRequesterId',p.requested_by,'postingApproverId',p.decided_by,'postingReason',p.reason,'postingApprovedAt',p.decided_at,
 'originalActorId',original.actor_id,'caseId',c.id,'caseSha256',c.source_sha256,'caseRequesterId',c.requested_by,'caseVerifierId',c.decided_by,
 'caseReason',c.reason,'caseEvidence',c.evidence,'returnId',original.id,'transferId',transfer.id,'originalQuantity',original.quantity,'correctionQuantity',c.quantity,
 'correctionRemaining',material_return_posting_effective(p.id),'returnEffective',stock_return_effective(original.id),'transferQuantity',transfer.quantity,
 'transferReturned',stock_transfer_returned(transfer.id),'transferRemaining',transfer.quantity-stock_transfer_returned(transfer.id),
 'itemId',original.item_id,'itemName',i.name,'unit',p.source_content::jsonb->>'unit','referencePrice',original.reference_unit_price,'itemEnabled',i.enabled,
 'receivingLocationId',a.id,'receivingLocationName',a.name,'receivingBalance',ab.quantity,'receivingVersion',ab.version,
 'sendingLocationId',b.id,'sendingLocationName',b.name,'sendingBalance',bb.quantity,'sendingVersion',bb.version,
 'locationsEnabled',a.enabled AND b.enabled AND a.kind='STORE' AND b.kind='STORE',
 'receivingChanged',material_return_reinstatement_changed(p.id,true),'sendingChanged',material_return_reinstatement_changed(p.id,false),
 'receivingBoundary',material_return_reinstatement_boundary(p.id,true),'sendingBoundary',material_return_reinstatement_boundary(p.id,false),
 'receivingCount',material_return_count_snapshot(material_return_reinstatement_count(p.id,true)),
 'sendingCount',material_return_count_snapshot(material_return_reinstatement_count(p.id,false)),
 'originalCounts',jsonb_build_array(material_return_count_snapshot(p.debit_count_id),material_return_count_snapshot(p.credit_count_id),material_return_count_snapshot(p.single_count_id)),
 'chain',COALESCE((SELECT jsonb_agg(jsonb_build_object('id',v.id,'effective',stock_return_effective(v.id)) ORDER BY v.id) FROM stock_movements v WHERE v.source_movement_id=transfer.id AND v.kind='RETURN'),'[]'::jsonb),
 'corrections',COALESCE((SELECT jsonb_agg(q.id ORDER BY q.id) FROM material_return_postings q JOIN material_correction_cases z ON z.id=q.case_id WHERE z.source_id=original.id AND q.status='POSTED'),'[]'::jsonb),
 'restorations',COALESCE((SELECT jsonb_agg(x.id ORDER BY x.id) FROM material_return_reinstatements x JOIN material_return_postings q ON q.id=x.posting_id JOIN material_correction_cases z ON z.id=q.case_id WHERE z.source_id=original.id AND x.status='APPROVED'),'[]'::jsonb))::text
 FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id JOIN stock_movements original ON original.id=c.source_id
 JOIN stock_movements transfer ON transfer.id=original.source_movement_id JOIN items i ON i.id=original.item_id
 JOIN locations a ON a.id=original.to_location_id JOIN locations b ON b.id=original.from_location_id
 JOIN stock_balances ab ON ab.item_id=original.item_id AND ab.location_id=a.id JOIN stock_balances bb ON bb.item_id=original.item_id AND bb.location_id=b.id
 WHERE p.id=posting AND p.status='POSTED';
$$;
CREATE FUNCTION material_return_reinstatement_ready(s jsonb,q numeric) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
 SELECT COALESCE(q>0 AND s->>'itemEnabled'='true' AND s->>'locationsEnabled'='true'
 AND q<=(s->>'correctionRemaining')::numeric AND q<=(s->>'transferRemaining')::numeric
 AND (s->>'returnEffective')::numeric+q<=(s->>'originalQuantity')::numeric
 AND (s->'receivingCount'<>'null'::jsonb OR s->>'receivingChanged'='true')
 AND (s->'sendingCount'<>'null'::jsonb OR s->>'sendingChanged'='true')
 AND (s->'receivingCount'='null'::jsonb OR (s->'receivingCount'->>'countedAt')::timestamptz>=(s->>'receivingBoundary')::timestamptz)
 AND (s->'sendingCount'='null'::jsonb OR (s->'sendingCount'->>'countedAt')::timestamptz>=(s->>'sendingBoundary')::timestamptz)
 AND (s->'sendingCount'<>'null'::jsonb OR q<=(s->>'sendingBalance')::numeric),false);
$$;
CREATE FUNCTION material_return_reinstatement_independent(s jsonb,requester uuid,actor uuid) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
 SELECT actor<>requester AND actor::text NOT IN (s->>'originalActorId',s->>'caseRequesterId',s->>'caseVerifierId',s->>'postingRequesterId',s->>'postingApproverId')
 AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(COALESCE(s->'originalCounts','[]'::jsonb)||jsonb_build_array(s->'receivingCount',s->'sendingCount')) n WHERE actor::text IN (n->>'counterId',n->>'approvedBy'));
$$;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_kind;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_path;
ALTER TABLE stock_movements DROP CONSTRAINT stock_return_source;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_kind CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME','RETURN','COUNT_GAIN','COUNT_LOSS','SUPPLY_REVERSAL','RETURN_REVERSAL','OMITTED_REVERSAL','COUNTED_CONSUME','RETURN_REVERSAL_SINGLE','OMITTED_REINSTATEMENT','SUPPLY_REINSTATEMENT','RETURN_REINSTATEMENT'));
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_path CHECK(
 (kind IN ('RECEIPT','COUNT_GAIN','SUPPLY_REVERSAL','OMITTED_REVERSAL') AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
 (kind IN ('CONSUME','COUNT_LOSS','COUNTED_CONSUME','OMITTED_REINSTATEMENT','SUPPLY_REINSTATEMENT') AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
 (kind IN ('TRANSFER','RETURN','RETURN_REVERSAL') AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id) OR
 (kind='RETURN_REVERSAL_SINGLE' AND ((from_location_id IS NULL AND to_location_id IS NOT NULL) OR (from_location_id IS NOT NULL AND to_location_id IS NULL))) OR
 (kind='RETURN_REINSTATEMENT' AND (from_location_id IS NOT NULL OR to_location_id IS NOT NULL) AND from_location_id IS DISTINCT FROM to_location_id));
ALTER TABLE stock_movements ADD CONSTRAINT stock_return_source CHECK((kind IN ('RETURN','RETURN_REVERSAL','RETURN_REVERSAL_SINGLE','RETURN_REINSTATEMENT'))=(source_movement_id IS NOT NULL));
CREATE FUNCTION protect_return_reinstatement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p material_return_postings; original stock_movements; s jsonb; actor uuid;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Return restoration evidence is retained'; END IF;
 SELECT * INTO p FROM material_return_postings WHERE id=NEW.posting_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id AND status='POSTED';
 SELECT m.* INTO original FROM stock_movements m JOIN material_correction_cases c ON c.source_id=m.id WHERE c.id=p.case_id;
 -- Same original-transfer lock serializes restoration against all new physical returns.
 PERFORM 1 FROM stock_movements WHERE id=original.source_movement_id FOR UPDATE;
 IF p.id IS NULL THEN RAISE EXCEPTION 'Only an original posted return correction can be restored'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 OR NEW.movement_id IS NOT NULL THEN RAISE EXCEPTION 'Restoration starts in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','movement_id']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','movement_id']) THEN RAISE EXCEPTION 'Original restoration and final decision are immutable'; END IF;
 END IF;
 actor=CASE WHEN TG_OP='INSERT' THEN NEW.requested_by ELSE NEW.decided_by END;
 IF NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id AND m.user_id=actor AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ')) THEN RAISE EXCEPTION 'Current local manager or HQ is required'; END IF;
 s=NEW.source_content::jsonb;
 IF s->>'postingId' IS DISTINCT FROM p.id::text OR s->>'postingSha256' IS DISTINCT FROM p.source_sha256 THEN RAISE EXCEPTION 'Restoration binds one immutable original correction'; END IF;
 IF NEW.status IN ('APPROVED','REJECTED') AND NOT material_return_reinstatement_independent(s,NEW.requested_by,actor) THEN RAISE EXCEPTION 'Original participants cannot decide restoration'; END IF;
 IF TG_OP='INSERT' OR NEW.status='APPROVED' THEN
  IF NOT material_return_reinstatement_ready(s,NEW.quantity)
   OR NEW.receiving_count_id IS DISTINCT FROM material_return_reinstatement_count(p.id,true)
   OR NEW.sending_count_id IS DISTINCT FROM material_return_reinstatement_count(p.id,false)
  THEN RAISE EXCEPTION 'Original residual return, transfer capacity and physical counts must match'; END IF;
  IF TG_OP='INSERT' AND (s IS DISTINCT FROM material_return_reinstatement_source(p.id)::jsonb
   OR EXISTS(SELECT 1 FROM material_return_reinstatements x JOIN material_return_postings z ON z.id=x.posting_id JOIN material_correction_cases c ON c.id=z.case_id WHERE c.source_id=original.id AND x.status='REVIEW')
   OR EXISTS(SELECT 1 FROM material_return_postings z JOIN material_correction_cases c ON c.id=z.case_id WHERE c.source_id=original.id AND z.status='REVIEW')) THEN RAISE EXCEPTION 'Return source changed or another correction is pending'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER return_reinstatement_frozen BEFORE INSERT OR UPDATE OR DELETE ON material_return_reinstatements FOR EACH ROW EXECUTE FUNCTION protect_return_reinstatement();
CREATE FUNCTION validate_return_reinstatement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE x material_return_reinstatements; s jsonb; live jsonb; m stock_movements; a integer; b integer;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  IF NEW.kind<>'RETURN_REINSTATEMENT' THEN RETURN NULL; END IF;
  SELECT * INTO x FROM material_return_reinstatements WHERE movement_id=NEW.id AND status='APPROVED';
 ELSE
  IF NEW.status<>'APPROVED' THEN RETURN NULL; END IF; x=NEW;
 END IF;
 IF x.id IS NULL THEN RAISE EXCEPTION 'Return restoration movement requires approved evidence'; END IF;
 s=x.source_content::jsonb;live=material_return_reinstatement_source(x.posting_id)::jsonb;
 a=CASE WHEN x.receiving_count_id IS NULL THEN 1 ELSE 0 END;b=CASE WHEN x.sending_count_id IS NULL THEN 1 ELSE 0 END;
 SELECT * INTO m FROM stock_movements WHERE id=x.movement_id;
 IF ((a+b>0) IS DISTINCT FROM (m.id IS NOT NULL))
  OR (m.id IS NOT NULL AND (m.kind<>'RETURN_REINSTATEMENT' OR m.tenant_id<>x.tenant_id OR m.property_id<>x.property_id OR m.actor_id<>x.decided_by
    OR m.quantity<>x.quantity OR m.entered_quantity<>x.quantity OR m.entered_unit IS DISTINCT FROM s->>'unit' OR m.conversion_factor<>1
    OR m.item_id::text IS DISTINCT FROM s->>'itemId' OR m.source_movement_id::text IS DISTINCT FROM s->>'returnId' OR m.reference_unit_price IS DISTINCT FROM (s->>'referencePrice')::numeric
    OR m.to_location_id IS DISTINCT FROM CASE WHEN a=1 THEN (s->>'receivingLocationId')::uuid ELSE NULL END
    OR m.from_location_id IS DISTINCT FROM CASE WHEN b=1 THEN (s->>'sendingLocationId')::uuid ELSE NULL END))
  OR (live->>'correctionRemaining')::numeric IS DISTINCT FROM (s->>'correctionRemaining')::numeric-x.quantity
  OR (live->>'returnEffective')::numeric IS DISTINCT FROM (s->>'returnEffective')::numeric+x.quantity
  OR (live->>'transferReturned')::numeric IS DISTINCT FROM (s->>'transferReturned')::numeric+x.quantity
  OR (live->>'transferRemaining')::numeric IS DISTINCT FROM (s->>'transferRemaining')::numeric-x.quantity
  OR (live->>'receivingBalance')::numeric IS DISTINCT FROM (s->>'receivingBalance')::numeric+a*x.quantity
  OR (live->>'sendingBalance')::numeric IS DISTINCT FROM (s->>'sendingBalance')::numeric-b*x.quantity
  OR (live->>'receivingVersion')::integer IS DISTINCT FROM (s->>'receivingVersion')::integer+a
  OR (live->>'sendingVersion')::integer IS DISTINCT FROM (s->>'sendingVersion')::integer+b
  OR (live-ARRAY['correctionRemaining','returnEffective','transferReturned','transferRemaining','receivingBalance','receivingVersion','sendingBalance','sendingVersion','chain','restorations']) IS DISTINCT FROM (s-ARRAY['correctionRemaining','returnEffective','transferReturned','transferRemaining','receivingBalance','receivingVersion','sendingBalance','sendingVersion','chain','restorations'])
  OR (live->>'correctionRemaining')::numeric<0 OR (live->>'transferRemaining')::numeric<0
  OR (SELECT count(*) FROM audit_events z WHERE z.object_id=x.id AND z.actor_id=x.decided_by AND z.action='MATERIAL_RETURN_REINSTATEMENT_APPROVED' AND z.details->>'sourceSha256'=x.source_sha256 AND z.details->>'movementId'=COALESCE(m.id::text,'NONE'))<>1
  OR (m.id IS NOT NULL AND (SELECT count(*) FROM audit_events z WHERE z.object_id=m.id AND z.actor_id=x.decided_by AND z.action='STOCK_RETURN_REINSTATEMENT' AND z.details->>'reinstatementId'=x.id::text)<>1)
 THEN RAISE EXCEPTION 'Return restoration needs atomic original-price endpoint stock, capacity, effective return and audit'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER return_reinstatement_evidence AFTER INSERT OR UPDATE ON material_return_reinstatements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_return_reinstatement();
CREATE CONSTRAINT TRIGGER return_reinstatement_movement_evidence AFTER INSERT ON stock_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_return_reinstatement();
CREATE FUNCTION protect_return_reinstatement_facts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (TG_TABLE_NAME='stock_counts' AND EXISTS(SELECT 1 FROM material_return_reinstatements x WHERE OLD.id IN (x.receiving_count_id,x.sending_count_id)))
 OR (TG_TABLE_NAME='stock_movements' AND EXISTS(SELECT 1 FROM material_return_reinstatements x LEFT JOIN stock_counts n ON n.id IN (x.receiving_count_id,x.sending_count_id) WHERE x.movement_id=OLD.id OR n.movement_id=OLD.id)) THEN RAISE EXCEPTION 'Return restoration stock and count facts are frozen'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;RETURN NEW;
END $$;
CREATE TRIGGER return_reinstatement_count_frozen BEFORE UPDATE OR DELETE ON stock_counts FOR EACH ROW EXECUTE FUNCTION protect_return_reinstatement_facts();
CREATE TRIGGER return_reinstatement_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_return_reinstatement_facts();
CREATE FUNCTION guard_pending_return_reinstatement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM material_return_reinstatements x JOIN material_return_postings p ON p.id=x.posting_id JOIN material_correction_cases c ON c.id=p.case_id JOIN material_correction_cases other ON other.source_id=c.source_id WHERE other.id=NEW.case_id AND x.status='REVIEW') THEN RAISE EXCEPTION 'Pending return restoration must be resolved before another correction'; END IF;RETURN NEW;
END $$;
CREATE TRIGGER return_reinstatement_post_guard BEFORE INSERT ON material_return_postings FOR EACH ROW EXECUTE FUNCTION guard_pending_return_reinstatement();
