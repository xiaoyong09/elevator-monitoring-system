CREATE TABLE linen_serial_disposals (
 disposal_id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,asset_id uuid NOT NULL,lot_id uuid NOT NULL,
 asset_code text NOT NULL,uid text NOT NULL,asset_version integer NOT NULL CHECK(asset_version>=0),
 FOREIGN KEY(tenant_id,property_id,disposal_id) REFERENCES linen_disposals(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,asset_id) REFERENCES linen_batch_assets(tenant_id,property_id,batch_id,asset_id),
 FOREIGN KEY(tenant_id,property_id,batch_id,lot_id) REFERENCES linen_quality_lots(tenant_id,property_id,batch_id,id)
);
CREATE INDEX linen_serial_disposal_member ON linen_serial_disposals(batch_id,asset_id);
ALTER TABLE linen_batch_assets ADD COLUMN disposal_release_id uuid;
ALTER TABLE linen_batch_assets ADD FOREIGN KEY(tenant_id,property_id,disposal_release_id) REFERENCES linen_disposals(tenant_id,property_id,id);
ALTER TABLE linen_batch_assets ADD CHECK(disposal_release_id IS NULL OR (receipt_status='HELD' AND quality_release_id IS NULL AND rewash_release_return_id IS NULL));
ALTER TABLE linen_assets ADD COLUMN disposed_by_disposal_id uuid;
ALTER TABLE linen_assets ADD FOREIGN KEY(tenant_id,property_id,disposed_by_disposal_id) REFERENCES linen_disposals(tenant_id,property_id,id);
ALTER TABLE linen_assets ADD CHECK(disposed_by_disposal_id IS NULL OR asset_status='RETIRED');
DROP INDEX linen_asset_custody_open;
CREATE UNIQUE INDEX linen_asset_custody_open ON linen_batch_assets(tenant_id,property_id,asset_id)
 WHERE receipt_status='OUT' OR (receipt_status='HELD' AND quality_release_id IS NULL AND rewash_release_return_id IS NULL AND disposal_release_id IS NULL);

CREATE OR REPLACE FUNCTION linen_quality_quantity_available(qid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT q.quantity-linen_quality_serial_quantity(q.id)
 - COALESCE((SELECT sum(r.quantity) FROM linen_rewashes r WHERE r.lot_id=q.id AND r.identification_mode='QUANTITY'),0)
 - COALESCE((SELECT sum(r.quantity) FROM linen_quality_releases r WHERE r.lot_id=q.id AND r.status IN ('REVIEW','APPROVED')
       AND NOT EXISTS(SELECT 1 FROM linen_serial_quality_releases s WHERE s.release_id=r.id)),0)
 - COALESCE((SELECT sum(d.quantity) FROM linen_disposals d WHERE d.lot_id=q.id AND d.status IN ('REVIEW','APPROVED','DISPOSED') AND NOT EXISTS(SELECT 1 FROM linen_serial_disposals s WHERE s.disposal_id=d.id)),0)
 FROM linen_quality_lots q WHERE q.id=qid;
$$;

CREATE OR REPLACE FUNCTION preserve_linen_serial_fact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Serial custody facts cannot be deleted'; END IF;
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

CREATE OR REPLACE FUNCTION linen_serial_rewash_problems(bid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT
 (SELECT count(*) FROM linen_rewashes r WHERE r.batch_id=bid AND r.identification_mode='SERIALIZED' AND
  (r.quantity<>(SELECT count(*) FROM linen_serial_rewash_assets s WHERE s.rewash_id=r.id) OR
   r.accepted_quantity<>(SELECT count(*) FROM linen_serial_rewash_assets s WHERE s.rewash_id=r.id AND s.receipt_status='ACCEPTED') OR
   r.held_quantity<>(SELECT count(*) FROM linen_serial_rewash_assets s WHERE s.rewash_id=r.id AND s.receipt_status='HELD')))
 +(SELECT count(*) FROM linen_rewash_returns t JOIN linen_rewashes r ON r.id=t.rewash_id WHERE r.batch_id=bid AND r.identification_mode='SERIALIZED' AND
   (t.accepted_quantity<>(SELECT count(*) FROM linen_serial_rewash_assets s WHERE s.rewash_id=r.id AND s.return_id=t.id AND s.receipt_status='ACCEPTED') OR
    t.held_quantity<>(SELECT count(*) FROM linen_serial_rewash_assets s WHERE s.rewash_id=r.id AND s.return_id=t.id AND s.receipt_status='HELD') OR
    (t.held_quantity>0 AND NOT EXISTS(SELECT 1 FROM linen_quality_lots q WHERE q.source_rewash_return_id=t.id AND q.quantity=t.held_quantity))))
 +(SELECT count(*) FROM linen_serial_rewash_assets s JOIN linen_rewashes r ON r.id=s.rewash_id JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id
   LEFT JOIN linen_rewash_returns t ON t.id=s.return_id
   WHERE s.batch_id=bid AND (r.identification_mode<>'SERIALIZED' OR r.lot_id<>s.lot_id OR s.asset_code<>c.asset_code OR s.uid<>c.uid OR
    NOT linen_serial_source_matches(s.batch_id,s.asset_id,s.lot_id) OR
    (s.return_id IS NOT NULL AND t.rewash_id<>s.rewash_id) OR
    (s.receipt_status='OUT' AND (c.active_rewash_id IS DISTINCT FROM r.id OR c.current_quality_lot_id IS DISTINCT FROM s.lot_id)) OR
    (s.receipt_status='ACCEPTED' AND c.rewash_release_return_id IS DISTINCT FROM s.return_id)))
 +(SELECT count(*) FROM linen_batch_assets c WHERE c.batch_id=bid AND
  ((c.receipt_status<>'HELD' AND (c.current_quality_lot_id IS NOT NULL OR c.active_rewash_id IS NOT NULL OR c.rewash_release_return_id IS NOT NULL)) OR
   (c.receipt_status='HELD' AND ((c.quality_release_id IS NOT NULL OR c.rewash_release_return_id IS NOT NULL OR c.disposal_release_id IS NOT NULL) AND (c.current_quality_lot_id IS NOT NULL OR c.active_rewash_id IS NOT NULL))) OR
   (c.rewash_release_return_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM linen_serial_rewash_assets s WHERE s.batch_id=bid AND s.asset_id=c.asset_id AND s.return_id=c.rewash_release_return_id AND s.receipt_status='ACCEPTED')) OR
   (c.receipt_status='HELD' AND c.quality_release_id IS NULL AND c.rewash_release_return_id IS NULL AND c.disposal_release_id IS NULL AND
    (c.current_quality_lot_id IS NULL OR NOT linen_serial_source_matches(bid,c.asset_id,c.current_quality_lot_id) OR
     (c.active_rewash_id IS NULL AND EXISTS(SELECT 1 FROM linen_serial_rewash_assets s WHERE s.lot_id=c.current_quality_lot_id AND s.asset_id=c.asset_id)) OR
     (c.active_rewash_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM linen_serial_rewash_assets s WHERE s.rewash_id=c.active_rewash_id AND s.asset_id=c.asset_id AND s.receipt_status='OUT'))))));
$$;

CREATE FUNCTION linen_serial_disposal_problems(bid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT
 (SELECT count(*) FROM linen_serial_disposals s JOIN linen_disposals d ON d.id=s.disposal_id
 JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id JOIN linen_assets a ON a.id=s.asset_id
 JOIN linen_quality_lots q ON q.id=s.lot_id JOIN linen_returns original ON original.id=c.return_id
 WHERE s.batch_id=bid AND (d.batch_id<>s.batch_id OR d.lot_id<>s.lot_id OR d.quantity<>1 OR s.asset_code<>c.asset_code OR s.uid<>c.uid
  OR NOT linen_serial_source_matches(s.batch_id,s.asset_id,s.lot_id)
  OR (d.status IN ('APPROVED','REJECTED','DISPOSED') AND (d.decided_by=d.requested_by OR d.decided_by=q.receiver_id OR d.decided_by=original.received_by))
  OR (d.status IN ('REVIEW','APPROVED') AND (c.current_quality_lot_id IS DISTINCT FROM s.lot_id OR c.active_rewash_id IS NOT NULL
    OR c.quality_release_id IS NOT NULL OR c.rewash_release_return_id IS NOT NULL OR c.disposal_release_id IS NOT NULL OR a.asset_status<>'ACTIVE'
    OR linen_quality_quantity_available(s.lot_id)<0
    OR EXISTS(SELECT 1 FROM linen_serial_quality_releases sq JOIN linen_quality_releases r ON r.id=sq.release_id
      WHERE sq.batch_id=s.batch_id AND sq.asset_id=s.asset_id AND r.status IN ('REVIEW','APPROVED'))))
  OR (d.status='DISPOSED' AND (c.disposal_release_id IS DISTINCT FROM d.id OR a.disposed_by_disposal_id IS DISTINCT FROM d.id OR a.asset_status<>'RETIRED'
    OR c.current_quality_lot_id IS NOT NULL OR c.active_rewash_id IS NOT NULL OR c.quality_release_id IS NOT NULL OR c.rewash_release_return_id IS NOT NULL
    OR d.disposal_date<(d.decided_at AT TIME ZONE 'Asia/Shanghai')::date OR d.disposal_date>(d.recorded_at AT TIME ZONE 'Asia/Shanghai')::date))
  OR (d.status IN ('CANCELLED','REJECTED') AND c.disposal_release_id=d.id)))
 +(SELECT count(*) FROM linen_batch_assets c WHERE c.batch_id=bid AND c.disposal_release_id IS NOT NULL AND NOT EXISTS(
  SELECT 1 FROM linen_serial_disposals s JOIN linen_disposals d ON d.id=s.disposal_id
  WHERE s.batch_id=bid AND s.asset_id=c.asset_id AND d.id=c.disposal_release_id AND d.status='DISPOSED'))
 +(SELECT count(*) FROM linen_assets a JOIN linen_batch_assets c ON c.asset_id=a.id WHERE c.batch_id=bid AND a.disposed_by_disposal_id IS NOT NULL AND NOT EXISTS(
  SELECT 1 FROM linen_serial_disposals s JOIN linen_disposals d ON d.id=s.disposal_id
  WHERE s.asset_id=a.id AND d.id=a.disposed_by_disposal_id AND d.status='DISPOSED'))
 +(SELECT count(*) FROM (SELECT s.asset_id FROM linen_serial_disposals s JOIN linen_disposals d ON d.id=s.disposal_id
  WHERE s.batch_id=bid AND d.status IN ('REVIEW','APPROVED','DISPOSED') GROUP BY s.asset_id HAVING count(*)>1) duplicates);
$$;

CREATE FUNCTION preserve_linen_serial_disposal() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_TABLE_NAME='linen_serial_disposals' THEN RAISE EXCEPTION 'Serial disposal identity is immutable'; END IF;
 IF EXISTS(SELECT 1 FROM linen_serial_disposals WHERE disposal_id=OLD.id) THEN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Serial disposal cannot be deleted'; END IF;
  IF NEW.version<>OLD.version+1 OR
   (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','disposed_by','recorded_at','disposal_date','reference','reference_key','witness','evidence','disposal_note'])
   IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','disposed_by','recorded_at','disposal_date','reference','reference_key','witness','evidence','disposal_note'])
  THEN RAISE EXCEPTION 'Serial disposal request facts are immutable'; END IF;
  IF OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') THEN RETURN NEW; END IF;
  IF OLD.status='APPROVED' AND NEW.status='DISPOSED' AND
   (NEW.decided_by,NEW.decided_at,NEW.decision_note) IS NOT DISTINCT FROM (OLD.decided_by,OLD.decided_at,OLD.decision_note) THEN RETURN NEW; END IF;
  RAISE EXCEPTION 'Serial disposal final decision or execution is immutable';
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;RETURN NEW;
END; $$;
CREATE TRIGGER linen_serial_disposal_identity BEFORE UPDATE OR DELETE ON linen_serial_disposals FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_disposal();
CREATE TRIGGER linen_serial_disposal_fact BEFORE UPDATE OR DELETE ON linen_disposals FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_disposal();

CREATE FUNCTION preserve_linen_disposed_asset() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF OLD.disposed_by_disposal_id IS NOT NULL THEN RAISE EXCEPTION 'Actually disposed asset is permanently retired and immutable'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 IF NEW.disposed_by_disposal_id IS NOT NULL AND
  (NEW.asset_status<>'RETIRED' OR NEW.version<>OLD.version+1 OR NOT EXISTS(
   SELECT 1 FROM linen_serial_disposals s JOIN linen_disposals d ON d.id=s.disposal_id
   JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id
   WHERE s.asset_id=NEW.id AND d.id=NEW.disposed_by_disposal_id AND d.status='DISPOSED' AND c.disposal_release_id=d.id))
 THEN RAISE EXCEPTION 'Asset retirement must reference its actual serial disposal'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_disposed_asset_terminal BEFORE UPDATE OR DELETE ON linen_assets FOR EACH ROW EXECUTE FUNCTION preserve_linen_disposed_asset();

CREATE FUNCTION check_linen_serial_disposal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE problems bigint;
BEGIN
 IF TG_TABLE_NAME='linen_assets' THEN
  SELECT coalesce(sum(linen_serial_disposal_problems(c.batch_id)),0) INTO problems FROM linen_batch_assets c WHERE c.asset_id=NEW.id;
 ELSE problems:=linen_serial_disposal_problems(NEW.batch_id); END IF;
 IF problems>0 THEN RAISE EXCEPTION 'Serial disposal must match held source, independent review, actual execution and terminal asset'; END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_serial_disposal_binding AFTER INSERT ON linen_serial_disposals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_disposal();
CREATE CONSTRAINT TRIGGER linen_serial_disposal_result AFTER INSERT OR UPDATE ON linen_disposals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_disposal();
CREATE CONSTRAINT TRIGGER linen_serial_disposal_custody AFTER INSERT OR UPDATE ON linen_batch_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_disposal();
CREATE CONSTRAINT TRIGGER linen_serial_disposal_asset AFTER INSERT OR UPDATE ON linen_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_disposal();
CREATE CONSTRAINT TRIGGER linen_serial_disposal_quality AFTER INSERT OR UPDATE ON linen_quality_releases DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_disposal();
