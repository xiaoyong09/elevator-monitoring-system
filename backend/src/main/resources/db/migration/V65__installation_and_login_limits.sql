CREATE TABLE installation_bootstrap (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 tenant_id uuid NOT NULL REFERENCES tenants(id), property_id uuid NOT NULL, admin_id uuid NOT NULL,
 configuration_sha256 text NOT NULL CHECK(length(configuration_sha256)=64),
 created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,admin_id) REFERENCES app_users(tenant_id,id)
);

-- Only hashed bucket identifiers are stored; request bodies and passwords are never retained.
CREATE TABLE login_rate_limits (
 bucket_sha256 text PRIMARY KEY CHECK(length(bucket_sha256)=64),
 window_started_at timestamptz NOT NULL DEFAULT now(), attempts integer NOT NULL CHECK(attempts>0)
);
CREATE INDEX login_rate_limit_cleanup ON login_rate_limits(window_started_at);
