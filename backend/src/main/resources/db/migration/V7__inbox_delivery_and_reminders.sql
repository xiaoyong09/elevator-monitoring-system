ALTER TABLE tasks ADD COLUMN routing_version integer NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN unassigned_since timestamptz;
UPDATE tasks SET unassigned_since=created_at WHERE status='OPEN';

ALTER TABLE outbox DROP CONSTRAINT outbox_status_check;
ALTER TABLE outbox ADD CONSTRAINT outbox_status_check CHECK(status IN ('PENDING','PROCESSING','LOCAL_READY','FAILED','SKIPPED'));
ALTER TABLE outbox ADD COLUMN attempts integer NOT NULL DEFAULT 0 CHECK(attempts>=0);
ALTER TABLE outbox ADD COLUMN total_attempts integer NOT NULL DEFAULT 0 CHECK(total_attempts>=0);
ALTER TABLE outbox ADD COLUMN next_attempt_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE outbox ADD COLUMN lease_id uuid;
ALTER TABLE outbox ADD COLUMN lease_until timestamptz;
ALTER TABLE outbox ADD COLUMN processed_at timestamptz;
ALTER TABLE outbox ADD COLUMN result_code text;
-- These events predate notification routing and have no reliable task version/recipient context.
-- Preserve them as history rather than broadcasting old tasks on upgrade.
UPDATE outbox SET status='SKIPPED',processed_at=now(),result_code='LEGACY_EVENT'
 WHERE status IN ('PENDING','FAILED');
CREATE INDEX outbox_dispatch ON outbox(next_attempt_at,created_at) WHERE status IN ('PENDING','FAILED','PROCESSING');
CREATE UNIQUE INDEX outbox_scoped_id ON outbox(tenant_id,property_id,id);

CREATE TABLE notification_attempts (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, outbox_id uuid NOT NULL,
 attempt_no integer NOT NULL, result text NOT NULL CHECK(result IN ('PROCESSING','LOCAL_READY','SKIPPED','FAILED','RETRY','ABANDONED')),
 error_code text, started_at timestamptz NOT NULL DEFAULT now(),finished_at timestamptz,
 UNIQUE(outbox_id,attempt_no),
 FOREIGN KEY(tenant_id,property_id,outbox_id) REFERENCES outbox(tenant_id,property_id,id)
);
CREATE TABLE inbox_notifications (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, outbox_id uuid NOT NULL,
 task_id uuid NOT NULL, recipient_id uuid NOT NULL, kind text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),read_at timestamptz,acknowledged_at timestamptz,
 UNIQUE(outbox_id,recipient_id),
 FOREIGN KEY(tenant_id,property_id,outbox_id) REFERENCES outbox(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,recipient_id) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX inbox_recipient ON inbox_notifications(property_id,recipient_id,created_at DESC);

CREATE TABLE notification_policies (
 tenant_id uuid NOT NULL, property_id uuid NOT NULL PRIMARY KEY,
 enabled boolean NOT NULL DEFAULT false,version integer NOT NULL DEFAULT 0,
 low_minutes integer NOT NULL DEFAULT 30 CHECK(low_minutes BETWEEN 1 AND 1440),
 normal_minutes integer NOT NULL DEFAULT 15 CHECK(normal_minutes BETWEEN 1 AND 1440),
 high_minutes integer NOT NULL DEFAULT 5 CHECK(high_minutes BETWEEN 1 AND 1440),
 critical_minutes integer NOT NULL DEFAULT 1 CHECK(critical_minutes BETWEEN 1 AND 1440),
 escalation_minutes integer NOT NULL DEFAULT 30 CHECK(escalation_minutes BETWEEN 1 AND 1440),
 approved_by uuid,approved_at timestamptz,approval_note text,
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE task_reminders (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,task_id uuid NOT NULL,
 routing_version integer NOT NULL,kind text NOT NULL CHECK(kind IN ('UNASSIGNED','OVERDUE')),
 level integer NOT NULL CHECK(level IN (1,2)),policy_version integer NOT NULL,outbox_id uuid NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(task_id,routing_version,policy_version,kind,level),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,outbox_id) REFERENCES outbox(tenant_id,property_id,id)
);
