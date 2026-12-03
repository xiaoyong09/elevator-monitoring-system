-- Store-wide pending/history discovery; original request and decision ledgers remain authoritative.
CREATE INDEX supply_missing_queue ON cleaning_supply_missing_corrections(tenant_id,property_id,status,requested_at,id);
CREATE INDEX supply_placement_queue ON cleaning_supply_placement_reversals(tenant_id,property_id,status,requested_at,id);
