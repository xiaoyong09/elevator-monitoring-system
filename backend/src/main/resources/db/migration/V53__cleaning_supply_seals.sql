CREATE FUNCTION validate_cleaning_supply_definition() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_id uuid; config cleaning_supply_plans; amount integer;
BEGIN
 owner_id=(to_jsonb(NEW)->>'task_id')::uuid;
 SELECT * INTO config FROM cleaning_supply_plans WHERE task_id=owner_id;
 SELECT count(*) INTO amount FROM cleaning_supply_items WHERE task_id=owner_id;
 IF amount NOT BETWEEN 1 AND 20 OR NOT EXISTS(SELECT 1 FROM tasks t JOIN cleaning_jobs j ON j.task_id=t.id JOIN locations l ON l.id=config.store_id
  WHERE t.id=owner_id AND t.category='CLEANING' AND j.cleaning_type=config.cleaning_type AND j.cleaning_type<>'PUBLIC' AND l.kind='STORE')
 THEN RAISE EXCEPTION 'Room supply definition must match the cleaning job and 1-20 approved items'; END IF;
 RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER cleaning_supply_definition_integrity AFTER INSERT ON cleaning_supply_plans DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_cleaning_supply_definition();
CREATE FUNCTION guard_cleaning_supply_append() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_TABLE_NAME='cleaning_supply_items' THEN
  IF NOT EXISTS(SELECT 1 FROM cleaning_supply_plans WHERE task_id=NEW.task_id AND approved_at=transaction_timestamp())
  THEN RAISE EXCEPTION 'Approved supply item set is sealed'; END IF;
 ELSE
  IF NOT EXISTS(SELECT 1 FROM cleaning_supply_receipts WHERE id=NEW.receipt_id AND created_at=transaction_timestamp())
  THEN RAISE EXCEPTION 'Committed supply receipt item set is sealed'; END IF;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_supply_item_sealed BEFORE INSERT ON cleaning_supply_items FOR EACH ROW EXECUTE FUNCTION guard_cleaning_supply_append();
CREATE TRIGGER cleaning_supply_line_sealed BEFORE INSERT ON cleaning_supply_receipt_lines FOR EACH ROW EXECUTE FUNCTION guard_cleaning_supply_append();
CREATE FUNCTION protect_room_supply_movement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM cleaning_supply_receipt_lines WHERE stock_movement_id=OLD.id)
 THEN RAISE EXCEPTION 'Room supply stock movement is retained with the physical receipt'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_supply_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_room_supply_movement();
CREATE FUNCTION guard_room_supply_acceptance() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.status='CLOSED' AND OLD.status IS DISTINCT FROM NEW.status AND NEW.category='CLEANING'
  AND EXISTS(SELECT 1 FROM cleaning_supply_plans WHERE task_id=NEW.id) THEN
  IF NOT EXISTS(SELECT 1 FROM cleaning_supply_receipts WHERE task_id=NEW.id AND kind='INITIAL')
   OR EXISTS(SELECT 1 FROM cleaning_supply_items p WHERE p.task_id=NEW.id AND p.required_for_acceptance
    AND COALESCE((SELECT sum(CASE WHEN r.kind='INITIAL' THEN l.missing_quantity ELSE -l.placed_quantity END)
     FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p.id),0)>0)
  THEN RAISE EXCEPTION 'Required room supply confirmation or shortage remains open'; END IF;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_supply_acceptance BEFORE UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION guard_room_supply_acceptance();
