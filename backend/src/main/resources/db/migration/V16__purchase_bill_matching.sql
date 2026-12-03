CREATE TABLE purchase_bills (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,purchase_id uuid NOT NULL,
 supplier_name varchar(200) NOT NULL,supplier_key text NOT NULL,bill_number varchar(100) NOT NULL,bill_number_key text NOT NULL,
 bill_date date NOT NULL,evidence_reference varchar(1000) NOT NULL,
 quantity numeric(18,3) NOT NULL CHECK(quantity>0),unit_price numeric(18,4) NOT NULL CHECK(unit_price>=0),amount numeric(30,2) NOT NULL CHECK(amount>=0),
 currency text NOT NULL DEFAULT 'CNY' CHECK(currency='CNY'),price_basis text NOT NULL DEFAULT 'TAX_INCLUDED_EX_FREIGHT' CHECK(price_basis='TAX_INCLUDED_EX_FREIGHT'),
 note text NOT NULL,created_by uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 version integer NOT NULL DEFAULT 0 CHECK(version>=0),status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','SUBMITTED','DISPUTED','CONFIRMED','VOID')),
 submitted_at timestamptz,order_snapshot jsonb,variance jsonb,
 confirmed_by uuid,confirmed_at timestamptz,confirmation_note text,variance_note text,evidence_verified boolean NOT NULL DEFAULT false,
 voided_by uuid,voided_at timestamptz,void_note text,
 CHECK(amount=round(quantity*unit_price,2)),
 CHECK((status='DRAFT' AND submitted_at IS NULL AND order_snapshot IS NULL AND variance IS NULL) OR status='VOID' OR (submitted_at IS NOT NULL AND order_snapshot IS NOT NULL AND variance IS NOT NULL)),
 CHECK((confirmed_by IS NULL AND confirmed_at IS NULL AND confirmation_note IS NULL AND NOT evidence_verified AND status<>'CONFIRMED') OR
       (confirmed_by IS NOT NULL AND confirmed_by<>created_by AND confirmed_at IS NOT NULL AND confirmation_note IS NOT NULL AND evidence_verified AND status IN ('CONFIRMED','VOID'))),
 CHECK((status='VOID' AND voided_by IS NOT NULL AND voided_at IS NOT NULL AND void_note IS NOT NULL) OR (status<>'VOID' AND voided_by IS NULL AND voided_at IS NULL AND void_note IS NULL)),
 UNIQUE(tenant_id,property_id,id),UNIQUE(tenant_id,property_id,purchase_id,id),
 FOREIGN KEY(tenant_id,property_id,purchase_id) REFERENCES purchase_requests(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,confirmed_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,voided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX purchase_bill_identity ON purchase_bills(tenant_id,supplier_key,bill_number_key) WHERE status<>'VOID';
CREATE INDEX purchase_bill_queue ON purchase_bills(property_id,status,created_at DESC);
ALTER TABLE purchase_receipts ADD CONSTRAINT purchase_receipts_bill_scope UNIQUE(tenant_id,property_id,purchase_id,id);
CREATE TABLE purchase_bill_allocations (
 tenant_id uuid NOT NULL,property_id uuid NOT NULL,purchase_id uuid NOT NULL,bill_id uuid NOT NULL,receipt_id uuid NOT NULL,
 quantity numeric(18,3) NOT NULL CHECK(quantity>0),PRIMARY KEY(bill_id,receipt_id),
 FOREIGN KEY(tenant_id,property_id,purchase_id,bill_id) REFERENCES purchase_bills(tenant_id,property_id,purchase_id,id),
 FOREIGN KEY(tenant_id,property_id,purchase_id,receipt_id) REFERENCES purchase_receipts(tenant_id,property_id,purchase_id,id)
);
