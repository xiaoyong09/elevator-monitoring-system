CREATE TABLE room_types (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, code text NOT NULL, name text NOT NULL,
 enabled boolean NOT NULL DEFAULT true, version integer NOT NULL DEFAULT 0, created_by uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(property_id,code), UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id), FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE room_type_assignments (
 location_id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, room_type_id uuid NOT NULL,
 version integer NOT NULL DEFAULT 0, assigned_by uuid NOT NULL, assigned_at timestamptz NOT NULL DEFAULT now(), note text NOT NULL,
 FOREIGN KEY(tenant_id,property_id,location_id) REFERENCES locations(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,room_type_id) REFERENCES room_types(tenant_id,property_id,id), FOREIGN KEY(tenant_id,assigned_by) REFERENCES app_users(tenant_id,id)
);
CREATE TABLE supply_standard_series (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, room_type_id uuid NOT NULL,
 cleaning_type text NOT NULL CHECK(cleaning_type IN ('CHECKOUT','STAYOVER','DEEP')), last_version integer NOT NULL DEFAULT 1,
 UNIQUE(room_type_id,cleaning_type), UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,room_type_id) REFERENCES room_types(tenant_id,property_id,id)
);
CREATE TABLE supply_standards (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, series_id uuid NOT NULL, version integer NOT NULL,
 title text NOT NULL, room_type_snapshot jsonb NOT NULL, items jsonb NOT NULL, content text NOT NULL, content_sha256 text NOT NULL,
 state text NOT NULL DEFAULT 'DRAFT' CHECK(state IN ('DRAFT','PUBLISHED','RETIRED','CANCELLED')),
 created_by uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), published_by uuid, published_at timestamptz, publication_note text,
 ended_by uuid, ended_at timestamptz, end_note text,
 UNIQUE(series_id,version), UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,series_id) REFERENCES supply_standard_series(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id), FOREIGN KEY(tenant_id,published_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,ended_by) REFERENCES app_users(tenant_id,id),
 CHECK(content_sha256=encode(sha256(convert_to(content,'UTF8')),'hex')),
 CHECK(jsonb_typeof(items)='array' AND jsonb_array_length(items) BETWEEN 1 AND 20),
 CHECK(published_by IS NULL OR published_by<>created_by), CHECK((published_by IS NULL)=(published_at IS NULL)),
 CHECK(state<>'PUBLISHED' OR published_at IS NOT NULL), CHECK((state IN ('RETIRED','CANCELLED'))=(ended_at IS NOT NULL))
);
CREATE UNIQUE INDEX supply_standard_one_draft ON supply_standards(series_id) WHERE state='DRAFT';
CREATE UNIQUE INDEX supply_standard_one_published ON supply_standards(series_id) WHERE state='PUBLISHED';
CREATE TABLE cleaning_supply_standard_sources (
 task_id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, standard_id uuid NOT NULL,
 room_type_id uuid NOT NULL, assignment_version integer NOT NULL, standard_content text NOT NULL, standard_sha256 text NOT NULL,
 batch_id uuid NOT NULL, applied_by uuid NOT NULL, applied_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_supply_plans(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,property_id,standard_id) REFERENCES supply_standards(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,room_type_id) REFERENCES room_types(tenant_id,property_id,id), FOREIGN KEY(tenant_id,applied_by) REFERENCES app_users(tenant_id,id),
 CHECK(standard_sha256=encode(sha256(convert_to(standard_content,'UTF8')),'hex'))
);
CREATE FUNCTION protect_room_type() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Room type history is retained'; END IF;
 IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.code,NEW.name,NEW.created_by,NEW.created_at) IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.code,OLD.name,OLD.created_by,OLD.created_at)
 OR NEW.version<>OLD.version+1 OR NEW.enabled=OLD.enabled THEN RAISE EXCEPTION 'Room type identity is fixed; availability requires a new version'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER room_type_frozen BEFORE UPDATE OR DELETE ON room_types FOR EACH ROW EXECUTE FUNCTION protect_room_type();
CREATE FUNCTION protect_room_assignment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Room assignment history is retained in audit'; END IF;
 IF NOT EXISTS(SELECT 1 FROM locations l JOIN room_types t ON t.id=NEW.room_type_id WHERE l.id=NEW.location_id AND l.kind='ROOM' AND l.enabled AND t.enabled)
 THEN RAISE EXCEPTION 'Room type assignment requires active room and type'; END IF;
 IF TG_OP='UPDATE' AND (ROW(NEW.location_id,NEW.tenant_id,NEW.property_id) IS DISTINCT FROM ROW(OLD.location_id,OLD.tenant_id,OLD.property_id)
 OR NEW.version<>OLD.version+1 OR NEW.room_type_id=OLD.room_type_id) THEN RAISE EXCEPTION 'Invalid room assignment revision'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER room_assignment_guard BEFORE INSERT OR UPDATE OR DELETE ON room_type_assignments FOR EACH ROW EXECUTE FUNCTION protect_room_assignment();
CREATE FUNCTION protect_supply_standard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Supply standard versions are retained'; END IF;
 IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.series_id,NEW.version,NEW.title,NEW.room_type_snapshot,NEW.items,NEW.content,NEW.content_sha256,NEW.created_by,NEW.created_at)
 IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.series_id,OLD.version,OLD.title,OLD.room_type_snapshot,OLD.items,OLD.content,OLD.content_sha256,OLD.created_by,OLD.created_at)
 OR NOT ((OLD.state='DRAFT' AND NEW.state IN ('PUBLISHED','CANCELLED')) OR (OLD.state='PUBLISHED' AND NEW.state='RETIRED'))
 THEN RAISE EXCEPTION 'Supply standard content and final history are fixed'; END IF;
 IF OLD.published_at IS NOT NULL AND ROW(NEW.published_by,NEW.published_at,NEW.publication_note) IS DISTINCT FROM ROW(OLD.published_by,OLD.published_at,OLD.publication_note)
 THEN RAISE EXCEPTION 'Original supply publication is retained'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER supply_standard_frozen BEFORE UPDATE OR DELETE ON supply_standards FOR EACH ROW EXECUTE FUNCTION protect_supply_standard();
CREATE TRIGGER supply_standard_source_frozen BEFORE UPDATE OR DELETE ON cleaning_supply_standard_sources FOR EACH ROW EXECUTE FUNCTION protect_cleaning_supply_fact();
CREATE FUNCTION validate_supply_standard_source() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM supply_standards s JOIN supply_standard_series series ON series.id=s.series_id
  JOIN cleaning_supply_plans c ON c.task_id=NEW.task_id JOIN tasks task ON task.id=c.task_id
  JOIN room_type_assignments a ON a.location_id=task.location_id
  WHERE s.id=NEW.standard_id AND s.state='PUBLISHED' AND series.room_type_id=NEW.room_type_id
  AND series.cleaning_type=c.cleaning_type AND a.room_type_id=NEW.room_type_id AND a.version=NEW.assignment_version
  AND s.content=NEW.standard_content AND s.content_sha256=NEW.standard_sha256 AND NEW.applied_by=c.approved_by
  AND jsonb_array_length(s.items)=(SELECT count(*) FROM cleaning_supply_items p WHERE p.task_id=c.task_id)
  AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(s.items) item WHERE NOT EXISTS(
   SELECT 1 FROM cleaning_supply_items p WHERE p.task_id=c.task_id AND p.item_id=(item->>'itemId')::uuid
   AND p.suggested_quantity=(item->>'suggestedQuantity')::integer AND p.required_for_acceptance=(item->>'requiredForAcceptance')::boolean
   AND p.item_code=item->>'itemCode' AND p.item_name=item->>'itemName' AND p.unit=item->>'unit')))
 THEN RAISE EXCEPTION 'Applied supply standard must match original type, version and exact item set'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER supply_standard_source_guard BEFORE INSERT ON cleaning_supply_standard_sources FOR EACH ROW EXECUTE FUNCTION validate_supply_standard_source();
