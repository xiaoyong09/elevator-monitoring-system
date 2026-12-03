ALTER TABLE comparison_scopes ADD CONSTRAINT comparison_scope_archive_reference UNIQUE(tenant_id,id);
CREATE TABLE comparison_archives (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,scope_id uuid NOT NULL,created_by uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 note varchar(2000) NOT NULL CHECK(length(trim(note))>0),scope_version integer NOT NULL CHECK(scope_version=1),
 evidence_sha256 varchar(64) NOT NULL,payload text NOT NULL,payload_sha256 varchar(64) NOT NULL,html_content text NOT NULL,html_sha256 varchar(64) NOT NULL,
 CHECK(octet_length(payload)<=20000000 AND octet_length(html_content)<=40000000),
 CHECK(payload_sha256=encode(sha256(convert_to(payload,'UTF8')),'hex')),
 CHECK(html_sha256=encode(sha256(convert_to(html_content,'UTF8')),'hex')),
 CHECK(payload::jsonb->>'archiveVersion'='comparison-archive-v1'),
 CHECK(payload::jsonb->>'archiveId'=id::text AND payload::jsonb->>'scopeId'=scope_id::text),
 CHECK(payload::jsonb->>'savedScopeStatus'='APPROVED' AND payload::jsonb->>'savedInputState'='APPROVED_CURRENT'),
 CHECK(payload::jsonb->>'scopeEvidenceSha256'=evidence_sha256),
 FOREIGN KEY(tenant_id,scope_id) REFERENCES comparison_scopes(tenant_id,id),
 FOREIGN KEY(tenant_id,created_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX comparison_archive_history ON comparison_archives(tenant_id,scope_id,created_at DESC,id);
CREATE TRIGGER comparison_archive_immutable BEFORE UPDATE OR DELETE ON comparison_archives FOR EACH ROW EXECUTE FUNCTION preserve_linen_group_snapshot();
CREATE FUNCTION validate_comparison_archive() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE s comparison_scopes%ROWTYPE; p jsonb;
BEGIN
 SELECT * INTO s FROM comparison_scopes WHERE tenant_id=NEW.tenant_id AND id=NEW.scope_id;
 p:=NEW.payload::jsonb;
 IF s.status IS DISTINCT FROM 'APPROVED' OR NEW.scope_version IS DISTINCT FROM s.version OR NEW.evidence_sha256 IS DISTINCT FROM s.evidence_sha256 OR
    p->>'originalScopeEvidence' IS DISTINCT FROM s.evidence_payload OR p->'scope'->>'code' IS DISTINCT FROM s.code OR
    p->'scope'->>'criteria' IS DISTINCT FROM s.criteria OR p->'scope'->>'decidedBy' IS DISTINCT FROM s.decided_by::text OR
    p->'scope'->>'decisionNote' IS DISTINCT FROM s.decision_note OR p->>'createdBy' IS DISTINCT FROM NEW.created_by::text OR
    p->>'note' IS DISTINCT FROM NEW.note THEN
   RAISE EXCEPTION 'Comparison archive must bind the approved scope and its original evidence';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER comparison_archive_binding BEFORE INSERT ON comparison_archives FOR EACH ROW EXECUTE FUNCTION validate_comparison_archive();
