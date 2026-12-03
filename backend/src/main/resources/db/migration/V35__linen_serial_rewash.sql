ALTER TABLE linen_rewashes ADD COLUMN identification_mode text NOT NULL DEFAULT 'QUANTITY' CHECK(identification_mode IN ('QUANTITY','SERIALIZED'));
CREATE TABLE linen_serial_rewash_assets (
 tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,rewash_id uuid NOT NULL,asset_id uuid NOT NULL,lot_id uuid NOT NULL,
 asset_code text NOT NULL,uid text NOT NULL,asset_version integer NOT NULL CHECK(asset_version>=0),
 receipt_status text NOT NULL DEFAULT 'OUT' CHECK(receipt_status IN ('OUT','ACCEPTED','HELD')),return_id uuid,
 PRIMARY KEY(rewash_id,asset_id),UNIQUE(lot_id,asset_id),
 FOREIGN KEY(tenant_id,property_id,batch_id,rewash_id) REFERENCES linen_rewashes(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,asset_id) REFERENCES linen_batch_assets(tenant_id,property_id,batch_id,asset_id),
 FOREIGN KEY(tenant_id,property_id,batch_id,lot_id) REFERENCES linen_quality_lots(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,return_id) REFERENCES linen_rewash_returns(tenant_id,property_id,batch_id,id),
 CHECK((receipt_status='OUT' AND return_id IS NULL) OR (receipt_status<>'OUT' AND return_id IS NOT NULL))
);
CREATE INDEX linen_serial_rewash_source ON linen_serial_rewash_assets(batch_id,asset_id,return_id);
CREATE UNIQUE INDEX linen_serial_rewash_open ON linen_serial_rewash_assets(tenant_id,property_id,asset_id) WHERE receipt_status='OUT';
ALTER TABLE linen_batch_assets ADD COLUMN current_quality_lot_id uuid;
ALTER TABLE linen_batch_assets ADD COLUMN active_rewash_id uuid;
ALTER TABLE linen_batch_assets ADD COLUMN rewash_release_return_id uuid;
ALTER TABLE linen_batch_assets ADD FOREIGN KEY(tenant_id,property_id,batch_id,current_quality_lot_id) REFERENCES linen_quality_lots(tenant_id,property_id,batch_id,id);
ALTER TABLE linen_batch_assets ADD FOREIGN KEY(tenant_id,property_id,batch_id,active_rewash_id) REFERENCES linen_rewashes(tenant_id,property_id,batch_id,id);
ALTER TABLE linen_batch_assets ADD FOREIGN KEY(tenant_id,property_id,batch_id,rewash_release_return_id) REFERENCES linen_rewash_returns(tenant_id,property_id,batch_id,id);
ALTER TABLE linen_batch_assets ADD CHECK(quality_release_id IS NULL OR rewash_release_return_id IS NULL);
DROP TRIGGER linen_serial_fact_immutable ON linen_batch_assets;
UPDATE linen_batch_assets SET current_quality_lot_id=return_id WHERE receipt_status='HELD' AND quality_release_id IS NULL;
SET CONSTRAINTS ALL IMMEDIATE;
SET CONSTRAINTS ALL DEFERRED;
DROP INDEX linen_asset_custody_open;
CREATE UNIQUE INDEX linen_asset_custody_open ON linen_batch_assets(tenant_id,property_id,asset_id)
 WHERE receipt_status='OUT' OR (receipt_status='HELD' AND quality_release_id IS NULL AND rewash_release_return_id IS NULL);

CREATE FUNCTION linen_serial_source_matches(bid uuid,aid uuid,lid uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
 SELECT EXISTS(SELECT 1 FROM linen_quality_lots q JOIN linen_batch_assets c ON c.batch_id=q.batch_id AND c.asset_id=aid
 WHERE q.id=lid AND q.batch_id=bid AND c.receipt_status='HELD' AND
 (q.source_return_id=c.return_id OR EXISTS(SELECT 1 FROM linen_serial_rewash_assets s
  WHERE s.batch_id=bid AND s.asset_id=aid AND s.return_id=q.source_rewash_return_id AND s.receipt_status='HELD')));
$$;
CREATE FUNCTION linen_quality_serial_quantity(qid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT (SELECT count(*) FROM linen_batch_assets c WHERE c.return_id=q.source_return_id AND c.receipt_status='HELD')
 + (SELECT count(*) FROM linen_serial_rewash_assets s WHERE s.return_id=q.source_rewash_return_id AND s.receipt_status='HELD')
 FROM linen_quality_lots q WHERE q.id=qid;
$$;
CREATE OR REPLACE FUNCTION linen_quality_quantity_available(qid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT q.quantity-linen_quality_serial_quantity(q.id)
 - COALESCE((SELECT sum(r.quantity) FROM linen_rewashes r WHERE r.lot_id=q.id AND r.identification_mode='QUANTITY'),0)
 - COALESCE((SELECT sum(r.quantity) FROM linen_quality_releases r WHERE r.lot_id=q.id AND r.status IN ('REVIEW','APPROVED')
       AND NOT EXISTS(SELECT 1 FROM linen_serial_quality_releases s WHERE s.release_id=r.id)),0)
 - COALESCE((SELECT sum(d.quantity) FROM linen_disposals d WHERE d.lot_id=q.id AND d.status IN ('REVIEW','APPROVED','DISPOSED')),0)
 FROM linen_quality_lots q WHERE q.id=qid;
$$;

CREATE OR REPLACE FUNCTION preserve_linen_serial_fact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Serial custody facts cannot be deleted'; END IF;
 IF (NEW.tenant_id,NEW.property_id,NEW.batch_id,NEW.asset_id,NEW.asset_code,NEW.uid,NEW.tag_version,NEW.asset_version)
 IS DISTINCT FROM (OLD.tenant_id,OLD.property_id,OLD.batch_id,OLD.asset_id,OLD.asset_code,OLD.uid,OLD.tag_version,OLD.asset_version)
 THEN RAISE EXCEPTION 'Original serial dispatch facts are immutable'; END IF;
 IF OLD.receipt_status='OUT' AND NEW.receipt_status IN ('ACCEPTED','HELD') AND NEW.quality_release_id IS NULL
    AND NEW.rewash_release_return_id IS NULL AND NEW.active_rewash_id IS NULL THEN
  NEW.current_quality_lot_id:=CASE WHEN NEW.receipt_status='HELD' THEN NEW.return_id ELSE NULL END;RETURN NEW;
 END IF;
 IF OLD.receipt_status<>'HELD' OR NEW.receipt_status<>'HELD' OR NEW.return_id IS DISTINCT FROM OLD.return_id
    OR OLD.quality_release_id IS NOT NULL OR OLD.rewash_release_return_id IS NOT NULL
 THEN RAISE EXCEPTION 'Original serial receipt and final release are immutable'; END IF;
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
CREATE TRIGGER linen_serial_fact_immutable BEFORE UPDATE OR DELETE ON linen_batch_assets FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_fact();

CREATE OR REPLACE FUNCTION check_linen_serial_quality() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE bid uuid;
BEGIN
 bid:=NEW.batch_id;
 IF EXISTS(SELECT 1 FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id
   JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id JOIN linen_quality_lots q ON q.id=s.lot_id
   JOIN linen_returns original ON original.id=c.return_id
   WHERE s.batch_id=bid AND (r.batch_id<>s.batch_id OR r.lot_id<>s.lot_id OR r.quantity<>1
    OR NOT linen_serial_source_matches(s.batch_id,s.asset_id,s.lot_id)
    OR (r.status='APPROVED' AND (c.quality_release_id IS DISTINCT FROM r.id OR r.decided_by=q.receiver_id OR r.decided_by=original.received_by OR r.decided_by=r.requested_by))
    OR (r.status='REVIEW' AND (c.quality_release_id IS NOT NULL OR c.rewash_release_return_id IS NOT NULL OR c.active_rewash_id IS NOT NULL OR c.current_quality_lot_id IS DISTINCT FROM s.lot_id))
    OR (r.status='CANCELLED' AND c.quality_release_id=r.id)))
 OR EXISTS(SELECT 1 FROM linen_batch_assets c WHERE c.batch_id=bid AND c.quality_release_id IS NOT NULL AND NOT EXISTS(
   SELECT 1 FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id
   WHERE s.batch_id=c.batch_id AND s.asset_id=c.asset_id AND r.id=c.quality_release_id AND r.status='APPROVED'))
 OR EXISTS(SELECT 1 FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id
   WHERE s.batch_id=bid AND r.status IN ('REVIEW','APPROVED') GROUP BY s.asset_id HAVING count(*)>1)
 THEN RAISE EXCEPTION 'Serial quality release must match current held source and independent decision'; END IF;
 RETURN NULL;
END; $$;

CREATE FUNCTION preserve_linen_serial_rewash() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_TABLE_NAME='linen_serial_rewash_assets' THEN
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
CREATE TRIGGER linen_serial_rewash_member_immutable BEFORE UPDATE OR DELETE ON linen_serial_rewash_assets FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_rewash();
CREATE TRIGGER linen_serial_rewash_dispatch_immutable BEFORE UPDATE OR DELETE ON linen_rewashes FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_rewash();
CREATE TRIGGER linen_serial_rewash_receipt_immutable BEFORE UPDATE OR DELETE ON linen_rewash_returns FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_rewash();

-- Reused by deferred constraints and isolated restore verification.
CREATE FUNCTION linen_serial_rewash_problems(bid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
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
   (c.receipt_status='HELD' AND ((c.quality_release_id IS NOT NULL OR c.rewash_release_return_id IS NOT NULL) AND (c.current_quality_lot_id IS NOT NULL OR c.active_rewash_id IS NOT NULL))) OR
   (c.rewash_release_return_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM linen_serial_rewash_assets s WHERE s.batch_id=bid AND s.asset_id=c.asset_id AND s.return_id=c.rewash_release_return_id AND s.receipt_status='ACCEPTED')) OR
   (c.receipt_status='HELD' AND c.quality_release_id IS NULL AND c.rewash_release_return_id IS NULL AND
    (c.current_quality_lot_id IS NULL OR NOT linen_serial_source_matches(bid,c.asset_id,c.current_quality_lot_id) OR
     (c.active_rewash_id IS NULL AND EXISTS(SELECT 1 FROM linen_serial_rewash_assets s WHERE s.lot_id=c.current_quality_lot_id AND s.asset_id=c.asset_id)) OR
     (c.active_rewash_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM linen_serial_rewash_assets s WHERE s.rewash_id=c.active_rewash_id AND s.asset_id=c.asset_id AND s.receipt_status='OUT'))))));
$$;
CREATE FUNCTION check_linen_serial_rewash() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF linen_serial_rewash_problems(NEW.batch_id)>0 THEN RAISE EXCEPTION 'Serial rewash list, source, receipt totals or custody state do not match'; END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_serial_rewash_members AFTER INSERT OR UPDATE ON linen_serial_rewash_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_rewash();
CREATE CONSTRAINT TRIGGER linen_serial_rewash_batches AFTER INSERT OR UPDATE ON linen_rewashes DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_rewash();
CREATE CONSTRAINT TRIGGER linen_serial_rewash_returns AFTER INSERT OR UPDATE ON linen_rewash_returns DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_rewash();
CREATE CONSTRAINT TRIGGER linen_serial_rewash_custody AFTER INSERT OR UPDATE ON linen_batch_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_rewash();
