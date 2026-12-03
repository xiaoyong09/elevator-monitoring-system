CREATE TABLE cleaning_check_photos (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, task_id uuid NOT NULL,
 round_number integer NOT NULL CHECK(round_number>0), mode text NOT NULL CHECK(mode IN ('SELF','SPOT')),
 item_key text NOT NULL, uploaded_by uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 storage_key text NOT NULL UNIQUE, size_bytes bigint NOT NULL CHECK(size_bytes>0), sha256 text NOT NULL,
 UNIQUE(tenant_id,property_id,id), UNIQUE(task_id,sha256),
 FOREIGN KEY(tenant_id,property_id,task_id) REFERENCES cleaning_jobs(tenant_id,property_id,task_id),
 FOREIGN KEY(tenant_id,uploaded_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX cleaning_photo_context ON cleaning_check_photos(task_id,round_number,mode,item_key);
CREATE TABLE cleaning_check_photo_links (
 inspection_id uuid NOT NULL, photo_id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL,
 item_key text NOT NULL,
 FOREIGN KEY(tenant_id,property_id,inspection_id) REFERENCES inspections(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,photo_id) REFERENCES cleaning_check_photos(tenant_id,property_id,id)
);
CREATE FUNCTION protect_cleaning_photo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Cleaning photo evidence is append-only'; END IF;
 IF NOT EXISTS(SELECT 1 FROM cleaning_jobs j JOIN tasks t ON t.id=j.task_id
  WHERE j.task_id=NEW.task_id AND j.tenant_id=NEW.tenant_id AND j.property_id=NEW.property_id
  AND j.active AND j.round_number=NEW.round_number AND j.started_at IS NOT NULL AND j.started_by=t.assignee_id
  AND ((NEW.mode='SELF' AND NEW.uploaded_by=j.started_by AND t.status IN ('IN_PROGRESS','REWORK'))
   OR (NEW.mode='SPOT' AND NEW.uploaded_by<>j.started_by AND t.status='REVIEW'))
  AND EXISTS(SELECT 1 FROM jsonb_array_elements(
   CASE WHEN NEW.mode='SELF' THEN j.self_template_snapshot ELSE j.spot_template_snapshot END->'items') q
   WHERE q->>'key'=NEW.item_key)
  AND NOT EXISTS(SELECT 1 FROM inspections i WHERE i.cleaning_task_id=j.task_id AND i.cleaning_round=NEW.round_number AND i.mode=NEW.mode))
 THEN RAISE EXCEPTION 'Photo must belong to an unsubmitted current cleaning check'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_photo_frozen BEFORE INSERT OR UPDATE OR DELETE ON cleaning_check_photos FOR EACH ROW EXECUTE FUNCTION protect_cleaning_photo();
CREATE FUNCTION protect_cleaning_photo_link() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Cleaning photo associations are frozen'; END IF;
 IF NOT EXISTS(SELECT 1 FROM inspections i JOIN cleaning_check_photos p ON p.id=NEW.photo_id
  WHERE i.id=NEW.inspection_id AND i.tenant_id=NEW.tenant_id AND i.property_id=NEW.property_id
  AND p.tenant_id=i.tenant_id AND p.property_id=i.property_id AND p.task_id=i.cleaning_task_id
  AND p.round_number=i.cleaning_round AND p.mode=i.mode AND p.uploaded_by=i.inspector_id AND p.item_key=NEW.item_key
  AND i.status='REVIEW' AND EXISTS(SELECT 1 FROM jsonb_array_elements(i.results) r
   WHERE r->>'key'=NEW.item_key AND (r->'photoIds') @> to_jsonb(NEW.photo_id::text)))
 THEN RAISE EXCEPTION 'Photo association must match the original inspector, item and result'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER cleaning_photo_link_frozen BEFORE INSERT OR UPDATE OR DELETE ON cleaning_check_photo_links FOR EACH ROW EXECUTE FUNCTION protect_cleaning_photo_link();
CREATE FUNCTION verify_cleaning_check_photos() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE q jsonb; r jsonb; pid jsonb;
BEGIN
 IF NEW.cleaning_task_id IS NULL THEN RETURN NEW; END IF;
 FOR q IN SELECT * FROM jsonb_array_elements(NEW.template_snapshot->'items') LOOP
  SELECT x INTO r FROM jsonb_array_elements(NEW.results) x WHERE x->>'key'=q->>'key';
  IF COALESCE((q->>'photoRequired')::boolean,false) AND
   (r IS NULL OR jsonb_typeof(r->'photoIds') IS DISTINCT FROM 'array' OR jsonb_array_length(r->'photoIds')=0)
  THEN RAISE EXCEPTION 'Required item photo is missing'; END IF;
 END LOOP;
 FOR r IN SELECT * FROM jsonb_array_elements(NEW.results) LOOP
  IF jsonb_typeof(r->'photoIds')='array' THEN
   IF jsonb_array_length(r->'photoIds')>3 THEN RAISE EXCEPTION 'Too many item photos'; END IF;
   FOR pid IN SELECT * FROM jsonb_array_elements(r->'photoIds') LOOP
    IF NOT EXISTS(SELECT 1 FROM cleaning_check_photo_links l WHERE l.inspection_id=NEW.id
      AND l.photo_id=(pid#>>'{}')::uuid AND l.item_key=r->>'key')
    THEN RAISE EXCEPTION 'Photo result and evidence association differ'; END IF;
   END LOOP;
  END IF;
 END LOOP;
 RETURN NEW;
END;
$$;
CREATE CONSTRAINT TRIGGER cleaning_required_photos AFTER INSERT ON inspections DEFERRABLE INITIALLY DEFERRED
 FOR EACH ROW EXECUTE FUNCTION verify_cleaning_check_photos();
