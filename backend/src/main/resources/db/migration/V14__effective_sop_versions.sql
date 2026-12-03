CREATE TABLE sop_series (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, code varchar(60) NOT NULL,
 last_version integer NOT NULL CHECK(last_version>0),
 UNIQUE(tenant_id,property_id,id), UNIQUE(property_id,code),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id)
);
CREATE TABLE sop_versions (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, series_id uuid NOT NULL,
 version integer NOT NULL CHECK(version>0), edit_version integer NOT NULL DEFAULT 0 CHECK(edit_version>=0),
 title varchar(150) NOT NULL, sections jsonb NOT NULL CHECK(jsonb_typeof(sections)='array' AND jsonb_array_length(sections)>0),
 roles jsonb NOT NULL CHECK(jsonb_typeof(roles)='array' AND jsonb_array_length(roles)>0),
 source_reference varchar(1000) NOT NULL, contact varchar(300) NOT NULL, content_hash varchar(64) NOT NULL,
 state text NOT NULL DEFAULT 'DRAFT' CHECK(state IN ('DRAFT','PUBLISHED','WITHDRAWN','CANCELLED')),
 created_by uuid NOT NULL, updated_by uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 effective_from timestamptz, effective_until timestamptz, approved_by uuid, approved_at timestamptz, approval_note text,
 ended_by uuid, ended_at timestamptz, end_note text,
 CHECK(effective_until IS NULL OR effective_until>effective_from),
 CHECK((approved_by IS NULL AND approved_at IS NULL AND effective_from IS NULL AND approval_note IS NULL AND state IN ('DRAFT','CANCELLED'))
    OR (approved_by IS NOT NULL AND approved_at IS NOT NULL AND effective_from IS NOT NULL AND approval_note IS NOT NULL AND approved_by<>updated_by AND state<>'DRAFT')),
 CHECK((state IN ('DRAFT','PUBLISHED') AND ended_by IS NULL AND ended_at IS NULL AND end_note IS NULL)
    OR (state IN ('WITHDRAWN','CANCELLED') AND ended_by IS NOT NULL AND ended_at IS NOT NULL AND end_note IS NOT NULL)),
 UNIQUE(series_id,version), UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,series_id) REFERENCES sop_series(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,updated_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,ended_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX sop_one_draft ON sop_versions(series_id) WHERE state='DRAFT';
CREATE INDEX sop_effective ON sop_versions(property_id,series_id,effective_from DESC) WHERE state IN ('PUBLISHED','WITHDRAWN');
CREATE TABLE sop_acknowledgements (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, sop_id uuid NOT NULL, user_id uuid NOT NULL,
 content_hash varchar(64) NOT NULL, role_code text NOT NULL, acknowledged_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(sop_id,user_id),
 FOREIGN KEY(tenant_id,property_id,sop_id) REFERENCES sop_versions(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,user_id) REFERENCES app_users(tenant_id,id)
);
