CREATE FUNCTION validate_inspection_outcomes() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item jsonb; outcome text; reason text;
BEGIN
 FOR item IN SELECT value FROM jsonb_array_elements(NEW.results) LOOP
  IF item ? 'outcome' THEN
   outcome=item->>'outcome'; reason=coalesce(item->>'reason','');
   IF outcome NOT IN ('PASS','FAIL','NOT_CHECKABLE','NOT_APPLICABLE') THEN RAISE EXCEPTION 'Invalid inspection outcome'; END IF;
   IF outcome IN ('NOT_CHECKABLE','NOT_APPLICABLE') AND length(btrim(reason))=0 THEN RAISE EXCEPTION 'Inspection exception requires a reason'; END IF;
   IF outcome='PASS' AND item ? 'passed' AND (item->>'passed')::boolean IS DISTINCT FROM true THEN RAISE EXCEPTION 'PASS outcome must be passed'; END IF;
   IF outcome IN ('FAIL','NOT_CHECKABLE','NOT_APPLICABLE') AND item ? 'passed' AND (item->>'passed')::boolean IS DISTINCT FROM false THEN RAISE EXCEPTION 'Non-pass outcome cannot be passed'; END IF;
  END IF;
 END LOOP;
 RETURN NEW;
END;
$$;
CREATE TRIGGER inspection_outcomes_valid BEFORE INSERT OR UPDATE OF results ON inspections FOR EACH ROW EXECUTE FUNCTION validate_inspection_outcomes();
