CREATE TABLE linen_group_snapshots (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,anchor_property_id uuid NOT NULL,created_by uuid NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),start_date date NOT NULL,end_date date NOT NULL,
 note varchar(2000) NOT NULL CHECK(length(trim(note))>0),
 metric_version text NOT NULL CHECK(metric_version='linen-cohort-v1'),classification_version text NOT NULL CHECK(classification_version='linen-group-v1'),
 payload text NOT NULL CHECK(jsonb_typeof(payload::jsonb)='object'),payload_sha256 varchar(64) NOT NULL,
 csv_content text NOT NULL,csv_sha256 varchar(64) NOT NULL,
 batch_count integer NOT NULL CHECK(batch_count BETWEEN 0 AND 500),property_count integer NOT NULL CHECK(property_count BETWEEN 1 AND 100),
 CHECK(start_date<=end_date),
 CHECK(payload_sha256=encode(sha256(convert_to(payload,'UTF8')),'hex')),
 CHECK(csv_sha256=encode(sha256(convert_to(csv_content,'UTF8')),'hex')),
 UNIQUE(tenant_id,id),
 FOREIGN KEY(tenant_id,anchor_property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE linen_group_snapshot_properties (
 tenant_id uuid NOT NULL,snapshot_id uuid NOT NULL,property_id uuid NOT NULL,
 PRIMARY KEY(snapshot_id,property_id),
 FOREIGN KEY(tenant_id,snapshot_id) REFERENCES linen_group_snapshots(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id)
);
CREATE INDEX linen_group_snapshots_owner ON linen_group_snapshots(tenant_id,created_by,created_at DESC,id);
CREATE FUNCTION preserve_linen_group_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
 BEGIN RAISE EXCEPTION 'Saved linen group snapshots cannot be changed or deleted'; END;
$$;
CREATE TRIGGER linen_group_snapshot_immutable BEFORE UPDATE OR DELETE ON linen_group_snapshots FOR EACH ROW EXECUTE FUNCTION preserve_linen_group_snapshot();
CREATE TRIGGER linen_group_snapshot_scope_immutable BEFORE UPDATE OR DELETE ON linen_group_snapshot_properties FOR EACH ROW EXECUTE FUNCTION preserve_linen_group_snapshot();
