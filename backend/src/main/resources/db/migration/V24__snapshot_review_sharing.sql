ALTER TABLE linen_group_snapshots ADD CONSTRAINT linen_snapshot_owner_scope UNIQUE(tenant_id,id,created_by);
CREATE TABLE linen_snapshot_reviews (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,snapshot_id uuid NOT NULL,requested_by uuid NOT NULL,reviewer_id uuid NOT NULL,
 requested_at timestamptz NOT NULL DEFAULT now(),request_note varchar(2000) NOT NULL CHECK(length(trim(request_note))>0),
 payload_sha256 varchar(64) NOT NULL,csv_sha256 varchar(64) NOT NULL,
 status text NOT NULL DEFAULT 'REVIEW' CHECK(status IN ('REVIEW','APPROVED','REJECTED','CANCELLED')),version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 decided_by uuid,decided_at timestamptz,decision_note varchar(2000),
 CHECK(reviewer_id<>requested_by),
 CHECK((status='REVIEW' AND decided_by IS NULL AND decided_at IS NULL AND decision_note IS NULL) OR (status<>'REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND length(trim(decision_note))>0)),
 CHECK(status NOT IN ('APPROVED','REJECTED') OR decided_by=reviewer_id),CHECK(status<>'CANCELLED' OR decided_by=requested_by),
 UNIQUE(tenant_id,snapshot_id,id),
 FOREIGN KEY(tenant_id,snapshot_id,requested_by) REFERENCES linen_group_snapshots(tenant_id,id,created_by),
 FOREIGN KEY(tenant_id,reviewer_id) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,decided_by) REFERENCES app_users(tenant_id,id)
);
CREATE UNIQUE INDEX linen_snapshot_review_current ON linen_snapshot_reviews(snapshot_id) WHERE status IN ('REVIEW','APPROVED');
CREATE TABLE linen_snapshot_shares (
 id uuid PRIMARY KEY,tenant_id uuid NOT NULL,snapshot_id uuid NOT NULL,review_id uuid NOT NULL,granted_by uuid NOT NULL,recipient_id uuid NOT NULL,
 granted_at timestamptz NOT NULL DEFAULT now(),expires_at timestamptz NOT NULL,grant_note varchar(2000) NOT NULL CHECK(length(trim(grant_note))>0),
 status text NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','REVOKED')),version integer NOT NULL DEFAULT 0 CHECK(version>=0),
 revoked_by uuid,revoked_at timestamptz,revoke_note varchar(2000),
 CHECK(recipient_id<>granted_by),CHECK(expires_at>granted_at),
 CHECK((status='ACTIVE' AND revoked_by IS NULL AND revoked_at IS NULL AND revoke_note IS NULL) OR (status='REVOKED' AND revoked_by=granted_by AND revoked_at IS NOT NULL AND revoke_note IS NOT NULL AND length(trim(revoke_note))>0)),
 FOREIGN KEY(tenant_id,snapshot_id,granted_by) REFERENCES linen_group_snapshots(tenant_id,id,created_by),
 FOREIGN KEY(tenant_id,snapshot_id,review_id) REFERENCES linen_snapshot_reviews(tenant_id,snapshot_id,id),
 FOREIGN KEY(tenant_id,recipient_id) REFERENCES app_users(tenant_id,id),FOREIGN KEY(tenant_id,revoked_by) REFERENCES app_users(tenant_id,id)
);
CREATE INDEX linen_snapshot_review_recipient ON linen_snapshot_reviews(tenant_id,reviewer_id,status);
CREATE INDEX linen_snapshot_share_recipient ON linen_snapshot_shares(tenant_id,recipient_id,status,expires_at);
