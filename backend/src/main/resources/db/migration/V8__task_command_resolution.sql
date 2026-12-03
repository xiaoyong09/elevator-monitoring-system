ALTER TABLE idempotency_records ADD COLUMN state text NOT NULL DEFAULT 'ACTIVE' CHECK(state IN ('ACTIVE','CANCELLED'));
ALTER TABLE idempotency_records ADD COLUMN cancelled_at timestamptz;
ALTER TABLE idempotency_records ADD CONSTRAINT cancelled_command_has_no_response CHECK(state<>'CANCELLED' OR response IS NULL);
