CREATE TABLE cleaning_supply_plans (
 task_id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, store_id uuid NOT NULL,
 initial_assignee_id uuid NOT NULL, approved_by uuid NOT NULL, approved_at timestamptz NOT NULL DEFAULT now(),
 approval_note text NOT NULL CHECK(length(btrim(approval_note)) BETWEEN 1 AND 2000), cleaning_type text NOT NULL,
 UNIQUE(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES tasks(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,store_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,initial_assignee_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,approved_by) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE cleaning_supply_items (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, task_id uuid NOT NULL, item_id uuid NOT NULL,
 item_code text NOT NULL, item_name text NOT NULL, unit text NOT NULL,
 suggested_quantity integer NOT NULL CHECK(suggested_quantity BETWEEN 1 AND 1000), required_for_acceptance boolean NOT NULL,
 UNIQUE(task_id,item_id), UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_supply_plans(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,property_id,item_id) REFERENCES items(tenant_id,property_id,id)
);
CREATE TABLE cleaning_supply_receipts (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, task_id uuid NOT NULL,
 kind text NOT NULL CHECK(kind IN ('INITIAL','SUPPLEMENT')), round_number integer NOT NULL CHECK(round_number>=1),
 actor_id uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), note text NOT NULL CHECK(length(btrim(note)) BETWEEN 1 AND 2000),
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_supply_plans(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX cleaning_supply_one_initial ON cleaning_supply_receipts(task_id) WHERE kind='INITIAL';
CREATE TABLE cleaning_supply_receipt_lines (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, receipt_id uuid NOT NULL, plan_item_id uuid NOT NULL,
 placed_quantity integer NOT NULL CHECK(placed_quantity BETWEEN 0 AND 1000), missing_quantity integer NOT NULL CHECK(missing_quantity BETWEEN 0 AND 1000),
 note text NOT NULL DEFAULT '' CHECK(length(note)<=2000), stock_movement_id uuid UNIQUE,
 UNIQUE(receipt_id,plan_item_id),
 FOREIGN KEY(tenant_id,property_id,receipt_id) REFERENCES cleaning_supply_receipts(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,plan_item_id) REFERENCES cleaning_supply_items(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,stock_movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 CHECK((placed_quantity>0)=(stock_movement_id IS NOT NULL)),
 CHECK(missing_quantity=0 OR length(btrim(note))>0)
);
CREATE FUNCTION protect_cleaning_supply_fact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Room supply approval and physical receipts are retained unchanged'; END;
$$;
CREATE TRIGGER cleaning_supply_plan_frozen BEFORE UPDATE OR DELETE ON cleaning_supply_plans FOR EACH ROW EXECUTE FUNCTION protect_cleaning_supply_fact();
CREATE TRIGGER cleaning_supply_item_frozen BEFORE UPDATE OR DELETE ON cleaning_supply_items FOR EACH ROW EXECUTE FUNCTION protect_cleaning_supply_fact();
CREATE TRIGGER cleaning_supply_receipt_frozen BEFORE UPDATE OR DELETE ON cleaning_supply_receipts FOR EACH ROW EXECUTE FUNCTION protect_cleaning_supply_fact();
CREATE TRIGGER cleaning_supply_line_frozen BEFORE UPDATE OR DELETE ON cleaning_supply_receipt_lines FOR EACH ROW EXECUTE FUNCTION protect_cleaning_supply_fact();
CREATE FUNCTION validate_cleaning_supply_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE receipt cleaning_supply_receipts; config cleaning_supply_plans; expected_count integer; actual_count integer;
BEGIN
 SELECT * INTO receipt FROM cleaning_supply_receipts WHERE id=COALESCE((to_jsonb(NEW)->>'receipt_id')::uuid,NEW.id);
 SELECT * INTO config FROM cleaning_supply_plans WHERE task_id=receipt.task_id;
 IF EXISTS(SELECT 1 FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_items p ON p.id=l.plan_item_id
  LEFT JOIN stock_movements m ON m.id=l.stock_movement_id
  WHERE l.receipt_id=receipt.id AND (p.task_id<>receipt.task_id
   OR (l.stock_movement_id IS NOT NULL AND (m.kind<>'CONSUME' OR m.item_id<>p.item_id OR m.from_location_id<>config.store_id OR m.to_location_id IS NOT NULL OR m.quantity<>l.placed_quantity OR m.actor_id<>receipt.actor_id))
   OR (receipt.kind='INITIAL' AND l.placed_quantity+l.missing_quantity>p.suggested_quantity)
   OR (receipt.kind='SUPPLEMENT' AND (l.missing_quantity<>0 OR l.placed_quantity=0))))
 THEN RAISE EXCEPTION 'Room supply receipt differs from approved item, source or exact stock movement'; END IF;
 IF receipt.kind='INITIAL' THEN
  SELECT count(*) INTO expected_count FROM cleaning_supply_items WHERE task_id=receipt.task_id;
  SELECT count(*) INTO actual_count FROM cleaning_supply_receipt_lines WHERE receipt_id=receipt.id;
  IF expected_count<>actual_count THEN RAISE EXCEPTION 'Initial receipt must account for every approved item'; END IF;
 END IF;
 IF EXISTS(SELECT 1 FROM cleaning_supply_items p WHERE p.task_id=receipt.task_id AND
  COALESCE((SELECT sum(l.placed_quantity) FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p.id AND r.kind='SUPPLEMENT'),0)>
  COALESCE((SELECT l.missing_quantity FROM cleaning_supply_receipt_lines l JOIN cleaning_supply_receipts r ON r.id=l.receipt_id WHERE l.plan_item_id=p.id AND r.kind='INITIAL'),0))
 THEN RAISE EXCEPTION 'Supplement exceeds original reported missing quantity'; END IF;
 RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER cleaning_supply_receipt_integrity AFTER INSERT ON cleaning_supply_receipt_lines DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_cleaning_supply_receipt();
CREATE CONSTRAINT TRIGGER cleaning_supply_header_integrity AFTER INSERT ON cleaning_supply_receipts DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_cleaning_supply_receipt();
CREATE FUNCTION validate_cleaning_supply_actor() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM tasks t JOIN cleaning_jobs j ON j.task_id=t.id
  WHERE t.id=NEW.task_id AND t.assignee_id=NEW.actor_id AND j.started_by=NEW.actor_id
  AND j.round_number=NEW.round_number AND j.started_at IS NOT NULL AND t.status<>'CANCELLED'
  AND (NEW.kind='SUPPLEMENT' OR t.status IN ('IN_PROGRESS','REWORK')))
 THEN RAISE EXCEPTION 'Supply receipt requires current cleaning worker and round'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_supply_actor BEFORE INSERT ON cleaning_supply_receipts FOR EACH ROW EXECUTE FUNCTION validate_cleaning_supply_actor();
