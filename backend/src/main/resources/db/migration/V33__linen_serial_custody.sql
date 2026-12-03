ALTER TABLE linen_batches ADD COLUMN identification_mode text NOT NULL DEFAULT 'QUANTITY'
 CHECK(identification_mode IN ('QUANTITY','SERIALIZED','MIXED'));
ALTER TABLE linen_batches ADD COLUMN tracked_quantity integer NOT NULL DEFAULT 0 CHECK(tracked_quantity BETWEEN 0 AND 100);
ALTER TABLE linen_batches ADD COLUMN untagged_quantity integer;
UPDATE linen_batches SET untagged_quantity=sent_quantity;
ALTER TABLE linen_batches ALTER COLUMN untagged_quantity SET NOT NULL;
ALTER TABLE linen_batches ADD CHECK(untagged_quantity>=0 AND sent_quantity::bigint=tracked_quantity::bigint+untagged_quantity);
ALTER TABLE linen_batches ADD CHECK((identification_mode='QUANTITY' AND tracked_quantity=0) OR
 (identification_mode='SERIALIZED' AND tracked_quantity>0 AND untagged_quantity=0) OR
 (identification_mode='MIXED' AND tracked_quantity>0 AND untagged_quantity>0));

ALTER TABLE linen_returns ADD COLUMN tracked_accepted integer NOT NULL DEFAULT 0 CHECK(tracked_accepted>=0);
ALTER TABLE linen_returns ADD COLUMN tracked_held integer NOT NULL DEFAULT 0 CHECK(tracked_held>=0);
ALTER TABLE linen_returns ADD COLUMN untagged_accepted integer;
ALTER TABLE linen_returns ADD COLUMN untagged_held integer;
UPDATE linen_returns SET untagged_accepted=accepted_quantity,untagged_held=held_quantity;
ALTER TABLE linen_returns ALTER COLUMN untagged_accepted SET NOT NULL;
ALTER TABLE linen_returns ALTER COLUMN untagged_held SET NOT NULL;
ALTER TABLE linen_returns ADD CHECK(untagged_accepted>=0 AND untagged_held>=0 AND
 accepted_quantity::bigint=tracked_accepted::bigint+untagged_accepted AND held_quantity::bigint=tracked_held::bigint+untagged_held);
ALTER TABLE linen_returns ADD CONSTRAINT linen_return_serial_reference UNIQUE(tenant_id,property_id,batch_id,id);

-- Existing quantity writers keep their original contract; composition is derived for legacy inserts.
CREATE FUNCTION fill_linen_quantity_composition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_TABLE_NAME='linen_batches' THEN
  IF NEW.identification_mode='QUANTITY' THEN NEW.untagged_quantity:=NEW.sent_quantity; END IF;
 ELSE
  IF NOT EXISTS(SELECT 1 FROM linen_batches WHERE id=NEW.batch_id AND identification_mode<>'QUANTITY') THEN
   NEW.untagged_accepted:=NEW.accepted_quantity;NEW.untagged_held:=NEW.held_quantity;
  END IF;
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_batch_composition BEFORE INSERT ON linen_batches FOR EACH ROW EXECUTE FUNCTION fill_linen_quantity_composition();
CREATE TRIGGER linen_return_composition BEFORE INSERT ON linen_returns FOR EACH ROW EXECUTE FUNCTION fill_linen_quantity_composition();

CREATE TABLE linen_batch_assets (
 tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,asset_id uuid NOT NULL,
 asset_code text NOT NULL,uid text NOT NULL,tag_version integer NOT NULL CHECK(tag_version>=0),asset_version integer NOT NULL CHECK(asset_version>=0),
 receipt_status text NOT NULL DEFAULT 'OUT' CHECK(receipt_status IN ('OUT','ACCEPTED','HELD')),
 return_id uuid,PRIMARY KEY(batch_id,asset_id),
 FOREIGN KEY(tenant_id,property_id,batch_id) REFERENCES linen_batches(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,asset_id) REFERENCES linen_assets(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,return_id) REFERENCES linen_returns(tenant_id,property_id,batch_id,id),
 CHECK((receipt_status='OUT' AND return_id IS NULL) OR (receipt_status<>'OUT' AND return_id IS NOT NULL))
);
CREATE UNIQUE INDEX linen_asset_custody_open ON linen_batch_assets(tenant_id,property_id,asset_id) WHERE receipt_status IN ('OUT','HELD');
CREATE FUNCTION preserve_linen_serial_fact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Serial custody facts cannot be deleted'; END IF;
 IF (NEW.tenant_id,NEW.property_id,NEW.batch_id,NEW.asset_id,NEW.asset_code,NEW.uid,NEW.tag_version,NEW.asset_version)
 IS DISTINCT FROM (OLD.tenant_id,OLD.property_id,OLD.batch_id,OLD.asset_id,OLD.asset_code,OLD.uid,OLD.tag_version,OLD.asset_version)
 OR OLD.receipt_status<>'OUT' OR NEW.receipt_status='OUT' THEN RAISE EXCEPTION 'Original serial dispatch and receipt facts are immutable'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_serial_fact_immutable BEFORE UPDATE OR DELETE ON linen_batch_assets FOR EACH ROW EXECUTE FUNCTION preserve_linen_serial_fact();

CREATE FUNCTION check_linen_serial_totals() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE bid uuid;b linen_batches%ROWTYPE;r linen_returns%ROWTYPE;
BEGIN
 IF TG_TABLE_NAME='linen_batches' THEN bid:=NEW.id; ELSE bid:=NEW.batch_id; END IF;
 SELECT * INTO b FROM linen_batches WHERE id=bid;
 IF b.tracked_quantity<>(SELECT count(*) FROM linen_batch_assets WHERE batch_id=bid) THEN RAISE EXCEPTION 'Serial dispatch count does not match its list'; END IF;
 IF b.identification_mode='QUANTITY' THEN RETURN NULL; END IF;
 FOR r IN SELECT * FROM linen_returns WHERE batch_id=bid LOOP
  IF r.tracked_accepted<>(SELECT count(*) FROM linen_batch_assets WHERE batch_id=bid AND return_id=r.id AND receipt_status='ACCEPTED') OR
     r.tracked_held<>(SELECT count(*) FROM linen_batch_assets WHERE batch_id=bid AND return_id=r.id AND receipt_status='HELD') THEN
   RAISE EXCEPTION 'Serial receipt count does not match its list';
  END IF;
 END LOOP;
 IF b.identification_mode<>'QUANTITY' AND (
  b.accepted_quantity<>(SELECT coalesce(sum(accepted_quantity),0) FROM linen_returns WHERE batch_id=bid) OR
  b.held_quantity<>(SELECT coalesce(sum(held_quantity),0) FROM linen_returns WHERE batch_id=bid) OR
  b.untagged_quantity<(SELECT coalesce(sum(untagged_accepted::bigint+untagged_held),0) FROM linen_returns WHERE batch_id=bid)) THEN
  RAISE EXCEPTION 'Serial/mixed receipt quantity exceeds its original components';
 END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_serial_batch_totals AFTER INSERT OR UPDATE ON linen_batches DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_totals();
CREATE CONSTRAINT TRIGGER linen_serial_return_totals AFTER INSERT OR UPDATE ON linen_returns DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_totals();
CREATE CONSTRAINT TRIGGER linen_serial_member_totals AFTER INSERT OR UPDATE ON linen_batch_assets DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_serial_totals();
