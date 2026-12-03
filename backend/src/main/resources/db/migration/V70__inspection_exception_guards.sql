CREATE OR REPLACE FUNCTION validate_inspection_outcomes() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item jsonb; outcome text; reason text;
BEGIN
 FOR item IN SELECT value FROM jsonb_array_elements(NEW.results) LOOP
  IF jsonb_typeof(item) IS DISTINCT FROM 'object' OR jsonb_typeof(item->'passed') IS DISTINCT FROM 'boolean' THEN
   RAISE EXCEPTION 'Inspection results require an explicit boolean passed marker';
  END IF;
  IF item ? 'outcome' THEN
   outcome=item->>'outcome'; reason=coalesce(item->>'reason','');
   IF outcome IS NULL OR outcome NOT IN ('PASS','FAIL','NOT_CHECKABLE','NOT_APPLICABLE') THEN RAISE EXCEPTION 'Invalid inspection outcome'; END IF;
   IF outcome IN ('NOT_CHECKABLE','NOT_APPLICABLE') THEN
    IF length(btrim(reason)) NOT BETWEEN 1 AND 2000 THEN RAISE EXCEPTION 'Inspection exception requires a bounded reason'; END IF;
    IF NEW.patrol_item_id IS NOT NULL THEN RAISE EXCEPTION 'Planned patrol exceptions use their original exception workflow'; END IF;
   END IF;
   IF (item->>'passed')::boolean IS DISTINCT FROM (outcome='PASS') THEN RAISE EXCEPTION 'Outcome and passed marker disagree'; END IF;
  END IF;
 END LOOP;
 IF NEW.status='ACCEPTED' AND EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.results) r WHERE r->>'outcome' IN ('NOT_CHECKABLE','NOT_APPLICABLE')) THEN
  RAISE EXCEPTION 'Unperformed inspection items cannot be accepted';
 END IF;
 RETURN NEW;
END;
$$;
DROP TRIGGER inspection_outcomes_valid ON inspections;
CREATE TRIGGER inspection_outcomes_valid BEFORE INSERT OR UPDATE OF results,status ON inspections FOR EACH ROW EXECUTE FUNCTION validate_inspection_outcomes();
