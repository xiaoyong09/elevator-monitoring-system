CREATE TABLE cleaning_service_routes (
 exception_id uuid PRIMARY KEY REFERENCES cleaning_service_exceptions(id),
 responsible_id uuid NOT NULL REFERENCES app_users(id),escalation_id uuid NOT NULL REFERENCES app_users(id),
 followup_at timestamptz NOT NULL,escalation_at timestamptz NOT NULL,version integer NOT NULL CHECK(version>=0),
 CHECK(responsible_id<>escalation_id),CHECK(followup_at<escalation_at)
);
CREATE TABLE cleaning_service_contacts (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,exception_id uuid NOT NULL REFERENCES cleaning_service_exceptions(id),
 route_version integer NOT NULL CHECK(route_version>0),action text NOT NULL CHECK(action IN ('CONTACT','REASSIGN')),
 outcome text NOT NULL CHECK(outcome IN ('NO_ANSWER','STILL_DECLINED','CONTACT_RECORDED','RESPONSIBILITY_CHANGED')),
 actual_at timestamptz NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),actor_id uuid NOT NULL,
 note text NOT NULL CHECK(length(btrim(note)) BETWEEN 1 AND 2000),
 before_content text NOT NULL,after_content text NOT NULL,evidence_sha256 text NOT NULL,
 UNIQUE(exception_id,route_version),FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id),
 CHECK(evidence_sha256=encode(sha256(convert_to(before_content||E'\n'||after_content,'UTF8')),'hex')),
 CHECK((action='REASSIGN')=(outcome='RESPONSIBILITY_CHANGED'))
);
CREATE INDEX service_contact_history ON cleaning_service_contacts(exception_id,route_version DESC);
CREATE VIEW cleaning_service_exception_current AS
 SELECT e.id,e.tenant_id,e.property_id,e.task_id,e.round_number,e.kind,e.reason,e.source_reference,
 COALESCE(r.followup_at,e.followup_at) AS followup_at,COALESCE(r.escalation_at,e.escalation_at) AS escalation_at,
 COALESCE(r.responsible_id,e.responsible_id) AS responsible_id,COALESCE(r.escalation_id,e.escalation_id) AS escalation_id,
 e.reported_by,e.created_at,e.status,e.version,e.resolved_by,e.resolved_at,e.resolution_note,
 e.followup_at AS original_followup_at,e.escalation_at AS original_escalation_at,e.responsible_id AS original_responsible_id,e.escalation_id AS original_escalation_id,
 COALESCE(r.version,0) AS route_version,
 EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=e.tenant_id AND m.property_id=e.property_id AND m.user_id=COALESCE(r.responsible_id,e.responsible_id) AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('SUPERVISOR','MANAGER','HQ')) AS responsible_available,
 EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=e.tenant_id AND m.property_id=e.property_id AND m.user_id=COALESCE(r.escalation_id,e.escalation_id) AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('SUPERVISOR','MANAGER','HQ')) AS escalation_available
 FROM cleaning_service_exceptions e LEFT JOIN cleaning_service_routes r ON r.exception_id=e.id;
CREATE FUNCTION freeze_cleaning_service_contact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Service contact and reassignment history is immutable';
END $$;
CREATE TRIGGER service_contact_frozen BEFORE UPDATE OR DELETE ON cleaning_service_contacts FOR EACH ROW EXECUTE FUNCTION freeze_cleaning_service_contact();
CREATE FUNCTION validate_cleaning_service_contact() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE e cleaning_service_exceptions; route cleaning_service_routes;
BEGIN
 SELECT * INTO e FROM cleaning_service_exceptions WHERE id=NEW.exception_id;
 SELECT * INTO route FROM cleaning_service_routes WHERE exception_id=NEW.exception_id;
 IF e.id IS NULL OR route.exception_id IS NULL OR e.tenant_id<>NEW.tenant_id OR e.property_id<>NEW.property_id OR e.status<>'OPEN'
  OR route.version<>NEW.route_version OR NEW.actual_at<e.created_at OR NEW.actual_at>now()
  OR (NEW.after_content::jsonb->>'routeVersion')::integer IS DISTINCT FROM NEW.route_version
  OR NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=e.tenant_id AND m.property_id=e.property_id AND m.user_id=NEW.actor_id AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('SUPERVISOR','MANAGER','HQ'))
 THEN RAISE EXCEPTION 'Service contact requires an open original exception and current management scope'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER service_contact_scope BEFORE INSERT ON cleaning_service_contacts FOR EACH ROW EXECUTE FUNCTION validate_cleaning_service_contact();
CREATE FUNCTION validate_cleaning_service_route_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.version=0 THEN RETURN NULL; END IF;
 IF NOT EXISTS(SELECT 1 FROM cleaning_service_contacts c WHERE c.exception_id=NEW.exception_id AND c.route_version=NEW.version
  AND c.after_content::jsonb->>'responsibleId'=NEW.responsible_id::text AND c.after_content::jsonb->>'escalationId'=NEW.escalation_id::text
  AND (c.after_content::jsonb->>'followupAt')::timestamptz=NEW.followup_at AND (c.after_content::jsonb->>'escalationAt')::timestamptz=NEW.escalation_at)
 THEN RAISE EXCEPTION 'Current service responsibility needs immutable contact history'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER service_route_evidence AFTER INSERT OR UPDATE ON cleaning_service_routes DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_cleaning_service_route_evidence();
CREATE FUNCTION protect_cleaning_service_route() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Service routing history is retained'; END IF;
 IF NOT EXISTS(SELECT 1 FROM cleaning_service_exceptions WHERE id=NEW.exception_id AND status='OPEN')
  OR (TG_OP='INSERT' AND NEW.version<>1) OR (TG_OP='UPDATE' AND (NEW.exception_id<>OLD.exception_id OR NEW.version<>OLD.version+1))
 THEN RAISE EXCEPTION 'Service route must advance one version under an open original exception'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER service_route_version BEFORE INSERT OR UPDATE OR DELETE ON cleaning_service_routes FOR EACH ROW EXECUTE FUNCTION protect_cleaning_service_route();
