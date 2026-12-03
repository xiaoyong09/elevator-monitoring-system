-- Earlier frozen receipts remain unchanged. New receipts retain the exact UTF-8 text
-- hashed by the application, since jsonb alone does not preserve key order or whitespace.
ALTER TABLE cleaning_receptions ADD COLUMN source_text text;
ALTER TABLE cleaning_receptions ADD CONSTRAINT reception_source_text_hash CHECK(
 source_text IS NULL OR (
  source_snapshot=source_text::jsonb AND
  source_sha256=encode(sha256(convert_to(source_text,'UTF8')),'hex')
 )
);
CREATE FUNCTION guard_new_reception_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.source_text IS NULL THEN RAISE EXCEPTION 'New reception requires the original source text'; END IF;
 IF (NEW.source_snapshot->>'taskId')::uuid IS DISTINCT FROM NEW.task_id OR
    (NEW.source_snapshot->>'round')::integer IS DISTINCT FROM NEW.round_number THEN
  RAISE EXCEPTION 'Reception source must identify its exact cleaning task and round';
 END IF;
 IF NEW.previous_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM cleaning_receptions p WHERE p.id=NEW.previous_id AND p.task_id=NEW.task_id) THEN
  RAISE EXCEPTION 'Reception predecessor must belong to the same cleaning task';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER reception_new_evidence_guard BEFORE INSERT ON cleaning_receptions FOR EACH ROW EXECUTE FUNCTION guard_new_reception_evidence();
