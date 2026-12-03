ALTER TABLE material_reconciliations ADD COLUMN source_report_id uuid;
ALTER TABLE material_reconciliations ADD CONSTRAINT material_recheck_source FOREIGN KEY(tenant_id,property_id,source_report_id) REFERENCES material_reconciliations(tenant_id,property_id,id);
CREATE INDEX material_recheck_history ON material_reconciliations(source_report_id) WHERE source_report_id IS NOT NULL;
CREATE FUNCTION protect_material_recheck() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE original material_reconciliations;
BEGIN
 IF TG_OP='UPDATE' AND NEW.source_report_id IS DISTINCT FROM OLD.source_report_id THEN RAISE EXCEPTION 'Original recheck reference is fixed'; END IF;
 IF NEW.source_report_id IS NOT NULL THEN
  SELECT * INTO original FROM material_reconciliations WHERE id=NEW.source_report_id;
  IF original.id IS NULL OR original.id=NEW.id OR original.status<>'APPROVED' OR original.cart_id<>NEW.cart_id
   OR original.tenant_id<>NEW.tenant_id OR original.property_id<>NEW.property_id
   OR NEW.source_content::jsonb->'recheckOf'->>'id' IS DISTINCT FROM original.id::text
   OR NEW.source_content::jsonb->'recheckOf'->>'sourceSha256' IS DISTINCT FROM original.source_sha256
  THEN RAISE EXCEPTION 'Recheck must retain exact original approved cart source'; END IF;
  IF NEW.status IN ('APPROVED','REJECTED') AND NEW.decided_by IN (original.submitted_by,original.decided_by)
  THEN RAISE EXCEPTION 'Original counter and approver cannot independently decide their recheck'; END IF;
 ELSIF NEW.source_content::jsonb ? 'recheckOf' THEN RAISE EXCEPTION 'Recheck evidence needs original report reference';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER material_recheck_frozen BEFORE INSERT OR UPDATE ON material_reconciliations FOR EACH ROW EXECUTE FUNCTION protect_material_recheck();
