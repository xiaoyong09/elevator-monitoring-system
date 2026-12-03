ALTER TABLE tasks ADD COLUMN submitted_by uuid;
ALTER TABLE tasks ADD CONSTRAINT task_submitter_scope FOREIGN KEY(tenant_id,submitted_by) REFERENCES app_users(tenant_id,id);
UPDATE tasks SET submitted_by=assignee_id WHERE status='REVIEW';
