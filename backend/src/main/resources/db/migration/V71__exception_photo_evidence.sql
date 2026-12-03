CREATE OR REPLACE FUNCTION verify_cleaning_check_photos() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE q jsonb; r jsonb; pid jsonb;
BEGIN
 IF NEW.cleaning_task_id IS NULL THEN RETURN NEW; END IF;
 FOR q IN SELECT * FROM jsonb_array_elements(NEW.template_snapshot->'items') LOOP
  SELECT x INTO r FROM jsonb_array_elements(NEW.results) x WHERE x->>'key'=q->>'key';
  -- An unperformed item can retain its reason without inventing an unavailable photo.
  -- The outcome guards independently prohibit acceptance of this inspection.
  IF COALESCE((q->>'photoRequired')::boolean,false)
   AND coalesce(r->>'outcome','') NOT IN ('NOT_CHECKABLE','NOT_APPLICABLE') AND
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
