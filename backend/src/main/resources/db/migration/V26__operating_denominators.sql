CREATE TABLE operating_denominators (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,business_date date NOT NULL,
 metric_version text NOT NULL DEFAULT 'operating-day-v1' CHECK(metric_version='operating-day-v1'),
 room_capacity integer NOT NULL CHECK(room_capacity>0),
 available_rooms integer NOT NULL CHECK(available_rooms>=0 AND available_rooms<=room_capacity),
 occupied_room_nights integer NOT NULL CHECK(occupied_room_nights>=0 AND occupied_room_nights<=available_rooms),
 cleaned_rooms integer NOT NULL CHECK(cleaned_rooms>=0 AND cleaned_rooms<=room_capacity),
 source_reference varchar(1000) NOT NULL CHECK(length(trim(source_reference))>0),
 request_note varchar(2000) NOT NULL CHECK(length(trim(request_note))>0),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 CHECK(business_date<(requested_at AT TIME ZONE 'Asia/Shanghai')::date),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED','VOID')),
 version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 decided_by uuid,decided_at timestamptz,decision_note varchar(2000),
 voided_by uuid,voided_at timestamptz,void_note varchar(2000),
 CHECK((status='REVIEW' AND version=0 AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL)
    OR (status IN ('APPROVED','REJECTED','CANCELLED','VOID') AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED','VOID') OR decided_by<>requested_by),
 CHECK(status<>'CANCELLED' OR decided_by=requested_by),
 CHECK((status='VOID' AND version=2 AND voided_by IS NOT NULL AND voided_by<>requested_by AND voided_at IS NOT NULL AND void_note IS NOT NULL AND length(trim(void_note))>0)
    OR (status<>'VOID' AND voided_by IS NULL AND voided_at IS NULL AND void_note IS NULL)),
 CHECK(status NOT IN ('APPROVED','REJECTED','CANCELLED') OR version=1),
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),
 FOREIGN KEY(tenant_id,voided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX operating_denominator_current ON operating_denominators(tenant_id,property_id,business_date) WHERE status IN ('REVIEW','APPROVED');
CREATE INDEX operating_denominator_history ON operating_denominators(tenant_id,property_id,business_date DESC,requested_at DESC,id);
CREATE FUNCTION preserve_operating_denominator() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Operating denominator history cannot be deleted'; END IF;
 IF (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) IS DISTINCT FROM
    (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) THEN
   RAISE EXCEPTION 'Original operating denominator evidence cannot be overwritten';
 END IF;
 IF NOT ((OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') AND NEW.version=OLD.version+1)
      OR (OLD.status='APPROVED' AND NEW.status='VOID' AND NEW.version=OLD.version+1 AND
          NEW.decided_by=OLD.decided_by AND NEW.decided_at=OLD.decided_at AND NEW.decision_note=OLD.decision_note)) THEN
   RAISE EXCEPTION 'Invalid operating denominator transition';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER operating_denominator_preserve BEFORE UPDATE OR DELETE ON operating_denominators
 FOR EACH ROW EXECUTE FUNCTION preserve_operating_denominator();
