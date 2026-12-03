ALTER TABLE material_cart_custodies ADD CONSTRAINT material_custody_scope UNIQUE(tenant_id,property_id,cart_id);
CREATE TABLE material_reconciliations (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,cart_id uuid NOT NULL,submitted_by uuid NOT NULL,
 source_content text NOT NULL,source_sha256 text NOT NULL,counts jsonb NOT NULL,returns jsonb NOT NULL,
 note text NOT NULL CHECK(length(btrim(note)) BETWEEN 1 AND 2000),created_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED')),
 version integer NOT NULL DEFAULT 0,decided_by uuid,decided_at timestamptz,decision_note text,
 count_results jsonb NOT NULL DEFAULT '[]',return_results jsonb NOT NULL DEFAULT '[]',
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,cart_id) REFERENCES material_cart_custodies(tenant_id,property_id,cart_id),
 FOREIGN KEY(tenant_id,submitted_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK(jsonb_typeof(counts)='array' AND jsonb_array_length(counts) BETWEEN 1 AND 500),
 CHECK(jsonb_typeof(returns)='array' AND jsonb_array_length(returns)<=20),
 CHECK(jsonb_typeof(count_results)='array' AND jsonb_typeof(return_results)='array'),
 CHECK((status='REVIEW')=(decided_at IS NULL)),CHECK((decided_at IS NULL)=(decided_by IS NULL)),
 CHECK(status NOT IN ('APPROVED','REJECTED') OR submitted_by<>decided_by),
 CHECK((status='REVIEW' AND version=0) OR (status<>'REVIEW' AND version=1)),
 CHECK(status='APPROVED' OR (count_results='[]' AND return_results='[]'))
);
CREATE UNIQUE INDEX material_one_reconciliation_pending ON material_reconciliations(cart_id) WHERE status='REVIEW';
CREATE INDEX material_reconciliation_person ON material_reconciliations(property_id,submitted_by,created_at DESC);
CREATE FUNCTION protect_material_reconciliation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Cart reconciliation history is retained'; END IF;
 IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.cart_id,NEW.submitted_by,NEW.source_content,NEW.source_sha256,NEW.counts,NEW.returns,NEW.note,NEW.created_at)
 IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.cart_id,OLD.submitted_by,OLD.source_content,OLD.source_sha256,OLD.counts,OLD.returns,OLD.note,OLD.created_at)
 OR OLD.status<>'REVIEW' OR NEW.status='REVIEW' THEN RAISE EXCEPTION 'Cart reconciliation source and decision are frozen'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER material_reconciliation_frozen BEFORE UPDATE OR DELETE ON material_reconciliations FOR EACH ROW EXECUTE FUNCTION protect_material_reconciliation();
CREATE FUNCTION protect_material_reconciliation_fact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_TABLE_NAME='stock_counts' THEN
  IF EXISTS(SELECT 1 FROM material_reconciliations r CROSS JOIN LATERAL jsonb_array_elements(r.count_results) e WHERE e->>'countId'=OLD.id::text)
  THEN RAISE EXCEPTION 'Cart reconciliation count is retained'; END IF;
 ELSE
  IF EXISTS(SELECT 1 FROM material_reconciliations r CROSS JOIN LATERAL jsonb_array_elements(r.count_results||r.return_results) e WHERE e->>'movementId'=OLD.id::text)
  THEN RAISE EXCEPTION 'Cart reconciliation stock fact is retained'; END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END;
$$;
CREATE TRIGGER material_reconciliation_count_frozen BEFORE UPDATE OR DELETE ON stock_counts FOR EACH ROW EXECUTE FUNCTION protect_material_reconciliation_fact();
CREATE TRIGGER material_reconciliation_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_material_reconciliation_fact();
