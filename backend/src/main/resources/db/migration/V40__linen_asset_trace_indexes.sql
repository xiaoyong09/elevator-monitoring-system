CREATE INDEX linen_trace_batch_asset ON linen_batch_assets(tenant_id,property_id,asset_id,batch_id);
CREATE INDEX linen_trace_quality_asset ON linen_serial_quality_releases(tenant_id,property_id,asset_id);
CREATE INDEX linen_trace_rewash_asset ON linen_serial_rewash_assets(tenant_id,property_id,asset_id);
CREATE INDEX linen_trace_disposal_asset ON linen_serial_disposals(tenant_id,property_id,asset_id);
CREATE INDEX linen_trace_shortage_asset ON linen_serial_shortages(tenant_id,property_id,asset_id);
CREATE INDEX linen_trace_found_acceptance_asset ON linen_found_acceptances(tenant_id,property_id,asset_id);
CREATE INDEX linen_trace_found_rewash_asset ON linen_found_rewashes(tenant_id,property_id,asset_id);
CREATE INDEX linen_trace_found_disposal_asset ON linen_found_disposals(tenant_id,property_id,asset_id);
CREATE INDEX linen_trace_asset_audit ON audit_events(tenant_id,property_id,object_id,created_at,id)
 WHERE action IN ('LINEN_ASSET_CREATED','LINEN_ASSET_STATE');
