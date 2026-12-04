CREATE FUNCTION guard_return_posting_source_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c material_correction_cases; original stock_movements; source jsonb;
BEGIN
 SELECT * INTO c FROM material_correction_cases WHERE id=NEW.case_id;
 SELECT * INTO original FROM stock_movements WHERE id=c.source_id;
 source=NEW.source_content::jsonb;
 IF source->>'itemId' IS DISTINCT FROM original.item_id::text
  OR source->>'transferId' IS DISTINCT FROM original.source_movement_id::text
  OR source->>'debitLocationId' IS DISTINCT FROM original.to_location_id::text
  OR source->>'creditLocationId' IS DISTINCT FROM original.from_location_id::text
  OR source->>'unit' IS DISTINCT FROM c.source_content::jsonb->'original'->>'unit'
  OR (source->>'referencePrice')::numeric IS DISTINCT FROM original.reference_unit_price
 THEN RAISE EXCEPTION 'Posting source must retain original item, base unit, locations and price'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER return_posting_source_snapshot BEFORE INSERT OR UPDATE ON material_return_postings FOR EACH ROW EXECUTE FUNCTION guard_return_posting_source_snapshot();
CREATE FUNCTION guard_service_contact_reassignment() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE after_state jsonb;
BEGIN
 after_state=NEW.after_content::jsonb;
 IF NEW.action='REASSIGN' THEN
  IF (after_state->>'followupAt')::timestamptz<=now() OR (after_state->>'followupAt')::timestamptz>now()+interval '24 hours'
   OR (after_state->>'escalationAt')::timestamptz<=(after_state->>'followupAt')::timestamptz OR (after_state->>'escalationAt')::timestamptz>now()+interval '48 hours'
   OR (SELECT count(*) FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id
    AND m.user_id IN ((after_state->>'responsibleId')::uuid,(after_state->>'escalationId')::uuid) AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('SUPERVISOR','MANAGER','HQ'))<>2
  THEN RAISE EXCEPTION 'Service reassignment needs two valid management contacts and explicit future deadlines'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER service_contact_reassignment BEFORE INSERT ON cleaning_service_contacts FOR EACH ROW EXECUTE FUNCTION guard_service_contact_reassignment();
CREATE FUNCTION require_service_contact_audit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (SELECT count(*) FROM audit_events a WHERE a.object_id=NEW.id AND a.action='CLEANING_SERVICE_FOLLOWUP_RECORDED' AND a.actor_id=NEW.actor_id AND a.details->>'evidenceSha256'=NEW.evidence_sha256 AND a.details->>'doesNotResolve'='true')<>1
 THEN RAISE EXCEPTION 'Service followup needs its immutable audit evidence'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER service_contact_audit AFTER INSERT ON cleaning_service_contacts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_service_contact_audit();
