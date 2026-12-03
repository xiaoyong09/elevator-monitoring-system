ALTER TABLE linen_returns ADD CONSTRAINT linen_returns_quality_scope UNIQUE(tenant_id,property_id,batch_id,id);
CREATE TABLE linen_quality_lots (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,
 source_return_id uuid,source_rewash_return_id uuid,
 quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000000000),receiver_id uuid NOT NULL,
 observation text NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 CHECK((source_return_id IS NOT NULL)<>(source_rewash_return_id IS NOT NULL)),
 UNIQUE(source_return_id),UNIQUE(source_rewash_return_id),UNIQUE(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id) REFERENCES linen_batches(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,source_return_id) REFERENCES linen_returns(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,receiver_id) REFERENCES app_users(tenant_id,id)
);
INSERT INTO linen_quality_lots(id,tenant_id,property_id,batch_id,source_return_id,quantity,receiver_id,observation,created_at)
 SELECT id,tenant_id,property_id,batch_id,id,held_quantity,received_by,quality_note,received_at FROM linen_returns WHERE held_quantity>0;
CREATE TABLE linen_rewashes (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,lot_id uuid NOT NULL,
 reference varchar(100) NOT NULL,reference_key text NOT NULL,quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000000000),
 laundry_name varchar(200) NOT NULL,contact varchar(300) NOT NULL,counterparty varchar(200) NOT NULL,
 fee_arrangement varchar(1000) NOT NULL,note text NOT NULL,expected_date date NOT NULL,sent_by uuid NOT NULL,sent_at timestamptz NOT NULL DEFAULT now(),
 accepted_quantity integer NOT NULL DEFAULT 0 CHECK(accepted_quantity>=0),held_quantity integer NOT NULL DEFAULT 0 CHECK(held_quantity>=0),
 status text NOT NULL DEFAULT 'IN_REWASH' CHECK(status IN ('IN_REWASH','PART_RETURNED','RETURNED')),version integer NOT NULL DEFAULT 0,
 CHECK(accepted_quantity+held_quantity<=quantity),
 CHECK((status='IN_REWASH' AND accepted_quantity+held_quantity=0) OR (status='PART_RETURNED' AND accepted_quantity+held_quantity>0 AND accepted_quantity+held_quantity<quantity) OR (status='RETURNED' AND accepted_quantity+held_quantity=quantity)),
 UNIQUE(property_id,reference_key),UNIQUE(tenant_id,property_id,batch_id,id),UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,lot_id) REFERENCES linen_quality_lots(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,sent_by) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE linen_rewash_returns (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,rewash_id uuid NOT NULL,
 reference varchar(100) NOT NULL,reference_key text NOT NULL,accepted_quantity integer NOT NULL CHECK(accepted_quantity>=0),held_quantity integer NOT NULL CHECK(held_quantity>=0),
 CHECK(accepted_quantity+held_quantity BETWEEN 1 AND 1000000000),
 counterparty varchar(200) NOT NULL,note text NOT NULL,received_by uuid NOT NULL,received_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(rewash_id,reference_key),UNIQUE(tenant_id,property_id,id),UNIQUE(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,rewash_id) REFERENCES linen_rewashes(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,received_by) REFERENCES app_users(tenant_id,id)
);
ALTER TABLE linen_quality_lots ADD FOREIGN KEY(tenant_id,property_id,batch_id,source_rewash_return_id) REFERENCES linen_rewash_returns(tenant_id,property_id,batch_id,id);
CREATE TABLE linen_quality_releases (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,lot_id uuid NOT NULL,
 quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000000000),note text NOT NULL,requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,
 CHECK((status='REVIEW' AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL)),
 CHECK(status<>'APPROVED' OR decided_by<>requested_by),
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,lot_id) REFERENCES linen_quality_lots(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX linen_quality_origin ON linen_quality_lots(batch_id,created_at);
CREATE INDEX linen_rewash_origin ON linen_rewashes(batch_id,lot_id);
CREATE INDEX linen_release_origin ON linen_quality_releases(lot_id,status);
