CREATE TABLE linen_review_photos (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,
 found_acceptance_id uuid,identity_review_id uuid,
 uploaded_by uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),note text NOT NULL CHECK(length(trim(note))>0),
 storage_key text NOT NULL UNIQUE,size_bytes bigint NOT NULL CHECK(size_bytes>0),content_type text NOT NULL CHECK(content_type='image/jpeg'),sha256 text NOT NULL CHECK(sha256 ~ '^[a-f0-9]{64}$'),
 CHECK(num_nonnulls(found_acceptance_id,identity_review_id)=1),UNIQUE(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,found_acceptance_id) REFERENCES linen_found_acceptances(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,identity_review_id) REFERENCES linen_identity_reviews(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,uploaded_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_review_photo_found_hash ON linen_review_photos(found_acceptance_id,sha256);
CREATE UNIQUE INDEX linen_review_photo_identity_hash ON linen_review_photos(identity_review_id,sha256);
CREATE TABLE linen_review_photo_seals (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,property_id uuid NOT NULL,found_acceptance_id uuid,identity_review_id uuid,
 version integer NOT NULL CHECK(version IN (1,2)),status text NOT NULL CHECK(status IN ('APPROVED','REJECTED','CANCELLED','VOID')),
 manifest_content text NOT NULL,manifest_sha256 text NOT NULL,photo_count integer NOT NULL CHECK(photo_count BETWEEN 0 AND 12),
 actor_id uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(num_nonnulls(found_acceptance_id,identity_review_id)=1),
 CHECK(manifest_sha256=encode(sha256(convert_to(manifest_content,'UTF8')),'hex') AND jsonb_typeof(manifest_content::jsonb)='array' AND jsonb_array_length(manifest_content::jsonb)=photo_count),
 UNIQUE(found_acceptance_id,version),UNIQUE(identity_review_id,version),
 FOREIGN KEY(tenant_id,property_id,found_acceptance_id) REFERENCES linen_found_acceptances(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,property_id,identity_review_id) REFERENCES linen_identity_reviews(tenant_id,property_id,id),
 FOREIGN KEY(tenant_id,actor_id) REFERENCES app_users(tenant_id,id)
);
CREATE FUNCTION linen_review_photo_manifest(fid uuid,iid uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT coalesce(jsonb_agg(jsonb_build_object('id',p.id,'sha256',p.sha256,'sizeBytes',p.size_bytes,'contentType',p.content_type,'note',p.note,'uploadedBy',p.uploaded_by,'createdAt',to_char(p.created_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"')) ORDER BY p.id),'[]'::jsonb)::text
 FROM linen_review_photos p WHERE (fid IS NOT NULL AND p.found_acceptance_id=fid) OR (iid IS NOT NULL AND p.identity_review_id=iid);
$$;
CREATE FUNCTION preserve_linen_review_photo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent record;copies integer;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Review photo evidence cannot be changed or deleted'; END IF;
 IF NEW.found_acceptance_id IS NOT NULL THEN
  SELECT status,version,requested_by INTO parent FROM linen_found_acceptances WHERE id=NEW.found_acceptance_id FOR UPDATE;
  SELECT count(*) INTO copies FROM linen_review_photos WHERE found_acceptance_id=NEW.found_acceptance_id;
 ELSE
  SELECT status,version,requested_by INTO parent FROM linen_identity_reviews WHERE id=NEW.identity_review_id FOR UPDATE;
  SELECT count(*) INTO copies FROM linen_review_photos WHERE identity_review_id=NEW.identity_review_id;
 END IF;
 IF parent.status IS DISTINCT FROM 'REVIEW' OR NEW.uploaded_by IS DISTINCT FROM parent.requested_by OR copies>=12 THEN RAISE EXCEPTION 'Only requester can append up to twelve photos before final review'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_review_photo_preserve BEFORE INSERT OR UPDATE OR DELETE ON linen_review_photos FOR EACH ROW EXECUTE FUNCTION preserve_linen_review_photo();
CREATE FUNCTION seal_linen_review_photos() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE fid uuid;iid uuid;content text;actor uuid;
BEGIN
 IF OLD.status=NEW.status OR NEW.status='REVIEW' THEN RETURN NEW; END IF;
 IF TG_TABLE_NAME='linen_found_acceptances' THEN fid:=NEW.id; ELSE iid:=NEW.id; END IF;
 content:=linen_review_photo_manifest(fid,iid);
 IF NEW.status='VOID' THEN actor:=NEW.voided_by; ELSE actor:=NEW.decided_by; END IF;
 INSERT INTO linen_review_photo_seals(id,tenant_id,property_id,found_acceptance_id,identity_review_id,version,status,manifest_content,manifest_sha256,photo_count,actor_id)
 VALUES(gen_random_uuid(),NEW.tenant_id,NEW.property_id,fid,iid,NEW.version,NEW.status,content,encode(sha256(convert_to(content,'UTF8')),'hex'),jsonb_array_length(content::jsonb),actor);
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_found_photo_seal AFTER UPDATE ON linen_found_acceptances FOR EACH ROW EXECUTE FUNCTION seal_linen_review_photos();
CREATE TRIGGER linen_identity_photo_seal AFTER UPDATE ON linen_identity_reviews FOR EACH ROW EXECUTE FUNCTION seal_linen_review_photos();
CREATE FUNCTION preserve_linen_review_photo_seal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent record;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Final review photo manifests are immutable'; END IF;
 IF NEW.found_acceptance_id IS NOT NULL THEN SELECT status,version,decided_by AS actor INTO parent FROM linen_found_acceptances WHERE id=NEW.found_acceptance_id;
 ELSE SELECT status,version,CASE WHEN status='VOID' THEN voided_by ELSE decided_by END AS actor INTO parent FROM linen_identity_reviews WHERE id=NEW.identity_review_id; END IF;
 IF NEW.status IS DISTINCT FROM parent.status OR NEW.version IS DISTINCT FROM parent.version OR NEW.actor_id IS DISTINCT FROM parent.actor OR NEW.manifest_content IS DISTINCT FROM linen_review_photo_manifest(NEW.found_acceptance_id,NEW.identity_review_id) THEN RAISE EXCEPTION 'Photo manifest must match actual final decision and original evidence'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER linen_review_photo_seal_preserve BEFORE INSERT OR UPDATE OR DELETE ON linen_review_photo_seals FOR EACH ROW EXECUTE FUNCTION preserve_linen_review_photo_seal();
