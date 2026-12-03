CREATE INDEX linen_reporting_cohort ON linen_batches(tenant_id,property_id,sent_at,id);
CREATE INDEX linen_reporting_releases ON linen_quality_releases(batch_id,status);
CREATE INDEX linen_reporting_disposals ON linen_disposals(batch_id,status);
CREATE INDEX linen_reporting_bills ON linen_bills(batch_id,status);
