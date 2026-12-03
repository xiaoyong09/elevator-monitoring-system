ALTER TABLE linen_batch_assets ADD CONSTRAINT linen_serial_member_scope UNIQUE(tenant_id,property_id,batch_id,asset_id);
ALTER TABLE linen_batch_assets ADD COLUMN quality_release_id uuid;
ALTER TABLE linen_batch_assets ADD FOREIGN KEY(tenant_id,property_id,quality_release_id) REFERENCES linen_quality_releases(tenant_id,property_id,id);
ALTER TABLE linen_batch_assets ADD CHECK(quality_release_id IS NULL OR receipt_status='HELD');
CREATE TABLE linen_serial_quality_releases (
 release_id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,asset_id uuid NOT NULL,
 lot_id uuid NOT NULL,asset_version integer NOT NULL CHECK(asset_version>=0),
 FOREIGN KEY(tenant_id,property_id,release_id) REFERENCES linen_quality_releases(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,asset_id) REFERENCES linen_batch_assets(tenant_id,property_id,batch_id,asset_id),
 FOREIGN KEY(tenant_id,property_id,batch_id,lot_id) REFERENCES linen_quality_lots(tenant_id,property_id,batch_id,id)
);
CREATE INDEX linen_serial_quality_member ON linen_serial_quality_releases(batch_id,asset_id);
DROP INDEX linen_asset_custody_open;
CREATE UNIQUE INDEX linen_asset_custody_open ON linen_batch_assets(tenant_id,property_id,asset_id)
 WHERE receipt_status='OUT' OR (receipt_status='HELD' AND quality_release_id IS NULL);

-- Quantity operations can only allocate the untagged share of an original receipt.
-- Negative values identify ambiguous legacy allocations; they are never reassigned to a serial item.
CREATE FUNCTION linen_quality_quantity_available(qid uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT q.quantity
 - (SELECT count(*) FROM linen_batch_assets c WHERE c.batch_id=q.batch_id AND c.return_id=q.source_return_id AND c.receipt_status='HELD')
 - COALESCE((SELECT sum(r.quantity) FROM linen_rewashes r WHERE r.lot_id=q.id),0)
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
 IF OLD.receipt_status='OUT' AND NEW.receipt_status IN ('ACCEPTED','HELD') AND NEW.quality_release_id IS NULL THEN RETURN NEW; END IF;
 IF OLD.receipt_status='HELD' AND OLD.quality_release_id IS NULL AND NEW.receipt_status='HELD'
    AND NEW.return_id=OLD.return_id AND NEW.quality_release_id IS NOT NULL THEN RETURN NEW; END IF;
 RAISE EXCEPTION 'Original serial receipt facts are immutable; only controlled quality release is allowed';
END; $$;

CREATE FUNCTION preserve_linen_serial_quality() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_TABLE_NAME='linen_serial_quality_releases' THEN RAISE EXCEPTION 'Serial quality identity is immutable'; END IF;
 IF EXISTS(SELECT 1 FROM linen_serial_quality_releases WHERE release_id=OLD.id) THEN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Serial quality decisions cannot be deleted'; END IF;
  IF OLD.status<>'REVIEW' OR NEW.status NOT IN ('APPROVED','CANCELLED') OR NEW.version<>OLD.version+1 OR
   (NEW.id,NEW.tenant_id,NEW.property_id,NEW.batch_id,NEW.lot_id,NEW.quantity,NEW.note,NEW.requested_by,NEW.requested_at)
   IS DISTINCT FROM (OLD.id,OLD.tenant_id,OLD.property_id,OLD.batch_id,OLD.lot_id,OLD.quantity,OLD.note,OLD.requested_by,OLD.requested_at)
  THEN RAISE EXCEPTION 'Serial quality source and final decision are immutable'; END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_serial_quality_identity BEFORE UPDATE OR DELETE ON linen_serial_quality_releases FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_quality();
CREATE TRIGGER linen_serial_quality_decision BEFORE UPDATE OR DELETE ON linen_quality_releases FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_quality();

CREATE FUNCTION check_linen_serial_quality() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE bid uuid;
BEGIN
 bid:=NEW.batch_id;
 IF EXISTS(SELECT 1 FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id
   JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id JOIN linen_quality_lots q ON q.id=s.lot_id
   WHERE s.batch_id=bid AND (r.batch_id<>s.batch_id OR r.lot_id<>s.lot_id OR r.quantity<>1 OR c.receipt_status<>'HELD'
    OR c.return_id IS DISTINCT FROM q.source_return_id
    OR (r.status='APPROVED' AND (c.quality_release_id IS DISTINCT FROM r.id OR r.decided_by=q.receiver_id OR r.decided_by=r.requested_by))
    OR (r.status='REVIEW' AND c.quality_release_id IS NOT NULL)
    OR (r.status='CANCELLED' AND c.quality_release_id=r.id)))
 OR EXISTS(SELECT 1 FROM linen_batch_assets c WHERE c.batch_id=bid AND c.quality_release_id IS NOT NULL AND NOT EXISTS(
   SELECT 1 FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id
   WHERE s.batch_id=c.batch_id AND s.asset_id=c.asset_id AND r.id=c.quality_release_id AND r.status='APPROVED'))
 OR EXISTS(SELECT 1 FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id
   WHERE s.batch_id=bid AND r.status IN ('REVIEW','APPROVED') GROUP BY s.asset_id HAVING count(*)>1)
 THEN RAISE EXCEPTION 'Serial quality release must match original held item and independent decision'; END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_serial_quality_binding AFTER INSERT ON linen_serial_quality_releases DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_quality();
CREATE CONSTRAINT TRIGGER linen_serial_quality_result AFTER INSERT OR UPDATE ON linen_quality_releases DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_quality();
CREATE CONSTRAINT TRIGGER linen_serial_quality_custody AFTER INSERT OR UPDATE ON linen_batch_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_quality();

CREATE FUNCTION check_linen_quality_pool() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF linen_quality_quantity_available(NEW.lot_id)<0 THEN RAISE EXCEPTION 'Quantity allocations exceed untagged quality share; legacy identity needs reconciliation'; END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_quality_release_pool AFTER INSERT ON linen_quality_releases DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_quality_pool();
CREATE CONSTRAINT TRIGGER linen_quality_rewash_pool AFTER INSERT ON linen_rewashes DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_quality_pool();
CREATE CONSTRAINT TRIGGER linen_quality_disposal_pool AFTER INSERT ON linen_disposals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_quality_pool();
