CREATE TABLE cleaning_reception_permissions (
 tenant_id uuid NOT NULL,property_id uuid NOT NULL,user_id uuid NOT NULL,
 enabled boolean NOT NULL,valid_until timestamptz,version integer NOT NULL DEFAULT 0,
 granted_by uuid NOT NULL,note text NOT NULL CHECK(length(btrim(note)) BETWEEN 1 AND 1000),
 updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(property_id,user_id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,user_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,granted_by) REFERENCES app_users(tenant_id,id)
);

-- New registrations have a monotonic order under the existing room lock. Historical jobs
-- remain NULL and use their original configured_at; no historical event is invented.
CREATE SEQUENCE cleaning_reception_registration;
ALTER TABLE cleaning_jobs ADD COLUMN reception_registration bigint;
ALTER TABLE cleaning_jobs ALTER COLUMN reception_registration SET DEFAULT nextval('cleaning_reception_registration');
CREATE UNIQUE INDEX cleaning_reception_registration_unique ON cleaning_jobs(reception_registration) WHERE reception_registration IS NOT NULL;
CREATE INDEX cleaning_reception_room_order ON cleaning_jobs(tenant_id,property_id,location_id,reception_registration DESC NULLS LAST,configured_at DESC,task_id DESC);
CREATE FUNCTION freeze_cleaning_reception_registration() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.reception_registration IS DISTINCT FROM OLD.reception_registration THEN RAISE EXCEPTION 'Cleaning registration order is immutable'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_reception_order_frozen BEFORE UPDATE ON cleaning_jobs FOR EACH ROW EXECUTE FUNCTION freeze_cleaning_reception_registration();

CREATE TABLE cleaning_receptions (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,task_id uuid NOT NULL,
 round_number integer NOT NULL CHECK(round_number>0),previous_id uuid,
 decision text NOT NULL CHECK(decision IN ('RECEIVED','DIFFERENCE')),
 source_sha256 text NOT NULL CHECK(source_sha256 ~ '^[a-f0-9]{64}$'),source_snapshot jsonb NOT NULL,
 source_reference text NOT NULL CHECK(length(btrim(source_reference)) BETWEEN 1 AND 300),
 note text NOT NULL CHECK(length(btrim(note)) BETWEEN 1 AND 2000),
 received_by uuid NOT NULL,receiver_name text NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_jobs(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,property_id,previous_id) REFERENCES cleaning_receptions(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,received_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX cleaning_reception_first_once ON cleaning_receptions(task_id) WHERE previous_id IS NULL;
CREATE UNIQUE INDEX cleaning_reception_successor_once ON cleaning_receptions(previous_id) WHERE previous_id IS NOT NULL;
CREATE INDEX cleaning_reception_history ON cleaning_receptions(tenant_id,property_id,task_id,created_at DESC,id DESC);
CREATE FUNCTION freeze_cleaning_reception() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Manual reception facts cannot be changed or deleted';
END;
$$;
CREATE TRIGGER cleaning_reception_frozen BEFORE UPDATE OR DELETE ON cleaning_receptions FOR EACH ROW EXECUTE FUNCTION freeze_cleaning_reception();
