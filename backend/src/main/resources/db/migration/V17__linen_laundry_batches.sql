CREATE TABLE linen_specs (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,code varchar(60) NOT NULL,
 name varchar(150) NOT NULL,description varchar(1000) NOT NULL,unit text NOT NULL DEFAULT '件' CHECK(unit='件'),
 enabled boolean NOT NULL DEFAULT true,version integer NOT NULL DEFAULT 0,
 approved_by uuid NOT NULL,approved_at timestamptz NOT NULL DEFAULT now(),approval_note text NOT NULL,
 UNIQUE(property_id,code),UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE linen_batches (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,spec_id uuid NOT NULL,
 batch_reference varchar(100) NOT NULL,batch_key text NOT NULL,spec_snapshot jsonb NOT NULL,
 laundry_name varchar(200) NOT NULL,laundry_contact varchar(300) NOT NULL,dispatch_counterparty varchar(200) NOT NULL,
 sent_quantity integer NOT NULL CHECK(sent_quantity BETWEEN 1 AND 1000000000),sent_by uuid NOT NULL,sent_at timestamptz NOT NULL DEFAULT now(),
 expected_date date NOT NULL,dispatch_note text NOT NULL,
 accepted_quantity integer NOT NULL DEFAULT 0 CHECK(accepted_quantity>=0),held_quantity integer NOT NULL DEFAULT 0 CHECK(held_quantity>=0),
 status text NOT NULL DEFAULT 'IN_LAUNDRY' CHECK(status IN ('IN_LAUNDRY','PART_RETURNED','RETURNED','CLOSE_REVIEW','SHORTAGE_CLOSED')),
 version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 closure_requested_by uuid,closure_requested_at timestamptz,closure_note text,closure_quantity integer,
 closed_by uuid,closed_at timestamptz,closure_approval_note text,
 CHECK(accepted_quantity+held_quantity<=sent_quantity),
 CHECK((status='IN_LAUNDRY' AND accepted_quantity+held_quantity=0) OR (status='PART_RETURNED' AND accepted_quantity+held_quantity>0 AND accepted_quantity+held_quantity<sent_quantity) OR (status='RETURNED' AND accepted_quantity+held_quantity=sent_quantity) OR status IN ('CLOSE_REVIEW','SHORTAGE_CLOSED')),
 CHECK((status IN ('CLOSE_REVIEW','SHORTAGE_CLOSED') AND closure_requested_by IS NOT NULL AND closure_requested_at IS NOT NULL AND closure_note IS NOT NULL AND closure_quantity IS NOT NULL AND closure_quantity>0 AND closure_quantity=sent_quantity-accepted_quantity-held_quantity) OR (status NOT IN ('CLOSE_REVIEW','SHORTAGE_CLOSED') AND closure_requested_by IS NULL AND closure_requested_at IS NULL AND closure_note IS NULL AND closure_quantity IS NULL)),
 CHECK((status='SHORTAGE_CLOSED' AND closed_by IS NOT NULL AND closed_by<>sent_by AND closed_by<>closure_requested_by AND closed_at IS NOT NULL AND closure_approval_note IS NOT NULL) OR (status<>'SHORTAGE_CLOSED' AND closed_by IS NULL AND closed_at IS NULL AND closure_approval_note IS NULL)),
 UNIQUE(property_id,batch_key),UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,spec_id) REFERENCES linen_specs(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,sent_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,closure_requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,closed_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX linen_batches_queue ON linen_batches(property_id,status,sent_at DESC);
CREATE TABLE linen_returns (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,
 return_reference varchar(100) NOT NULL,return_key text NOT NULL,
 accepted_quantity integer NOT NULL CHECK(accepted_quantity>=0),held_quantity integer NOT NULL CHECK(held_quantity>=0),
 CHECK(accepted_quantity+held_quantity BETWEEN 1 AND 1000000000),
 counterparty varchar(200) NOT NULL,quality_note text NOT NULL,received_by uuid NOT NULL,received_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(batch_id,return_key),UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id) REFERENCES linen_batches(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,received_by) REFERENCES app_users(tenant_id,id)
);
