CREATE TABLE tenants (id uuid PRIMARY KEY, name text NOT NULL);
CREATE TABLE properties (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id), name text NOT NULL,
 code text NOT NULL, room_count integer NOT NULL CHECK (room_count>0), timezone text NOT NULL DEFAULT 'Asia/Shanghai',
 UNIQUE (tenant_id,id), UNIQUE (tenant_id,code)
);
CREATE TABLE app_users (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id), username varchar(100) NOT NULL UNIQUE,
 display_name text NOT NULL, password_hash text NOT NULL, enabled boolean NOT NULL DEFAULT true,
 UNIQUE (tenant_id,id)
);
CREATE TABLE memberships (
 tenant_id uuid NOT NULL, property_id uuid NOT NULL, user_id uuid NOT NULL,
 role_code text NOT NULL CHECK (role_code IN ('MANAGER','SUPERVISOR','ENGINEER','STAFF','STOREKEEPER','HQ')),
 PRIMARY KEY(property_id,user_id), FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,user_id) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE locations (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, name text NOT NULL,
 kind text NOT NULL CHECK(kind IN ('ROOM','PUBLIC','STORE','PLANT')), UNIQUE(property_id,name),
 UNIQUE(tenant_id,property_id,id), FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id)
);
CREATE TABLE assets (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, location_id uuid NOT NULL,
 name text NOT NULL, code text NOT NULL, model text NOT NULL DEFAULT '', warranty_until date,
 status text NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','OUT_OF_SERVICE','RETIRED')),
 version integer NOT NULL DEFAULT 0, UNIQUE(property_id,code), UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,location_id) REFERENCES locations(tenant_id,property_id,id)
);
CREATE TABLE tasks (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, location_id uuid NOT NULL,
 asset_id uuid, title varchar(200) NOT NULL, description text NOT NULL, category text NOT NULL
 CHECK(category IN ('SERVICE','CLEANING','QUALITY','SAFETY','MAINTENANCE')),
 priority text NOT NULL CHECK(priority IN ('LOW','NORMAL','HIGH','CRITICAL')),
 status text NOT NULL CHECK(status IN ('PENDING_CONFIRMATION','OPEN','IN_PROGRESS','WAITING','REVIEW','REWORK','CLOSED','CANCELLED')),
 created_by uuid NOT NULL, assignee_id uuid, version integer NOT NULL DEFAULT 0,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 due_at timestamptz NOT NULL, closed_at timestamptz, waiting_reason text,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,location_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,asset_id) REFERENCES assets(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,assignee_id) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX tasks_property_queue ON tasks(property_id,status,due_at);
CREATE TABLE task_events (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, task_id uuid NOT NULL,
 actor_id uuid NOT NULL, action text NOT NULL, from_status text, to_status text NOT NULL, note text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE findings (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, task_id uuid NOT NULL UNIQUE,
 severity text NOT NULL CHECK(severity IN ('LOW','MEDIUM','HIGH','CRITICAL')),
 status text NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','TEMPORARY_CONTROL','RESOLVED')),
 control_note text, resolution_note text, resolved_by uuid, resolved_at timestamptz,
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id)
);
CREATE TABLE items (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, code text NOT NULL,
 name text NOT NULL, unit text NOT NULL, reference_price numeric(18,4) NOT NULL CHECK(reference_price>=0),
 minimum_quantity numeric(18,3) NOT NULL DEFAULT 0 CHECK(minimum_quantity>=0),
 UNIQUE(property_id,code), UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id)
);
CREATE TABLE stock_balances (
 tenant_id uuid NOT NULL, property_id uuid NOT NULL, item_id uuid NOT NULL, location_id uuid NOT NULL,
 quantity numeric(18,3) NOT NULL DEFAULT 0 CHECK(quantity>=0), version integer NOT NULL DEFAULT 0,
 PRIMARY KEY(item_id,location_id), FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,location_id) REFERENCES locations(tenant_id,property_id,id)
);
CREATE TABLE stock_movements (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, item_id uuid NOT NULL,
 from_location_id uuid, to_location_id uuid, kind text NOT NULL CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME')),
 quantity numeric(18,3) NOT NULL CHECK(quantity>0), reference_unit_price numeric(18,4) NOT NULL,
 note text NOT NULL, actor_id uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 CHECK((kind='RECEIPT' AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
       (kind='CONSUME' AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
       (kind='TRANSFER' AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id)),
 FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,from_location_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,to_location_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE idempotency_records (
 tenant_id uuid NOT NULL, property_id uuid NOT NULL, actor_id uuid NOT NULL,
 operation text NOT NULL, request_key varchar(100) NOT NULL, request_hash text NOT NULL,
 response jsonb, created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(property_id,actor_id,operation,request_key),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE outbox (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, object_id uuid NOT NULL,
 event_type text NOT NULL, payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','LOCAL_READY','FAILED')),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id)
);
CREATE TABLE audit_events (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, actor_id uuid NOT NULL,
 object_id uuid NOT NULL, action text NOT NULL, details jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
