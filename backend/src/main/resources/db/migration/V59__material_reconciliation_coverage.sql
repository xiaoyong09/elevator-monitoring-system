-- Coverage uses identities, not transaction-start timestamps, so late commits cannot disappear.
CREATE TABLE material_reconciliation_coverage (
 tenant_id uuid NOT NULL,property_id uuid NOT NULL,cart_id uuid NOT NULL,report_id uuid NOT NULL,movement_id uuid NOT NULL,
 PRIMARY KEY(cart_id,movement_id),
 FOREIGN KEY(tenant_id,property_id,report_id) REFERENCES material_reconciliations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,cart_id) REFERENCES locations(tenant_id,property_id,id)
);
INSERT INTO material_reconciliation_coverage(tenant_id,property_id,cart_id,report_id,movement_id)
 SELECT DISTINCT ON(r.cart_id,m.id) r.tenant_id,r.property_id,r.cart_id,r.id,m.id FROM material_reconciliations r
 CROSS JOIN LATERAL jsonb_array_elements(r.source_content::jsonb->'movements') saved JOIN stock_movements m ON m.id=(saved->>'id')::uuid
 WHERE r.status='APPROVED' ORDER BY r.cart_id,m.id,r.decided_at,r.id;
INSERT INTO material_reconciliation_coverage(tenant_id,property_id,cart_id,report_id,movement_id)
 SELECT r.tenant_id,r.property_id,r.cart_id,r.id,m.id FROM material_reconciliations r
 CROSS JOIN LATERAL jsonb_array_elements(r.count_results||r.return_results) saved JOIN stock_movements m ON m.id::text=saved->>'movementId'
 WHERE r.status='APPROVED' ON CONFLICT DO NOTHING;
CREATE FUNCTION protect_material_reconciliation_coverage() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Reconciliation coverage is retained'; END IF;
 IF NOT EXISTS(SELECT 1 FROM material_reconciliations r WHERE r.id=NEW.report_id AND r.cart_id=NEW.cart_id
  AND r.tenant_id=NEW.tenant_id AND r.property_id=NEW.property_id AND r.status='APPROVED'
  AND r.xmin::text=pg_current_xact_id()::text AND
  (EXISTS(SELECT 1 FROM jsonb_array_elements(r.source_content::jsonb->'movements') e WHERE e->>'id'=NEW.movement_id::text)
  OR EXISTS(SELECT 1 FROM jsonb_array_elements(r.count_results||r.return_results) e WHERE e->>'movementId'=NEW.movement_id::text)))
 THEN RAISE EXCEPTION 'Coverage requires exact newly approved original source or posted fact'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER material_reconciliation_coverage_frozen BEFORE INSERT OR UPDATE OR DELETE ON material_reconciliation_coverage FOR EACH ROW EXECUTE FUNCTION protect_material_reconciliation_coverage();
CREATE FUNCTION protect_material_covered_stock() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM material_reconciliation_coverage WHERE movement_id=OLD.id) THEN RAISE EXCEPTION 'Reconciled original stock fact is retained'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END;
$$;
CREATE TRIGGER material_reconciled_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_material_covered_stock();
