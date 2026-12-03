CREATE TABLE linen_disposals (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,lot_id uuid NOT NULL,
 quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000000000),
 reason text NOT NULL CHECK(reason IN ('WORN','DAMAGED','PERSISTENT_DEFECT','OTHER')),
 method text NOT NULL CHECK(method IN ('DESTROY','RECYCLE')),note text NOT NULL CHECK(length(trim(note))>0),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','DISPOSED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,
 disposed_by uuid,recorded_at timestamptz,disposal_date date,reference varchar(100),reference_key text,witness varchar(200),evidence varchar(1000),disposal_note text,
 CHECK((status='REVIEW' AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','DISPOSED','REJECTED') OR decided_by<>requested_by),
 CHECK((status='DISPOSED' AND disposed_by IS NOT NULL AND disposed_by<>decided_by AND recorded_at IS NOT NULL AND disposal_date IS NOT NULL AND reference IS NOT NULL AND reference_key IS NOT NULL AND witness IS NOT NULL AND evidence IS NOT NULL AND disposal_note IS NOT NULL AND length(trim(reference))>0 AND length(trim(reference_key))>0 AND length(trim(witness))>0 AND length(trim(evidence))>0 AND length(trim(disposal_note))>0) OR (status<>'DISPOSED' AND disposed_by IS NULL AND recorded_at IS NULL AND disposal_date IS NULL AND reference IS NULL AND reference_key IS NULL AND witness IS NULL AND evidence IS NULL AND disposal_note IS NULL)),
 UNIQUE(property_id,reference_key),UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,batch_id,lot_id) REFERENCES linen_quality_lots(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,disposed_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX linen_disposal_origin ON linen_disposals(lot_id,status);
CREATE INDEX linen_disposal_queue ON linen_disposals(property_id,status,requested_at);
