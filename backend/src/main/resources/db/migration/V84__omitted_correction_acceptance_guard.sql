CREATE FUNCTION guard_pending_omitted_correction_acceptance() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.status='CLOSED' AND OLD.status IS DISTINCT FROM NEW.status AND NEW.category='CLEANING'
  AND EXISTS(SELECT 1 FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=NEW.id AND r.status='REVIEW')
 THEN RAISE EXCEPTION 'Pending omitted posting correction blocks cleaning acceptance'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER omitted_correction_acceptance BEFORE UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION guard_pending_omitted_correction_acceptance();
