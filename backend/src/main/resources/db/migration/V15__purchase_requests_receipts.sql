CREATE TABLE purchase_requests (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,item_id uuid NOT NULL,location_id uuid NOT NULL,
 item_name varchar(150) NOT NULL,item_code text NOT NULL,unit varchar(20) NOT NULL,
 requested_quantity numeric(18,3) NOT NULL CHECK(requested_quantity>0),purpose text NOT NULL,expected_date date NOT NULL,
 requester_id uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),submitted_at timestamptz,
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','SUBMITTED','RETURNED','APPROVED','PART_RECEIVED','RECEIVED','CANCELLED','CLOSED')),
 version integer NOT NULL DEFAULT 0 CHECK(version>=0),review_note text,
 approved_quantity numeric(18,3),received_quantity numeric(18,3) NOT NULL DEFAULT 0 CHECK(received_quantity>=0),
 supplier_name varchar(200),order_reference varchar(100),budget_reference varchar(300),
 agreed_unit_price numeric(18,4),currency text NOT NULL DEFAULT 'CNY' CHECK(currency='CNY'),
 price_basis text NOT NULL DEFAULT 'TAX_INCLUDED_EX_FREIGHT' CHECK(price_basis='TAX_INCLUDED_EX_FREIGHT'),
 approved_by uuid,approved_at timestamptz,approval_note text,ended_by uuid,ended_at timestamptz,end_note text,
 CHECK((approved_by IS NULL AND approved_quantity IS NULL AND approved_at IS NULL AND supplier_name IS NULL AND agreed_unit_price IS NULL AND received_quantity=0 AND status IN ('DRAFT','SUBMITTED','RETURNED','CANCELLED')) OR
       (approved_by IS NOT NULL AND approved_by<>requester_id AND approved_quantity IS NOT NULL AND approved_quantity>0 AND approved_quantity<=requested_quantity AND received_quantity<=approved_quantity AND agreed_unit_price IS NOT NULL AND agreed_unit_price>=0 AND supplier_name IS NOT NULL AND order_reference IS NOT NULL AND budget_reference IS NOT NULL AND approved_at IS NOT NULL AND approval_note IS NOT NULL AND status IN ('APPROVED','PART_RECEIVED','RECEIVED','CLOSED'))),
 CHECK((status='APPROVED' AND received_quantity=0) OR (status='PART_RECEIVED' AND received_quantity>0 AND received_quantity<approved_quantity) OR (status='RECEIVED' AND received_quantity=approved_quantity) OR status NOT IN ('APPROVED','PART_RECEIVED','RECEIVED')),
 CHECK((status IN ('CANCELLED','CLOSED') AND ended_by IS NOT NULL AND ended_at IS NOT NULL AND end_note IS NOT NULL) OR (status NOT IN ('CANCELLED','CLOSED') AND ended_by IS NULL AND ended_at IS NULL AND end_note IS NULL)),
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,location_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,requester_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,ended_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX purchase_property_status ON purchase_requests(property_id,status,created_at DESC);
ALTER TABLE stock_movements ADD COLUMN purchase_id uuid;
ALTER TABLE stock_movements ADD FOREIGN KEY(tenant_id,property_id,purchase_id) REFERENCES purchase_requests(tenant_id,property_id,id);
ALTER TABLE stock_movements ADD CONSTRAINT stock_purchase_receipt CHECK(purchase_id IS NULL OR kind='RECEIPT');
CREATE TABLE purchase_receipts (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,purchase_id uuid NOT NULL,
 quantity numeric(18,3) NOT NULL CHECK(quantity>0),agreed_unit_price numeric(18,4) NOT NULL CHECK(agreed_unit_price>=0),
 delivery_reference varchar(150) NOT NULL,note text NOT NULL,receiver_id uuid NOT NULL,received_at timestamptz NOT NULL DEFAULT now(),movement_id uuid NOT NULL UNIQUE,
 UNIQUE(tenant_id,property_id,id),UNIQUE(purchase_id,delivery_reference),
 FOREIGN KEY(tenant_id,property_id,purchase_id) REFERENCES purchase_requests(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,receiver_id) REFERENCES app_users(tenant_id,id)
);
