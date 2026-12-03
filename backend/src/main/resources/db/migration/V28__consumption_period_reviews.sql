CREATE TABLE consumption_period_reviews (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,start_date date NOT NULL,end_date date NOT NULL,
 metric_version text NOT NULL DEFAULT 'consumption-completeness-v1' CHECK(metric_version='consumption-completeness-v1'),
 scope_description varchar(2000) NOT NULL CHECK(length(trim(scope_description))>0),
 source_reference varchar(1000) NOT NULL CHECK(length(trim(source_reference))>0),request_note varchar(2000) NOT NULL CHECK(length(trim(request_note))>0),
 source_content text NOT NULL,source_sha256 varchar(64) NOT NULL,source_count integer NOT NULL CHECK(source_count BETWEEN 0 AND 2000),
 confirmed_zero boolean NOT NULL,requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED','VOID')),version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 decided_by uuid,decided_at timestamptz,decision_note varchar(2000),voided_by uuid,voided_at timestamptz,void_note varchar(2000),
 CHECK(start_date<=end_date AND end_date-start_date<=30 AND end_date<(requested_at AT TIME ZONE 'Asia/Shanghai')::date),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK(jsonb_typeof(source_content::jsonb)='array' AND jsonb_array_length(source_content::jsonb)=source_count),
 CHECK(source_count<>0 OR confirmed_zero),
 CHECK((status='REVIEW' AND version=0 AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR
       (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED','VOID') OR decided_by<>requested_by),CHECK(status<>'CANCELLED' OR decided_by=requested_by),
 CHECK(status NOT IN ('APPROVED','REJECTED','CANCELLED') OR version=1),
 CHECK((status='VOID' AND version=2 AND voided_by IS NOT NULL AND voided_by<>requested_by AND voided_at IS NOT NULL AND void_note IS NOT NULL AND length(trim(void_note))>0) OR
       (status<>'VOID' AND voided_by IS NULL AND voided_at IS NULL AND void_note IS NULL)),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,voided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX consumption_review_current ON consumption_period_reviews(tenant_id,property_id,start_date,end_date) WHERE status IN ('REVIEW','APPROVED');
CREATE INDEX consumption_review_history ON consumption_period_reviews(tenant_id,property_id,requested_at DESC,id);
CREATE FUNCTION preserve_consumption_review() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE actor uuid;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Consumption review history cannot be deleted'; END IF;
 IF (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) IS DISTINCT FROM
    (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) THEN
   RAISE EXCEPTION 'Original consumption evidence cannot be overwritten';
 END IF;
 IF NOT ((OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') AND NEW.version=1) OR
   (OLD.status='APPROVED' AND NEW.status='VOID' AND NEW.version=2 AND NEW.decided_by=OLD.decided_by AND NEW.decided_at=OLD.decided_at AND NEW.decision_note=OLD.decision_note)) THEN
   RAISE EXCEPTION 'Invalid consumption review transition';
 END IF;
 IF NEW.status IN ('APPROVED','REJECTED','VOID') THEN
   actor:=CASE WHEN NEW.status='VOID' THEN NEW.voided_by ELSE NEW.decided_by END;
   IF EXISTS(SELECT 1 FROM jsonb_array_elements(OLD.source_content::jsonb) r WHERE r->>'actorId'=actor::text) THEN
     RAISE EXCEPTION 'Consumption recorder cannot decide their own evidence';
   END IF;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER consumption_review_preserve BEFORE UPDATE OR DELETE ON consumption_period_reviews FOR EACH ROW EXECUTE FUNCTION preserve_consumption_review();
