CREATE TABLE linen_snapshot_review_exports (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,snapshot_id uuid NOT NULL,review_id uuid NOT NULL UNIQUE,
 generated_by uuid NOT NULL,generated_at timestamptz NOT NULL DEFAULT now(),
 payload text NOT NULL,payload_sha256 varchar(64) NOT NULL,
 html_content text NOT NULL,html_sha256 varchar(64) NOT NULL,
 CHECK(payload_sha256=encode(sha256(convert_to(payload,'UTF8')),'hex')),
 CHECK(html_sha256=encode(sha256(convert_to(html_content,'UTF8')),'hex')),
 CHECK(payload::jsonb->>'certificateVersion'='linen-review-certificate-v1'),
 CHECK(payload::jsonb->>'certificateId'=id::text),
 CHECK(payload::jsonb->>'snapshotId'=snapshot_id::text),
 CHECK(payload::jsonb->>'reviewId'=review_id::text),
 CHECK(payload::jsonb->>'status' IN ('APPROVED','REJECTED','CANCELLED')),
 FOREIGN KEY(tenant_id,snapshot_id,review_id) REFERENCES linen_snapshot_reviews(tenant_id,snapshot_id,id),
 FOREIGN KEY(tenant_id,generated_by) REFERENCES app_users(tenant_id,id)
);
CREATE TRIGGER linen_review_export_immutable BEFORE UPDATE OR DELETE ON linen_snapshot_review_exports
 FOR EACH ROW EXECUTE FUNCTION preserve_linen_group_snapshot();
CREATE FUNCTION validate_linen_review_certificate() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r linen_snapshot_reviews%ROWTYPE; c jsonb;
BEGIN
 SELECT * INTO r FROM linen_snapshot_reviews WHERE tenant_id=NEW.tenant_id AND snapshot_id=NEW.snapshot_id AND id=NEW.review_id;
 c:=NEW.payload::jsonb;
 IF r.id IS NULL OR r.status='REVIEW' OR
    c->>'status' IS DISTINCT FROM r.status OR
    (c->>'reviewVersion')::integer IS DISTINCT FROM r.version OR
    c->>'originalPayloadSha256' IS DISTINCT FROM r.payload_sha256 OR
    c->>'originalCsvSha256' IS DISTINCT FROM r.csv_sha256 OR
    c->>'requestedBy' IS DISTINCT FROM r.requested_by::text OR
    c->>'reviewerId' IS DISTINCT FROM r.reviewer_id::text OR
    c->>'decidedBy' IS DISTINCT FROM r.decided_by::text OR
    c->>'decisionNote' IS DISTINCT FROM r.decision_note THEN
   RAISE EXCEPTION 'Certificate must match the terminal review';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER linen_review_export_binding BEFORE INSERT ON linen_snapshot_review_exports
 FOR EACH ROW EXECUTE FUNCTION validate_linen_review_certificate();
