CREATE FUNCTION linen_identity_source_actors(qid uuid) RETURNS uuid[] LANGUAGE sql STABLE AS $$
 SELECT coalesce(array_agg(DISTINCT actor ORDER BY actor) FILTER(WHERE actor IS NOT NULL),'{}'::uuid[]) FROM (
 SELECT q.receiver_id AS actor FROM linen_quality_lots q WHERE q.id=qid
 UNION ALL SELECT b.sent_by FROM linen_batches b JOIN linen_quality_lots q ON q.batch_id=b.id WHERE q.id=qid
 UNION ALL SELECT unnest(ARRAY[r.requested_by,r.decided_by]) FROM linen_quality_releases r WHERE r.lot_id=qid
 UNION ALL SELECT r.sent_by FROM linen_rewashes r WHERE r.lot_id=qid
 UNION ALL SELECT t.received_by FROM linen_rewash_returns t JOIN linen_rewashes r ON r.id=t.rewash_id WHERE r.lot_id=qid
 UNION ALL SELECT unnest(ARRAY[d.requested_by,d.decided_by,d.disposed_by]) FROM linen_disposals d WHERE d.lot_id=qid
 ) actors;
$$;
CREATE FUNCTION linen_identity_source_snapshot(qid uuid) RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT jsonb_build_object('schemaVersion','linen-identity-source-v1','lotId',q.id,'batchId',q.batch_id,'batchReference',b.batch_reference,
 'sourceReturnId',q.source_return_id,'sourceRewashReturnId',q.source_rewash_return_id,'quantity',q.quantity,'serialQuantity',linen_quality_serial_quantity(q.id),
 'availableQuantity',linen_quality_quantity_available(q.id),'observation',q.observation,'receiverId',q.receiver_id,'senderId',b.sent_by,
 'actors',to_jsonb(linen_identity_source_actors(q.id)),
 'pieces',coalesce((SELECT jsonb_agg(jsonb_build_object('assetId',p.asset_id,'assetCode',p.asset_code,'uid',p.uid) ORDER BY p.asset_id) FROM (
  SELECT c.asset_id,c.asset_code,c.uid FROM linen_batch_assets c WHERE c.batch_id=q.batch_id AND c.return_id=q.source_return_id AND c.receipt_status='HELD'
  UNION ALL SELECT r.asset_id,r.asset_code,r.uid FROM linen_serial_rewash_assets r WHERE r.return_id=q.source_rewash_return_id AND r.receipt_status='HELD') p),'[]'::jsonb),
 'releases',coalesce((SELECT jsonb_agg(jsonb_build_object('id',r.id,'quantity',r.quantity,'status',r.status,'version',r.version,'note',r.note,'decisionNote',r.decision_note,'requesterId',r.requested_by,'deciderId',r.decided_by) ORDER BY r.id)
  FROM (SELECT r.* FROM linen_quality_releases r WHERE r.lot_id=q.id AND NOT EXISTS(SELECT 1 FROM linen_serial_quality_releases sq WHERE sq.release_id=r.id) ORDER BY r.id LIMIT 2001) r),'[]'::jsonb),
 'rewashes',coalesce((SELECT jsonb_agg(jsonb_build_object('id',r.id,'reference',r.reference,'quantity',r.quantity,'accepted',r.accepted_quantity,'held',r.held_quantity,'status',r.status,'version',r.version,'note',r.note,'senderId',r.sent_by) ORDER BY r.id)
  FROM (SELECT r.* FROM linen_rewashes r WHERE r.lot_id=q.id AND r.identification_mode='QUANTITY' ORDER BY r.id LIMIT 2001) r),'[]'::jsonb),
 'rewashReturns',coalesce((SELECT jsonb_agg(jsonb_build_object('id',t.id,'rewashId',t.rewash_id,'reference',t.reference,'accepted',t.accepted_quantity,'held',t.held_quantity,'receiverId',t.received_by,'note',t.note) ORDER BY t.id)
  FROM (SELECT t.* FROM linen_rewash_returns t JOIN linen_rewashes r ON r.id=t.rewash_id WHERE r.lot_id=q.id AND r.identification_mode='QUANTITY' ORDER BY t.id LIMIT 2001) t),'[]'::jsonb),
 'disposals',coalesce((SELECT jsonb_agg(jsonb_build_object('id',d.id,'quantity',d.quantity,'status',d.status,'version',d.version,'reason',d.reason,'method',d.method,'note',d.note,'decisionNote',d.decision_note,'reference',d.reference,'evidence',d.evidence,'requesterId',d.requested_by,'deciderId',d.decided_by,'disposerId',d.disposed_by) ORDER BY d.id)
  FROM (SELECT d.* FROM linen_disposals d WHERE d.lot_id=q.id AND NOT EXISTS(SELECT 1 FROM linen_serial_disposals sd WHERE sd.disposal_id=d.id) ORDER BY d.id LIMIT 2001) d),'[]'::jsonb))
 FROM linen_quality_lots q JOIN linen_batches b ON b.id=q.batch_id WHERE q.id=qid;
$$;
CREATE TABLE linen_identity_reviews (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,batch_id uuid NOT NULL,lot_id uuid NOT NULL,
 source_content text NOT NULL,source_sha256 text NOT NULL,source_actor_ids uuid[] NOT NULL,
 outcome text NOT NULL CHECK(outcome IN ('KEEP_ISOLATED','SOURCE_CORRECTION_REQUIRED')),
 reference varchar(100) NOT NULL,reference_key text NOT NULL,physical_evidence text NOT NULL,document_evidence text NOT NULL,follow_up text NOT NULL,note text NOT NULL,
 requested_by uuid NOT NULL,requested_at timestamptz NOT NULL DEFAULT now(),status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED','VOID')),version integer NOT NULL DEFAULT 0,
 decided_by uuid,decided_at timestamptz,decision_note text,voided_by uuid,voided_at timestamptz,void_note text,
 UNIQUE(tenant_id,property_id,id),UNIQUE(property_id,reference_key),
 CHECK(length(trim(reference))>0 AND length(trim(reference_key))>0 AND length(trim(physical_evidence))>0 AND length(trim(document_evidence))>0 AND length(trim(follow_up))>0 AND length(trim(note))>0),
 CHECK(source_sha256=encode(sha256(convert_to(source_content,'UTF8')),'hex') AND jsonb_typeof(source_content::jsonb)='object' AND (source_content::jsonb->>'lotId')::uuid=lot_id AND (source_content::jsonb->>'batchId')::uuid=batch_id AND (source_content::jsonb->>'availableQuantity')::bigint<0),
 CHECK((status='REVIEW' AND version=0 AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED','VOID') OR (decided_by<>requested_by AND NOT decided_by=ANY(source_actor_ids))),
 CHECK(status<>'CANCELLED' OR decided_by=requested_by),CHECK(status NOT IN ('APPROVED','REJECTED','CANCELLED') OR version=1),
 CHECK((status='VOID' AND version=2 AND voided_by IS NOT NULL AND voided_by<>requested_by AND NOT voided_by=ANY(source_actor_ids) AND voided_at IS NOT NULL AND void_note IS NOT NULL AND length(trim(void_note))>0) OR (status<>'VOID' AND voided_by IS NULL AND voided_at IS NULL AND void_note IS NULL)),
 FOREIGN KEY(tenant_id,property_id,batch_id,lot_id) REFERENCES linen_quality_lots(tenant_id,property_id,batch_id,id),
 FOREIGN KEY(tenant_id,requested_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,voided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_identity_review_pending ON linen_identity_reviews(lot_id) WHERE status='REVIEW';
CREATE UNIQUE INDEX linen_identity_review_approved ON linen_identity_reviews(lot_id,source_sha256) WHERE status='APPROVED';
CREATE INDEX linen_identity_review_history ON linen_identity_reviews(tenant_id,property_id,requested_at DESC,id);
CREATE FUNCTION preserve_linen_identity_review() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Identity review history cannot be deleted'; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.status<>'REVIEW' OR NEW.source_content IS DISTINCT FROM linen_identity_source_snapshot(NEW.lot_id)::text OR NEW.source_actor_ids IS DISTINCT FROM linen_identity_source_actors(NEW.lot_id) THEN RAISE EXCEPTION 'Identity review must freeze the actual current source'; END IF;
  RETURN NEW;
 END IF;
 IF (to_jsonb(NEW)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) IS DISTINCT FROM
    (to_jsonb(OLD)-ARRAY['status','version','decided_by','decided_at','decision_note','voided_by','voided_at','void_note']) THEN RAISE EXCEPTION 'Original identity review evidence is immutable'; END IF;
 IF OLD.status='REVIEW' AND NEW.status IN ('APPROVED','REJECTED','CANCELLED') AND NEW.version=1 THEN
  IF NEW.status IN ('APPROVED','REJECTED') AND NEW.decided_by=ANY(linen_identity_source_actors(OLD.lot_id)) THEN RAISE EXCEPTION 'Current source participants cannot review their own evidence'; END IF;
  IF NEW.status='APPROVED' AND NEW.source_content IS DISTINCT FROM linen_identity_source_snapshot(NEW.lot_id)::text THEN RAISE EXCEPTION 'Changed source cannot use old identity review'; END IF;
  RETURN NEW;
 END IF;
 IF OLD.status='APPROVED' AND NEW.status='VOID' AND NEW.version=2 AND (NEW.decided_by,NEW.decided_at,NEW.decision_note) IS NOT DISTINCT FROM (OLD.decided_by,OLD.decided_at,OLD.decision_note) AND NOT NEW.voided_by=ANY(linen_identity_source_actors(OLD.lot_id)) THEN RETURN NEW; END IF;
 RAISE EXCEPTION 'Invalid identity review transition';
END; $$;
CREATE TRIGGER linen_identity_review_preserve BEFORE INSERT OR UPDATE OR DELETE ON linen_identity_reviews FOR EACH ROW EXECUTE FUNCTION preserve_linen_identity_review();
