-- Query access paths only; original evidence and business quantities remain intact.
CREATE INDEX audit_history_page ON audit_events(tenant_id,property_id,created_at DESC,id DESC);
CREATE INDEX inbox_history_page ON inbox_notifications(tenant_id,property_id,recipient_id,created_at DESC,id DESC);
CREATE INDEX outbox_history_page ON outbox(tenant_id,property_id,created_at DESC,id DESC);
CREATE INDEX purchase_history_page ON purchase_requests(tenant_id,property_id,created_at DESC,id DESC);
