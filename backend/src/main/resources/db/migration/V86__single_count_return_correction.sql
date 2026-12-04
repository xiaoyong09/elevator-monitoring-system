-- Explicit mixed correction: one endpoint is rebased by an approved count;
-- only the other endpoint receives the original return correction.
ALTER TABLE material_return_postings ADD COLUMN single_count_id uuid REFERENCES stock_counts(id);
ALTER TABLE material_return_postings ADD COLUMN single_count_side text;
ALTER TABLE material_return_postings DROP CONSTRAINT IF EXISTS return_posting_mode;
ALTER TABLE material_return_postings ADD CONSTRAINT return_posting_mode CHECK(
 (posting_mode='DIRECT' AND debit_count_id IS NULL AND credit_count_id IS NULL AND single_count_id IS NULL AND single_count_side IS NULL AND ((status='POSTED')=(movement_id IS NOT NULL))) OR
 (posting_mode='COUNT_LINKED' AND debit_count_id IS NOT NULL AND credit_count_id IS NOT NULL AND debit_count_id<>credit_count_id AND single_count_id IS NULL AND single_count_side IS NULL AND movement_id IS NULL) OR
 (posting_mode='SINGLE_COUNT' AND single_count_id IS NOT NULL AND single_count_side IS NOT NULL AND single_count_side IN ('DEBIT','CREDIT') AND debit_count_id IS NULL AND credit_count_id IS NULL AND ((status='POSTED')=(movement_id IS NOT NULL)))
);
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_kind;
ALTER TABLE stock_movements DROP CONSTRAINT stock_movement_path;
ALTER TABLE stock_movements DROP CONSTRAINT stock_return_source;
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_kind CHECK(kind IN ('RECEIPT','TRANSFER','CONSUME','RETURN','COUNT_GAIN','COUNT_LOSS','SUPPLY_REVERSAL','RETURN_REVERSAL','OMITTED_REVERSAL','COUNTED_CONSUME','RETURN_REVERSAL_SINGLE'));
ALTER TABLE stock_movements ADD CONSTRAINT stock_movement_path CHECK(
 (kind IN ('RECEIPT','COUNT_GAIN','SUPPLY_REVERSAL','OMITTED_REVERSAL') AND from_location_id IS NULL AND to_location_id IS NOT NULL) OR
 (kind IN ('CONSUME','COUNT_LOSS','COUNTED_CONSUME') AND from_location_id IS NOT NULL AND to_location_id IS NULL) OR
 (kind IN ('TRANSFER','RETURN','RETURN_REVERSAL') AND from_location_id IS NOT NULL AND to_location_id IS NOT NULL AND from_location_id<>to_location_id) OR
 (kind='RETURN_REVERSAL_SINGLE' AND ((from_location_id IS NULL AND to_location_id IS NOT NULL) OR (from_location_id IS NOT NULL AND to_location_id IS NULL))));
ALTER TABLE stock_movements ADD CONSTRAINT stock_return_source CHECK((kind IN ('RETURN','RETURN_REVERSAL','RETURN_REVERSAL_SINGLE'))=(source_movement_id IS NOT NULL));

CREATE FUNCTION material_return_single_count_valid(return_id uuid,count_id uuid,side text) RETURNS boolean LANGUAGE sql STABLE AS $$
 SELECT EXISTS(SELECT 1 FROM stock_movements original JOIN stock_counts n ON n.id=count_id
  WHERE original.id=return_id AND original.kind='RETURN' AND side IN ('DEBIT','CREDIT')
   AND n.tenant_id=original.tenant_id AND n.property_id=original.property_id AND n.item_id=original.item_id
   AND n.location_id=CASE WHEN side='DEBIT' THEN original.to_location_id ELSE original.from_location_id END
   AND n.status='APPROVED' AND n.counted_at>=original.created_at AND n.approved_at>=original.created_at
   AND n.id=material_return_latest_count(return_id,n.location_id));
$$;

CREATE OR REPLACE FUNCTION protect_material_return_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c material_correction_cases; original stock_movements; snapshot jsonb; other_location uuid; count_location uuid;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Posting evidence is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Posting must start in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR
   ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.case_id,NEW.source_content,NEW.source_sha256,NEW.requested_by,NEW.requested_at,NEW.reason,NEW.ledger_reference,NEW.posting_mode,NEW.debit_count_id,NEW.credit_count_id,NEW.single_count_id,NEW.single_count_side)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.case_id,OLD.source_content,OLD.source_sha256,OLD.requested_by,OLD.requested_at,OLD.reason,OLD.ledger_reference,OLD.posting_mode,OLD.debit_count_id,OLD.credit_count_id,OLD.single_count_id,OLD.single_count_side)
  THEN RAISE EXCEPTION 'Original posting request, count links and final result are frozen'; END IF;
 END IF;
 SELECT * INTO c FROM material_correction_cases WHERE id=NEW.case_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id;
 SELECT * INTO original FROM stock_movements WHERE id=c.source_id;
 snapshot=NEW.source_content::jsonb;
 IF c.id IS NULL OR c.kind<>'RETURN_FACT' OR c.status<>'VERIFIED' OR original.kind<>'RETURN'
  OR snapshot->>'caseId' IS DISTINCT FROM c.id::text OR snapshot->>'caseSha256' IS DISTINCT FROM c.source_sha256
  OR snapshot->>'returnId' IS DISTINCT FROM original.id::text OR (snapshot->>'quantity')::numeric IS DISTINCT FROM c.quantity
 THEN RAISE EXCEPTION 'Posting must bind a verified original return fact'; END IF;
 IF NEW.status IN ('POSTED','REJECTED') AND (NEW.decided_by IN (NEW.requested_by,c.requested_by,c.decided_by,original.actor_id)
  OR EXISTS(SELECT 1 FROM stock_counts n WHERE n.id IN (NEW.debit_count_id,NEW.credit_count_id,NEW.single_count_id) AND NEW.decided_by IN (n.counter_id,n.approved_by)))
 THEN RAISE EXCEPTION 'Original fact, posting and count participants cannot independently decide their posting'; END IF;
 IF TG_OP='INSERT' OR NEW.status='POSTED' THEN
  IF NEW.posting_mode='DIRECT' THEN
   IF snapshot ? 'countLinked' OR snapshot ? 'singleCountLinked' OR EXISTS(SELECT 1 FROM stock_counts n WHERE n.tenant_id=NEW.tenant_id AND n.property_id=NEW.property_id AND n.item_id=original.item_id AND n.location_id IN (original.from_location_id,original.to_location_id) AND n.status='APPROVED' AND n.approved_at>=original.created_at)
   THEN RAISE EXCEPTION 'Later approved count blocks direct original-return correction'; END IF;
  ELSIF NEW.posting_mode='COUNT_LINKED' THEN
   IF snapshot->>'countLinked' IS DISTINCT FROM 'true' OR snapshot->>'countLinkReady' IS DISTINCT FROM 'true'
    OR NOT material_return_count_valid(original.id,NEW.debit_count_id,original.to_location_id)
    OR NOT material_return_count_valid(original.id,NEW.credit_count_id,original.from_location_id)
    OR snapshot->'debitCount' IS DISTINCT FROM material_return_count_snapshot(NEW.debit_count_id)
    OR snapshot->'creditCount' IS DISTINCT FROM material_return_count_snapshot(NEW.credit_count_id)
    OR EXISTS(SELECT 1 FROM stock_balances b WHERE b.item_id=original.item_id AND ((b.location_id=original.to_location_id AND (b.quantity IS DISTINCT FROM (snapshot->>'debitBalance')::numeric OR b.version IS DISTINCT FROM (snapshot->>'debitVersion')::integer)) OR (b.location_id=original.from_location_id AND (b.quantity IS DISTINCT FROM (snapshot->>'creditBalance')::numeric OR b.version IS DISTINCT FROM (snapshot->>'creditVersion')::integer))))
   THEN RAISE EXCEPTION 'Both latest subsequent physical counts and unchanged stock snapshot must be explicitly linked'; END IF;
  ELSIF NEW.posting_mode='SINGLE_COUNT' THEN
   count_location=CASE WHEN NEW.single_count_side='DEBIT' THEN original.to_location_id ELSE original.from_location_id END;
   other_location=CASE WHEN NEW.single_count_side='DEBIT' THEN original.from_location_id ELSE original.to_location_id END;
   IF snapshot->>'singleCountLinked' IS DISTINCT FROM 'true' OR snapshot->>'singleCountReady' IS DISTINCT FROM 'true' OR snapshot->>'singleCountSide' IS DISTINCT FROM NEW.single_count_side
    OR snapshot->'singleCount' IS DISTINCT FROM material_return_count_snapshot(NEW.single_count_id)
    OR NOT material_return_single_count_valid(original.id,NEW.single_count_id,NEW.single_count_side)
    OR EXISTS(SELECT 1 FROM stock_counts n WHERE n.tenant_id=NEW.tenant_id AND n.property_id=NEW.property_id AND n.item_id=original.item_id AND n.location_id=other_location AND n.status='APPROVED' AND n.approved_at>=original.created_at)
    OR (TG_OP='INSERT' AND EXISTS(SELECT 1 FROM stock_balances b WHERE b.item_id=original.item_id AND b.location_id IN (count_location,other_location) AND ((b.location_id=count_location AND (b.quantity IS DISTINCT FROM CASE WHEN NEW.single_count_side='DEBIT' THEN (snapshot->>'debitBalance')::numeric ELSE (snapshot->>'creditBalance')::numeric END OR b.version IS DISTINCT FROM CASE WHEN NEW.single_count_side='DEBIT' THEN (snapshot->>'debitVersion')::integer ELSE (snapshot->>'creditVersion')::integer END)) OR (b.location_id=other_location AND (b.quantity IS DISTINCT FROM CASE WHEN NEW.single_count_side='DEBIT' THEN (snapshot->>'creditBalance')::numeric ELSE (snapshot->>'debitBalance')::numeric END OR b.version IS DISTINCT FROM CASE WHEN NEW.single_count_side='DEBIT' THEN (snapshot->>'creditVersion')::integer ELSE (snapshot->>'debitVersion')::integer END)))))
   THEN RAISE EXCEPTION 'Single counted return requires one latest count, no opposite count and unchanged snapshot'; END IF;
  END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION validate_material_return_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p material_return_postings; c material_correction_cases; original stock_movements; m stock_movements; source jsonb;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  IF NEW.kind NOT IN ('RETURN_REVERSAL','RETURN_REVERSAL_SINGLE') THEN RETURN NULL; END IF;
  SELECT * INTO p FROM material_return_postings WHERE movement_id=NEW.id AND status='POSTED';
 ELSE
  IF NEW.status<>'POSTED' THEN RETURN NULL; END IF; p=NEW;
 END IF;
 SELECT * INTO c FROM material_correction_cases WHERE id=p.case_id; SELECT * INTO original FROM stock_movements WHERE id=c.source_id; SELECT * INTO m FROM stock_movements WHERE id=p.movement_id; source=p.source_content::jsonb;
 IF p.id IS NULL OR stock_return_effective(original.id)<0
  OR (p.posting_mode='DIRECT' AND (m.id IS NULL OR m.kind<>'RETURN_REVERSAL' OR m.quantity<>c.quantity OR m.tenant_id<>p.tenant_id OR m.property_id<>p.property_id OR m.actor_id<>p.decided_by OR m.item_id<>original.item_id OR m.from_location_id IS DISTINCT FROM original.to_location_id OR m.to_location_id IS DISTINCT FROM original.from_location_id OR m.source_movement_id IS DISTINCT FROM original.id OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price OR m.entered_unit IS DISTINCT FROM source->>'unit'))
  OR (p.posting_mode='COUNT_LINKED' AND (p.movement_id IS NOT NULL OR p.debit_count_id IS NULL OR p.credit_count_id IS NULL))
  OR (p.posting_mode='SINGLE_COUNT' AND (m.id IS NULL OR m.kind<>'RETURN_REVERSAL_SINGLE' OR m.quantity<>c.quantity OR m.tenant_id<>p.tenant_id OR m.property_id<>p.property_id OR m.actor_id<>p.decided_by OR m.item_id<>original.item_id OR m.source_movement_id IS DISTINCT FROM original.id OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price OR m.entered_unit IS DISTINCT FROM source->>'unit' OR (p.single_count_side='DEBIT' AND (m.from_location_id IS NOT NULL OR m.to_location_id IS DISTINCT FROM original.from_location_id)) OR (p.single_count_side='CREDIT' AND (m.from_location_id IS DISTINCT FROM original.to_location_id OR m.to_location_id IS NOT NULL))))
  OR (p.posting_mode='SINGLE_COUNT' AND (
   NOT material_return_single_count_valid(original.id,p.single_count_id,p.single_count_side)
   OR EXISTS(SELECT 1 FROM stock_counts n WHERE n.item_id=original.item_id AND n.location_id=CASE WHEN p.single_count_side='DEBIT' THEN original.from_location_id ELSE original.to_location_id END AND n.status='APPROVED' AND n.approved_at>=original.created_at)
   OR NOT EXISTS(SELECT 1 FROM stock_balances b WHERE b.item_id=original.item_id AND b.location_id=original.to_location_id AND b.quantity=(source->>'debitBalance')::numeric-CASE WHEN p.single_count_side='CREDIT' THEN c.quantity ELSE 0 END AND b.version=(source->>'debitVersion')::integer+CASE WHEN p.single_count_side='CREDIT' THEN 1 ELSE 0 END)
   OR NOT EXISTS(SELECT 1 FROM stock_balances b WHERE b.item_id=original.item_id AND b.location_id=original.from_location_id AND b.quantity=(source->>'creditBalance')::numeric+CASE WHEN p.single_count_side='DEBIT' THEN c.quantity ELSE 0 END AND b.version=(source->>'creditVersion')::integer+CASE WHEN p.single_count_side='DEBIT' THEN 1 ELSE 0 END)
   OR m.entered_quantity IS DISTINCT FROM c.quantity OR m.conversion_factor IS DISTINCT FROM 1
   OR (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.actor_id=p.decided_by AND a.action='STOCK_RETURN_REVERSAL_SINGLE' AND a.details->>'postingId'=p.id::text AND a.details->>'countedSide'=p.single_count_side AND a.details->>'doesNotChangeCountedSide'='true')<>1))
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='MATERIAL_RETURN_POSTED' AND a.actor_id=p.decided_by AND a.details->>'movementId'=COALESCE(m.id::text,'NONE') AND a.details->>'sourceSha256'=p.source_sha256 AND (p.posting_mode='DIRECT' OR (p.posting_mode='COUNT_LINKED' AND a.details->>'postingMode'='COUNT_LINKED' AND a.details->>'noStockAdjustment'='true' AND a.details->>'debitCountId'=p.debit_count_id::text AND a.details->>'creditCountId'=p.credit_count_id::text) OR (p.posting_mode='SINGLE_COUNT' AND a.details->>'postingMode'='SINGLE_COUNT' AND a.details->>'singleCountId'=p.single_count_id::text AND a.details->>'singleCountSide'=p.single_count_side AND a.details->>'preservedCountedSide'='true')))<>1
 THEN RAISE EXCEPTION 'Return posting needs exact original facts, count-aware stock treatment and immutable audit'; END IF;
 RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION protect_return_posting_count_facts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (TG_TABLE_NAME='stock_counts' AND EXISTS(SELECT 1 FROM material_return_postings p WHERE OLD.id IN (p.debit_count_id,p.credit_count_id,p.single_count_id)))
  OR (TG_TABLE_NAME='stock_movements' AND EXISTS(SELECT 1 FROM material_return_postings p JOIN stock_counts n ON n.id IN (p.debit_count_id,p.credit_count_id,p.single_count_id) WHERE n.movement_id=OLD.id))
 THEN RAISE EXCEPTION 'Linked original counts and their stock movements are retained'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
