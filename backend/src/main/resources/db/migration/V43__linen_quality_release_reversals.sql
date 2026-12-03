ALTER TABLE linen_quality_releases DROP CONSTRAINT linen_quality_releases_status_check;
ALTER TABLE linen_quality_releases ADD CHECK(status IN ('REVIEW','APPROVED','CANCELLED','REVERSED'));
CREATE TABLE linen_quality_reversals (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,lot_id uuid NOT NULL,release_id uuid NOT NULL,identity_review_id uuid NOT NULL,
 quantity integer NOT NULL CHECK(quantity>0),source_content text NOT NULL,source_sha256 text NOT NULL,release_snapshot jsonb NOT NULL,source_actor_ids uuid[] NOT NULL,
 reference varchar(100) NOT NULL,reference_key text NOT NULL,reason text NOT NULL,document_evidence text NOT NULL,follow_up text NOT NULL,
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,
 UNIQUE(tenant_id,property_id,id),UNIQUE(property_id,reference_key),
 CHECK(length(trim(reference))>0 AND length(trim(reference_key))>0 AND length(trim(reason))>0 AND length(trim(document_evidence))>0 AND length(trim(follow_up))>0),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK((status='REVIEW' AND version=0 AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR (status<>'REVIEW' AND version=1 AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED') OR (decided_by<>requested_by AND NOT decided_by=ANY(source_actor_ids))),CHECK(status<>'CANCELLED' OR decided_by=requested_by),
 FOREIGN KEY(tenant_id,property_id,batch_id,lot_id) REFERENCES linen_quality_lots(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,release_id) REFERENCES linen_quality_releases(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,identity_review_id) REFERENCES linen_identity_reviews(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_quality_reversal_current ON linen_quality_reversals(release_id) WHERE status IN ('REVIEW','APPROVED');
CREATE INDEX linen_quality_reversal_history ON linen_quality_reversals(tenant_id,property_id,requested_at DESC,id);
ALTER TABLE linen_quality_releases ADD COLUMN reversed_by_correction_id uuid;
ALTER TABLE linen_quality_releases ADD FOREIGN KEY(tenant_id,property_id,reversed_by_correction_id) REFERENCES linen_quality_reversals(tenant_id,property_id,id);
ALTER TABLE linen_quality_releases ADD CHECK((status='REVERSED')=(reversed_by_correction_id IS NOT NULL));
CREATE FUNCTION preserve_linen_quality_reversal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE original linen_quality_releases%ROWTYPE;review linen_identity_reviews%ROWTYPE;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Reversal history cannot be deleted'; END IF;
 IF TG_OP='UPDATE' THEN
  IF OLD.status<>'REVIEW' OR NEW.status NOT IN ('APPROVED','REJECTED','CANCELLED') OR NEW.version<>1 OR
   (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note']) THEN RAISE EXCEPTION 'Original reversal evidence and final decision are immutable'; END IF;
  IF NEW.status IN ('APPROVED','REJECTED') AND NEW.decided_by=ANY(linen_identity_source_actors(NEW.lot_id)) THEN RAISE EXCEPTION 'Current source participants cannot review reversal'; END IF;
 END IF;
 IF TG_OP='INSERT' OR NEW.status='APPROVED' THEN
  SELECT * INTO original FROM linen_quality_releases WHERE id=NEW.release_id;
  SELECT * INTO review FROM linen_identity_reviews WHERE id=NEW.identity_review_id;
  IF original.status IS DISTINCT FROM 'APPROVED' OR EXISTS(SELECT 1 FROM linen_serial_quality_releases WHERE release_id=NEW.release_id) OR
   original.lot_id IS DISTINCT FROM NEW.lot_id OR original.batch_id IS DISTINCT FROM NEW.batch_id OR original.quantity IS DISTINCT FROM NEW.quantity OR
   NEW.release_snapshot IS DISTINCT FROM to_jsonb(original) OR review.status IS DISTINCT FROM 'APPROVED' OR review.outcome IS DISTINCT FROM 'SOURCE_CORRECTION_REQUIRED' OR review.lot_id IS DISTINCT FROM NEW.lot_id OR
   NEW.source_content IS DISTINCT FROM review.source_content OR NEW.source_content IS DISTINCT FROM linen_identity_source_snapshot(NEW.lot_id)::text OR
   NEW.source_actor_ids IS DISTINCT FROM linen_identity_source_actors(NEW.lot_id) OR linen_quality_quantity_available(NEW.lot_id)>=0
  THEN RAISE EXCEPTION 'Reversal requires current approved correction review and exact original quantity release'; END IF;
  IF TG_OP='INSERT' AND (NEW.status<>'REVIEW' OR NEW.version<>0) THEN RAISE EXCEPTION 'Reversal must start pending'; END IF;
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_quality_reversal_preserve BEFORE INSERT OR UPDATE OR DELETE ON linen_quality_reversals FOR EACH ROW EXECUTE FUNCTION preserve_linen_quality_reversal();
CREATE FUNCTION guard_linen_quantity_release_reversal() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN
  IF OLD.status IN ('APPROVED','REVERSED') THEN RAISE EXCEPTION 'Approved original quality facts cannot be deleted'; END IF;RETURN OLD;
 END IF;
 IF TG_OP='INSERT' THEN IF NEW.status='REVERSED' THEN RAISE EXCEPTION 'Reversal cannot be inserted as original quality release'; END IF;RETURN NEW; END IF;
 IF OLD.status='REVERSED' THEN RAISE EXCEPTION 'Reversed original record is immutable'; END IF;
 IF OLD.status='APPROVED' THEN
  IF NEW.status<>'REVERSED' OR NEW.version<>OLD.version+1 OR
    (to_jsonb(NEW)-ARRAY['status','version','reversed_by_correction_id']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','reversed_by_correction_id']) OR
    NOT EXISTS(SELECT 1 FROM linen_quality_reversals c WHERE c.id=NEW.reversed_by_correction_id AND c.release_id=OLD.id AND c.status='APPROVED' AND c.release_snapshot=to_jsonb(OLD)) OR
    EXISTS(SELECT 1 FROM linen_serial_quality_releases WHERE release_id=OLD.id) THEN RAISE EXCEPTION 'Only independently approved quantity reversal may reverse an original release'; END IF;
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_quantity_release_reversal_guard BEFORE INSERT OR UPDATE OR DELETE ON linen_quality_releases FOR EACH ROW EXECUTE FUNCTION guard_linen_quantity_release_reversal();
CREATE FUNCTION check_linen_quality_reversal_link() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM linen_quality_reversals c JOIN linen_quality_releases r ON r.id=c.release_id
   WHERE c.batch_id=NEW.batch_id AND ((c.status='APPROVED' AND (r.status<>'REVERSED' OR r.reversed_by_correction_id IS DISTINCT FROM c.id)) OR (r.reversed_by_correction_id=c.id AND c.status<>'APPROVED')))
 OR EXISTS(SELECT 1 FROM linen_quality_releases r WHERE r.batch_id=NEW.batch_id AND r.status='REVERSED' AND NOT EXISTS(SELECT 1 FROM linen_quality_reversals c WHERE c.id=r.reversed_by_correction_id AND c.release_id=r.id AND c.status='APPROVED')) THEN RAISE EXCEPTION 'Reversal decision and original effective status must commit together'; END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_quality_reversal_link AFTER INSERT OR UPDATE ON linen_quality_reversals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_quality_reversal_link();
CREATE CONSTRAINT TRIGGER linen_quality_reversal_original_link AFTER INSERT OR UPDATE ON linen_quality_releases DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_quality_reversal_link();
