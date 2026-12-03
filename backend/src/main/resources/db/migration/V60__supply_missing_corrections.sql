CREATE TABLE cleaning_supply_missing_corrections (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,task_id uuid NOT NULL,plan_item_id uuid NOT NULL,
 missing_quantity integer NOT NULL CHECK(missing_quantity BETWEEN 0 AND 1000),source_content text NOT NULL,source_sha256 text NOT NULL,
 reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),evidence text NOT NULL CHECK(length(btrim(evidence)) BETWEEN 1 AND 2000),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,applied_revision integer,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_supply_plans(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,property_id,plan_item_id) REFERENCES cleaning_supply_items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK((status='REVIEW')=(decided_at IS NULL)),CHECK((decided_at IS NULL)=(decided_by IS NULL)),
 CHECK((status='APPROVED')=(applied_revision IS NOT NULL)),CHECK(applied_revision IS NULL OR applied_revision>0),
 CHECK((status='REVIEW' AND version=0) OR (status<>'REVIEW' AND version=1)),
 CHECK(status NOT IN ('APPROVED','REJECTED') OR requested_by<>decided_by)
);
CREATE UNIQUE INDEX supply_missing_pending ON cleaning_supply_missing_corrections(plan_item_id) WHERE status='REVIEW';
CREATE UNIQUE INDEX supply_missing_revision ON cleaning_supply_missing_corrections(plan_item_id,applied_revision) WHERE status='APPROVED';
CREATE INDEX supply_missing_history ON cleaning_supply_missing_corrections(task_id,requested_at DESC,id);
CREATE FUNCTION cleaning_supply_missing(p uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT COALESCE((SELECT missing_quantity FROM cleaning_supply_missing_corrections WHERE plan_item_id=p AND status='APPROVED' ORDER BY applied_revision DESC LIMIT 1),
  (SELECT l.missing_quantity FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p AND r.kind='INITIAL'),0)::bigint;
$$;
CREATE FUNCTION cleaning_supply_remaining(p uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT cleaning_supply_missing(p)-COALESCE((SELECT sum(l.placed_quantity) FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p AND r.kind='SUPPLEMENT'),0);
$$;
CREATE FUNCTION cleaning_supply_missing_source(p uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('format','supply-missing-correction-v1','taskId',t.id,'taskVersion',t.version,'status',t.status,'round',j.round_number,
  'responsibleId',CASE WHEN t.status='CLOSED' THEN COALESCE(d.responsible_id,t.assignee_id) ELSE t.assignee_id END,
  'planItemId',i.id,'itemName',i.item_name,'unit',i.unit,'requiredForAcceptance',i.required_for_acceptance,'approvedLimit',i.suggested_quantity,
  'initialReceiptId',r.id,'initialActorId',r.actor_id,'initialPlaced',l.placed_quantity,'originalMissing',l.missing_quantity,
  'currentMissing',cleaning_supply_missing(i.id),'remaining',cleaning_supply_remaining(i.id),
  'revision',COALESCE((SELECT max(applied_revision) FROM cleaning_supply_missing_corrections WHERE plan_item_id=i.id AND status='APPROVED'),0),
  'supplements',COALESCE((SELECT jsonb_agg(jsonb_build_object('receiptId',s.id,'quantity',a.placed_quantity,'actorId',s.actor_id) ORDER BY s.id)
    FROM cleaning_supply_receipt_lines a JOIN cleaning_supply_receipts s ON s.id=a.receipt_id WHERE a.plan_item_id=i.id AND s.kind='SUPPLEMENT'),'[]'::jsonb))::text
 FROM cleaning_supply_items i JOIN tasks t ON t.id=i.task_id JOIN cleaning_jobs j ON j.task_id=t.id
 JOIN cleaning_supply_receipt_lines l ON l.plan_item_id=i.id JOIN cleaning_supply_receipts r ON r.id=l.receipt_id AND r.kind='INITIAL'
 LEFT JOIN material_supply_responsibilities d ON d.task_id=t.id WHERE i.id=p;
$$;
CREATE FUNCTION protect_supply_missing_correction() RETURNS trigger LANGUAGE plpgsql AS $$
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
  cap=(source->>'approvedLimit')::integer-(source->>'initialPlaced')::integer;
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
CREATE TRIGGER supply_missing_correction_frozen BEFORE INSERT OR UPDATE OR DELETE ON cleaning_supply_missing_corrections FOR EACH ROW EXECUTE FUNCTION protect_supply_missing_correction();
CREATE FUNCTION validate_supply_missing_decision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.status<>'REVIEW' AND (SELECT count(*) FROM audit_events a WHERE a.object_id=NEW.id AND a.action='SUPPLY_MISSING_CORRECTION_'||NEW.status AND a.actor_id=NEW.decided_by AND a.details->>'sourceSha256'=NEW.source_sha256)<>1
 THEN RAISE EXCEPTION 'Missing correction decision requires matching audit'; END IF;
 IF NEW.status='APPROVED' AND cleaning_supply_remaining(NEW.plan_item_id)<0 THEN RAISE EXCEPTION 'Actual supplements cannot be erased'; END IF;
 RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER supply_missing_correction_evidence AFTER INSERT OR UPDATE ON cleaning_supply_missing_corrections DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_supply_missing_decision();
CREATE OR REPLACE FUNCTION guard_room_supply_acceptance() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.status='CLOSED' AND OLD.status IS DISTINCT FROM NEW.status AND NEW.category='CLEANING'
  AND EXISTS(SELECT 1 FROM cleaning_supply_plans WHERE task_id=NEW.id) THEN
  IF NOT EXISTS(SELECT 1 FROM cleaning_supply_receipts WHERE task_id=NEW.id AND kind='INITIAL')
   OR EXISTS(SELECT 1 FROM cleaning_supply_items p WHERE p.task_id=NEW.id AND p.required_for_acceptance AND cleaning_supply_remaining(p.id)>0)
   OR EXISTS(SELECT 1 FROM cleaning_supply_missing_corrections WHERE task_id=NEW.id AND status='REVIEW')
  THEN RAISE EXCEPTION 'Required supply shortage or pending missing correction remains open'; END IF;
 END IF;
 RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION validate_cleaning_supply_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE receipt cleaning_supply_receipts; config cleaning_supply_plans; expected_count integer; actual_count integer;
BEGIN
 SELECT * INTO receipt FROM cleaning_supply_receipts WHERE id=COALESCE((to_jsonb(NEW)->>'receipt_id')::uuid,NEW.id);
 SELECT * INTO config FROM cleaning_supply_plans WHERE task_id=receipt.task_id;
 IF EXISTS(SELECT 1 FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_items p ON p.id=l.plan_item_id
  LEFT JOIN stock_movements m ON m.id=l.stock_movement_id
  WHERE l.receipt_id=receipt.id AND (p.task_id<>receipt.task_id
   OR (l.stock_movement_id IS NOT NULL AND (m.kind<>'CONSUME' OR m.item_id<>p.item_id OR m.from_location_id<>config.store_id OR m.to_location_id IS NOT NULL OR m.quantity<>l.placed_quantity OR m.actor_id<>receipt.actor_id))
   OR (receipt.kind='INITIAL' AND l.placed_quantity+l.missing_quantity>p.suggested_quantity)
   OR (receipt.kind='SUPPLEMENT' AND (l.missing_quantity<>0 OR l.placed_quantity=0))))
 THEN RAISE EXCEPTION 'Room supply receipt differs from approved item, source or exact stock movement'; END IF;
 IF receipt.kind='INITIAL' THEN
  SELECT count(*) INTO expected_count FROM cleaning_supply_items WHERE task_id=receipt.task_id;
  SELECT count(*) INTO actual_count FROM cleaning_supply_receipt_lines WHERE receipt_id=receipt.id;
  IF expected_count<>actual_count THEN RAISE EXCEPTION 'Initial receipt must account for every approved item'; END IF;
 END IF;
 IF EXISTS(SELECT 1 FROM cleaning_supply_items p WHERE p.task_id=receipt.task_id AND cleaning_supply_remaining(p.id)<0)
 THEN RAISE EXCEPTION 'Supplement exceeds original reported missing quantity'; END IF;
 RETURN NULL;
END;
$$;
