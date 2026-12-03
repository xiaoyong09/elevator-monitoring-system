CREATE TABLE inspection_templates (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, title text NOT NULL,
 kind text NOT NULL CHECK(kind IN ('SAFETY','QUALITY')), version integer NOT NULL CHECK(version>0),
 items jsonb NOT NULL CHECK(jsonb_typeof(items)='array'), published boolean NOT NULL DEFAULT false,
 UNIQUE(tenant_id,property_id,id), FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id)
);
CREATE TABLE inspections (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, template_id uuid NOT NULL,
 template_version integer NOT NULL, location_id uuid NOT NULL, inspector_id uuid NOT NULL,
 results jsonb NOT NULL, status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','ACCEPTED')),
 reviewed_by uuid, review_note text, created_at timestamptz NOT NULL DEFAULT now(), reviewed_at timestamptz,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,template_id) REFERENCES inspection_templates(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,location_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,inspector_id) REFERENCES app_users(tenant_id,id)
);
ALTER TABLE findings ADD COLUMN inspection_id uuid;
ALTER TABLE findings ADD CONSTRAINT findings_inspection_scope FOREIGN KEY(tenant_id,property_id,inspection_id) REFERENCES inspections(tenant_id,property_id,id);
CREATE TABLE media_assets (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, task_id uuid NOT NULL,
 uploaded_by uuid NOT NULL, storage_key text NOT NULL UNIQUE, size_bytes bigint NOT NULL CHECK(size_bytes>0),
 content_type text NOT NULL CHECK(content_type='image/jpeg'), sha256 text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,uploaded_by) REFERENCES app_users(tenant_id,id)
);
