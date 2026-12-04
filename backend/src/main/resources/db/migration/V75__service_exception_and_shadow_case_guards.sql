CREATE FUNCTION validate_cleaning_service_exception() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE task tasks; job cleaning_jobs;
BEGIN
 SELECT * INTO task FROM tasks WHERE id=NEW.task_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id;
 SELECT * INTO job FROM cleaning_jobs WHERE task_id=NEW.task_id;
 IF task.id IS NULL OR task.category<>'CLEANING' OR job.task_id IS NULL THEN RAISE EXCEPTION 'Service exception must reference cleaning work'; END IF;
 IF TG_OP='INSERT' THEN
  IF NOT job.active OR task.status NOT IN ('IN_PROGRESS','REWORK','WAITING') OR job.round_number<>NEW.round_number
   OR NEW.followup_at<=now() OR NEW.followup_at>now()+interval '24 hours' OR NEW.escalation_at>now()+interval '48 hours'
  THEN RAISE EXCEPTION 'Service exception scope or contact deadline differs'; END IF;
  IF (SELECT count(*) FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id
   AND m.user_id IN (NEW.responsible_id,NEW.escalation_id) AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('SUPERVISOR','MANAGER','HQ'))<>2
  THEN RAISE EXCEPTION 'Contact and escalation need two current local management roles'; END IF;
 ELSE
  IF NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id
   AND m.user_id=NEW.resolved_by AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('SUPERVISOR','MANAGER','HQ'))
  THEN RAISE EXCEPTION 'Service exception resolution needs current local management'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER service_exception_scope BEFORE INSERT OR UPDATE ON cleaning_service_exceptions FOR EACH ROW EXECUTE FUNCTION validate_cleaning_service_exception();

CREATE FUNCTION validate_shadow_material_case() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE original_quantity numeric; verified numeric;
BEGIN
 IF NEW.kind='RETURN_FACT' THEN
  SELECT quantity INTO original_quantity FROM stock_movements WHERE id=NEW.source_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id AND kind='RETURN';
  SELECT COALESCE(sum(quantity),0) INTO verified FROM material_correction_cases WHERE property_id=NEW.property_id AND kind='RETURN_FACT' AND source_id=NEW.source_id AND status='VERIFIED' AND id<>NEW.id;
  IF original_quantity IS NULL OR (TG_OP='INSERT' OR NEW.status='VERIFIED') AND NEW.quantity+verified>original_quantity THEN RAISE EXCEPTION 'Original return fact or cumulative correction quantity differs'; END IF;
 ELSE
  IF NOT EXISTS(SELECT 1 FROM cleaning_supply_items WHERE id=NEW.source_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id) OR NEW.quantity<>trunc(NEW.quantity)
  THEN RAISE EXCEPTION 'Omitted placement needs original plan item and whole quantity'; END IF;
 END IF;
 IF NEW.status IN ('VERIFIED','REJECTED') AND NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id AND m.user_id=NEW.decided_by AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))
 THEN RAISE EXCEPTION 'Independent shadow case decision needs current owner or HQ'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER material_shadow_scope BEFORE INSERT OR UPDATE ON material_correction_cases FOR EACH ROW EXECUTE FUNCTION validate_shadow_material_case();
