CREATE TABLE linen_charge_terms (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,
 unit_price numeric(18,4) NOT NULL CHECK(unit_price>=0),
 basis text NOT NULL DEFAULT 'ORIGINAL_ACCEPTED' CHECK(basis='ORIGINAL_ACCEPTED'),
 currency text NOT NULL DEFAULT 'CNY' CHECK(currency='CNY'),
 price_basis text NOT NULL DEFAULT 'TAX_INCLUDED_EX_FREIGHT' CHECK(price_basis='TAX_INCLUDED_EX_FREIGHT'),
 evidence_reference varchar(1000) NOT NULL CHECK(length(trim(evidence_reference))>0),note text NOT NULL CHECK(length(trim(note))>0),
 created_by uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','CANCELLED')),
 decided_by uuid,decided_at timestamptz,decision_note text,
 CHECK((status='REVIEW' AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status<>'APPROVED' OR decided_by<>created_by),
 UNIQUE(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id) REFERENCES linen_batches(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_charge_terms_active ON linen_charge_terms(batch_id) WHERE status IN ('REVIEW','APPROVED');
CREATE TABLE linen_bills (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,terms_id uuid NOT NULL,
 supplier_name varchar(200) NOT NULL,supplier_key text NOT NULL,bill_number varchar(100) NOT NULL,bill_number_key text NOT NULL,
 bill_date date NOT NULL,evidence_reference varchar(1000) NOT NULL,
 quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000000000),unit_price numeric(18,4) NOT NULL CHECK(unit_price>=0),amount numeric(30,2) NOT NULL CHECK(amount>=0),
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
 UNIQUE(tenant_id,property_id,id),UNIQUE(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id) REFERENCES linen_batches(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,terms_id) REFERENCES linen_charge_terms(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,confirmed_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,voided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_bill_identity ON linen_bills(tenant_id,supplier_key,bill_number_key) WHERE status<>'VOID';
CREATE INDEX linen_bill_queue ON linen_bills(property_id,status,created_at DESC);
CREATE TABLE linen_bill_allocations (
 tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,bill_id uuid NOT NULL,receipt_id uuid NOT NULL,
 quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000000000),PRIMARY KEY(bill_id,receipt_id),
 FOREIGN KEY(tenant_id,property_id,batch_id,bill_id) REFERENCES linen_bills(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,receipt_id) REFERENCES linen_returns(tenant_id,property_id,batch_id,id)
);
