CREATE FUNCTION validate_material_reconciliation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE line jsonb; original jsonb; result jsonb; c stock_counts; m stock_movements;
BEGIN
 IF TG_OP='INSERT' AND (NEW.status<>'REVIEW' OR NEW.decided_at IS NOT NULL) THEN RAISE EXCEPTION 'Cart reconciliation starts with review'; END IF;
 IF (NEW.source_content::jsonb->>'cartId')::uuid IS DISTINCT FROM NEW.cart_id
  OR jsonb_array_length(NEW.counts)<>jsonb_array_length(NEW.source_content::jsonb->'balances')
  OR (SELECT count(DISTINCT e->>'itemId') FROM jsonb_array_elements(NEW.counts) e)<>jsonb_array_length(NEW.counts)
  OR (SELECT count(DISTINCT e->>'sourceMovementId') FROM jsonb_array_elements(NEW.returns) e)<>jsonb_array_length(NEW.returns)
 THEN RAISE EXCEPTION 'Cart reconciliation needs exact original scope'; END IF;
 FOR line IN SELECT * FROM jsonb_array_elements(NEW.counts) LOOP
  SELECT e INTO original FROM jsonb_array_elements(NEW.source_content::jsonb->'balances') e WHERE e->>'item_id'=line->>'itemId';
  IF original IS NULL OR (line->>'quantity')::numeric<0
   OR ((line->>'quantity')::numeric<>(original->>'quantity')::numeric AND length(btrim(COALESCE(line->>'note','')))=0)
  THEN RAISE EXCEPTION 'Cart count must preserve original item and difference reason'; END IF;
  IF NEW.status='APPROVED' THEN
   SELECT e INTO result FROM jsonb_array_elements(NEW.count_results) e WHERE e->>'itemId'=line->>'itemId';
   SELECT * INTO c FROM stock_counts WHERE id=(result->>'countId')::uuid;
   IF c.id IS NULL OR c.tenant_id<>NEW.tenant_id OR c.property_id<>NEW.property_id OR c.location_id<>NEW.cart_id
    OR c.item_id<>(line->>'itemId')::uuid OR c.status<>'APPROVED' OR c.counter_id<>NEW.submitted_by OR c.approved_by<>NEW.decided_by
    OR c.book_quantity<>(original->>'quantity')::numeric OR c.book_version<>(original->>'version')::integer
    OR c.counted_quantity<>(line->>'quantity')::numeric OR c.count_note IS DISTINCT FROM line->>'note'
    OR c.counted_quantity-c.book_quantity IS DISTINCT FROM (result->>'difference')::numeric
    OR COALESCE(c.movement_id::text,'NONE') IS DISTINCT FROM result->>'movementId'
   THEN RAISE EXCEPTION 'Approved cart count requires exact independent count evidence'; END IF;
   IF c.movement_id IS NOT NULL THEN
    SELECT * INTO m FROM stock_movements WHERE id=c.movement_id;
    IF m.id IS NULL OR m.item_id<>c.item_id OR m.tenant_id<>NEW.tenant_id OR m.property_id<>NEW.property_id
     OR m.actor_id<>NEW.decided_by OR m.quantity<>abs(c.counted_quantity-c.book_quantity)
     OR m.kind<>(CASE WHEN c.counted_quantity>c.book_quantity THEN 'COUNT_GAIN' ELSE 'COUNT_LOSS' END)
     OR (c.counted_quantity>c.book_quantity AND (m.to_location_id IS DISTINCT FROM NEW.cart_id OR m.from_location_id IS NOT NULL))
     OR (c.counted_quantity<c.book_quantity AND (m.from_location_id IS DISTINCT FROM NEW.cart_id OR m.to_location_id IS NOT NULL))
    THEN RAISE EXCEPTION 'Cart difference stock evidence is inconsistent'; END IF;
   ELSIF c.counted_quantity<>c.book_quantity THEN RAISE EXCEPTION 'Cart difference needs stock movement'; END IF;
  END IF;
 END LOOP;
 FOR line IN SELECT * FROM jsonb_array_elements(NEW.returns) LOOP
  SELECT e INTO original FROM jsonb_array_elements(NEW.source_content::jsonb->'returnSources') e WHERE e->>'id'=line->>'sourceMovementId';
  IF original IS NULL OR (line->>'quantity')::numeric<=0 OR (line->>'quantity')::numeric>(original->>'remaining')::numeric
  THEN RAISE EXCEPTION 'Unused return must retain original issue limit'; END IF;
  IF NEW.status='APPROVED' THEN
   SELECT e INTO result FROM jsonb_array_elements(NEW.return_results) e WHERE e->>'sourceMovementId'=line->>'sourceMovementId';
   SELECT * INTO m FROM stock_movements WHERE id=(result->>'movementId')::uuid;
   IF m.id IS NULL OR m.kind<>'RETURN' OR m.tenant_id<>NEW.tenant_id OR m.property_id<>NEW.property_id OR m.actor_id<>NEW.decided_by
    OR m.source_movement_id IS DISTINCT FROM (line->>'sourceMovementId')::uuid OR m.item_id<>(original->>'item_id')::uuid
    OR m.from_location_id IS DISTINCT FROM NEW.cart_id OR m.to_location_id IS DISTINCT FROM (original->>'from_location_id')::uuid
    OR m.quantity<>(line->>'quantity')::numeric OR m.quantity IS DISTINCT FROM (result->>'quantity')::numeric
   THEN RAISE EXCEPTION 'Unused return requires exact original stock evidence'; END IF;
  END IF;
 END LOOP;
 IF EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.counts) count_line WHERE (count_line->>'quantity')::numeric<
  (SELECT COALESCE(sum((r->>'quantity')::numeric),0) FROM jsonb_array_elements(NEW.returns) r
   JOIN LATERAL(SELECT e FROM jsonb_array_elements(NEW.source_content::jsonb->'returnSources') e WHERE e->>'id'=r->>'sourceMovementId') origin ON true
   WHERE origin.e->>'item_id'=count_line->>'itemId'))
 THEN RAISE EXCEPTION 'Unused returns cannot exceed physical count'; END IF;
 IF NEW.status='APPROVED' AND (jsonb_array_length(NEW.count_results)<>jsonb_array_length(NEW.counts)
  OR jsonb_array_length(NEW.return_results)<>jsonb_array_length(NEW.returns)
  OR (SELECT count(DISTINCT e->>'itemId') FROM jsonb_array_elements(NEW.count_results) e)<>jsonb_array_length(NEW.count_results)
  OR (SELECT count(DISTINCT e->>'sourceMovementId') FROM jsonb_array_elements(NEW.return_results) e)<>jsonb_array_length(NEW.return_results)
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=NEW.id AND a.action='MATERIAL_RECONCILIATION_APPROVED' AND a.actor_id=NEW.decided_by)<>1)
 THEN RAISE EXCEPTION 'Approved reconciliation evidence must be complete'; END IF;
 RETURN NEW;
END;
$$;
CREATE CONSTRAINT TRIGGER material_reconciliation_evidence AFTER INSERT OR UPDATE ON material_reconciliations DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_material_reconciliation();
