CREATE TABLE patrol_summaries (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, property_id uuid NOT NULL, plan_id uuid NOT NULL,
 created_by uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), as_of timestamptz NOT NULL,
 use_ai boolean NOT NULL, source_content text NOT NULL, source_sha256 text NOT NULL,
 status text NOT NULL DEFAULT 'PREPARED' CHECK(status IN ('PREPARED','RUNNING','DRAFT','CONFIRMED','DISCARDED')),
 version integer NOT NULL DEFAULT 0, started_at timestamptz, lease_until timestamptz, finished_at timestamptz,
 provider_model text, prompt_version text, result_mode text CHECK(result_mode IN ('AI_SELECTION','RULE_BASED')),
 failure_code text, selected_source_ids jsonb, original_text text, latency_ms bigint,
 input_tokens integer CHECK(input_tokens>=0), output_tokens integer CHECK(output_tokens>=0),
 final_text text, correction_note text, decided_at timestamptz,
 UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,plan_id) REFERENCES patrol_plans(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex')),
 CHECK(status NOT IN ('RUNNING','DRAFT','CONFIRMED') OR started_at IS NOT NULL),
 CHECK(status NOT IN ('DRAFT','CONFIRMED') OR (finished_at IS NOT NULL AND original_text IS NOT NULL AND selected_source_ids IS NOT NULL AND result_mode IS NOT NULL)),
 CHECK((status IN ('CONFIRMED','DISCARDED'))=(decided_at IS NOT NULL)),
 CHECK(status<>'CONFIRMED' OR (length(btrim(final_text)) BETWEEN 1 AND 10000 AND length(btrim(correction_note)) BETWEEN 1 AND 2000))
);
CREATE INDEX patrol_summary_history ON patrol_summaries(property_id,plan_id,created_at DESC,id);
CREATE FUNCTION protect_patrol_summary() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Summary source and human decisions are retained'; END IF;
 IF ROW(NEW.id,NEW.tenant_id,NEW.property_id,NEW.plan_id,NEW.created_by,NEW.created_at,NEW.as_of,NEW.use_ai,NEW.source_content,NEW.source_sha256)
 IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.property_id,OLD.plan_id,OLD.created_by,OLD.created_at,OLD.as_of,OLD.use_ai,OLD.source_content,OLD.source_sha256)
 OR NEW.version<>OLD.version+1 OR NOT
 ((OLD.status='PREPARED' AND NEW.status IN ('RUNNING','DISCARDED')) OR (OLD.status='RUNNING' AND NEW.status='DRAFT') OR (OLD.status='DRAFT' AND NEW.status IN ('CONFIRMED','DISCARDED')))
 THEN RAISE EXCEPTION 'Summary lifecycle and frozen source cannot be rewritten'; END IF;
 IF OLD.started_at IS NOT NULL AND ROW(NEW.started_at,NEW.lease_until,NEW.provider_model,NEW.prompt_version) IS DISTINCT FROM ROW(OLD.started_at,OLD.lease_until,OLD.provider_model,OLD.prompt_version)
 THEN RAISE EXCEPTION 'Original model attempt is retained'; END IF;
 IF OLD.original_text IS NOT NULL AND ROW(NEW.finished_at,NEW.result_mode,NEW.failure_code,NEW.selected_source_ids,NEW.original_text,NEW.latency_ms,NEW.input_tokens,NEW.output_tokens)
 IS DISTINCT FROM ROW(OLD.finished_at,OLD.result_mode,OLD.failure_code,OLD.selected_source_ids,OLD.original_text,OLD.latency_ms,OLD.input_tokens,OLD.output_tokens)
 THEN RAISE EXCEPTION 'Original draft and model usage are retained'; END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER patrol_summary_frozen BEFORE UPDATE OR DELETE ON patrol_summaries FOR EACH ROW EXECUTE FUNCTION protect_patrol_summary();
