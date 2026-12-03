CREATE TABLE group_reference_prices (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,anchor_property_id uuid NOT NULL,
 code varchar(60) NOT NULL,name varchar(150) NOT NULL,definition varchar(2000) NOT NULL CHECK(length(trim(definition))>0),
 unit varchar(20) NOT NULL CHECK(length(trim(unit))>0),unit_price numeric(16,4) NOT NULL CHECK(unit_price>=0),
 basis text NOT NULL DEFAULT 'CNY_TAX_INCLUSIVE_EX_FREIGHT_PER_BASE_UNIT' CHECK(basis='CNY_TAX_INCLUSIVE_EX_FREIGHT_PER_BASE_UNIT'),
 source_reference varchar(1000) NOT NULL CHECK(length(trim(source_reference))>0),request_note varchar(2000) NOT NULL CHECK(length(trim(request_note))>0),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED','RETIRED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note varchar(2000),retired_by uuid,retired_at timestamptz,retirement_note varchar(2000),
 CHECK((status='REVIEW' AND version=0 AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR
       (status IN ('APPROVED','REJECTED','CANCELLED','RETIRED') AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED','RETIRED') OR decided_by<>requested_by),
 CHECK(status<>'CANCELLED' OR decided_by=requested_by),
 CHECK(status NOT IN ('APPROVED','REJECTED','CANCELLED') OR version=1),
 CHECK((status='RETIRED' AND version=2 AND retired_by IS NOT NULL AND retired_by<>requested_by AND retired_at IS NOT NULL AND retirement_note IS NOT NULL AND length(trim(retirement_note))>0) OR
       (status<>'RETIRED' AND retired_by IS NULL AND retired_at IS NULL AND retirement_note IS NULL)),
 UNIQUE(tenant_id,id),UNIQUE(tenant_id,id,status),
 FOREIGN KEY(tenant_id,anchor_property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,retired_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX group_reference_price_code_current ON group_reference_prices(tenant_id,code) WHERE status IN ('REVIEW','APPROVED');
CREATE TABLE group_reference_price_items (
 tenant_id uuid NOT NULL,price_id uuid NOT NULL,property_id uuid NOT NULL,item_id uuid NOT NULL,
 status text NOT NULL DEFAULT 'REVIEW',item_snapshot jsonb NOT NULL,
 PRIMARY KEY(price_id,item_id),
 FOREIGN KEY(tenant_id,price_id,status) REFERENCES group_reference_prices(tenant_id,id,status) ON UPDATE CASCADE,
 FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES items(tenant_id,property_id,id),
 CHECK(item_snapshot->>'id'=item_id::text AND item_snapshot->>'propertyId'=property_id::text)
);
CREATE UNIQUE INDEX group_reference_price_item_current ON group_reference_price_items(tenant_id,item_id) WHERE status IN ('REVIEW','APPROVED');
CREATE INDEX group_reference_price_local ON group_reference_price_items(tenant_id,property_id,status);
CREATE FUNCTION preserve_group_reference_price() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Group price history cannot be deleted'; END IF;
 IF (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','retired_by','retired_at','retirement_note']) IS DISTINCT FROM
    (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','retired_by','retired_at','retirement_note']) THEN
   RAISE EXCEPTION 'Original group price evidence cannot be overwritten';
 END IF;
 IF NOT ((OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') AND NEW.version=1) OR
   (OLD.status='APPROVED' AND NEW.status='RETIRED' AND NEW.version=2 AND NEW.decided_by=OLD.decided_by AND NEW.decided_at=OLD.decided_at AND NEW.decision_note=OLD.decision_note)) THEN
   RAISE EXCEPTION 'Invalid group price transition';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER group_reference_price_preserve BEFORE UPDATE OR DELETE ON group_reference_prices FOR EACH ROW EXECUTE FUNCTION preserve_group_reference_price();
CREATE FUNCTION preserve_group_reference_price_item() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p group_reference_prices%ROWTYPE;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Group price item history cannot be deleted'; END IF;
 IF TG_OP='UPDATE' THEN
   IF (to_jsonb(NEW)-'status') IS DISTINCT FROM (to_jsonb(OLD)-'status') OR NEW.status=OLD.status THEN
     RAISE EXCEPTION 'Group price member snapshot is immutable';
   END IF;
 ELSE
   SELECT * INTO p FROM group_reference_prices WHERE tenant_id=NEW.tenant_id AND id=NEW.price_id;
   IF p.status IS DISTINCT FROM 'REVIEW' OR NEW.status<>'REVIEW' OR NEW.item_snapshot->>'unit' IS DISTINCT FROM p.unit THEN
     RAISE EXCEPTION 'Members must be proposed with the same base unit';
   END IF;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER group_reference_price_item_preserve BEFORE INSERT OR UPDATE OR DELETE ON group_reference_price_items FOR EACH ROW EXECUTE FUNCTION preserve_group_reference_price_item();
