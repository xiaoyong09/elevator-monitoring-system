CREATE TABLE patrol_reminder_policies (
 tenant_id uuid NOT NULL, property_id uuid PRIMARY KEY, enabled boolean NOT NULL DEFAULT false,
 version integer NOT NULL DEFAULT 0, escalation_minutes integer NOT NULL DEFAULT 30 CHECK(escalation_minutes BETWEEN 1 AND 1440),
 approved_by uuid NOT NULL, approved_at timestamptz NOT NULL DEFAULT now(), approval_note text NOT NULL,
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE patrol_reminders (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, item_id uuid NOT NULL,
 item_version integer NOT NULL, policy_version integer NOT NULL, level integer NOT NULL CHECK(level IN (1,2)),
 recipient_id uuid NOT NULL, due_at timestamptz NOT NULL, source_snapshot jsonb NOT NULL,
 outbox_id uuid NOT NULL UNIQUE, created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(item_id,item_version,policy_version,level), UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES patrol_items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,recipient_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id,outbox_id) REFERENCES outbox(tenant_id,property_id,id)
);
CREATE TABLE patrol_notifications (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, reminder_id uuid NOT NULL UNIQUE,
 recipient_id uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), read_at timestamptz, acknowledged_at timestamptz,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,reminder_id) REFERENCES patrol_reminders(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,recipient_id) REFERENCES app_users(tenant_id,id),
 CHECK(acknowledged_at IS NULL OR read_at IS NOT NULL)
);
CREATE INDEX patrol_personal_inbox ON patrol_notifications(property_id,recipient_id,created_at DESC);
CREATE TABLE patrol_reminder_receipts (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, notification_id uuid NOT NULL,
 actor_id uuid NOT NULL, action text NOT NULL CHECK(action IN ('ACKNOWLEDGED','FOLLOW_UP')),
 note text NOT NULL CHECK(length(btrim(note)) BETWEEN 1 AND 2000), created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(tenant_id,property_id,notification_id) REFERENCES patrol_notifications(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX patrol_one_acknowledgement ON patrol_reminder_receipts(notification_id) WHERE action='ACKNOWLEDGED';
CREATE FUNCTION protect_patrol_reminder_fact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Patrol reminder sources and handling receipts are append-only'; END;
$$;
CREATE TRIGGER patrol_reminder_frozen BEFORE UPDATE OR DELETE ON patrol_reminders FOR EACH ROW EXECUTE FUNCTION protect_patrol_reminder_fact();
CREATE TRIGGER patrol_receipt_frozen BEFORE UPDATE OR DELETE ON patrol_reminder_receipts FOR EACH ROW EXECUTE FUNCTION protect_patrol_reminder_fact();
CREATE FUNCTION protect_patrol_notification() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Patrol notification history is retained'; END IF;
 IF TG_OP='INSERT' AND NOT EXISTS(SELECT 1 FROM patrol_reminders r WHERE r.id=NEW.reminder_id AND r.tenant_id=NEW.tenant_id AND r.property_id=NEW.property_id AND r.recipient_id=NEW.recipient_id)
 THEN RAISE EXCEPTION 'Patrol notification recipient must match source'; END IF;
 IF TG_OP='UPDATE' AND (ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.reminder_id,NEW.recipient_id,NEW.created_at)
 IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.reminder_id,OLD.recipient_id,OLD.created_at)
 OR (OLD.read_at IS NOT NULL AND NEW.read_at IS DISTINCT FROM OLD.read_at)
 OR (OLD.acknowledged_at IS NOT NULL AND NEW.acknowledged_at IS DISTINCT FROM OLD.acknowledged_at))
 THEN RAISE EXCEPTION 'Patrol notification source and prior acknowledgements are retained'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER patrol_notification_frozen BEFORE INSERT OR UPDATE OR DELETE ON patrol_notifications FOR EACH ROW EXECUTE FUNCTION protect_patrol_notification();
CREATE FUNCTION protect_patrol_receipt_actor() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM patrol_notifications n WHERE n.id=NEW.notification_id AND n.tenant_id=NEW.tenant_id AND n.property_id=NEW.property_id AND n.recipient_id=NEW.actor_id AND n.acknowledged_at IS NOT NULL)
 THEN RAISE EXCEPTION 'Only the notified recipient can acknowledge and record follow-up'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER patrol_receipt_actor BEFORE INSERT ON patrol_reminder_receipts FOR EACH ROW EXECUTE FUNCTION protect_patrol_receipt_actor();
