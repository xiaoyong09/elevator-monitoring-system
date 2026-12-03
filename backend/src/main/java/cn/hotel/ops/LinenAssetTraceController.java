package cn.hotel.ops;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen-assets/{assetId}/trace")
class LinenAssetTraceController {
    private final Access access;
    private final JdbcTemplate db;
    LinenAssetTraceController(Access access,JdbcTemplate db){this.access=access;this.db=db;}

    @GetMapping
    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> trace(@PathVariable UUID propertyId,@PathVariable UUID assetId,
        @RequestParam(defaultValue="ALL") String category,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=access.scope(propertyId);s.requireStock();
        if(offset<0||offset>10000||limit<1||limit>100||!Set.of("ALL","ASSET","LAUNDRY","QUALITY","REWASH","DISPOSAL","SHORTAGE","FOUND","RECOGNITION").contains(category))
            throw ApiException.invalid("追溯类别无效，每页1至100条，起点0至10000");
        var asset=access.one("""
            SELECT a.id,a.asset_code,a.asset_status,a.version,a.spec_snapshot::text AS spec_snapshot,t.uid AS current_uid,
            CASE WHEN a.disposed_by_disposal_id IS NOT NULL OR a.disposed_by_found_disposal_id IS NOT NULL THEN 'DISPOSED'
             WHEN EXISTS(SELECT 1 FROM linen_found_rewashes r WHERE r.asset_id=a.id AND r.status='OUT') THEN 'FOUND_REWASH'
             WHEN EXISTS(SELECT 1 FROM linen_found_disposals d WHERE d.asset_id=a.id AND d.status IN ('REVIEW','APPROVED')) THEN 'FOUND_DISPOSAL'
             WHEN a.missing_by_shortage_id IS NOT NULL THEN 'ISOLATED'
             WHEN a.asset_status='RETIRED' THEN 'RETIRED'
             WHEN EXISTS(SELECT 1 FROM linen_batch_assets c WHERE c.asset_id=a.id AND c.shortage_release_id IS NULL AND c.receipt_status='OUT') THEN 'IN_LAUNDRY'
             WHEN EXISTS(SELECT 1 FROM linen_serial_rewash_assets r WHERE r.asset_id=a.id AND r.receipt_status='OUT' AND r.shortage_release_id IS NULL) THEN 'IN_REWASH'
             WHEN EXISTS(SELECT 1 FROM linen_batch_assets c WHERE c.asset_id=a.id AND c.shortage_release_id IS NULL AND c.receipt_status='HELD'
               AND c.quality_release_id IS NULL AND c.rewash_release_return_id IS NULL AND c.disposal_release_id IS NULL) THEN 'QUALITY_HELD'
             ELSE 'AVAILABLE' END AS current_state
            FROM linen_assets a LEFT JOIN linen_nfc_tags t ON t.tenant_id=a.tenant_id AND t.property_id=a.property_id AND t.asset_id=a.id AND t.tag_status='BOUND'
            WHERE a.tenant_id=? AND a.property_id=? AND a.id=?
            """,s.actor().tenantId(),propertyId,assetId);
        var rows=db.queryForList(EVENTS+"""
            SELECT e.*,e.source_kind||':'||e.source_id||':'||e.event_type AS event_key,u.display_name AS actor_name,b.batch_reference
            FROM events e CROSS JOIN subject s
            LEFT JOIN app_users u ON u.tenant_id=s.tenant_id AND u.id=e.actor_id
            LEFT JOIN linen_batches b ON b.tenant_id=s.tenant_id AND b.property_id=s.property_id AND b.id=e.batch_id
            WHERE e.event_time IS NOT NULL AND (?='ALL' OR e.category=?)
            ORDER BY e.event_time DESC,(e.source_kind||':'||e.source_id||':'||e.event_type) COLLATE "C" DESC LIMIT ? OFFSET ?
            """,s.actor().tenantId(),propertyId,assetId,category,category,limit+1,offset);
        boolean more=rows.size()>limit;
        return Map.of("asset",asset,"records",more?rows.subList(0,limit):rows,"hasMore",more,
            "observedAt",db.queryForObject("SELECT transaction_timestamp()",java.sql.Timestamp.class).toInstant(),
            "nameBasis","CURRENT_DISPLAY_NAME_ACCOUNT_ID_AUTHORITATIVE","stateBasis","CURRENT_AT_QUERY","traceVersion","linen-asset-trace-v1");
    }

    // Identity comes from serial source tables. Quantity-only records never imply membership of an asset.
    static final String EVENTS="""
        WITH subject AS (SELECT * FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=?),
        members AS (SELECT c.* FROM linen_batch_assets c JOIN subject s ON s.id=c.asset_id AND s.tenant_id=c.tenant_id AND s.property_id=c.property_id),
        events(category,event_type,source_kind,source_id,batch_id,uid,reference,event_time,actor_id,note,status,business_day) AS (
        SELECT 'ASSET','ASSET_CREATED','ASSET',s.id,NULL::uuid,NULL::text,s.asset_code,s.created_at,s.created_by,
         (SELECT a.details->>'note' FROM audit_events a WHERE a.tenant_id=s.tenant_id AND a.property_id=s.property_id AND a.object_id=s.id AND a.action='LINEN_ASSET_CREATED' ORDER BY a.created_at,a.id LIMIT 1),'ACTIVE',NULL::text FROM subject s
        UNION ALL
        SELECT 'ASSET','ASSET_STATE','AUDIT',a.id,NULL,NULL,NULL,a.created_at,a.actor_id,a.details->>'note',a.details->>'status',NULL
         FROM audit_events a JOIN subject s ON s.id=a.object_id AND s.tenant_id=a.tenant_id AND s.property_id=a.property_id WHERE a.action='LINEN_ASSET_STATE'
        UNION ALL
        SELECT 'ASSET','TAG_'||h.action,'TAG_HISTORY',h.id,NULL,h.uid,h.uid,h.created_at,h.actor_id,h.note,h.action,NULL
         FROM linen_nfc_tag_history h JOIN subject s ON s.id=h.asset_id AND s.tenant_id=h.tenant_id AND s.property_id=h.property_id
        UNION ALL
        SELECT 'LAUNDRY','DISPATCHED','BATCH',b.id,b.id,c.uid,b.batch_reference,b.sent_at,b.sent_by,b.dispatch_note,'OUT',NULL
         FROM members c JOIN linen_batches b ON b.id=c.batch_id
        UNION ALL
        SELECT 'LAUNDRY','RECEIVED_'||c.receipt_status,'RECEIPT',r.id,c.batch_id,c.uid,r.return_reference,r.received_at,r.received_by,r.quality_note,c.receipt_status,NULL
         FROM members c JOIN linen_returns r ON r.id=c.return_id
        UNION ALL
        SELECT 'QUALITY','QUALITY_'||v.phase,'QUALITY',q.id,m.batch_id,c.uid,NULL,v.at,v.actor,v.note,v.phase,NULL
         FROM linen_serial_quality_releases m JOIN subject s ON s.id=m.asset_id AND s.tenant_id=m.tenant_id AND s.property_id=m.property_id
         JOIN linen_quality_releases q ON q.id=m.release_id JOIN members c ON c.batch_id=m.batch_id
         CROSS JOIN LATERAL (VALUES ('REQUESTED',q.requested_at,q.requested_by,q.note),(q.status,q.decided_at,q.decided_by,q.decision_note)) v(phase,at,actor,note)
        UNION ALL
        SELECT 'REWASH','REWASH_SENT','REWASH',r.id,m.batch_id,m.uid,r.reference,r.sent_at,r.sent_by,r.note,'OUT',NULL
         FROM linen_serial_rewash_assets m JOIN subject s ON s.id=m.asset_id AND s.tenant_id=m.tenant_id AND s.property_id=m.property_id JOIN linen_rewashes r ON r.id=m.rewash_id
        UNION ALL
        SELECT 'REWASH','REWASH_RECEIVED_'||m.receipt_status,'REWASH_RECEIPT',r.id,m.batch_id,m.uid,r.reference,r.received_at,r.received_by,r.note,m.receipt_status,NULL
         FROM linen_serial_rewash_assets m JOIN subject s ON s.id=m.asset_id AND s.tenant_id=m.tenant_id AND s.property_id=m.property_id JOIN linen_rewash_returns r ON r.id=m.return_id
        UNION ALL
        SELECT 'DISPOSAL','DISPOSAL_'||v.phase,'DISPOSAL',d.id,m.batch_id,m.uid,v.ref,v.at,v.actor,v.note,v.phase,v.day
         FROM linen_serial_disposals m JOIN subject s ON s.id=m.asset_id AND s.tenant_id=m.tenant_id AND s.property_id=m.property_id JOIN linen_disposals d ON d.id=m.disposal_id
         CROSS JOIN LATERAL (VALUES ('REQUESTED',d.requested_at,d.requested_by,d.note,NULL::text,NULL::text),
          (CASE WHEN d.status='DISPOSED' THEN 'APPROVED' ELSE d.status END,d.decided_at,d.decided_by,d.decision_note,NULL,NULL),
          ('DISPOSED',d.recorded_at,d.disposed_by,d.disposal_note,d.disposal_date::text,d.reference)) v(phase,at,actor,note,day,ref)
        UNION ALL
        SELECT 'SHORTAGE','SHORTAGE_'||v.phase,'SHORTAGE',q.id,q.batch_id,q.uid,v.ref,v.at,v.actor,v.note,v.phase,v.day
         FROM linen_serial_shortages q JOIN subject s ON s.id=q.asset_id AND s.tenant_id=q.tenant_id AND s.property_id=q.property_id
         CROSS JOIN LATERAL (VALUES ('REQUESTED',q.requested_at,q.requested_by,q.note,q.reference,NULL::text),
          (CASE WHEN q.status='FOUND' THEN 'APPROVED' ELSE q.status END,q.decided_at,q.decided_by,q.decision_note,q.reference,NULL),
          ('FOUND',q.found_at,q.found_by,q.found_note,q.found_reference,q.found_date::text)) v(phase,at,actor,note,ref,day)
        UNION ALL
        SELECT 'FOUND','FOUND_ACCEPTANCE_'||v.phase,'FOUND_ACCEPTANCE',f.id,f.batch_id,f.uid,f.reference,v.at,v.actor,v.note,
         CASE WHEN v.phase IN ('REQUESTED','APPROVED') THEN f.outcome ELSE v.phase END,f.inspection_date::text
         FROM linen_found_acceptances f JOIN subject s ON s.id=f.asset_id AND s.tenant_id=f.tenant_id AND s.property_id=f.property_id
         CROSS JOIN LATERAL (VALUES ('REQUESTED',f.requested_at,f.requested_by,f.note),(f.status,f.decided_at,f.decided_by,f.decision_note)) v(phase,at,actor,note)
        UNION ALL
        SELECT 'FOUND','FOUND_REWASH_'||v.phase,'FOUND_REWASH',r.id,r.batch_id,r.uid,v.ref,v.at,v.actor,v.note,v.state,NULL
         FROM linen_found_rewashes r JOIN subject s ON s.id=r.asset_id AND s.tenant_id=r.tenant_id AND s.property_id=r.property_id
         CROSS JOIN LATERAL (VALUES ('SENT',r.sent_at,r.sent_by,r.note,r.reference,'OUT'),
          ('RETURNED',r.received_at,r.received_by,r.return_note,r.return_reference,r.receipt_status)) v(phase,at,actor,note,ref,state)
        UNION ALL
        SELECT 'FOUND','FOUND_DISPOSAL_'||v.phase,'FOUND_DISPOSAL',d.id,d.batch_id,d.uid,v.ref,v.at,v.actor,v.note,v.phase,v.day
         FROM linen_found_disposals d JOIN subject s ON s.id=d.asset_id AND s.tenant_id=d.tenant_id AND s.property_id=d.property_id
         CROSS JOIN LATERAL (VALUES ('REQUESTED',d.requested_at,d.requested_by,d.note,NULL::text,NULL::text),
          (CASE WHEN d.status='DISPOSED' THEN 'APPROVED' ELSE d.status END,d.decided_at,d.decided_by,d.decision_note,NULL,NULL),
          ('DISPOSED',d.recorded_at,d.disposed_by,d.disposal_note,d.disposal_date::text,d.reference)) v(phase,at,actor,note,day,ref)
        UNION ALL
        SELECT 'RECOGNITION','RECOGNITION_'||v.phase,'IDENTITY_RECOGNITION',c.id,c.batch_id,c.uid,c.reference,v.at,v.actor,v.note,
         CASE WHEN v.phase='APPROVED' AND c.status='VOID' THEN 'VOID_RECOGNITION' ELSE v.phase END,NULL
         FROM linen_identity_recognitions c JOIN subject s ON s.id=c.asset_id AND s.tenant_id=c.tenant_id AND s.property_id=c.property_id
         CROSS JOIN LATERAL (VALUES ('REQUESTED',c.requested_at,c.requested_by,c.note),
          (CASE WHEN c.status='VOID' THEN 'APPROVED' ELSE c.status END,c.decided_at,c.decided_by,c.decision_note),
          ('VOID',c.voided_at,c.voided_by,c.void_note)) v(phase,at,actor,note)
        )
        """;
}
