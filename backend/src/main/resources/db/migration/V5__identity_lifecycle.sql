ALTER TABLE tenants ADD COLUMN version integer NOT NULL DEFAULT 0;
ALTER TABLE properties ADD COLUMN version integer NOT NULL DEFAULT 0;
ALTER TABLE app_users ADD COLUMN version integer NOT NULL DEFAULT 0;
ALTER TABLE app_users ADD COLUMN auth_version integer NOT NULL DEFAULT 0;
ALTER TABLE app_users ADD COLUMN password_change_required boolean NOT NULL DEFAULT false;
ALTER TABLE memberships ADD COLUMN enabled boolean NOT NULL DEFAULT true;
ALTER TABLE memberships ADD COLUMN valid_until timestamptz;
ALTER TABLE memberships ADD COLUMN version integer NOT NULL DEFAULT 0;
CREATE TABLE tenant_administrators (
 tenant_id uuid NOT NULL, user_id uuid NOT NULL,
 PRIMARY KEY(tenant_id,user_id),
 FOREIGN KEY(tenant_id,user_id) REFERENCES app_users(tenant_id,id)
);
-- Explicitly existing HQ accounts only. A store MANAGER is not automatically an organization administrator.
INSERT INTO tenant_administrators(tenant_id,user_id)
 SELECT DISTINCT tenant_id,user_id FROM memberships WHERE role_code='HQ';
CREATE TABLE identity_audit (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id), actor_id uuid NOT NULL,
 object_id uuid NOT NULL, action text NOT NULL, details jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX identity_audit_tenant_date ON identity_audit(tenant_id,created_at DESC);
