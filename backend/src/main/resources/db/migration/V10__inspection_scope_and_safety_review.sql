ALTER TABLE inspection_templates ADD COLUMN applicability jsonb NOT NULL DEFAULT '{"locationKinds":["ROOM","PUBLIC","STORE","PLANT"],"roles":["MANAGER","SUPERVISOR","STAFF","ENGINEER","STOREKEEPER","HQ"],"modes":["ROUTINE","SELF","SPOT"]}'::jsonb CHECK(jsonb_typeof(applicability)='object');
ALTER TABLE inspections ADD COLUMN mode text NOT NULL DEFAULT 'ROUTINE' CHECK(mode IN ('ROUTINE','SELF','SPOT'));
ALTER TABLE tasks ADD COLUMN safety_reviewer_id uuid;
ALTER TABLE tasks ADD CONSTRAINT safety_reviewer_scope FOREIGN KEY(tenant_id,safety_reviewer_id) REFERENCES app_users(tenant_id,id);
-- Existing unresolved CRITICAL safety findings use the new gate; closed history is not reopened.
