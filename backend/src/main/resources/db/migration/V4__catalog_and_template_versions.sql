ALTER TABLE locations ADD COLUMN enabled boolean NOT NULL DEFAULT true;
ALTER TABLE locations ADD COLUMN version integer NOT NULL DEFAULT 0;
ALTER TABLE items ADD COLUMN enabled boolean NOT NULL DEFAULT true;
ALTER TABLE items ADD COLUMN version integer NOT NULL DEFAULT 0;

CREATE TABLE inspection_template_series (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL,
 last_version integer NOT NULL CHECK(last_version>0),
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id)
);
INSERT INTO inspection_template_series(id,tenant_id,property_id,last_version)
 SELECT id,tenant_id,property_id,version FROM inspection_templates;
ALTER TABLE inspection_templates ADD COLUMN series_id uuid;
UPDATE inspection_templates SET series_id=id;
ALTER TABLE inspection_templates ALTER COLUMN series_id SET NOT NULL;
ALTER TABLE inspection_templates ADD CONSTRAINT template_series_scope FOREIGN KEY(tenant_id,property_id,series_id) REFERENCES inspection_template_series(tenant_id,property_id,id);
ALTER TABLE inspection_templates ADD COLUMN state text NOT NULL DEFAULT 'DRAFT' CHECK(state IN ('DRAFT','PUBLISHED','RETIRED'));
UPDATE inspection_templates SET state=CASE WHEN published THEN 'PUBLISHED' ELSE 'DRAFT' END;
ALTER TABLE inspection_templates ADD COLUMN edit_version integer NOT NULL DEFAULT 0;
ALTER TABLE inspection_templates ADD COLUMN created_by uuid;
ALTER TABLE inspection_templates ADD COLUMN approved_by uuid;
ALTER TABLE inspection_templates ADD COLUMN published_at timestamptz;
ALTER TABLE inspection_templates ADD COLUMN approval_note text;
ALTER TABLE inspection_templates ADD COLUMN content_hash text;
ALTER TABLE inspection_templates ADD CONSTRAINT template_creator_scope FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id);
ALTER TABLE inspection_templates ADD CONSTRAINT template_approver_scope FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id);
ALTER TABLE inspection_templates ADD CONSTRAINT template_publish_state CHECK(published=(state='PUBLISHED'));
CREATE UNIQUE INDEX template_version_unique ON inspection_templates(series_id,version);
CREATE UNIQUE INDEX template_one_published ON inspection_templates(series_id) WHERE published;
CREATE UNIQUE INDEX template_one_draft ON inspection_templates(series_id) WHERE state='DRAFT';

ALTER TABLE inspections ADD COLUMN template_snapshot jsonb;
UPDATE inspections i SET template_snapshot=jsonb_build_object('title',t.title,'kind',t.kind,'version',i.template_version,'items',t.items)
 FROM inspection_templates t WHERE t.id=i.template_id;
ALTER TABLE inspections ALTER COLUMN template_snapshot SET NOT NULL;

CREATE TABLE catalog_imports (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, actor_id uuid NOT NULL,
 kind text NOT NULL CHECK(kind IN ('LOCATIONS','ITEMS')), payload jsonb NOT NULL,
 validation jsonb NOT NULL, status text NOT NULL DEFAULT 'PREVIEW' CHECK(status IN ('PREVIEW','APPLIED')),
 result jsonb, created_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL,
 applied_at timestamptz,
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
