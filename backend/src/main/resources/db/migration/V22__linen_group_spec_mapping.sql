CREATE TABLE linen_group_specs (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL REFERENCES tenants(id),code varchar(60) NOT NULL,
 name varchar(150) NOT NULL,usage_description varchar(500) NOT NULL,dimensions varchar(300) NOT NULL,material varchar(300) NOT NULL,
 unit text NOT NULL DEFAULT '件' CHECK(unit='件'),enabled boolean NOT NULL DEFAULT true,version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 created_by uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),creation_note text NOT NULL,
 UNIQUE(tenant_id,id),UNIQUE(tenant_id,code),FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE linen_spec_mappings (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,spec_id uuid NOT NULL,group_spec_id uuid NOT NULL,
 evidence_reference varchar(1000) NOT NULL CHECK(length(trim(evidence_reference))>0),note text NOT NULL CHECK(length(trim(note))>0),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','ACTIVE','REJECTED','CANCELLED','RETIRED')),version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 decided_by uuid,decided_at timestamptz,decision_note text,retired_by uuid,retired_at timestamptz,retirement_note text,
 CHECK((status='REVIEW' AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('ACTIVE','REJECTED','RETIRED') OR decided_by<>requested_by),
 CHECK((status='RETIRED' AND retired_by IS NOT NULL AND retired_by<>requested_by AND retired_at IS NOT NULL AND retirement_note IS NOT NULL AND length(trim(retirement_note))>0) OR (status<>'RETIRED' AND retired_by IS NULL AND retired_at IS NULL AND retirement_note IS NULL)),
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,spec_id) REFERENCES linen_specs(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,group_spec_id) REFERENCES linen_group_specs(tenant_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,retired_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_mapping_one_current ON linen_spec_mappings(spec_id) WHERE status IN ('REVIEW','ACTIVE');
CREATE INDEX linen_mapping_group ON linen_spec_mappings(tenant_id,group_spec_id,status);
