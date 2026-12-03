CREATE TABLE comparison_scopes (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,anchor_property_id uuid NOT NULL,code varchar(60) NOT NULL,name varchar(150) NOT NULL,
 start_date date NOT NULL,end_date date NOT NULL,criteria varchar(2000) NOT NULL CHECK(length(trim(criteria))>0),
 source_reference varchar(1000) NOT NULL CHECK(length(trim(source_reference))>0),request_note varchar(2000) NOT NULL CHECK(length(trim(request_note))>0),
 evidence_payload text NOT NULL,evidence_sha256 varchar(64) NOT NULL,property_count integer NOT NULL CHECK(property_count BETWEEN 2 AND 10),
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED','RETIRED')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note varchar(2000),retired_by uuid,retired_at timestamptz,retirement_note varchar(2000),
 CHECK(start_date<=end_date AND end_date-start_date<=30 AND end_date<(requested_at AT TIME ZONE 'Asia/Shanghai')::date),
 CHECK(octet_length(evidence_payload)<=10000000),
 CHECK(evidence_sha256=encode(sha256(convert_to(evidence_payload,'UTF8')),'hex')),
 CHECK(evidence_payload::jsonb->>'evidenceVersion'='comparison-scope-evidence-v1'),
 CHECK(evidence_payload::jsonb->>'start'=start_date::text AND evidence_payload::jsonb->>'end'=end_date::text),
 CHECK(jsonb_array_length(evidence_payload::jsonb->'properties')=property_count),
 CHECK((status='REVIEW' AND version=0 AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR
       (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED','RETIRED') OR decided_by<>requested_by),CHECK(status<>'CANCELLED' OR decided_by=requested_by),
 CHECK(status NOT IN ('APPROVED','REJECTED','CANCELLED') OR version=1),
 CHECK((status='RETIRED' AND version=2 AND retired_by IS NOT NULL AND retired_by<>requested_by AND retired_at IS NOT NULL AND retirement_note IS NOT NULL AND length(trim(retirement_note))>0) OR
       (status<>'RETIRED' AND retired_by IS NULL AND retired_at IS NULL AND retirement_note IS NULL)),
 UNIQUE(tenant_id,id,start_date,end_date,status),
 FOREIGN KEY(tenant_id,anchor_property_id) REFERENCES properties(tenant_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,retired_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX comparison_scope_code_current ON comparison_scopes(tenant_id,code) WHERE status IN ('REVIEW','APPROVED');
CREATE TABLE comparison_scope_members (
 tenant_id uuid NOT NULL,scope_id uuid NOT NULL,property_id uuid NOT NULL,start_date date NOT NULL,end_date date NOT NULL,
 status text NOT NULL DEFAULT 'REVIEW',room_type_mix varchar(1000) NOT NULL CHECK(length(trim(room_type_mix))>0),
 service_standard varchar(1000) NOT NULL CHECK(length(trim(service_standard))>0),operating_conditions varchar(1000) NOT NULL CHECK(length(trim(operating_conditions))>0),
 exclusions varchar(1000) NOT NULL CHECK(length(trim(exclusions))>0),evidence_reference varchar(1000) NOT NULL CHECK(length(trim(evidence_reference))>0),
 PRIMARY KEY(scope_id,property_id),
 FOREIGN KEY(tenant_id,scope_id,start_date,end_date,status) REFERENCES comparison_scopes(tenant_id,id,start_date,end_date,status) ON UPDATE CASCADE,
 FOREIGN KEY(tenant_id,property_id) REFERENCES properties(tenant_id,id)
);
CREATE UNIQUE INDEX comparison_scope_member_current ON comparison_scope_members(tenant_id,property_id,start_date,end_date) WHERE status IN ('REVIEW','APPROVED');
CREATE FUNCTION preserve_comparison_scope() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Comparison scope history cannot be deleted'; END IF;
 IF (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','retired_by','retired_at','retirement_note']) IS DISTINCT FROM
    (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','retired_by','retired_at','retirement_note']) THEN RAISE EXCEPTION 'Original scope evidence cannot be overwritten'; END IF;
 IF NOT ((OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') AND NEW.version=1) OR
    (OLD.status='APPROVED' AND NEW.status='RETIRED' AND NEW.version=2 AND NEW.decided_by=OLD.decided_by AND NEW.decided_at=OLD.decided_at AND NEW.decision_note=OLD.decision_note)) THEN RAISE EXCEPTION 'Invalid comparison scope transition'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER comparison_scope_preserve BEFORE UPDATE OR DELETE ON comparison_scopes FOR EACH ROW EXECUTE FUNCTION preserve_comparison_scope();
CREATE FUNCTION preserve_comparison_scope_member() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Comparison scope member history cannot be deleted'; END IF;
 IF TG_OP='UPDATE' THEN
   IF (to_jsonb(NEW)-'status') IS DISTINCT FROM (to_jsonb(OLD)-'status') OR NEW.status=OLD.status THEN RAISE EXCEPTION 'Original comparison profiles cannot be overwritten'; END IF;
 ELSE
   IF NEW.status<>'REVIEW' OR NOT EXISTS(SELECT 1 FROM comparison_scopes s WHERE s.id=NEW.scope_id AND s.status='REVIEW' AND EXISTS(SELECT 1 FROM jsonb_array_elements(s.evidence_payload::jsonb->'properties') p WHERE p->>'propertyId'=NEW.property_id::text)) THEN RAISE EXCEPTION 'Member must belong to proposed evidence'; END IF;
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER comparison_scope_member_preserve BEFORE INSERT OR UPDATE OR DELETE ON comparison_scope_members FOR EACH ROW EXECUTE FUNCTION preserve_comparison_scope_member();
