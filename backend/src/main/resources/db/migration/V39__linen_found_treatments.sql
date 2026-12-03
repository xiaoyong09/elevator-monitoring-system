CREATE TABLE linen_found_rewashes (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,asset_id uuid NOT NULL,shortage_id uuid NOT NULL,isolation_acceptance_id uuid NOT NULL,
 asset_code text NOT NULL,uid text NOT NULL,asset_version integer NOT NULL CHECK(asset_version>=0),
 reference varchar(100) NOT NULL,reference_key text NOT NULL,laundry_name text NOT NULL,contact text NOT NULL,counterparty text NOT NULL,fee_arrangement text NOT NULL,
 expected_date date NOT NULL,note text NOT NULL,sent_by uuid NOT NULL,sent_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'OUT' CHECK(status IN ('OUT','RETURNED')),version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 receipt_status text CHECK(receipt_status IN ('ACCEPTED','HELD')),received_by uuid,received_at timestamptz,return_reference varchar(100),return_reference_key text,return_counterparty text,return_note text,
 UNIQUE(tenant_id,property_id,id),UNIQUE(property_id,reference_key),UNIQUE(property_id,return_reference_key),
 CHECK((status='OUT' AND receipt_status IS NULL AND received_by IS NULL AND received_at IS NULL AND return_reference IS NULL AND return_reference_key IS NULL AND return_counterparty IS NULL AND return_note IS NULL) OR
  (status='RETURNED' AND receipt_status IS NOT NULL AND received_by IS NOT NULL AND received_at IS NOT NULL AND length(trim(return_reference))>0 AND length(trim(return_reference_key))>0 AND length(trim(return_counterparty))>0 AND length(trim(return_note))>0)),
 FOREIGN KEY(tenant_id,property_id,batch_id,shortage_id) REFERENCES linen_serial_shortages(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,isolation_acceptance_id) REFERENCES linen_found_acceptances(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,asset_id) REFERENCES linen_assets(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,sent_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,received_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_found_rewash_open ON linen_found_rewashes(shortage_id) WHERE status='OUT';
CREATE TABLE linen_found_disposals (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,asset_id uuid NOT NULL,shortage_id uuid NOT NULL,isolation_acceptance_id uuid NOT NULL,
 asset_code text NOT NULL,uid text NOT NULL,asset_version integer NOT NULL CHECK(asset_version>=0),reason text NOT NULL CHECK(reason IN ('WORN','DAMAGED','PERSISTENT_DEFECT','OTHER')),
 method text NOT NULL CHECK(method IN ('DESTROY','RECYCLE')),note text NOT NULL,requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED','DISPOSED')),version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 decided_by uuid,decided_at timestamptz,decision_note text,excluded_actor_ids uuid[],
 disposed_by uuid,recorded_at timestamptz,disposal_date date,reference varchar(100),reference_key text,witness text,evidence text,disposal_note text,
 UNIQUE(tenant_id,property_id,id),UNIQUE(property_id,reference_key),
 CHECK((status='REVIEW' AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL AND excluded_actor_ids IS NULL) OR
  (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED','DISPOSED') OR (excluded_actor_ids IS NOT NULL AND decided_by<>requested_by AND NOT decided_by=ANY(excluded_actor_ids))),
 CHECK((status='DISPOSED' AND disposed_by IS NOT NULL AND disposed_by<>decided_by AND recorded_at IS NOT NULL AND disposal_date IS NOT NULL AND reference IS NOT NULL AND reference_key IS NOT NULL AND witness IS NOT NULL AND evidence IS NOT NULL AND disposal_note IS NOT NULL AND length(trim(reference))>0 AND length(trim(reference_key))>0 AND length(trim(witness))>0 AND length(trim(evidence))>0 AND length(trim(disposal_note))>0) OR
  (status<>'DISPOSED' AND disposed_by IS NULL AND recorded_at IS NULL AND disposal_date IS NULL AND reference IS NULL AND reference_key IS NULL AND witness IS NULL AND evidence IS NULL AND disposal_note IS NULL)),
 FOREIGN KEY(tenant_id,property_id,batch_id,shortage_id) REFERENCES linen_serial_shortages(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,isolation_acceptance_id) REFERENCES linen_found_acceptances(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,asset_id) REFERENCES linen_assets(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,disposed_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_found_disposal_open ON linen_found_disposals(shortage_id) WHERE status IN ('REVIEW','APPROVED','DISPOSED');
CREATE TABLE linen_found_treatment_steps (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,asset_id uuid NOT NULL,shortage_id uuid NOT NULL,
 kind text NOT NULL CHECK(kind IN ('REWASH_SENT','REWASH_RETURNED','DISPOSED')),rewash_id uuid,disposal_id uuid,previous_asset_version integer NOT NULL CHECK(previous_asset_version>=0),
 actor_id uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),UNIQUE(tenant_id,property_id,id),UNIQUE(asset_id,previous_asset_version),
 CHECK((kind IN ('REWASH_SENT','REWASH_RETURNED') AND rewash_id IS NOT NULL AND disposal_id IS NULL) OR (kind='DISPOSED' AND disposal_id IS NOT NULL AND rewash_id IS NULL)),
 FOREIGN KEY(tenant_id,property_id,batch_id,shortage_id) REFERENCES linen_serial_shortages(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,asset_id) REFERENCES linen_assets(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,rewash_id) REFERENCES linen_found_rewashes(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,disposal_id) REFERENCES linen_found_disposals(tenant_id,property_id,id),FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
ALTER TABLE linen_assets ADD COLUMN found_treatment_step_id uuid;
ALTER TABLE linen_assets ADD FOREIGN KEY(tenant_id,property_id,found_treatment_step_id) REFERENCES linen_found_treatment_steps(tenant_id,property_id,id);
ALTER TABLE linen_assets ADD COLUMN disposed_by_found_disposal_id uuid;
ALTER TABLE linen_assets ADD FOREIGN KEY(tenant_id,property_id,disposed_by_found_disposal_id) REFERENCES linen_found_disposals(tenant_id,property_id,id);
ALTER TABLE linen_assets ADD CHECK(disposed_by_found_disposal_id IS NULL OR asset_status='RETIRED');

CREATE FUNCTION linen_found_treatment_actors(qid uuid) RETURNS uuid[] LANGUAGE sql STABLE AS $$
 SELECT array_agg(DISTINCT actor) FILTER(WHERE actor IS NOT NULL) FROM (
 SELECT unnest(excluded_actor_ids) AS actor FROM linen_serial_shortages WHERE id=qid
 UNION ALL SELECT found_by FROM linen_serial_shortages WHERE id=qid
 UNION ALL SELECT sent_by FROM linen_found_rewashes WHERE shortage_id=qid
 UNION ALL SELECT received_by FROM linen_found_rewashes WHERE shortage_id=qid) actors;
$$;
CREATE FUNCTION linen_found_treatment_blocked(qid uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
 SELECT EXISTS(SELECT 1 FROM linen_found_rewashes WHERE shortage_id=qid AND status='OUT') OR
 EXISTS(SELECT 1 FROM linen_found_disposals WHERE shortage_id=qid AND status IN ('REVIEW','APPROVED','DISPOSED'));
$$;
CREATE FUNCTION linen_found_latest_inspection_date(qid uuid) RETURNS date LANGUAGE sql STABLE AS $$
 SELECT greatest(s.found_date,(SELECT max((received_at AT TIME ZONE 'Asia/Shanghai')::date) FROM linen_found_rewashes WHERE shortage_id=qid)) FROM linen_serial_shortages s WHERE s.id=qid;
$$;

CREATE FUNCTION preserve_linen_found_treatment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Found treatment facts cannot be deleted'; END IF;
 IF TG_TABLE_NAME='linen_found_treatment_steps' THEN RAISE EXCEPTION 'Physical treatment steps are immutable'; END IF;
 IF TG_TABLE_NAME='linen_found_rewashes' THEN
  IF OLD.status<>'OUT' OR NEW.status<>'RETURNED' OR NEW.version<>OLD.version+1 OR
   (to_jsonb(NEW)-ARRAY['status','version','receipt_status','received_by','received_at','return_reference','return_reference_key','return_counterparty','return_note']) IS DISTINCT FROM
   (to_jsonb(OLD)-ARRAY['status','version','receipt_status','received_by','received_at','return_reference','return_reference_key','return_counterparty','return_note'])
  THEN RAISE EXCEPTION 'Found rewash dispatch and final receipt are immutable'; END IF;
 ELSE
  IF NEW.version<>OLD.version+1 OR (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','excluded_actor_ids','disposed_by','recorded_at','disposal_date','reference','reference_key','witness','evidence','disposal_note']) IS DISTINCT FROM
   (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','excluded_actor_ids','disposed_by','recorded_at','disposal_date','reference','reference_key','witness','evidence','disposal_note']) THEN RAISE EXCEPTION 'Original found disposal request is immutable'; END IF;
  IF OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') THEN
   IF NEW.status<>'CANCELLED' AND (NEW.decided_by=OLD.requested_by OR NEW.decided_by=ANY(linen_found_treatment_actors(OLD.shortage_id)) OR NOT (linen_found_treatment_actors(OLD.shortage_id)||ARRAY[OLD.requested_by])<@NEW.excluded_actor_ids) THEN RAISE EXCEPTION 'Found disposal requires independent reviewer'; END IF;
   RETURN NEW;
  END IF;
  IF OLD.status='APPROVED' AND NEW.status='DISPOSED' AND (NEW.decided_by,NEW.decided_at,NEW.decision_note,NEW.excluded_actor_ids) IS NOT DISTINCT FROM (OLD.decided_by,OLD.decided_at,OLD.decision_note,OLD.excluded_actor_ids) THEN RETURN NEW; END IF;
  RAISE EXCEPTION 'Found disposal final decision or execution is immutable';
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_found_rewash_preserve BEFORE UPDATE OR DELETE ON linen_found_rewashes FOR EACH ROW EXECUTE FUNCTION preserve_linen_found_treatment();
CREATE TRIGGER linen_found_disposal_preserve BEFORE UPDATE OR DELETE ON linen_found_disposals FOR EACH ROW EXECUTE FUNCTION preserve_linen_found_treatment();
CREATE TRIGGER linen_found_step_preserve BEFORE UPDATE OR DELETE ON linen_found_treatment_steps FOR EACH ROW EXECUTE FUNCTION preserve_linen_found_treatment();

CREATE FUNCTION guard_linen_found_treatment_asset() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF OLD.disposed_by_found_disposal_id IS NOT NULL THEN RAISE EXCEPTION 'Actually disposed found asset is permanently retired'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 IF NEW.found_treatment_step_id IS DISTINCT FROM OLD.found_treatment_step_id AND NOT EXISTS(
  SELECT 1 FROM linen_found_treatment_steps t WHERE t.id=NEW.found_treatment_step_id AND t.asset_id=OLD.id AND t.shortage_id=OLD.missing_by_shortage_id AND t.previous_asset_version=OLD.version AND NEW.version=OLD.version+1)
 THEN RAISE EXCEPTION 'Treatment asset version must match immutable physical step'; END IF;
 IF NEW.disposed_by_found_disposal_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM linen_found_disposals d JOIN linen_found_treatment_steps t ON t.disposal_id=d.id AND t.kind='DISPOSED'
  WHERE d.id=NEW.disposed_by_found_disposal_id AND d.asset_id=NEW.id AND d.status='DISPOSED' AND t.id=NEW.found_treatment_step_id AND NEW.asset_status='RETIRED') THEN RAISE EXCEPTION 'Found terminal disposal must match actual execution'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_found_treatment_asset_guard BEFORE UPDATE OR DELETE ON linen_assets FOR EACH ROW EXECUTE FUNCTION guard_linen_found_treatment_asset();

CREATE FUNCTION check_linen_found_treatment_acceptance() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (TG_OP='INSERT' OR OLD.status='REVIEW') AND linen_found_treatment_blocked(NEW.shortage_id) THEN RAISE EXCEPTION 'Physical rewash/disposal blocks found acceptance'; END IF;
 IF NEW.inspection_date<linen_found_latest_inspection_date(NEW.shortage_id) THEN RAISE EXCEPTION 'Acceptance cannot predate the latest rewash return'; END IF;
 IF TG_OP='UPDATE' AND NEW.status IN ('APPROVED','REJECTED') AND NEW.decided_by=ANY(linen_found_treatment_actors(NEW.shortage_id)) THEN RAISE EXCEPTION 'Physical treatment actors cannot approve their own found acceptance'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_found_treatment_acceptance_guard BEFORE INSERT OR UPDATE ON linen_found_acceptances FOR EACH ROW EXECUTE FUNCTION check_linen_found_treatment_acceptance();

CREATE FUNCTION linen_found_treatment_problems(bid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT
 (SELECT count(*) FROM linen_found_rewashes r JOIN linen_serial_shortages s ON s.id=r.shortage_id JOIN linen_found_acceptances f ON f.id=r.isolation_acceptance_id JOIN linen_assets a ON a.id=r.asset_id
  WHERE r.batch_id=bid AND (r.asset_id<>s.asset_id OR r.batch_id<>s.batch_id OR r.uid<>s.uid OR r.asset_code<>s.asset_code OR s.status<>'FOUND' OR f.shortage_id<>s.id OR f.status<>'APPROVED' OR f.outcome<>'ISOLATE' OR
   NOT EXISTS(SELECT 1 FROM linen_found_treatment_steps t WHERE t.rewash_id=r.id AND t.kind='REWASH_SENT' AND t.previous_asset_version=r.asset_version) OR
   (r.status='RETURNED' AND NOT EXISTS(SELECT 1 FROM linen_found_treatment_steps t WHERE t.rewash_id=r.id AND t.kind='REWASH_RETURNED')) OR
   (r.status='OUT' AND (a.missing_by_shortage_id IS DISTINCT FROM s.id OR a.asset_status<>'RETIRED' OR EXISTS(SELECT 1 FROM linen_found_acceptances x WHERE x.shortage_id=s.id AND x.status='REVIEW') OR EXISTS(SELECT 1 FROM linen_found_disposals d WHERE d.shortage_id=s.id AND d.status IN ('REVIEW','APPROVED','DISPOSED'))))))
 +(SELECT count(*) FROM linen_found_disposals d JOIN linen_serial_shortages s ON s.id=d.shortage_id JOIN linen_found_acceptances f ON f.id=d.isolation_acceptance_id JOIN linen_assets a ON a.id=d.asset_id
  WHERE d.batch_id=bid AND (d.asset_id<>s.asset_id OR d.batch_id<>s.batch_id OR d.uid<>s.uid OR d.asset_code<>s.asset_code OR s.status<>'FOUND' OR f.shortage_id<>s.id OR f.status<>'APPROVED' OR f.outcome<>'ISOLATE' OR
   (d.status IN ('REVIEW','APPROVED') AND (a.missing_by_shortage_id IS DISTINCT FROM s.id OR a.asset_status<>'RETIRED' OR EXISTS(SELECT 1 FROM linen_found_acceptances x WHERE x.shortage_id=s.id AND x.status='REVIEW') OR EXISTS(SELECT 1 FROM linen_found_rewashes r WHERE r.shortage_id=s.id AND r.status='OUT'))) OR
   (d.status='DISPOSED' AND (a.disposed_by_found_disposal_id IS DISTINCT FROM d.id OR a.asset_status<>'RETIRED' OR NOT EXISTS(SELECT 1 FROM linen_found_treatment_steps t WHERE t.disposal_id=d.id AND t.kind='DISPOSED') OR d.disposal_date<(d.decided_at AT TIME ZONE 'Asia/Shanghai')::date OR d.disposal_date>(d.recorded_at AT TIME ZONE 'Asia/Shanghai')::date))))
 +(SELECT count(*) FROM linen_found_treatment_steps t WHERE t.batch_id=bid AND (t.asset_id IS DISTINCT FROM coalesce((SELECT asset_id FROM linen_found_rewashes WHERE id=t.rewash_id),(SELECT asset_id FROM linen_found_disposals WHERE id=t.disposal_id)) OR
  t.shortage_id IS DISTINCT FROM coalesce((SELECT shortage_id FROM linen_found_rewashes WHERE id=t.rewash_id),(SELECT shortage_id FROM linen_found_disposals WHERE id=t.disposal_id))))
 +(SELECT count(*) FROM linen_assets a JOIN linen_serial_shortages s ON s.asset_id=a.id WHERE s.batch_id=bid AND a.found_treatment_step_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM linen_found_treatment_steps t WHERE t.id=a.found_treatment_step_id AND t.asset_id=a.id AND t.previous_asset_version<a.version));
$$;
CREATE FUNCTION check_linen_found_treatment() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE problems bigint;
BEGIN
 IF TG_TABLE_NAME='linen_assets' THEN SELECT coalesce(sum(linen_found_treatment_problems(s.batch_id)),0) INTO problems FROM linen_serial_shortages s WHERE s.asset_id=NEW.id;
 ELSE problems:=linen_found_treatment_problems(NEW.batch_id); END IF;
 IF problems>0 THEN RAISE EXCEPTION 'Found treatment identity, physical steps, isolation or terminal evidence mismatch'; END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_found_treatment_rewash AFTER INSERT OR UPDATE ON linen_found_rewashes DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_found_treatment();
CREATE CONSTRAINT TRIGGER linen_found_treatment_disposal AFTER INSERT OR UPDATE ON linen_found_disposals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_found_treatment();
CREATE CONSTRAINT TRIGGER linen_found_treatment_step AFTER INSERT ON linen_found_treatment_steps DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_found_treatment();
CREATE CONSTRAINT TRIGGER linen_found_treatment_asset AFTER INSERT OR UPDATE ON linen_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_found_treatment();

CREATE OR REPLACE FUNCTION preserve_linen_missing_asset() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN
  IF OLD.missing_by_shortage_id IS NOT NULL THEN RAISE EXCEPTION 'Missing isolation facts cannot be deleted'; END IF;RETURN OLD;
 END IF;
 IF OLD.missing_by_shortage_id IS NOT NULL THEN
  IF NEW.version=OLD.version+1 AND NEW.asset_status='RETIRED' AND NEW.missing_by_shortage_id=OLD.missing_by_shortage_id AND
   (to_jsonb(NEW)-ARRAY['version','found_treatment_step_id','disposed_by_found_disposal_id']) IS NOT DISTINCT FROM (to_jsonb(OLD)-ARRAY['version','found_treatment_step_id','disposed_by_found_disposal_id']) AND EXISTS(
    SELECT 1 FROM linen_found_treatment_steps t WHERE t.id=NEW.found_treatment_step_id AND t.asset_id=OLD.id AND t.shortage_id=OLD.missing_by_shortage_id AND t.previous_asset_version=OLD.version)
  THEN RETURN NEW; END IF;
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
