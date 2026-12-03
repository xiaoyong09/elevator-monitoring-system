CREATE TABLE task_handovers (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, task_id uuid NOT NULL,
 shift_id uuid NOT NULL, sender_id uuid NOT NULL, offered_by uuid NOT NULL, recipient_id uuid NOT NULL,
 task_version integer NOT NULL CHECK(task_version>=0), snapshot jsonb NOT NULL, offer_note text NOT NULL,
 status text NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','ACCEPTED','DECLINED','WITHDRAWN')),
 version integer NOT NULL DEFAULT 0 CHECK(version>=0), offered_at timestamptz NOT NULL DEFAULT now(),
 decided_by uuid, decided_at timestamptz, decision_note text, accepted_task_version integer,
 CHECK(sender_id<>recipient_id),
 CHECK((status='PENDING' AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL)
    OR (status<>'PENDING' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL)),
 CHECK((status='ACCEPTED' AND decided_by=recipient_id AND accepted_task_version IS NOT NULL AND accepted_task_version=task_version+1)
    OR (status<>'ACCEPTED' AND accepted_task_version IS NULL)),
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,shift_id) REFERENCES duty_shifts(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,sender_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,offered_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,recipient_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX task_handovers_pending ON task_handovers(task_id) WHERE status='PENDING';
CREATE INDEX task_handovers_inbox ON task_handovers(property_id,recipient_id,status,offered_at DESC);
