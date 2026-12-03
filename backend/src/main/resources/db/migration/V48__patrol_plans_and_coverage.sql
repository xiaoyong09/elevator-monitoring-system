CREATE TABLE patrol_plans (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL,
 title text NOT NULL, starts_at timestamptz NOT NULL, due_at timestamptz NOT NULL CHECK(due_at>starts_at),
 basis text NOT NULL CHECK(basis IN ('FIXED','RISK')), purpose text NOT NULL,
 mode text NOT NULL CHECK(mode IN ('ROUTINE','SPOT')), template_id uuid NOT NULL, template_snapshot jsonb NOT NULL,
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','APPROVED','CANCELLED')), version integer NOT NULL DEFAULT 0,
 created_by uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 approved_by uuid, approved_at timestamptz, approval_note text,
 cancelled_by uuid, cancelled_at timestamptz, cancellation_note text,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id,template_id) REFERENCES inspection_templates(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,cancelled_by) REFERENCES app_users(tenant_id,id),
 CHECK(approved_by IS NULL OR approved_by<>created_by),
 CHECK((approved_by IS NULL)=(approved_at IS NULL)),
 CHECK(status<>'APPROVED' OR approved_at IS NOT NULL),
 CHECK((status='CANCELLED')=(cancelled_at IS NOT NULL))
);
CREATE INDEX patrol_plans_window ON patrol_plans(tenant_id,property_id,starts_at,due_at);
CREATE TABLE patrol_items (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, plan_id uuid NOT NULL,
 location_id uuid NOT NULL, location_snapshot jsonb NOT NULL,
 original_assignee_id uuid NOT NULL, assignee_id uuid NOT NULL, version integer NOT NULL DEFAULT 0,
 UNIQUE(plan_id,location_id), UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,plan_id) REFERENCES patrol_plans(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,location_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,original_assignee_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,assignee_id) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE patrol_item_events (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, item_id uuid NOT NULL,
 action text NOT NULL CHECK(action IN ('MISSING_NOTE','REASSIGNED')), actor_id uuid NOT NULL,
 note text NOT NULL CHECK(length(btrim(note))>0), previous_assignee uuid, next_assignee uuid,
 created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES patrol_items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,previous_assignee) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,next_assignee) REFERENCES app_users(tenant_id,id)
);
ALTER TABLE inspections ADD COLUMN patrol_item_id uuid;
ALTER TABLE inspections ADD CONSTRAINT inspection_patrol_scope FOREIGN KEY(tenant_id,property_id,patrol_item_id) REFERENCES patrol_items(tenant_id,property_id,id);
ALTER TABLE inspections ADD CONSTRAINT inspection_exclusive_origin CHECK(cleaning_task_id IS NULL OR patrol_item_id IS NULL);
CREATE UNIQUE INDEX patrol_one_inspection ON inspections(patrol_item_id) WHERE patrol_item_id IS NOT NULL;

CREATE FUNCTION protect_patrol_plan() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Patrol plan history is retained'; END IF;
 IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.title,NEW.starts_at,NEW.due_at,NEW.basis,NEW.purpose,NEW.mode,NEW.template_id,NEW.template_snapshot,NEW.created_by,NEW.created_at)
 IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.title,OLD.starts_at,OLD.due_at,OLD.basis,OLD.purpose,OLD.mode,OLD.template_id,OLD.template_snapshot,OLD.created_by,OLD.created_at)
 THEN RAISE EXCEPTION 'Patrol expected scope and deadline are frozen'; END IF;
 IF NEW.version<>OLD.version+1 OR OLD.status='CANCELLED' OR NOT
  ((OLD.status='DRAFT' AND NEW.status IN ('APPROVED','CANCELLED')) OR (OLD.status='APPROVED' AND NEW.status='CANCELLED'))
 THEN RAISE EXCEPTION 'Invalid patrol decision'; END IF;
 IF OLD.approved_at IS NOT NULL AND ROW(NEW.approved_by,NEW.approved_at,NEW.approval_note) IS DISTINCT FROM ROW(OLD.approved_by,OLD.approved_at,OLD.approval_note)
 THEN RAISE EXCEPTION 'Original patrol approval is retained'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER patrol_plan_frozen BEFORE UPDATE OR DELETE ON patrol_plans FOR EACH ROW EXECUTE FUNCTION protect_patrol_plan();
CREATE FUNCTION protect_patrol_item() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Patrol expected locations are retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NOT EXISTS(SELECT 1 FROM patrol_plans p WHERE p.id=NEW.plan_id AND p.status='DRAFT') THEN RAISE EXCEPTION 'Only draft plans accept expected points'; END IF;
 ELSE
  IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.plan_id,NEW.location_id,NEW.location_snapshot,NEW.original_assignee_id)
  IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.plan_id,OLD.location_id,OLD.location_snapshot,OLD.original_assignee_id)
  OR NEW.version<>OLD.version+1 OR NEW.assignee_id=OLD.assignee_id
  OR EXISTS(SELECT 1 FROM inspections WHERE patrol_item_id=OLD.id)
  OR NOT EXISTS(SELECT 1 FROM patrol_plans WHERE id=OLD.plan_id AND status='APPROVED')
  THEN RAISE EXCEPTION 'Patrol assignment cannot rewrite scope or submitted inspection'; END IF;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER patrol_item_frozen BEFORE INSERT OR UPDATE OR DELETE ON patrol_items FOR EACH ROW EXECUTE FUNCTION protect_patrol_item();
CREATE FUNCTION protect_patrol_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Patrol execution history is append-only'; END;
$$;
CREATE TRIGGER patrol_event_frozen BEFORE UPDATE OR DELETE ON patrol_item_events FOR EACH ROW EXECUTE FUNCTION protect_patrol_event();
CREATE FUNCTION protect_patrol_inspection() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='UPDATE' AND (OLD.patrol_item_id IS NOT NULL OR NEW.patrol_item_id IS NOT NULL) AND
 ROW(NEW.patrol_item_id,NEW.template_id,NEW.template_version,NEW.template_snapshot,NEW.results,NEW.mode,NEW.location_id,NEW.inspector_id,NEW.created_at)
 IS DISTINCT FROM ROW(OLD.patrol_item_id,OLD.template_id,OLD.template_version,OLD.template_snapshot,OLD.results,OLD.mode,OLD.location_id,OLD.inspector_id,OLD.created_at)
 THEN RAISE EXCEPTION 'Patrol inspection evidence cannot be rewritten'; END IF;
 IF TG_OP='INSERT' AND NEW.patrol_item_id IS NOT NULL AND NOT EXISTS(
  SELECT 1 FROM patrol_items x JOIN patrol_plans p ON p.id=x.plan_id WHERE x.id=NEW.patrol_item_id
  AND p.tenant_id=NEW.tenant_id AND p.property_id=NEW.property_id AND p.status='APPROVED'
  AND p.starts_at<=statement_timestamp() AND x.location_id=NEW.location_id AND x.assignee_id=NEW.inspector_id
  AND p.template_id=NEW.template_id AND p.mode=NEW.mode AND (p.template_snapshot->>'version')::integer=NEW.template_version)
 THEN RAISE EXCEPTION 'Patrol inspection must match approved assignment'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER patrol_inspection_frozen BEFORE INSERT OR UPDATE ON inspections FOR EACH ROW EXECUTE FUNCTION protect_patrol_inspection();
