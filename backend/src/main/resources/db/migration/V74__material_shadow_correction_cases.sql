CREATE TABLE material_correction_cases (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,kind text NOT NULL CHECK(kind IN ('RETURN_FACT','OMITTED_PLACEMENT')),
 source_id uuid NOT NULL,quantity numeric(15,3) NOT NULL CHECK(quantity>0),actual_at timestamptz NOT NULL,
 source_content text NOT NULL,source_sha256 text NOT NULL,
 reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),evidence text NOT NULL CHECK(length(btrim(evidence)) BETWEEN 1 AND 2000),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','VERIFIED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,main_ledger_reference text,
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK((status='REVIEW')=(decided_at IS NULL)),CHECK((status='REVIEW')=(decided_by IS NULL)),
 CHECK((status='REVIEW' AND version=0) OR (status<>'REVIEW' AND version=1 AND length(btrim(decision_note)) BETWEEN 1 AND 2000)),
 CHECK(status NOT IN ('VERIFIED','REJECTED') OR requested_by<>decided_by),
 CHECK(status<>'VERIFIED' OR length(btrim(main_ledger_reference)) BETWEEN 1 AND 200)
);
CREATE UNIQUE INDEX material_case_one_pending ON material_correction_cases(property_id,kind,source_id) WHERE status='REVIEW';
CREATE INDEX material_case_history ON material_correction_cases(property_id,requested_at DESC,id);
CREATE FUNCTION protect_material_correction_case() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE source jsonb;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Material correction case evidence is retained'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' THEN RAISE EXCEPTION 'Material correction starts in review'; END IF;
 ELSE
  IF OLD.status<>'REVIEW' OR NEW.status='REVIEW' OR
   ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.kind,NEW.source_id,NEW.quantity,NEW.actual_at,NEW.source_content,NEW.source_sha256,NEW.reason,NEW.evidence,NEW.requested_by,NEW.requested_at)
   IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.kind,OLD.source_id,OLD.quantity,OLD.actual_at,OLD.source_content,OLD.source_sha256,OLD.reason,OLD.evidence,OLD.requested_by,OLD.requested_at)
  THEN RAISE EXCEPTION 'Original case and final evidence are frozen'; END IF;
 END IF;
 source=NEW.source_content::jsonb;
 IF source->>'kind' IS DISTINCT FROM NEW.kind OR (source->>'sourceId')::uuid IS DISTINCT FROM NEW.source_id
  OR (source->>'propertyId')::uuid IS DISTINCT FROM NEW.property_id OR source->>'postingMode'<>'SHADOW_ONLY'
  OR (NEW.status IN ('VERIFIED','REJECTED') AND NEW.decided_by=(source->>'originalActorId')::uuid)
 THEN RAISE EXCEPTION 'Correction source or independent decision differs'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER material_case_frozen BEFORE INSERT OR UPDATE OR DELETE ON material_correction_cases FOR EACH ROW EXECUTE FUNCTION protect_material_correction_case();
