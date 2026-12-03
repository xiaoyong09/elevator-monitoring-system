CREATE TABLE patrol_exceptions (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, item_id uuid NOT NULL,
 item_version integer NOT NULL CHECK(item_version>=0), requested_by uuid NOT NULL,
 kind text NOT NULL CHECK(kind IN ('BLOCKED','NOT_APPLICABLE')),
 reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),
 reference text NOT NULL CHECK(length(btrim(reference)) BETWEEN 1 AND 200),
 evidence text NOT NULL CHECK(length(btrim(evidence)) BETWEEN 1 AND 2000),
 follow_up text NOT NULL CHECK(length(btrim(follow_up)) BETWEEN 1 AND 2000),
 no_photo_reason text NOT NULL DEFAULT '' CHECK(length(no_photo_reason)<=2000),
 source_snapshot jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','REVIEW','CONFIRMED','RETURNED','WITHDRAWN')),
 version integer NOT NULL DEFAULT 0 CHECK(version>=0), submitted_at timestamptz,
 photo_manifest text, evidence_sha256 text,
 decided_by uuid, decided_at timestamptz, decision_note text,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES patrol_items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 CHECK((submitted_at IS NULL)=(photo_manifest IS NULL)),
 CHECK((submitted_at IS NULL)=(evidence_sha256 IS NULL)),
 CHECK(status NOT IN ('REVIEW','CONFIRMED','RETURNED') OR submitted_at IS NOT NULL),
 CHECK((status IN ('CONFIRMED','RETURNED','WITHDRAWN'))=(decided_at IS NOT NULL)),
 CHECK((decided_at IS NULL)=(decided_by IS NULL)),
 CHECK(decision_note IS NULL OR length(btrim(decision_note)) BETWEEN 1 AND 2000),
 CHECK(status NOT IN ('CONFIRMED','RETURNED') OR decided_by<>requested_by)
);
CREATE UNIQUE INDEX patrol_one_pending_exception ON patrol_exceptions(item_id,item_version) WHERE status IN ('DRAFT','REVIEW');
CREATE INDEX patrol_exception_history ON patrol_exceptions(item_id,created_at DESC,id);
CREATE TABLE patrol_exception_photos (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, exception_id uuid NOT NULL,
 uploaded_by uuid NOT NULL, note text NOT NULL CHECK(length(btrim(note)) BETWEEN 1 AND 2000),
 storage_key text NOT NULL UNIQUE, size_bytes bigint NOT NULL CHECK(size_bytes>0), sha256 text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(exception_id,sha256),
 FOREIGN KEY(tenant_id,property_id,exception_id) REFERENCES patrol_exceptions(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,uploaded_by) REFERENCES app_users(tenant_id,id)
);
CREATE FUNCTION patrol_exception_photo_manifest(owner uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT COALESCE(jsonb_agg(jsonb_build_object('id',id,'sha256',sha256,'sizeBytes',size_bytes,'uploadedBy',uploaded_by,'note',note) ORDER BY id),'[]'::jsonb)::text FROM patrol_exception_photos WHERE exception_id=owner;
$$;
CREATE FUNCTION protect_patrol_exception() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Patrol exception history is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'DRAFT' OR NEW.version<>0 OR NEW.submitted_at IS NOT NULL OR NOT EXISTS(
   SELECT 1 FROM patrol_items x JOIN patrol_plans p ON p.id=x.plan_id
   WHERE x.id=NEW.item_id AND x.version=NEW.item_version AND x.assignee_id=NEW.requested_by
   AND p.status='APPROVED' AND p.starts_at<=statement_timestamp()
   AND NOT EXISTS(SELECT 1 FROM inspections i WHERE i.patrol_item_id=x.id))
  THEN RAISE EXCEPTION 'Patrol exception requires current uninspected assignment'; END IF;
  RETURN NEW;
 END IF;
 IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.item_id,NEW.item_version,NEW.requested_by,NEW.kind,NEW.reason,NEW.reference,NEW.evidence,NEW.follow_up,NEW.no_photo_reason,NEW.source_snapshot,NEW.created_at)
 IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.item_id,OLD.item_version,OLD.requested_by,OLD.kind,OLD.reason,OLD.reference,OLD.evidence,OLD.follow_up,OLD.no_photo_reason,OLD.source_snapshot,OLD.created_at)
 OR NEW.version<>OLD.version+1 OR NOT ((OLD.status='DRAFT' AND NEW.status IN ('REVIEW','WITHDRAWN')) OR (OLD.status='REVIEW' AND NEW.status IN ('CONFIRMED','RETURNED','WITHDRAWN')))
 THEN RAISE EXCEPTION 'Patrol exception source and final decisions cannot be rewritten'; END IF;
 IF OLD.submitted_at IS NOT NULL AND ROW(NEW.submitted_at,NEW.photo_manifest,NEW.evidence_sha256) IS DISTINCT FROM ROW(OLD.submitted_at,OLD.photo_manifest,OLD.evidence_sha256)
 THEN RAISE EXCEPTION 'Patrol submitted evidence is frozen'; END IF;
 IF NEW.status='REVIEW' THEN
  IF NEW.photo_manifest IS DISTINCT FROM patrol_exception_photo_manifest(NEW.id)
   OR NEW.evidence_sha256 IS DISTINCT FROM encode(sha256(convert_to(NEW.photo_manifest,'UTF8')),'hex')
   OR (NEW.photo_manifest='[]' AND length(btrim(NEW.no_photo_reason))=0)
  THEN RAISE EXCEPTION 'Patrol exception must freeze supporting evidence'; END IF;
 END IF;
 IF NEW.status IN ('REVIEW','CONFIRMED') AND NOT EXISTS(
  SELECT 1 FROM patrol_items x JOIN patrol_plans p ON p.id=x.plan_id WHERE x.id=NEW.item_id
  AND x.version=NEW.item_version AND x.assignee_id=NEW.requested_by AND p.status='APPROVED'
  AND NOT EXISTS(SELECT 1 FROM inspections i WHERE i.patrol_item_id=x.id))
 THEN RAISE EXCEPTION 'Patrol exception source is no longer current'; END IF;
 IF NEW.status='WITHDRAWN' AND NEW.decided_by<>NEW.requested_by THEN RAISE EXCEPTION 'Only reporter withdraws'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER patrol_exception_frozen BEFORE INSERT OR UPDATE OR DELETE ON patrol_exceptions FOR EACH ROW EXECUTE FUNCTION protect_patrol_exception();
CREATE FUNCTION protect_patrol_exception_photo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner patrol_exceptions;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Patrol exception photos are retained unchanged'; END IF;
 SELECT * INTO owner FROM patrol_exceptions WHERE id=NEW.exception_id FOR UPDATE;
 IF owner.status<>'DRAFT' OR owner.requested_by<>NEW.uploaded_by OR (SELECT count(*) FROM patrol_exception_photos WHERE exception_id=NEW.exception_id)>=6
 THEN RAISE EXCEPTION 'Only reporter may attach at most six draft photos'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER patrol_exception_photo_frozen BEFORE INSERT OR UPDATE OR DELETE ON patrol_exception_photos FOR EACH ROW EXECUTE FUNCTION protect_patrol_exception_photo();
