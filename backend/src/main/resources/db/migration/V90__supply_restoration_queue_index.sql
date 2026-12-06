-- Keep store-scoped restoration history and oldest pending work bounded by the current property.
CREATE INDEX supply_restoration_queue ON cleaning_supply_reinstatements(tenant_id,property_id,status,requested_at,id);
