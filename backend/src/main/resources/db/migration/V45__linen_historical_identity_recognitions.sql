-- Later evidence may identify an untagged accepted item, but never rewrites the original serial list.
CREATE FUNCTION linen_historical_binding(rid uuid,aid uuid,tag_uid text) RETURNS uuid LANGUAGE sql STABLE AS $$
 SELECT h.id FROM linen_returns r JOIN linen_assets a ON a.tenant_id=r.tenant_id AND a.property_id=r.property_id AND a.id=aid
 JOIN linen_batches b ON b.id=r.batch_id AND b.spec_id=a.spec_id
 JOIN linen_nfc_tag_history h ON h.tenant_id=a.tenant_id AND h.property_id=a.property_id AND h.asset_id=a.id
 WHERE r.id=rid AND a.created_at<=r.received_at AND h.uid=tag_uid AND h.action='BOUND' AND h.created_at<=r.received_at
 AND NOT EXISTS(SELECT 1 FROM linen_nfc_tag_history n WHERE n.tenant_id=h.tenant_id AND n.property_id=h.property_id AND (n.asset_id=aid OR n.uid=tag_uid)
  AND n.id<>h.id AND n.created_at>=h.created_at AND n.created_at<=r.received_at)
 ORDER BY h.id LIMIT 1;
$$;
CREATE FUNCTION linen_recognition_source(rid uuid,aid uuid,tag_uid text) RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('schemaVersion','linen-historical-recognition-v1','receiptId',r.id,'batchId',r.batch_id,'batchReference',b.batch_reference,
 'reference',r.return_reference,'acceptedQuantity',r.accepted_quantity,'untaggedAccepted',r.untagged_accepted,'heldQuantity',r.held_quantity,
 'receivedAt',to_char(r.received_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),'observation',r.quality_note,'counterparty',r.counterparty,
 'specId',b.spec_id,'specification',b.spec_snapshot,'assetId',a.id,'assetCode',a.asset_code,'uid',h.uid,'bindingHistoryId',h.id,
 'actors',to_jsonb(ARRAY(SELECT DISTINCT x FROM unnest(ARRAY[b.sent_by,r.received_by,a.created_by,h.actor_id]) x ORDER BY x)))
 FROM linen_returns r JOIN linen_batches b ON b.id=r.batch_id JOIN linen_assets a ON a.tenant_id=r.tenant_id AND a.property_id=r.property_id AND a.id=aid
 JOIN linen_nfc_tag_history h ON h.id=linen_historical_binding(rid,aid,tag_uid) WHERE r.id=rid;
$$;
CREATE TABLE linen_identity_recognitions (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,receipt_id uuid NOT NULL,asset_id uuid NOT NULL,
 asset_version integer NOT NULL CHECK(asset_version>=0),uid text NOT NULL,binding_history_id uuid NOT NULL,
 source_content text NOT NULL,source_sha256 text NOT NULL,source_actor_ids uuid[] NOT NULL,
 reference varchar(100) NOT NULL,reference_key text NOT NULL,document_evidence text NOT NULL,identity_evidence text NOT NULL,note text NOT NULL,
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED','VOID')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,voided_by uuid,voided_at timestamptz,void_note text,
 UNIQUE(tenant_id,property_id,id),UNIQUE(property_id,reference_key),
 CHECK(length(trim(reference))>0 AND length(trim(reference_key))>0 AND length(trim(document_evidence))>0 AND length(trim(identity_evidence))>0 AND length(trim(note))>0),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex') AND source_content::jsonb->>'assetId'=asset_id::text AND source_content::jsonb->>'receiptId'=receipt_id::text AND source_content::jsonb->>'uid'=uid),
 CHECK((status='REVIEW' AND version=0 AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED','VOID') OR (decided_by<>requested_by AND NOT decided_by=ANY(source_actor_ids))),
 CHECK(status<>'CANCELLED' OR decided_by=requested_by),CHECK(status NOT IN ('APPROVED','REJECTED','CANCELLED') OR version=1),
 CHECK((status='VOID' AND version=2 AND voided_by IS NOT NULL AND voided_by<>requested_by AND NOT voided_by=ANY(source_actor_ids) AND voided_at IS NOT NULL AND void_note IS NOT NULL AND length(trim(void_note))>0) OR (status<>'VOID' AND voided_by IS NULL AND voided_at IS NULL AND void_note IS NULL)),
 FOREIGN KEY(tenant_id,property_id,batch_id,receipt_id) REFERENCES linen_returns(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,property_id,asset_id) REFERENCES linen_assets(tenant_id,property_id,id),
 FOREIGN KEY(binding_history_id) REFERENCES linen_nfc_tag_history(id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,voided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_recognition_asset_batch ON linen_identity_recognitions(batch_id,asset_id) WHERE status IN ('REVIEW','APPROVED');
CREATE INDEX linen_recognition_receipt ON linen_identity_recognitions(receipt_id,status);
CREATE INDEX linen_recognition_asset ON linen_identity_recognitions(tenant_id,property_id,asset_id,requested_at DESC,id);
CREATE INDEX linen_recognition_history ON linen_identity_recognitions(tenant_id,property_id,requested_at DESC,id);
CREATE FUNCTION preserve_linen_identity_recognition() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE content jsonb;original linen_returns%ROWTYPE;actor uuid;
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Historical recognition evidence cannot be deleted'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.version<>0 THEN RAISE EXCEPTION 'Recognition must start pending'; END IF;
 ELSE
  IF (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) IS DISTINCT FROM
   (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) THEN RAISE EXCEPTION 'Original recognition source and evidence are immutable'; END IF;
  IF NOT ((OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') AND NEW.version=1) OR
   (OLD.status='APPROVED' AND NEW.status='VOID' AND NEW.version=2 AND (NEW.decided_by,NEW.decided_at,NEW.decision_note) IS NOT DISTINCT FROM (OLD.decided_by,OLD.decided_at,OLD.decision_note))) THEN RAISE EXCEPTION 'Invalid historical recognition transition'; END IF;
 END IF;
 IF TG_OP='INSERT' OR NEW.status='APPROVED' THEN
  SELECT * INTO original FROM linen_returns WHERE id=NEW.receipt_id;
  PERFORM id FROM linen_batches WHERE id=NEW.batch_id FOR UPDATE;
  content:=linen_recognition_source(NEW.receipt_id,NEW.asset_id,NEW.uid);
  IF original.untagged_accepted<=0 OR content IS NULL OR content::text IS DISTINCT FROM NEW.source_content OR content->>'bindingHistoryId' IS DISTINCT FROM NEW.binding_history_id::text OR
    NEW.source_actor_ids IS DISTINCT FROM ARRAY(SELECT jsonb_array_elements_text(content->'actors')::uuid) OR
    (SELECT version FROM linen_assets WHERE id=NEW.asset_id) IS DISTINCT FROM NEW.asset_version OR
    EXISTS(SELECT 1 FROM linen_batch_assets WHERE batch_id=NEW.batch_id AND asset_id=NEW.asset_id)
   THEN RAISE EXCEPTION 'Historical recognition must match original accepted untagged receipt and unambiguous historical tag binding'; END IF;
  IF (SELECT count(*) FROM linen_identity_recognitions c WHERE c.receipt_id=NEW.receipt_id AND c.id<>NEW.id AND c.status IN ('REVIEW','APPROVED'))>=original.untagged_accepted THEN RAISE EXCEPTION 'Original untagged accepted share already reserved'; END IF;
 END IF;
 IF TG_OP='UPDATE' AND NEW.status IN ('APPROVED','REJECTED','VOID') THEN
  actor:=CASE WHEN NEW.status='VOID' THEN NEW.voided_by ELSE NEW.decided_by END;
  content:=linen_recognition_source(NEW.receipt_id,NEW.asset_id,NEW.uid);
  IF EXISTS(SELECT 1 FROM jsonb_array_elements_text(content->'actors') p WHERE p.value=actor::text) THEN RAISE EXCEPTION 'Original source participants cannot review their own recognition'; END IF;
 END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_recognition_preserve BEFORE INSERT OR UPDATE OR DELETE ON linen_identity_recognitions FOR EACH ROW EXECUTE FUNCTION preserve_linen_identity_recognition();
CREATE FUNCTION check_linen_recognition_capacity() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE rid uuid;
BEGIN
 IF TG_TABLE_NAME='linen_returns' THEN rid:=NEW.id; ELSE rid:=NEW.receipt_id; END IF;
 IF (SELECT count(*) FROM linen_identity_recognitions WHERE receipt_id=rid AND status IN ('REVIEW','APPROVED'))>(SELECT untagged_accepted FROM linen_returns WHERE id=rid)
 OR EXISTS(SELECT 1 FROM linen_identity_recognitions c JOIN linen_batch_assets s ON s.batch_id=c.batch_id AND s.asset_id=c.asset_id WHERE c.receipt_id=rid AND c.status IN ('REVIEW','APPROVED'))
 THEN RAISE EXCEPTION 'Historical recognition duplicates original piece or exceeds its untagged accepted share'; END IF;
 RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER linen_recognition_capacity AFTER INSERT OR UPDATE ON linen_identity_recognitions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_recognition_capacity();
CREATE CONSTRAINT TRIGGER linen_recognition_receipt_capacity AFTER INSERT OR UPDATE ON linen_returns DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_linen_recognition_capacity();
CREATE FUNCTION prevent_recognized_original_piece() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 PERFORM id FROM linen_batches WHERE id=NEW.batch_id FOR UPDATE;
 IF EXISTS(SELECT 1 FROM linen_identity_recognitions WHERE batch_id=NEW.batch_id AND asset_id=NEW.asset_id AND status IN ('REVIEW','APPROVED'))
 THEN RAISE EXCEPTION 'An active historical recognition cannot also become an original serial piece'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_recognition_original_piece BEFORE INSERT OR UPDATE OF batch_id,asset_id ON linen_batch_assets FOR EACH ROW EXECUTE FUNCTION prevent_recognized_original_piece();
