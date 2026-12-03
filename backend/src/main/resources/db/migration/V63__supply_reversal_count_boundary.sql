-- A later approved physical count can already have absorbed an erroneous original outflow.
-- Its relationship to the misrecord must be reconciled before crediting stock again.
CREATE FUNCTION cleaning_supply_reversal_counted(line_id uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
 SELECT EXISTS(SELECT 1 FROM cleaning_supply_receipt_lines l JOIN stock_movements m ON m.id=l.stock_movement_id
  JOIN stock_counts c ON c.item_id=m.item_id AND c.location_id=m.from_location_id
  WHERE l.id=line_id AND c.status='APPROVED' AND c.approved_at>=m.created_at);
$$;
CREATE FUNCTION guard_supply_reversal_count_boundary() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (TG_OP='INSERT' OR NEW.status='APPROVED') AND cleaning_supply_reversal_counted(NEW.receipt_line_id)
 THEN RAISE EXCEPTION 'Later approved physical count requires linked reconciliation before stock reversal'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER supply_reversal_count_boundary BEFORE INSERT OR UPDATE ON cleaning_supply_placement_reversals FOR EACH ROW EXECUTE FUNCTION guard_supply_reversal_count_boundary();
