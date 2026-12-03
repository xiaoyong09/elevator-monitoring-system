CREATE TABLE duty_shifts (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,
 title varchar(120) NOT NULL,starts_at timestamptz NOT NULL,ends_at timestamptz NOT NULL,
 primary_contact uuid NOT NULL,secondary_contact uuid NOT NULL,
 status text NOT NULL DEFAULT 'APPROVED' CHECK(status IN ('APPROVED','CANCELLED')),
 version integer NOT NULL DEFAULT 0,approved_by uuid NOT NULL,approved_at timestamptz NOT NULL DEFAULT now(),
 approval_note text NOT NULL,cancelled_by uuid,cancelled_at timestamptz,cancellation_note text,
 CHECK(ends_at>starts_at AND ends_at<=starts_at+interval '24 hours'),
 CHECK(primary_contact<>secondary_contact),
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,primary_contact) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,secondary_contact) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,cancelled_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX duty_shifts_period ON duty_shifts(property_id,starts_at,ends_at) WHERE status='APPROVED';
CREATE TABLE duty_shift_members (
 tenant_id uuid NOT NULL,property_id uuid NOT NULL,shift_id uuid NOT NULL,user_id uuid NOT NULL,
 PRIMARY KEY(shift_id,user_id),
 FOREIGN KEY(tenant_id,property_id,shift_id) REFERENCES duty_shifts(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,user_id) REFERENCES app_users(tenant_id,id)
);
ALTER TABLE notification_policies ADD COLUMN duty_routing boolean NOT NULL DEFAULT false;
ALTER TABLE notification_attempts ADD COLUMN duty_shift_id uuid;
ALTER TABLE notification_attempts ADD COLUMN duty_contact_id uuid;
ALTER TABLE notification_attempts ADD FOREIGN KEY(tenant_id,property_id,duty_shift_id) REFERENCES duty_shifts(tenant_id,property_id,id);
ALTER TABLE notification_attempts ADD FOREIGN KEY(tenant_id,duty_contact_id) REFERENCES app_users(tenant_id,id);
