CREATE FUNCTION guard_return_posting_current_role() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE actor uuid;
BEGIN
 actor=CASE WHEN TG_OP='INSERT' THEN NEW.requested_by ELSE NEW.decided_by END;
 IF NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id AND m.user_id=actor AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))
 THEN RAISE EXCEPTION 'Return posting requires current local owner or HQ authorization'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER return_posting_current_role BEFORE INSERT OR UPDATE ON material_return_postings FOR EACH ROW EXECUTE FUNCTION guard_return_posting_current_role();
