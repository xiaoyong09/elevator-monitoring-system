CREATE TABLE material_omitted_postings (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,case_id uuid NOT NULL REFERENCES material_correction_cases(id),
 plan_item_id uuid NOT NULL,task_id uuid NOT NULL,quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 1000),
 source_content text NOT NULL,source_sha256 text NOT NULL,reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),
 ledger_reference text NOT NULL CHECK(length(btrim(ledger_reference)) BETWEEN 1 AND 200),requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','POSTED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,movement_id uuid UNIQUE,
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_supply_plans(tenant_id,property_id,task_id),
 FOREIGN KEY(plan_item_id) REFERENCES cleaning_supply_items(id),FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,property_id,movement_id) REFERENCES stock_movements(tenant_id,property_id,id),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK((status='REVIEW')=(decided_by IS NULL)),CHECK((status='REVIEW')=(decided_at IS NULL)),CHECK((status='POSTED')=(movement_id IS NOT NULL)),
 CHECK((status='REVIEW' AND version=0) OR (status<>'REVIEW' AND version=1 AND length(btrim(decision_note)) BETWEEN 1 AND 2000))
);
CREATE UNIQUE INDEX omitted_posting_one_live ON material_omitted_postings(case_id) WHERE status IN ('REVIEW','POSTED');
CREATE INDEX omitted_posting_history ON material_omitted_postings(property_id,requested_at DESC,id);
CREATE FUNCTION cleaning_supply_omitted(p uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT COALESCE(sum(quantity),0)::bigint FROM material_omitted_postings WHERE plan_item_id=p AND status='POSTED';
$$;
ALTER FUNCTION cleaning_supply_remaining(uuid) RENAME TO cleaning_supply_remaining_v81;
CREATE FUNCTION cleaning_supply_remaining(p uuid) RETURNS bigint LANGUAGE sql STABLE AS $$
 SELECT cleaning_supply_remaining_v81(p)-cleaning_supply_omitted(p);
$$;

CREATE FUNCTION material_omitted_source(case_id uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('format','verified-omitted-posting-v1','caseId',c.id,'caseSha256',c.source_sha256,
  'caseRequesterId',c.requested_by,'caseVerifierId',c.decided_by,'originalActorId',r.actor_id,'initialReceiptId',r.id,
  'planItemId',p.id,'taskId',t.id,'taskVersion',t.version,'taskStatus',t.status,'roomName',room.name,
  'itemId',p.item_id,'itemName',p.item_name,'unit',p.unit,'itemEnabled',i.enabled,'storeId',s.store_id,'storeName',loc.name,
  'storeEnabled',loc.enabled AND loc.kind='STORE','quantity',c.quantity,'actualAt',c.actual_at,'planApprovedAt',s.approved_at,
  'remaining',cleaning_supply_remaining(p.id),'priorOmittedQuantity',cleaning_supply_omitted(p.id),
  'balance',COALESCE(b.quantity,0),'balanceVersion',COALESCE(b.version,0),
  'referencePrice',i.reference_price,'priceBasis','CURRENT_REFERENCE_AT_POSTING_NOT_HISTORICAL_COST',
  'holderId',cust.holder_id,'custodyVersion',COALESCE(cust.version,0),
  'countBlocked',EXISTS(SELECT 1 FROM stock_counts n WHERE n.tenant_id=c.tenant_id AND n.property_id=c.property_id
   AND n.item_id=p.item_id AND n.location_id=s.store_id AND n.status='APPROVED' AND n.approved_at>=c.actual_at))::text
 FROM material_correction_cases c JOIN cleaning_supply_items p ON p.id=c.source_id AND p.tenant_id=c.tenant_id AND p.property_id=c.property_id
 JOIN cleaning_supply_plans s ON s.task_id=p.task_id JOIN tasks t ON t.id=p.task_id JOIN locations room ON room.id=t.location_id
 JOIN cleaning_supply_receipts r ON r.task_id=p.task_id AND r.kind='INITIAL' JOIN items i ON i.id=p.item_id
 JOIN locations loc ON loc.id=s.store_id LEFT JOIN stock_balances b ON b.item_id=p.item_id AND b.location_id=s.store_id
 LEFT JOIN material_cart_custodies cust ON cust.cart_id=s.store_id
 WHERE c.id=case_id AND c.kind='OMITTED_PLACEMENT' AND c.status='VERIFIED';
$$;

CREATE FUNCTION protect_material_omitted_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE c material_correction_cases; source jsonb; actor uuid;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Omitted posting facts are retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Omitted posting starts in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR
   ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.case_id,NEW.plan_item_id,NEW.task_id,NEW.quantity,NEW.source_content,NEW.source_sha256,NEW.reason,NEW.ledger_reference,NEW.requested_by,NEW.requested_at)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.case_id,OLD.plan_item_id,OLD.task_id,OLD.quantity,OLD.source_content,OLD.source_sha256,OLD.reason,OLD.ledger_reference,OLD.requested_by,OLD.requested_at)
  THEN RAISE EXCEPTION 'Original omitted posting and final decision are frozen'; END IF;
 END IF;
 actor=CASE WHEN TG_OP='INSERT' THEN NEW.requested_by ELSE NEW.decided_by END;
 IF NOT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=NEW.tenant_id AND m.property_id=NEW.property_id AND m.user_id=actor
  AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))
 THEN RAISE EXCEPTION 'Omitted stock posting needs current local manager or HQ'; END IF;
 SELECT * INTO c FROM material_correction_cases WHERE id=NEW.case_id AND tenant_id=NEW.tenant_id AND property_id=NEW.property_id;
 source=NEW.source_content::jsonb;
 IF c.id IS NULL OR c.kind<>'OMITTED_PLACEMENT' OR c.status<>'VERIFIED' OR c.source_id<>NEW.plan_item_id OR c.quantity<>NEW.quantity
  OR source->>'caseId' IS DISTINCT FROM c.id::text OR source->>'caseSha256' IS DISTINCT FROM c.source_sha256
  OR source->>'planItemId' IS DISTINCT FROM NEW.plan_item_id::text OR source->>'taskId' IS DISTINCT FROM NEW.task_id::text
  OR (source->>'quantity')::numeric IS DISTINCT FROM NEW.quantity
 THEN RAISE EXCEPTION 'Omitted posting must bind exact verified original plan fact'; END IF;
 IF NEW.status IN ('POSTED','REJECTED') AND NEW.decided_by IN (NEW.requested_by,c.requested_by,c.decided_by,(source->>'originalActorId')::uuid)
 THEN RAISE EXCEPTION 'Original participants cannot decide omitted posting'; END IF;
 IF TG_OP='INSERT' OR NEW.status='POSTED' THEN
  IF source->>'taskStatus'='CANCELLED' OR source->>'countBlocked' IS DISTINCT FROM 'false'
   OR source->>'itemEnabled' IS DISTINCT FROM 'true' OR source->>'storeEnabled' IS DISTINCT FROM 'true'
   OR c.actual_at<(source->>'planApprovedAt')::timestamptz OR c.actual_at>now()
   OR NEW.quantity>(source->>'remaining')::numeric OR NEW.quantity>(source->>'balance')::numeric
  THEN RAISE EXCEPTION 'Omitted posting requires original shortage, stock and no subsequent physical count'; END IF;
  -- Before posting stock is deducted; compare the remaining original facts separately at that point.
  IF TG_OP='INSERT' AND source IS DISTINCT FROM material_omitted_source(c.id)::jsonb
  THEN RAISE EXCEPTION 'Omitted posting source changed'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER omitted_posting_frozen BEFORE INSERT OR UPDATE OR DELETE ON material_omitted_postings FOR EACH ROW EXECUTE FUNCTION protect_material_omitted_posting();

CREATE FUNCTION validate_material_omitted_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p material_omitted_postings; source jsonb; m stock_movements; current_source jsonb;
BEGIN
 IF TG_TABLE_NAME='stock_movements' THEN
  SELECT * INTO p FROM material_omitted_postings WHERE movement_id=NEW.id AND status='POSTED';
  IF p.id IS NULL THEN RETURN NULL; END IF;
 ELSE
  IF NEW.status<>'POSTED' THEN RETURN NULL; END IF; p=NEW;
 END IF;
 source=p.source_content::jsonb;
 SELECT * INTO m FROM stock_movements WHERE id=p.movement_id;
 current_source=material_omitted_source(p.case_id)::jsonb;
 IF m.id IS NULL OR m.kind<>'CONSUME' OR m.tenant_id<>p.tenant_id OR m.property_id<>p.property_id OR m.actor_id<>p.decided_by
  OR m.item_id::text IS DISTINCT FROM source->>'itemId' OR m.from_location_id::text IS DISTINCT FROM source->>'storeId' OR m.to_location_id IS NOT NULL
  OR m.quantity<>p.quantity OR m.entered_quantity<>p.quantity OR m.entered_unit IS DISTINCT FROM source->>'unit' OR m.conversion_factor<>1
  OR m.reference_unit_price IS DISTINCT FROM (source->>'referencePrice')::numeric OR m.source_movement_id IS NOT NULL
  OR cleaning_supply_remaining(p.plan_item_id)<0
  OR (current_source->>'balance')::numeric IS DISTINCT FROM (source->>'balance')::numeric-p.quantity
  OR (current_source->>'balanceVersion')::integer IS DISTINCT FROM (source->>'balanceVersion')::integer+1
  OR (current_source->>'remaining')::numeric IS DISTINCT FROM (source->>'remaining')::numeric-p.quantity
  OR (current_source->>'taskVersion')::integer IS DISTINCT FROM (source->>'taskVersion')::integer+1
  OR (current_source-'balance'-'balanceVersion'-'remaining'-'taskVersion'-'priorOmittedQuantity') IS DISTINCT FROM (source-'balance'-'balanceVersion'-'remaining'-'taskVersion'-'priorOmittedQuantity')
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=p.id AND a.actor_id=p.decided_by AND a.action='MATERIAL_OMITTED_POSTED'
    AND a.details->>'sourceSha256'=p.source_sha256 AND a.details->>'movementId'=m.id::text AND a.details->>'actualAt'=source->>'actualAt')<>1
  OR (SELECT count(*) FROM audit_events a WHERE a.object_id=m.id AND a.actor_id=p.decided_by AND a.action='STOCK_OMITTED_PLACEMENT'
    AND a.details->>'postingId'=p.id::text)<>1
 THEN RAISE EXCEPTION 'Omitted posting requires exact atomic stock, shortage, task version and immutable audit'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER omitted_posting_evidence AFTER INSERT OR UPDATE ON material_omitted_postings DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_material_omitted_posting();
CREATE CONSTRAINT TRIGGER omitted_posting_stock_evidence AFTER INSERT ON stock_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_material_omitted_posting();
CREATE FUNCTION protect_material_omitted_original() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM material_omitted_postings p WHERE p.movement_id=OLD.id) THEN RAISE EXCEPTION 'Omitted posting stock movement is retained'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $$;
CREATE TRIGGER omitted_posting_stock_frozen BEFORE UPDATE OR DELETE ON stock_movements FOR EACH ROW EXECUTE FUNCTION protect_material_omitted_original();
