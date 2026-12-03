CREATE TABLE maintenance_plans (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,asset_id uuid NOT NULL,
 title varchar(150) NOT NULL,instructions text NOT NULL,interval_days integer NOT NULL CHECK(interval_days BETWEEN 1 AND 366),
 completion_hours integer NOT NULL CHECK(completion_hours BETWEEN 1 AND 720),
 priority text NOT NULL CHECK(priority IN ('LOW','NORMAL','HIGH','CRITICAL')),
 first_due_at timestamptz NOT NULL,next_due_at timestamptz NOT NULL,
 status text NOT NULL DEFAULT 'APPROVED' CHECK(status IN ('APPROVED','STOPPED')),version integer NOT NULL DEFAULT 0,
 approved_by uuid NOT NULL,approved_at timestamptz NOT NULL DEFAULT now(),approval_note text NOT NULL,
 stopped_by uuid,stopped_at timestamptz,stop_note text,
 last_attempt_at timestamptz,next_attempt_at timestamptz NOT NULL DEFAULT now(),last_error_code text,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,asset_id) REFERENCES assets(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,stopped_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX maintenance_due ON maintenance_plans(next_attempt_at,next_due_at) WHERE status='APPROVED';
ALTER TABLE tasks ALTER COLUMN created_by DROP NOT NULL;
ALTER TABLE tasks ADD COLUMN creation_executor text NOT NULL DEFAULT 'USER' CHECK(creation_executor IN ('USER','SYSTEM'));
ALTER TABLE tasks ADD CONSTRAINT task_creator_executor CHECK((creation_executor='SYSTEM' AND created_by IS NULL) OR (creation_executor='USER' AND created_by IS NOT NULL));
CREATE TABLE maintenance_occurrences (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,plan_id uuid NOT NULL,
 scheduled_at timestamptz NOT NULL,task_id uuid NOT NULL UNIQUE,plan_snapshot jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(plan_id,scheduled_at),
 FOREIGN KEY(tenant_id,property_id,plan_id) REFERENCES maintenance_plans(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id)
);
