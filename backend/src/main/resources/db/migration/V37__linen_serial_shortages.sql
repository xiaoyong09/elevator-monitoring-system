CREATE TABLE linen_serial_shortages (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,asset_id uuid NOT NULL,rewash_id uuid,
 source_kind text NOT NULL CHECK(source_kind IN ('DISPATCH','REWASH')),asset_code text NOT NULL,uid text NOT NULL,
 asset_version integer NOT NULL CHECK(asset_version>=0),source_version integer NOT NULL CHECK(source_version>=0),
 quantity integer NOT NULL DEFAULT 1 CHECK(quantity=1),reference varchar(100) NOT NULL,reference_key text NOT NULL,
 counterparty_evidence text NOT NULL CHECK(length(trim(counterparty_evidence))>0),search_evidence text NOT NULL CHECK(length(trim(search_evidence))>0),
 note text NOT NULL CHECK(length(trim(note))>0),requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED','FOUND')),version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 decided_by uuid,decided_at timestamptz,decision_note text,excluded_actor_ids uuid[],
 found_by uuid,found_at timestamptz,found_date date,found_reference varchar(100),found_reference_key text,found_counterparty text,found_evidence text,found_note text,
 UNIQUE(tenant_id,property_id,id),UNIQUE(tenant_id,property_id,batch_id,id),UNIQUE(property_id,reference_key),UNIQUE(property_id,found_reference_key),
 CHECK(length(trim(reference))>0 AND length(trim(reference_key))>0),
 CHECK((source_kind='DISPATCH' AND rewash_id IS NULL) OR (source_kind='REWASH' AND rewash_id IS NOT NULL)),
 CHECK((status='REVIEW' AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL AND excluded_actor_ids IS NULL) OR
       (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED','FOUND') OR (excluded_actor_ids IS NOT NULL AND decided_by<>requested_by AND NOT decided_by=ANY(excluded_actor_ids))),
 CHECK((status='FOUND' AND found_by IS NOT NULL AND found_at IS NOT NULL AND found_date IS NOT NULL AND found_reference IS NOT NULL AND found_reference_key IS NOT NULL AND found_counterparty IS NOT NULL AND found_evidence IS NOT NULL AND found_note IS NOT NULL AND length(trim(found_reference))>0 AND length(trim(found_reference_key))>0
    AND length(trim(found_counterparty))>0 AND length(trim(found_evidence))>0 AND length(trim(found_note))>0) OR
   (status<>'FOUND' AND found_by IS NULL AND found_at IS NULL AND found_date IS NULL AND found_reference IS NULL AND found_reference_key IS NULL
    AND found_counterparty IS NULL AND found_evidence IS NULL AND found_note IS NULL)),
 FOREIGN KEY(tenant_id,property_id,batch_id,asset_id) REFERENCES linen_batch_assets(tenant_id,property_id,batch_id,asset_id),
 FOREIGN KEY(tenant_id,property_id,batch_id,rewash_id) REFERENCES linen_rewashes(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,found_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_serial_shortage_active ON linen_serial_shortages(batch_id,asset_id) WHERE status IN ('REVIEW','APPROVED','FOUND');
ALTER TABLE linen_batch_assets ADD COLUMN shortage_release_id uuid;
ALTER TABLE linen_batch_assets ADD FOREIGN KEY(tenant_id,property_id,batch_id,shortage_release_id) REFERENCES linen_serial_shortages(tenant_id,property_id,batch_id,id);
ALTER TABLE linen_serial_rewash_assets ADD COLUMN shortage_release_id uuid;
ALTER TABLE linen_serial_rewash_assets ADD FOREIGN KEY(tenant_id,property_id,batch_id,shortage_release_id) REFERENCES linen_serial_shortages(tenant_id,property_id,batch_id,id);
ALTER TABLE linen_assets ADD COLUMN missing_by_shortage_id uuid;
ALTER TABLE linen_assets ADD FOREIGN KEY(tenant_id,property_id,missing_by_shortage_id) REFERENCES linen_serial_shortages(tenant_id,property_id,id);
ALTER TABLE linen_assets ADD CHECK(missing_by_shortage_id IS NULL OR (asset_status='RETIRED' AND disposed_by_disposal_id IS NULL));
DROP INDEX linen_asset_custody_open;
CREATE UNIQUE INDEX linen_asset_custody_open ON linen_batch_assets(tenant_id,property_id,asset_id)
 WHERE shortage_release_id IS NULL AND (receipt_status='OUT' OR (receipt_status='HELD' AND quality_release_id IS NULL AND rewash_release_return_id IS NULL AND disposal_release_id IS NULL));
DROP INDEX linen_serial_rewash_open;
CREATE UNIQUE INDEX linen_serial_rewash_open ON linen_serial_rewash_assets(tenant_id,property_id,asset_id) WHERE receipt_status='OUT' AND shortage_release_id IS NULL;

CREATE OR REPLACE FUNCTION preserve_linen_serial_fact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Serial custody facts cannot be deleted'; END IF;
 IF OLD.shortage_release_id IS NOT NULL THEN RAISE EXCEPTION 'Approved missing custody fact is immutable'; END IF;
 IF NEW.shortage_release_id IS NOT NULL THEN
  IF (to_jsonb(NEW)-'shortage_release_id') IS NOT DISTINCT FROM (to_jsonb(OLD)-'shortage_release_id') THEN RETURN NEW; END IF;
  RAISE EXCEPTION 'Missing closure cannot rewrite original receipt';
 END IF;
 IF OLD.disposal_release_id IS NOT NULL THEN RAISE EXCEPTION 'Actual disposal release is immutable'; END IF;
 IF (NEW.tenant_id,NEW.property_id,NEW.batch_id,NEW.asset_id,NEW.asset_code,NEW.uid,NEW.tag_version,NEW.asset_version)
 IS DISTINCT FROM (OLD.tenant_id,OLD.property_id,OLD.batch_id,OLD.asset_id,OLD.asset_code,OLD.uid,OLD.tag_version,OLD.asset_version)
 THEN RAISE EXCEPTION 'Original serial dispatch facts are immutable'; END IF;
 IF OLD.receipt_status='OUT' AND NEW.disposal_release_id IS NULL AND NEW.receipt_status IN ('ACCEPTED','HELD') AND NEW.quality_release_id IS NULL
    AND NEW.rewash_release_return_id IS NULL AND NEW.active_rewash_id IS NULL THEN
  NEW.current_quality_lot_id:=CASE WHEN NEW.receipt_status='HELD' THEN NEW.return_id ELSE NULL END;RETURN NEW;
 END IF;
 IF OLD.receipt_status<>'HELD' OR NEW.receipt_status<>'HELD' OR NEW.return_id IS DISTINCT FROM OLD.return_id
    OR OLD.quality_release_id IS NOT NULL OR OLD.rewash_release_return_id IS NOT NULL
 THEN RAISE EXCEPTION 'Original serial receipt and final release are immutable'; END IF;
 IF OLD.active_rewash_id IS NULL AND NEW.disposal_release_id IS NOT NULL AND NEW.active_rewash_id IS NULL
  AND NEW.current_quality_lot_id IS NULL AND NEW.quality_release_id IS NULL AND NEW.rewash_release_return_id IS NULL THEN RETURN NEW; END IF;
 IF NEW.disposal_release_id IS NOT NULL THEN RAISE EXCEPTION 'Disposal cannot release in-transit custody'; END IF;
 IF OLD.active_rewash_id IS NULL THEN
  IF NEW.active_rewash_id IS NOT NULL AND NEW.current_quality_lot_id=OLD.current_quality_lot_id
    AND NEW.quality_release_id IS NULL AND NEW.rewash_release_return_id IS NULL THEN RETURN NEW; END IF;
  IF NEW.active_rewash_id IS NULL AND NEW.current_quality_lot_id IS NULL AND NEW.quality_release_id IS NOT NULL
    AND NEW.rewash_release_return_id IS NULL THEN RETURN NEW; END IF;
 ELSE
  IF NEW.active_rewash_id IS NULL AND NEW.quality_release_id IS NULL AND
   ((NEW.rewash_release_return_id IS NOT NULL AND NEW.current_quality_lot_id IS NULL) OR
    (NEW.rewash_release_return_id IS NULL AND NEW.current_quality_lot_id IS NOT NULL AND NEW.current_quality_lot_id<>OLD.current_quality_lot_id)) THEN RETURN NEW; END IF;
 END IF;
 RAISE EXCEPTION 'Only controlled rewash or independent quality transitions are allowed';
END; $$;

CREATE OR REPLACE FUNCTION preserve_linen_serial_rewash() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_TABLE_NAME='linen_serial_rewash_assets' THEN
  IF OLD.shortage_release_id IS NOT NULL THEN RAISE EXCEPTION 'Missing-closed rewash fact is immutable'; END IF;
  IF TG_OP='UPDATE' AND NEW.shortage_release_id IS NOT NULL THEN
   IF (to_jsonb(NEW)-'shortage_release_id') IS NOT DISTINCT FROM (to_jsonb(OLD)-'shortage_release_id') THEN RETURN NEW; END IF;
   RAISE EXCEPTION 'Missing closure cannot rewrite rewash receipt';
  END IF;
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Serial rewash facts cannot be deleted'; END IF;
  IF OLD.receipt_status<>'OUT' OR NEW.receipt_status NOT IN ('ACCEPTED','HELD') OR
   (NEW.tenant_id,NEW.property_id,NEW.batch_id,NEW.rewash_id,NEW.asset_id,NEW.lot_id,NEW.asset_code,NEW.uid,NEW.asset_version)
   IS DISTINCT FROM (OLD.tenant_id,OLD.property_id,OLD.batch_id,OLD.rewash_id,OLD.asset_id,OLD.lot_id,OLD.asset_code,OLD.uid,OLD.asset_version)
  THEN RAISE EXCEPTION 'Serial rewash original list and receipt are immutable'; END IF;
 ELSIF TG_TABLE_NAME='linen_rewashes' THEN
  IF OLD.identification_mode='SERIALIZED' THEN
   IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Serial rewash cannot be deleted'; END IF;
   IF (to_jsonb(NEW)-ARRAY['accepted_quantity','held_quantity','status','version']) IS DISTINCT FROM
      (to_jsonb(OLD)-ARRAY['accepted_quantity','held_quantity','status','version'])
    OR NEW.version<>OLD.version+1 OR NEW.accepted_quantity<OLD.accepted_quantity OR NEW.held_quantity<OLD.held_quantity
   THEN RAISE EXCEPTION 'Serial rewash dispatch facts are immutable'; END IF;
  ELSIF TG_OP='UPDATE' AND NEW.identification_mode<>OLD.identification_mode THEN RAISE EXCEPTION 'Rewash identification mode is immutable'; END IF;
 ELSE
  IF EXISTS(SELECT 1 FROM linen_rewashes r WHERE r.id=OLD.rewash_id AND r.identification_mode='SERIALIZED') THEN RAISE EXCEPTION 'Serial rewash receipt facts are immutable'; END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;RETURN NEW;
END; $$;

CREATE FUNCTION linen_serial_shortage_actors(bid uuid,rid uuid) RETURNS uuid[] LANGUAGE sql STABLE AS $$
 SELECT array_agg(DISTINCT actor) FROM (
 SELECT sent_by AS actor FROM linen_batches WHERE id=bid
 UNION ALL SELECT received_by FROM linen_returns WHERE batch_id=bid
 UNION ALL SELECT sent_by FROM linen_rewashes WHERE id=rid
 UNION ALL SELECT received_by FROM linen_rewash_returns WHERE rewash_id=rid) people;
$$;

CREATE FUNCTION linen_serial_shortage_problems(bid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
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
   (s.status IN ('APPROVED','FOUND') AND (c.shortage_release_id IS DISTINCT FROM s.id OR a.missing_by_shortage_id IS DISTINCT FROM s.id OR a.asset_status<>'RETIRED' OR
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

CREATE FUNCTION preserve_linen_serial_shortage() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Serial shortage facts cannot be deleted'; END IF;
 IF (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','excluded_actor_ids','found_by','found_at','found_date','found_reference','found_reference_key','found_counterparty','found_evidence','found_note'])
 IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','excluded_actor_ids','found_by','found_at','found_date','found_reference','found_reference_key','found_counterparty','found_evidence','found_note'])
 OR NEW.version<>OLD.version+1 THEN RAISE EXCEPTION 'Original shortage request facts are immutable'; END IF;
 IF OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') THEN
  IF NEW.status IN ('APPROVED','REJECTED') AND (NEW.decided_by=ANY(linen_serial_shortage_actors(OLD.batch_id,OLD.rewash_id)) OR NEW.decided_by=OLD.requested_by OR
   NOT (linen_serial_shortage_actors(OLD.batch_id,OLD.rewash_id)||ARRAY[OLD.requested_by])<@NEW.excluded_actor_ids)
  THEN RAISE EXCEPTION 'Shortage decision requires independent actor and frozen exclusions'; END IF;
  RETURN NEW;
 END IF;
 IF OLD.status='APPROVED' AND NEW.status='FOUND' AND
  (NEW.decided_by,NEW.decided_at,NEW.decision_note,NEW.excluded_actor_ids) IS NOT DISTINCT FROM (OLD.decided_by,OLD.decided_at,OLD.decision_note,OLD.excluded_actor_ids) THEN RETURN NEW; END IF;
 RAISE EXCEPTION 'Final shortage decision or found evidence is immutable';
END; $$;
CREATE TRIGGER linen_serial_shortage_immutable BEFORE UPDATE OR DELETE ON linen_serial_shortages FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_shortage();

CREATE FUNCTION preserve_linen_missing_asset() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF OLD.missing_by_shortage_id IS NOT NULL THEN RAISE EXCEPTION 'Missing-closed asset remains isolated until independent physical acceptance'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 IF NEW.missing_by_shortage_id IS NOT NULL AND
  (NEW.asset_status<>'RETIRED' OR NEW.disposed_by_disposal_id IS NOT NULL OR NEW.version<>OLD.version+1 OR NOT EXISTS(
   SELECT 1 FROM linen_serial_shortages s JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id
   WHERE s.id=NEW.missing_by_shortage_id AND s.asset_id=NEW.id AND s.status='APPROVED' AND c.shortage_release_id=s.id))
 THEN RAISE EXCEPTION 'Missing isolation must match approved original shortage'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_missing_asset_guard BEFORE UPDATE OR DELETE ON linen_assets FOR EACH ROW EXECUTE FUNCTION preserve_linen_missing_asset();

CREATE FUNCTION check_linen_serial_shortage() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE problems bigint;
BEGIN
 IF TG_TABLE_NAME='linen_assets' THEN SELECT coalesce(sum(linen_serial_shortage_problems(c.batch_id)),0) INTO problems FROM linen_batch_assets c WHERE c.asset_id=NEW.id;
 ELSE problems:=linen_serial_shortage_problems(NEW.batch_id); END IF;
 IF problems>0 THEN RAISE EXCEPTION 'Shortage must retain original unreceived fact, independent closure and missing isolation'; END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_serial_shortage_result AFTER INSERT OR UPDATE ON linen_serial_shortages DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_shortage();
CREATE CONSTRAINT TRIGGER linen_serial_shortage_custody AFTER INSERT OR UPDATE ON linen_batch_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_shortage();
CREATE CONSTRAINT TRIGGER linen_serial_shortage_rewash AFTER INSERT OR UPDATE ON linen_serial_rewash_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_shortage();
CREATE CONSTRAINT TRIGGER linen_serial_shortage_asset AFTER INSERT OR UPDATE ON linen_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_shortage();
