CREATE TABLE material_handovers (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL,
 kind text NOT NULL CHECK(kind IN ('ISSUE','CART_TRANSFER','SUPPLY_TRANSFER')),
 cart_id uuid NOT NULL, source_store_id uuid, task_id uuid, recipient_id uuid NOT NULL, requested_by uuid NOT NULL,
 note text NOT NULL CHECK(length(btrim(note)) BETWEEN 1 AND 2000), source_content text NOT NULL, source_sha256 text NOT NULL,
 status text NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','ACCEPTED','DECLINED','CANCELLED')),
 version integer NOT NULL DEFAULT 0, created_at timestamptz NOT NULL DEFAULT now(),
 decided_by uuid, decided_at timestamptz, decision_note text, stock_movement_ids jsonb,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,cart_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,source_store_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_supply_plans(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,recipient_id) REFERENCES app_users(tenant_id,id), FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK((kind='ISSUE')=(source_store_id IS NOT NULL)), CHECK((kind='SUPPLY_TRANSFER')=(task_id IS NOT NULL)),
 CHECK(source_store_id IS NULL OR source_store_id<>cart_id),
 CHECK((status='PENDING')=(decided_at IS NULL)), CHECK((decided_at IS NULL)=(decided_by IS NULL)),
 CHECK(status NOT IN ('ACCEPTED','DECLINED') OR decided_by=recipient_id)
);
CREATE UNIQUE INDEX material_one_cart_pending ON material_handovers(cart_id) WHERE status='PENDING' AND kind IN ('ISSUE','CART_TRANSFER');
CREATE UNIQUE INDEX material_one_supply_pending ON material_handovers(task_id) WHERE status='PENDING' AND kind='SUPPLY_TRANSFER';
CREATE INDEX material_personal_pending ON material_handovers(property_id,recipient_id,status,created_at DESC);
CREATE TABLE material_cart_custodies (
 cart_id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, holder_id uuid, version integer NOT NULL DEFAULT 0,
 last_handover_id uuid, updated_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(tenant_id,property_id,cart_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,holder_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id,last_handover_id) REFERENCES material_handovers(tenant_id,property_id,id)
);
CREATE TABLE material_supply_responsibilities (
 task_id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, responsible_id uuid NOT NULL,
 version integer NOT NULL, last_handover_id uuid NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_supply_plans(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,responsible_id) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,property_id,last_handover_id) REFERENCES material_handovers(tenant_id,property_id,id)
);
ALTER TABLE cleaning_supply_receipts ADD COLUMN delegation_id uuid;
ALTER TABLE cleaning_supply_receipts ADD CONSTRAINT supply_receipt_delegation FOREIGN KEY(tenant_id,property_id,delegation_id) REFERENCES material_handovers(tenant_id,property_id,id);
CREATE FUNCTION protect_material_handover() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Material handover history is retained'; END IF;
 IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.kind,NEW.cart_id,NEW.source_store_id,NEW.task_id,NEW.recipient_id,NEW.requested_by,NEW.note,NEW.source_content,NEW.source_sha256,NEW.created_at)
 IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.kind,OLD.cart_id,OLD.source_store_id,OLD.task_id,OLD.recipient_id,OLD.requested_by,OLD.note,OLD.source_content,OLD.source_sha256,OLD.created_at)
 OR OLD.status<>'PENDING' OR NEW.status='PENDING' OR NEW.version<>OLD.version+1
 THEN RAISE EXCEPTION 'Material handover source and final decision are frozen'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER material_handover_frozen BEFORE UPDATE OR DELETE ON material_handovers FOR EACH ROW EXECUTE FUNCTION protect_material_handover();
CREATE FUNCTION protect_material_responsibility() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE transfer material_handovers;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Material responsibility history is retained'; END IF;
 IF TG_TABLE_NAME='material_cart_custodies' THEN
  IF NEW.holder_id IS NULL AND NEW.version=0 AND TG_OP='INSERT' THEN RETURN NEW; END IF;
 END IF;
 SELECT * INTO transfer FROM material_handovers WHERE id=NEW.last_handover_id;
 IF transfer.status<>'ACCEPTED' OR transfer.tenant_id<>NEW.tenant_id OR transfer.property_id<>NEW.property_id THEN RAISE EXCEPTION 'Responsibility requires accepted original handover'; END IF;
 IF TG_OP='UPDATE' AND NEW.version<>OLD.version+1 THEN RAISE EXCEPTION 'Responsibility version must advance'; END IF;
 IF TG_TABLE_NAME='material_cart_custodies' THEN
  IF transfer.kind NOT IN ('ISSUE','CART_TRANSFER') OR transfer.cart_id<>NEW.cart_id OR transfer.recipient_id<>NEW.holder_id THEN RAISE EXCEPTION 'Cart responsibility differs from recipient'; END IF;
 ELSE
  IF transfer.kind<>'SUPPLY_TRANSFER' OR transfer.task_id<>NEW.task_id OR transfer.recipient_id<>NEW.responsible_id THEN RAISE EXCEPTION 'Supply responsibility differs from recipient'; END IF;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER material_cart_responsibility BEFORE INSERT OR UPDATE OR DELETE ON material_cart_custodies FOR EACH ROW EXECUTE FUNCTION protect_material_responsibility();
CREATE TRIGGER material_supply_responsibility BEFORE INSERT OR UPDATE OR DELETE ON material_supply_responsibilities FOR EACH ROW EXECUTE FUNCTION protect_material_responsibility();
CREATE OR REPLACE FUNCTION validate_cleaning_supply_actor() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE delegated material_supply_responsibilities;
BEGIN
 IF NEW.kind='SUPPLEMENT' AND EXISTS(SELECT 1 FROM tasks WHERE id=NEW.task_id AND status='CLOSED') THEN
  SELECT * INTO delegated FROM material_supply_responsibilities WHERE task_id=NEW.task_id;
  IF delegated.task_id IS NOT NULL THEN
   IF delegated.responsible_id<>NEW.actor_id OR NEW.delegation_id IS DISTINCT FROM delegated.last_handover_id
    OR NOT EXISTS(SELECT 1 FROM cleaning_jobs WHERE task_id=NEW.task_id AND round_number=NEW.round_number)
   THEN RAISE EXCEPTION 'Closed supply supplement requires current accepted responsibility'; END IF;
   RETURN NEW;
  END IF;
 END IF;
 IF NEW.delegation_id IS NOT NULL OR NOT EXISTS(SELECT 1 FROM tasks t JOIN cleaning_jobs j ON j.task_id=t.id
  WHERE t.id=NEW.task_id AND t.assignee_id=NEW.actor_id AND j.started_by=NEW.actor_id
  AND j.round_number=NEW.round_number AND j.started_at IS NOT NULL AND t.status<>'CANCELLED'
  AND (NEW.kind='SUPPLEMENT' OR t.status IN ('IN_PROGRESS','REWORK')))
 THEN RAISE EXCEPTION 'Supply receipt requires original cleaning actor or accepted supplement responsibility'; END IF;
 RETURN NEW;
END;
$$;
CREATE FUNCTION protect_material_stock_fact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM material_handovers WHERE stock_movement_ids ? OLD.id::text) THEN RAISE EXCEPTION 'Accepted cart issue movement is retained'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END;
$$;
CREATE TRIGGER material_issue_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_material_stock_fact();
