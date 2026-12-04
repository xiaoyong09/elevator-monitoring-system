CREATE TABLE cleaning_service_exceptions (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,task_id uuid NOT NULL,round_number integer NOT NULL CHECK(round_number>0),
 kind text NOT NULL CHECK(kind IN ('DO_NOT_DISTURB','SERVICE_DECLINED')),
 reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),source_reference text NOT NULL CHECK(length(btrim(source_reference)) BETWEEN 1 AND 200),
 followup_at timestamptz NOT NULL,escalation_at timestamptz NOT NULL CHECK(escalation_at>followup_at),
 responsible_id uuid NOT NULL,escalation_id uuid NOT NULL,reported_by uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','RESOLVED')),version integer NOT NULL DEFAULT 0,
 resolved_by uuid,resolved_at timestamptz,resolution_note text,
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,responsible_id) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,escalation_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,reported_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,resolved_by) REFERENCES app_users(tenant_id,id),
 CHECK(responsible_id<>escalation_id),CHECK((status='OPEN')=(resolved_at IS NULL)),CHECK((status='OPEN')=(resolved_by IS NULL)),
 CHECK((status='OPEN' AND version=0 AND resolution_note IS NULL) OR (status='RESOLVED' AND version=1 AND length(btrim(resolution_note)) BETWEEN 1 AND 2000))
);
CREATE UNIQUE INDEX cleaning_service_one_open ON cleaning_service_exceptions(task_id) WHERE status='OPEN';
CREATE INDEX cleaning_service_due ON cleaning_service_exceptions(property_id,status,followup_at,id);
CREATE FUNCTION freeze_cleaning_service_exception() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Service exception evidence is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'OPEN' OR NEW.version<>0 THEN RAISE EXCEPTION 'Service exception must start open'; END IF;
 ELSE
  IF OLD.status<>'OPEN' OR NEW.status<>'RESOLVED' OR
   ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.task_id,NEW.round_number,NEW.kind,NEW.reason,NEW.source_reference,NEW.followup_at,NEW.escalation_at,NEW.responsible_id,NEW.escalation_id,NEW.reported_by,NEW.created_at)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.task_id,OLD.round_number,OLD.kind,OLD.reason,OLD.source_reference,OLD.followup_at,OLD.escalation_at,OLD.responsible_id,OLD.escalation_id,OLD.reported_by,OLD.created_at)
  THEN RAISE EXCEPTION 'Original exception and final resolution are frozen'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER cleaning_service_frozen BEFORE INSERT OR UPDATE OR DELETE ON cleaning_service_exceptions FOR EACH ROW EXECUTE FUNCTION freeze_cleaning_service_exception();
CREATE FUNCTION guard_service_exception_acceptance() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.category='CLEANING' AND NEW.status='CLOSED' AND OLD.status<>'CLOSED' AND EXISTS(
  SELECT 1 FROM cleaning_service_exceptions e JOIN tasks t ON t.id=e.task_id WHERE e.tenant_id=NEW.tenant_id AND e.property_id=NEW.property_id AND t.location_id=NEW.location_id AND e.status='OPEN')
 THEN RAISE EXCEPTION 'Open service exception prevents cleaning acceptance'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER cleaning_service_acceptance BEFORE UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION guard_service_exception_acceptance();
