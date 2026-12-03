-- Reject null/unrelated evidence and changes to responsibility identity as well as actor.
CREATE OR REPLACE FUNCTION protect_material_responsibility() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE transfer material_handovers;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Material responsibility history is retained'; END IF;
 IF TG_OP='UPDATE' THEN
  IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.property_id IS DISTINCT FROM OLD.property_id
   OR NEW.version<>OLD.version+1 THEN RAISE EXCEPTION 'Responsibility identity is fixed and version must advance'; END IF;
  IF TG_TABLE_NAME='material_cart_custodies' THEN
   IF NEW.cart_id IS DISTINCT FROM OLD.cart_id THEN RAISE EXCEPTION 'Cart identity is fixed'; END IF;
  ELSE
   IF NEW.task_id IS DISTINCT FROM OLD.task_id THEN RAISE EXCEPTION 'Supply task identity is fixed'; END IF;
  END IF;
 END IF;
 IF TG_TABLE_NAME='material_cart_custodies' AND TG_OP='INSERT' THEN
  IF NEW.holder_id IS NULL AND NEW.last_handover_id IS NULL AND NEW.version=0 THEN RETURN NEW; END IF;
 END IF;
 SELECT * INTO transfer FROM material_handovers WHERE id=NEW.last_handover_id;
 IF NOT FOUND OR transfer.status IS DISTINCT FROM 'ACCEPTED'
  OR transfer.tenant_id IS DISTINCT FROM NEW.tenant_id OR transfer.property_id IS DISTINCT FROM NEW.property_id
 THEN RAISE EXCEPTION 'Responsibility requires accepted original handover'; END IF;
 IF TG_OP='INSERT' AND NEW.version<>1 THEN RAISE EXCEPTION 'First accepted responsibility version must be one'; END IF;
 IF TG_TABLE_NAME='material_cart_custodies' THEN
  IF transfer.kind NOT IN ('ISSUE','CART_TRANSFER') OR transfer.cart_id IS DISTINCT FROM NEW.cart_id
   OR transfer.recipient_id IS DISTINCT FROM NEW.holder_id THEN RAISE EXCEPTION 'Cart responsibility differs from recipient'; END IF;
 ELSE
  IF transfer.kind<>'SUPPLY_TRANSFER' OR transfer.task_id IS DISTINCT FROM NEW.task_id
   OR transfer.recipient_id IS DISTINCT FROM NEW.responsible_id THEN RAISE EXCEPTION 'Supply responsibility differs from recipient'; END IF;
 END IF;
 RETURN NEW;
END;
$$;
