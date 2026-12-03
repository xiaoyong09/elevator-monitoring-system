CREATE OR REPLACE FUNCTION linen_identity_source_actors(qid uuid) RETURNS uuid[] LANGUAGE sql STABLE AS $$
 SELECT coalesce(array_agg(DISTINCT actor ORDER BY actor) FILTER(WHERE actor IS NOT NULL),'{}'::uuid[]) FROM (
 SELECT q.receiver_id AS actor FROM linen_quality_lots q WHERE q.id=qid
 UNION ALL SELECT b.sent_by FROM linen_batches b JOIN linen_quality_lots q ON q.batch_id=b.id WHERE q.id=qid
 UNION ALL SELECT unnest(ARRAY[r.requested_by,r.decided_by]) FROM linen_quality_releases r WHERE r.lot_id=qid
 UNION ALL SELECT r.sent_by FROM linen_rewashes r WHERE r.lot_id=qid
 UNION ALL SELECT t.received_by FROM linen_rewash_returns t JOIN linen_rewashes r ON r.id=t.rewash_id WHERE r.lot_id=qid
 UNION ALL SELECT unnest(ARRAY[d.requested_by,d.decided_by,d.disposed_by]) FROM linen_disposals d WHERE d.lot_id=qid
 UNION ALL SELECT unnest(ARRAY[c.requested_by,c.decided_by]) FROM linen_quality_reversals c JOIN linen_quality_releases r ON r.id=c.release_id
  WHERE c.lot_id=qid AND c.status='APPROVED' AND r.status='REVERSED' AND r.reversed_by_correction_id=c.id
 ) actors;
$$;
