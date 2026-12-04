-- Both physical counts already rebase stock. Correct effective return facts only.
ALTER TABLE material_return_postings ADD COLUMN posting_mode text NOT NULL DEFAULT 'DIRECT';
ALTER TABLE material_return_postings ADD COLUMN debit_count_id uuid REFERENCES stock_counts(id);
ALTER TABLE material_return_postings ADD COLUMN credit_count_id uuid REFERENCES stock_counts(id);
DO $$ DECLARE c record; BEGIN
 FOR c IN SELECT conname FROM pg_constraint WHERE conrelid='material_return_postings'::regclass AND contype='c' AND pg_get_constraintdef(oid) LIKE '%movement_id IS NOT NULL%'
 LOOP EXECUTE format('ALTER TABLE material_return_postings DROP CONSTRAINT %I',c.conname); END LOOP;
END $$;
ALTER TABLE material_return_postings ADD CONSTRAINT return_posting_mode CHECK(
 (posting_mode='DIRECT' AND debit_count_id IS NULL AND credit_count_id IS NULL AND ((status='POSTED')=(movement_id IS NOT NULL))) OR
 (posting_mode='COUNT_LINKED' AND debit_count_id IS NOT NULL AND credit_count_id IS NOT NULL AND debit_count_id<>credit_count_id AND movement_id IS NULL));

CREATE FUNCTION material_return_latest_count(return_id uuid,location uuid) RETURNS uuid LANGUAGE sql STABLE AS $$
 SELECT n.id FROM stock_movements original JOIN stock_counts n ON n.tenant_id=original.tenant_id AND n.property_id=original.property_id AND n.item_id=original.item_id
 WHERE original.id=return_id AND original.kind='RETURN' AND location IN (original.from_location_id,original.to_location_id)
  AND n.location_id=location AND n.status='APPROVED' AND n.approved_at>=original.created_at
 ORDER BY n.approved_at DESC,n.id DESC LIMIT 1;
$$;
CREATE FUNCTION material_return_count_snapshot(count_id uuid) RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('id',id,'tenantId',tenant_id,'propertyId',property_id,'itemId',item_id,'locationId',location_id,
  'bookQuantity',book_quantity,'bookVersion',book_version,'countedQuantity',counted_quantity,'counterId',counter_id,
  'approvedBy',approved_by,'countedAt',counted_at,'approvedAt',approved_at,'status',status,'version',version,'movementId',movement_id,
  'counterName',(SELECT display_name FROM app_users WHERE id=counter_id),'approverName',(SELECT display_name FROM app_users WHERE id=approved_by),
  'countNote',count_note,'approvalNote',approval_note)
 FROM stock_counts WHERE id=count_id;
$$;
CREATE FUNCTION material_return_count_valid(return_id uuid,count_id uuid,location uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
 SELECT EXISTS(SELECT 1 FROM stock_movements original JOIN stock_counts n ON n.id=count_id
  WHERE original.id=return_id AND original.kind='RETURN' AND n.tenant_id=original.tenant_id AND n.property_id=original.property_id
   AND n.item_id=original.item_id AND n.location_id=location AND location IN (original.from_location_id,original.to_location_id)
   AND n.status='APPROVED' AND n.counted_at>=original.created_at AND n.approved_at>=original.created_at
   AND n.id=material_return_latest_count(return_id,location));
$$;
CREATE FUNCTION material_return_counts_ready(return_id uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
 SELECT COALESCE((SELECT material_return_count_valid(original.id,material_return_latest_count(original.id,original.to_location_id),original.to_location_id)
  AND material_return_count_valid(original.id,material_return_latest_count(original.id,original.from_location_id),original.from_location_id)
  FROM stock_movements original WHERE original.id=return_id AND original.kind='RETURN'),false);
$$;

CREATE OR REPLACE FUNCTION protect_material_return_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c material_correction_cases; original stock_movements; snapshot jsonb;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Posting evidence is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Posting must start in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR
   ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.case_id,NEW.source_content,NEW.source_sha256,NEW.requested_by,NEW.requested_at,NEW.reason,NEW.ledger_reference,NEW.posting_mode,NEW.debit_count_id,NEW.credit_count_id)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.case_id,OLD.source_content,OLD.source_sha256,OLD.requested_by,OLD.requested_at,OLD.reason,OLD.ledger_reference,OLD.posting_mode,OLD.debit_count_id,OLD.credit_count_id)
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
  OR EXISTS(SELECT 1 FROM stock_counts n WHERE n.id IN (NEW.debit_count_id,NEW.credit_count_id) AND NEW.decided_by IN (n.counter_id,n.approved_by)))
 THEN RAISE EXCEPTION 'Original fact, posting and count participants cannot independently decide their posting'; END IF;
 IF TG_OP='INSERT' OR NEW.status='POSTED' THEN
  IF NEW.posting_mode='DIRECT' THEN
   IF snapshot ? 'countLinked' OR EXISTS(SELECT 1 FROM stock_counts n WHERE n.tenant_id=NEW.tenant_id AND n.property_id=NEW.property_id AND n.item_id=original.item_id AND n.location_id IN (original.from_location_id,original.to_location_id) AND n.status='APPROVED' AND n.approved_at>=original.created_at)
   THEN RAISE EXCEPTION 'Later approved count blocks direct original-return correction'; END IF;
  ELSE
   IF snapshot->>'countLinked' IS DISTINCT FROM 'true' OR snapshot->>'countLinkReady' IS DISTINCT FROM 'true'
    OR NOT material_return_count_valid(original.id,NEW.debit_count_id,original.to_location_id)
    OR NOT material_return_count_valid(original.id,NEW.credit_count_id,original.from_location_id)
    OR snapshot->'debitCount' IS DISTINCT FROM material_return_count_snapshot(NEW.debit_count_id)
    OR snapshot->'creditCount' IS DISTINCT FROM material_return_count_snapshot(NEW.credit_count_id)
    OR EXISTS(SELECT 1 FROM stock_balances b WHERE b.item_id=original.item_id AND
     ((b.location_id=original.to_location_id AND (b.quantity IS DISTINCT FROM (snapshot->>'debitBalance')::numeric OR b.version IS DISTINCT FROM (snapshot->>'debitVersion')::integer)) OR
      (b.location_id=original.from_location_id AND (b.quantity IS DISTINCT FROM (snapshot->>'creditBalance')::numeric OR b.version IS DISTINCT FROM (snapshot->>'creditVersion')::integer))))
   THEN RAISE EXCEPTION 'Both latest subsequent physical counts and unchanged stock snapshot must be explicitly linked'; END IF;
  END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION validate_material_return_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p material_return_postings; c material_correction_cases; original stock_movements; m stock_movements;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  IF NEW.kind<>'RETURN_REVERSAL' THEN RETURN NULL; END IF;
  SELECT * INTO p FROM material_return_postings WHERE movement_id=NEW.id AND status='POSTED';
 ELSE
  IF NEW.status<>'POSTED' THEN RETURN NULL; END IF;
  p=NEW;
 END IF;
 SELECT * INTO c FROM material_correction_cases WHERE id=p.case_id;
 SELECT * INTO original FROM stock_movements WHERE id=c.source_id;
 SELECT * INTO m FROM stock_movements WHERE id=p.movement_id;
 IF p.id IS NULL OR stock_return_effective(original.id)<0
  OR (p.posting_mode='DIRECT' AND (m.id IS NULL OR m.kind<>'RETURN_REVERSAL' OR m.quantity<>c.quantity
   OR m.tenant_id<>p.tenant_id OR m.property_id<>p.property_id OR m.actor_id<>p.decided_by OR m.item_id<>original.item_id
   OR m.from_location_id IS DISTINCT FROM original.to_location_id OR m.to_location_id IS DISTINCT FROM original.from_location_id
   OR m.source_movement_id IS DISTINCT FROM original.id OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price
   OR m.entered_unit IS DISTINCT FROM p.source_content::jsonb->>'unit'))
  OR (p.posting_mode='COUNT_LINKED' AND (p.movement_id IS NOT NULL OR p.debit_count_id IS NULL OR p.credit_count_id IS NULL))
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.action='MATERIAL_RETURN_POSTED' AND a.actor_id=p.decided_by AND a.details->>'movementId'=COALESCE(m.id::text,'NONE') AND a.details->>'sourceSha256'=p.source_sha256
   AND (p.posting_mode='DIRECT' OR (a.details->>'postingMode'='COUNT_LINKED' AND a.details->>'noStockAdjustment'='true' AND a.details->>'debitCountId'=p.debit_count_id::text AND a.details->>'creditCountId'=p.credit_count_id::text)))<>1
 THEN RAISE EXCEPTION 'Return posting needs exact original facts, count-aware stock treatment and immutable audit'; END IF;
 RETURN NULL;
END $$;

CREATE FUNCTION protect_return_posting_count_facts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (TG_TABLE_NAME='stock_counts' AND EXISTS(SELECT 1 FROM material_return_postings p WHERE OLD.id IN (p.debit_count_id,p.credit_count_id)))
  OR (TG_TABLE_NAME='stock_movements' AND EXISTS(SELECT 1 FROM material_return_postings p JOIN stock_counts n ON n.id IN (p.debit_count_id,p.credit_count_id) WHERE n.movement_id=OLD.id))
 THEN RAISE EXCEPTION 'Linked original counts and their stock movements are retained'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE TRIGGER return_posting_counts_frozen BEFORE UPDATE OR DELETE ON stock_counts FOR EACH ROW EXECUTE FUNCTION protect_return_posting_count_facts();
CREATE TRIGGER return_posting_count_movements_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_return_posting_count_facts();
