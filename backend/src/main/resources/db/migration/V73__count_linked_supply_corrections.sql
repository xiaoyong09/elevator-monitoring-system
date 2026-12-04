-- A later physical count rebases book stock. Correct the original consumption fact
-- without crediting the already counted quantity a second time.
ALTER TABLE cleaning_supply_placement_reversals ADD COLUMN absorbed_quantity integer NOT NULL DEFAULT 0;
ALTER TABLE cleaning_supply_placement_reversals ADD COLUMN absorbed_count_id uuid REFERENCES stock_counts(id);
DO $$ DECLARE c record; BEGIN
 FOR c IN SELECT conname FROM pg_constraint WHERE conrelid='cleaning_supply_placement_reversals'::regclass AND contype='c' AND pg_get_constraintdef(oid) LIKE '%stock_movement_id IS NOT NULL%'
 LOOP EXECUTE format('ALTER TABLE cleaning_supply_placement_reversals DROP CONSTRAINT %I',c.conname); END LOOP;
END $$;
ALTER TABLE cleaning_supply_placement_reversals ADD CONSTRAINT reversal_count_absorption CHECK(
 absorbed_quantity IN (0,quantity) AND ((absorbed_quantity>0)=(absorbed_count_id IS NOT NULL))
 AND ((status='APPROVED' AND absorbed_quantity=0)=(stock_movement_id IS NOT NULL)));
ALTER FUNCTION cleaning_supply_placement_source(uuid) RENAME TO cleaning_supply_placement_source_v71;
CREATE FUNCTION cleaning_supply_latest_count(line_id uuid) RETURNS uuid LANGUAGE sql STABLE AS $$
 SELECT c.id FROM cleaning_supply_receipt_lines l JOIN stock_movements m ON m.id=l.stock_movement_id
 JOIN stock_counts c ON c.item_id=m.item_id AND c.location_id=m.from_location_id
 WHERE l.id=line_id AND c.status='APPROVED' AND c.approved_at>=m.created_at
 ORDER BY c.approved_at DESC,c.id DESC LIMIT 1;
$$;
CREATE FUNCTION cleaning_supply_placement_source(line_id uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT (cleaning_supply_placement_source_v71(line_id)::jsonb || jsonb_build_object('countBoundary',
  (SELECT jsonb_build_object('id',c.id,'bookQuantity',c.book_quantity,'countedQuantity',c.counted_quantity,'counterId',c.counter_id,'approvedBy',c.approved_by,'approvedAt',c.approved_at)
   FROM stock_counts c WHERE c.id=cleaning_supply_latest_count(line_id))))::text;
$$;
CREATE OR REPLACE FUNCTION guard_supply_reversal_count_boundary() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE latest uuid; count_record stock_counts;
BEGIN
 IF TG_OP='UPDATE' AND ROW(NEW.absorbed_count_id,NEW.absorbed_quantity) IS DISTINCT FROM ROW(OLD.absorbed_count_id,OLD.absorbed_quantity)
 THEN RAISE EXCEPTION 'Original count linkage is frozen'; END IF;
 IF TG_OP='INSERT' OR NEW.status='APPROVED' THEN
  latest=cleaning_supply_latest_count(NEW.receipt_line_id);
  IF NEW.absorbed_count_id IS DISTINCT FROM latest OR NEW.absorbed_quantity<>(CASE WHEN latest IS NULL THEN 0 ELSE NEW.quantity END)
  THEN RAISE EXCEPTION 'Latest approved physical count must be explicitly linked; no double stock credit'; END IF;
  IF latest IS NOT NULL AND NEW.status='APPROVED' THEN
   SELECT * INTO count_record FROM stock_counts WHERE id=latest;
   IF NEW.decided_by IN (count_record.counter_id,count_record.approved_by)
   THEN RAISE EXCEPTION 'Original physical count participants cannot decide their own linked correction'; END IF;
  END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION validate_supply_reversal_stock() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c cleaning_supply_placement_reversals; m stock_movements; original stock_movements; plan_item uuid;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  IF NEW.kind<>'SUPPLY_REVERSAL' THEN RETURN NULL; END IF;
  SELECT * INTO c FROM cleaning_supply_placement_reversals WHERE stock_movement_id=NEW.id AND status='APPROVED';
 ELSE
  IF NEW.status<>'APPROVED' THEN RETURN NULL; END IF;
  c=NEW;
 END IF;
 SELECT * INTO m FROM stock_movements WHERE id=c.stock_movement_id;
 SELECT original_stock.* INTO original FROM cleaning_supply_receipt_lines l JOIN stock_movements original_stock ON original_stock.id=l.stock_movement_id WHERE l.id=c.receipt_line_id;
 SELECT plan_item_id INTO plan_item FROM cleaning_supply_receipt_lines WHERE id=c.receipt_line_id;
 IF c.id IS NULL OR (c.absorbed_quantity=0 AND (m.id IS NULL OR m.kind<>'SUPPLY_REVERSAL' OR m.quantity<>c.quantity OR m.tenant_id<>c.tenant_id OR m.property_id<>c.property_id
  OR m.actor_id<>c.decided_by OR m.item_id<>original.item_id OR m.to_location_id IS DISTINCT FROM original.from_location_id OR m.from_location_id IS NOT NULL
  OR m.reference_unit_price IS DISTINCT FROM original.reference_unit_price OR m.entered_unit IS DISTINCT FROM original.entered_unit))
  OR (c.absorbed_quantity=c.quantity AND (c.stock_movement_id IS NOT NULL OR c.absorbed_count_id IS NULL))
  OR cleaning_supply_placed(c.receipt_line_id)<0 OR cleaning_supply_remaining(plan_item)<0
  OR cleaning_supply_missing(plan_item)+cleaning_supply_initial_placed(plan_item)>(SELECT suggested_quantity FROM cleaning_supply_items WHERE id=plan_item)
  OR (SELECT count(*) FROM audit_events WHERE object_id=c.id AND action='SUPPLY_PLACEMENT_REVERSAL_APPROVED' AND actor_id=c.decided_by AND details->>'sourceSha256'=c.source_sha256)<>1
 THEN RAISE EXCEPTION 'Approved placement reversal needs exact original stock, valid effective quantities and audit'; END IF;
 RETURN NULL;
END;
$$;
