CREATE TABLE linen_found_acceptances (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,asset_id uuid NOT NULL,shortage_id uuid NOT NULL,
 asset_code text NOT NULL,uid text NOT NULL,asset_version integer NOT NULL CHECK(asset_version>=0),shortage_version integer NOT NULL CHECK(shortage_version>=0),
 outcome text NOT NULL CHECK(outcome IN ('RESTORE','ISOLATE')),inspection_date date NOT NULL,reference varchar(100) NOT NULL,reference_key text NOT NULL,
 identity_evidence text NOT NULL CHECK(length(trim(identity_evidence))>0),quality_evidence text NOT NULL CHECK(length(trim(quality_evidence))>0),note text NOT NULL CHECK(length(trim(note))>0),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED')),
 version integer NOT NULL DEFAULT 0 CHECK(version>=0),decided_by uuid,decided_at timestamptz,decision_note text,excluded_actor_ids uuid[],
 UNIQUE(tenant_id,property_id,id),UNIQUE(property_id,reference_key),
 CHECK(length(trim(reference))>0 AND length(trim(reference_key))>0),
 CHECK((status='REVIEW' AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL AND excluded_actor_ids IS NULL) OR
  (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED') OR (excluded_actor_ids IS NOT NULL AND NOT decided_by=ANY(excluded_actor_ids))),
 FOREIGN KEY(tenant_id,property_id,batch_id,asset_id) REFERENCES linen_batch_assets(tenant_id,property_id,batch_id,asset_id),
 FOREIGN KEY(tenant_id,property_id,batch_id,shortage_id) REFERENCES linen_serial_shortages(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_found_acceptance_pending ON linen_found_acceptances(shortage_id) WHERE status='REVIEW';
CREATE UNIQUE INDEX linen_found_acceptance_restore ON linen_found_acceptances(shortage_id) WHERE status='APPROVED' AND outcome='RESTORE';
CREATE INDEX linen_found_acceptance_origin ON linen_found_acceptances(shortage_id,requested_at);
ALTER TABLE linen_assets ADD COLUMN restored_by_acceptance_id uuid;
ALTER TABLE linen_assets ADD FOREIGN KEY(tenant_id,property_id,restored_by_acceptance_id) REFERENCES linen_found_acceptances(tenant_id,property_id,id);

CREATE OR REPLACE FUNCTION preserve_linen_missing_asset() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN
  IF OLD.missing_by_shortage_id IS NOT NULL THEN RAISE EXCEPTION 'Missing isolation facts cannot be deleted'; END IF;RETURN OLD;
 END IF;
 IF OLD.missing_by_shortage_id IS NOT NULL THEN
  IF NEW.version=OLD.version+1 AND (to_jsonb(NEW)-ARRAY['asset_status','missing_by_shortage_id','restored_by_acceptance_id','version'])
   IS NOT DISTINCT FROM (to_jsonb(OLD)-ARRAY['asset_status','missing_by_shortage_id','restored_by_acceptance_id','version']) AND EXISTS(
    SELECT 1 FROM linen_found_acceptances f WHERE f.shortage_id=OLD.missing_by_shortage_id AND f.asset_id=OLD.id AND f.status='APPROVED'
     AND f.asset_version=OLD.version AND
     ((f.outcome='RESTORE' AND NEW.asset_status='ACTIVE' AND NEW.missing_by_shortage_id IS NULL AND NEW.restored_by_acceptance_id=f.id) OR
      (f.outcome='ISOLATE' AND NEW.asset_status='RETIRED' AND NEW.missing_by_shortage_id=OLD.missing_by_shortage_id AND NEW.restored_by_acceptance_id IS NOT DISTINCT FROM OLD.restored_by_acceptance_id)))
   THEN RETURN NEW; END IF;
  RAISE EXCEPTION 'Missing isolation can change only through independent found acceptance';
 END IF;
 IF NEW.restored_by_acceptance_id IS DISTINCT FROM OLD.restored_by_acceptance_id THEN RAISE EXCEPTION 'Restore evidence cannot be rewritten'; END IF;
 IF NEW.missing_by_shortage_id IS NOT NULL AND
  (NEW.asset_status<>'RETIRED' OR NEW.disposed_by_disposal_id IS NOT NULL OR NEW.version<>OLD.version+1 OR NOT EXISTS(
   SELECT 1 FROM linen_serial_shortages s JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id
   WHERE s.id=NEW.missing_by_shortage_id AND s.asset_id=NEW.id AND s.status='APPROVED' AND c.shortage_release_id=s.id))
 THEN RAISE EXCEPTION 'Missing isolation must match approved original shortage'; END IF;
 RETURN NEW;
END; $$;

CREATE FUNCTION preserve_linen_found_acceptance() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Found acceptance cannot be deleted'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Acceptance must start in review'; END IF;RETURN NEW;
 END IF;
 IF OLD.status<>'REVIEW' OR NEW.status NOT IN ('APPROVED','REJECTED','CANCELLED') OR NEW.version<>OLD.version+1 OR
  (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','excluded_actor_ids']) IS DISTINCT FROM
  (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','excluded_actor_ids'])
 THEN RAISE EXCEPTION 'Original acceptance and final decision are immutable'; END IF;
 IF NEW.status IN ('APPROVED','REJECTED') AND EXISTS(SELECT 1 FROM linen_serial_shortages s WHERE s.id=OLD.shortage_id AND
  (NEW.decided_by=OLD.requested_by OR NEW.decided_by=s.found_by OR NEW.decided_by=ANY(s.excluded_actor_ids) OR
   NOT (s.excluded_actor_ids||ARRAY[s.found_by,OLD.requested_by])<@NEW.excluded_actor_ids))
 THEN RAISE EXCEPTION 'Acceptance requires independent physical reviewer and frozen exclusions'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_found_acceptance_preserve BEFORE INSERT OR UPDATE OR DELETE ON linen_found_acceptances FOR EACH ROW EXECUTE FUNCTION preserve_linen_found_acceptance();

CREATE FUNCTION linen_found_acceptance_problems(bid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT
 (SELECT count(*) FROM linen_found_acceptances f JOIN linen_serial_shortages s ON s.id=f.shortage_id JOIN linen_assets a ON a.id=f.asset_id
 WHERE f.batch_id=bid AND (f.asset_id<>s.asset_id OR f.batch_id<>s.batch_id OR f.asset_code<>s.asset_code OR f.uid<>s.uid OR s.status<>'FOUND' OR
   f.shortage_version<>s.version OR f.inspection_date<s.found_date OR f.inspection_date>(f.requested_at AT TIME ZONE 'Asia/Shanghai')::date OR
   (f.status='REVIEW' AND (a.missing_by_shortage_id IS DISTINCT FROM s.id OR a.asset_status<>'RETIRED' OR a.version<>f.asset_version)) OR
   (f.status='APPROVED' AND f.outcome='RESTORE' AND NOT EXISTS(SELECT 1 FROM audit_events e WHERE e.object_id=f.id AND e.action='LINEN_FOUND_ACCEPTANCE_APPROVED'))))
 +(SELECT count(*) FROM linen_assets a JOIN linen_found_acceptances f ON f.id=a.restored_by_acceptance_id WHERE f.batch_id=bid AND
   (f.asset_id<>a.id OR f.status<>'APPROVED' OR f.outcome<>'RESTORE'));
$$;
CREATE FUNCTION check_linen_found_acceptance() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE problems bigint;
BEGIN
 IF TG_TABLE_NAME='linen_assets' THEN
  SELECT coalesce(sum(linen_found_acceptance_problems(c.batch_id)),0) INTO problems FROM linen_batch_assets c WHERE c.asset_id=NEW.id;
 ELSE problems:=linen_found_acceptance_problems(NEW.batch_id); END IF;
 IF problems>0 THEN RAISE EXCEPTION 'Found acceptance source, version, independence or restoration evidence mismatch'; END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_found_acceptance_binding AFTER INSERT OR UPDATE ON linen_found_acceptances DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_found_acceptance();
CREATE CONSTRAINT TRIGGER linen_found_acceptance_asset AFTER INSERT OR UPDATE ON linen_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_found_acceptance();

CREATE OR REPLACE FUNCTION linen_serial_shortage_problems(bid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT
 (SELECT count(*) FROM linen_serial_shortages s JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id
  JOIN linen_assets a ON a.id=s.asset_id LEFT JOIN linen_serial_rewash_assets rw ON rw.rewash_id=s.rewash_id AND rw.asset_id=s.asset_id
  WHERE s.batch_id=bid AND (s.asset_code<>c.asset_code OR s.uid<>c.uid OR
   (s.status IN ('REVIEW','APPROVED','FOUND') AND
    (c.quality_release_id IS NOT NULL OR c.rewash_release_return_id IS NOT NULL OR c.disposal_release_id IS NOT NULL OR
     (s.source_kind='DISPATCH' AND (c.receipt_status<>'OUT' OR c.return_id IS NOT NULL OR c.active_rewash_id IS NOT NULL)) OR
     (s.source_kind='REWASH' AND (rw.asset_id IS NULL OR rw.receipt_status<>'OUT' OR rw.return_id IS NOT NULL OR c.receipt_status<>'HELD' OR c.active_rewash_id IS DISTINCT FROM s.rewash_id)) OR
     EXISTS(SELECT 1 FROM linen_serial_quality_releases sq JOIN linen_quality_releases q ON q.id=sq.release_id WHERE sq.batch_id=bid AND sq.asset_id=s.asset_id AND q.status IN ('REVIEW','APPROVED')) OR
     EXISTS(SELECT 1 FROM linen_serial_disposals sd JOIN linen_disposals d ON d.id=sd.disposal_id WHERE sd.batch_id=bid AND sd.asset_id=s.asset_id AND d.status IN ('REVIEW','APPROVED','DISPOSED')))) OR
   (s.status='REVIEW' AND (c.shortage_release_id IS NOT NULL OR a.asset_status<>'ACTIVE' OR a.missing_by_shortage_id IS NOT NULL OR (s.source_kind='REWASH' AND rw.shortage_release_id IS NOT NULL))) OR
   (s.status IN ('APPROVED','FOUND') AND (c.shortage_release_id IS DISTINCT FROM s.id OR (NOT EXISTS(SELECT 1 FROM linen_found_acceptances f WHERE f.shortage_id=s.id AND f.status='APPROVED' AND f.outcome='RESTORE') AND (a.missing_by_shortage_id IS DISTINCT FROM s.id OR a.asset_status<>'RETIRED')) OR
     (s.source_kind='REWASH' AND rw.shortage_release_id IS DISTINCT FROM s.id))) OR
   (s.status IN ('CANCELLED','REJECTED') AND c.shortage_release_id=s.id) OR
   (s.status='FOUND' AND (s.found_date<(s.decided_at AT TIME ZONE 'Asia/Shanghai')::date OR s.found_date>(s.found_at AT TIME ZONE 'Asia/Shanghai')::date))))
 +(SELECT count(*) FROM linen_batch_assets c WHERE c.batch_id=bid AND c.shortage_release_id IS NOT NULL AND NOT EXISTS(
  SELECT 1 FROM linen_serial_shortages s WHERE s.id=c.shortage_release_id AND s.batch_id=bid AND s.asset_id=c.asset_id AND s.status IN ('APPROVED','FOUND')))
 +(SELECT count(*) FROM linen_serial_rewash_assets rw WHERE rw.batch_id=bid AND rw.shortage_release_id IS NOT NULL AND NOT EXISTS(
  SELECT 1 FROM linen_serial_shortages s WHERE s.id=rw.shortage_release_id AND s.rewash_id=rw.rewash_id AND s.asset_id=rw.asset_id AND s.status IN ('APPROVED','FOUND')))
 +(SELECT count(*) FROM linen_assets a JOIN linen_batch_assets c ON c.asset_id=a.id WHERE c.batch_id=bid AND a.missing_by_shortage_id IS NOT NULL AND NOT EXISTS(
  SELECT 1 FROM linen_serial_shortages s WHERE s.id=a.missing_by_shortage_id AND s.asset_id=a.id AND s.status IN ('APPROVED','FOUND')));
$$;
