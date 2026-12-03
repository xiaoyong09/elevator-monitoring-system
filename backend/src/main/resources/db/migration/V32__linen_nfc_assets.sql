CREATE TABLE linen_assets (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,spec_id uuid NOT NULL,
 asset_code varchar(100) NOT NULL,asset_status text NOT NULL DEFAULT 'ACTIVE' CHECK(asset_status IN ('ACTIVE','RETIRED')),
 spec_snapshot jsonb NOT NULL,created_by uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 version integer NOT NULL DEFAULT 0 CHECK(version>=0),note text NOT NULL,
 UNIQUE(property_id,asset_code),UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,spec_id) REFERENCES linen_specs(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX linen_assets_property_status ON linen_assets(property_id,asset_status,created_at DESC);

CREATE TABLE linen_nfc_tags (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,uid varchar(128) NOT NULL,
 asset_id uuid,tag_status text NOT NULL DEFAULT 'UNBOUND' CHECK(tag_status IN ('BOUND','UNBOUND')),
 bound_at timestamptz,bound_by uuid,unbound_at timestamptz,unbound_by uuid,note text NOT NULL DEFAULT '',version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 UNIQUE(tenant_id,property_id,uid),UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,asset_id) REFERENCES linen_assets(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,bound_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,unbound_by) REFERENCES app_users(tenant_id,id),
 CHECK((tag_status='BOUND' AND asset_id IS NOT NULL AND bound_at IS NOT NULL AND bound_by IS NOT NULL) OR (tag_status='UNBOUND' AND asset_id IS NULL))
);
CREATE UNIQUE INDEX linen_nfc_active_asset ON linen_nfc_tags(tenant_id,property_id,asset_id) WHERE tag_status='BOUND';
CREATE INDEX linen_nfc_lookup ON linen_nfc_tags(tenant_id,property_id,uid);

CREATE TABLE linen_nfc_tag_history (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,tag_id uuid NOT NULL,asset_id uuid,
 uid varchar(128) NOT NULL,action text NOT NULL CHECK(action IN ('BOUND','UNBOUND')),actor_id uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),note text NOT NULL,
 FOREIGN KEY(tenant_id,property_id,tag_id) REFERENCES linen_nfc_tags(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,asset_id) REFERENCES linen_assets(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX linen_nfc_history_asset ON linen_nfc_tag_history(tenant_id,property_id,asset_id,created_at DESC,id);
CREATE FUNCTION preserve_linen_nfc_history() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'NFC tag history is immutable'; END; $$;
CREATE TRIGGER linen_nfc_history_immutable BEFORE UPDATE OR DELETE ON linen_nfc_tag_history FOR EACH ROW EXECUTE FUNCTION preserve_linen_nfc_history();
