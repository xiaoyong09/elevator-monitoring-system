CREATE INDEX tasks_record_dates ON tasks(tenant_id,property_id,created_at DESC,id DESC);
CREATE INDEX tasks_personal_created_records ON tasks(tenant_id,property_id,created_by,created_at DESC,id DESC);
CREATE INDEX tasks_personal_assigned_records ON tasks(tenant_id,property_id,assignee_id,created_at DESC,id DESC);
CREATE INDEX inspections_record_dates ON inspections(tenant_id,property_id,created_at DESC,id DESC);
CREATE INDEX inspections_personal_records ON inspections(tenant_id,property_id,inspector_id,created_at DESC,id DESC);
