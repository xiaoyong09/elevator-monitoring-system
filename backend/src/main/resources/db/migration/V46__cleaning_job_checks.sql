CREATE TABLE cleaning_jobs (
 task_id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, location_id uuid NOT NULL,
 cleaning_type text NOT NULL CHECK(cleaning_type IN ('CHECKOUT','STAYOVER','DEEP','PUBLIC')),
 source_reference text NOT NULL CHECK(length(btrim(source_reference)) BETWEEN 1 AND 200),
 self_template_id uuid NOT NULL, spot_template_id uuid NOT NULL,
 self_template_snapshot jsonb NOT NULL, spot_template_snapshot jsonb NOT NULL,
 configured_by uuid NOT NULL, configured_at timestamptz NOT NULL DEFAULT now(),
 round_number integer NOT NULL DEFAULT 1 CHECK(round_number>0),
 started_by uuid, started_at timestamptz, active boolean NOT NULL DEFAULT true, acceptance_snapshot jsonb,
 UNIQUE(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,location_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,self_template_id) REFERENCES inspection_templates(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,spot_template_id) REFERENCES inspection_templates(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,configured_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,started_by) REFERENCES app_users(tenant_id,id),
 CHECK((started_by IS NULL)=(started_at IS NULL))
);
CREATE UNIQUE INDEX cleaning_one_active_location ON cleaning_jobs(tenant_id,property_id,location_id) WHERE active;
ALTER TABLE inspections ADD COLUMN cleaning_task_id uuid;
ALTER TABLE inspections ADD COLUMN cleaning_round integer;
ALTER TABLE inspections ADD CONSTRAINT cleaning_inspection_scope FOREIGN KEY(tenant_id,property_id,cleaning_task_id) REFERENCES cleaning_jobs(tenant_id,property_id,task_id);
ALTER TABLE inspections ADD CONSTRAINT cleaning_inspection_round CHECK(
 (cleaning_task_id IS NULL AND cleaning_round IS NULL) OR
 (cleaning_task_id IS NOT NULL AND cleaning_round IS NOT NULL AND cleaning_round>0 AND mode IN ('SELF','SPOT'))
);
CREATE UNIQUE INDEX cleaning_round_mode_once ON inspections(cleaning_task_id,cleaning_round,mode) WHERE cleaning_task_id IS NOT NULL;
CREATE FUNCTION protect_cleaning_definition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Cleaning history cannot be deleted'; END IF;
 IF ROW(NEW.task_id,NEW.tenant_id,NEW.property_id,NEW.location_id,NEW.cleaning_type,NEW.source_reference,
 NEW.self_template_id,NEW.spot_template_id,NEW.self_template_snapshot,NEW.spot_template_snapshot,NEW.configured_by,NEW.configured_at)
 IS DISTINCT FROM ROW(OLD.task_id,OLD.tenant_id,OLD.property_id,OLD.location_id,OLD.cleaning_type,OLD.source_reference,
 OLD.self_template_id,OLD.spot_template_id,OLD.self_template_snapshot,OLD.spot_template_snapshot,OLD.configured_by,OLD.configured_at)
 THEN RAISE EXCEPTION 'Cleaning definition is frozen'; END IF;
 IF NOT OLD.active OR NEW.round_number<OLD.round_number OR NEW.round_number>OLD.round_number+1
 THEN RAISE EXCEPTION 'Closed cleaning history and rounds cannot be rewritten'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_definition_frozen BEFORE UPDATE OR DELETE ON cleaning_jobs FOR EACH ROW EXECUTE FUNCTION protect_cleaning_definition();

-- Reassignment, accepted shift handover and access revocation all invalidate the previous worker's checks.
CREATE FUNCTION reset_cleaning_worker() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF OLD.assignee_id IS DISTINCT FROM NEW.assignee_id THEN
  UPDATE cleaning_jobs SET round_number=round_number+1,started_by=NULL,started_at=NULL
  WHERE task_id=NEW.id AND active AND started_at IS NOT NULL;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_worker_changed AFTER UPDATE OF assignee_id ON tasks FOR EACH ROW EXECUTE FUNCTION reset_cleaning_worker();
CREATE FUNCTION protect_cleaning_inspection_link() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='UPDATE' AND ROW(NEW.cleaning_task_id,NEW.cleaning_round,NEW.mode,NEW.template_id,NEW.template_version,NEW.location_id,NEW.inspector_id,NEW.results,NEW.template_snapshot)
 IS DISTINCT FROM ROW(OLD.cleaning_task_id,OLD.cleaning_round,OLD.mode,OLD.template_id,OLD.template_version,OLD.location_id,OLD.inspector_id,OLD.results,OLD.template_snapshot)
 AND (OLD.cleaning_task_id IS NOT NULL OR NEW.cleaning_task_id IS NOT NULL)
 THEN RAISE EXCEPTION 'Cleaning inspection evidence and association are frozen'; END IF;
 IF TG_OP='INSERT' AND NEW.cleaning_task_id IS NOT NULL AND NOT EXISTS(
  SELECT 1 FROM cleaning_jobs j JOIN tasks t ON t.id=j.task_id WHERE j.task_id=NEW.cleaning_task_id
  AND j.tenant_id=NEW.tenant_id AND j.property_id=NEW.property_id AND j.location_id=NEW.location_id
  AND j.active AND j.round_number=NEW.cleaning_round AND j.started_at IS NOT NULL AND j.started_by=t.assignee_id
  AND ((NEW.mode='SELF' AND NEW.inspector_id=j.started_by AND NEW.template_id=j.self_template_id)
    OR (NEW.mode='SPOT' AND NEW.inspector_id<>j.started_by AND NEW.template_id=j.spot_template_id))
 ) THEN RAISE EXCEPTION 'Cleaning inspection must match the current job and worker'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_inspection_link_frozen BEFORE INSERT OR UPDATE ON inspections FOR EACH ROW EXECUTE FUNCTION protect_cleaning_inspection_link();
