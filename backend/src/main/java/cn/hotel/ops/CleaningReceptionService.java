package cn.hotel.ops;

import java.time.Instant;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/** Reception is an additional manual fact, never a PMS inventory or occupancy command. */
@Service
class CleaningReceptionService {
    private final JdbcTemplate db;private final Access access;private final CleaningWorkflow cleaning;private final CleaningEvidence evidence;private final ObjectMapper json;
    CleaningReceptionService(JdbcTemplate db,Access access,CleaningWorkflow cleaning,CleaningEvidence evidence,ObjectMapper json){this.db=db;this.access=access;this.cleaning=cleaning;this.evidence=evidence;this.json=json;}
    boolean receiver(Access.Scope s){return Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_reception_permissions WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND (valid_until IS NULL OR valid_until>now()))",Boolean.class,s.actor().tenantId(),s.propertyId(),s.actor().id()));}
    void requireReceiver(Access.Scope s){access.scope(s.propertyId());if(!receiver(s))throw ApiException.forbidden();}
    void lockReceiver(Access.Scope s){
        access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());
        access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND (valid_until IS NULL OR valid_until>now()) FOR SHARE",s.actor().tenantId(),s.propertyId(),s.actor().id());
        var rows=db.queryForList("SELECT user_id FROM cleaning_reception_permissions WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND (valid_until IS NULL OR valid_until>now()) FOR SHARE",s.actor().tenantId(),s.propertyId(),s.actor().id());
        if(rows.isEmpty())throw ApiException.forbidden();
    }
    Access.Scope board(UUID property){var s=access.scope(property);if(!s.manager()&&!receiver(s))throw ApiException.forbidden();return s;}
    Map<String,Object> task(Access.Scope s,UUID id,boolean lock){
        var task=access.one("SELECT t.*,l.name AS location_name,l.kind AS location_kind,l.version AS location_version,l.enabled AS location_enabled FROM tasks t JOIN locations l ON l.id=t.location_id WHERE t.tenant_id=? AND t.property_id=? AND t.id=?",s.actor().tenantId(),s.propertyId(),id);
        if(!"CLEANING".equals(task.get("category"))||!"ROOM".equals(task.get("location_kind")))throw ApiException.missing();
        if(lock){cleaning.lockLocation(s,(UUID)task.get("location_id"));return task(s,id,false);}return task;
    }
    Map<String,Object> source(Access.Scope s,Map<String,Object> task){
        UUID id=(UUID)task.get("id"),location=(UUID)task.get("location_id");var job=cleaning.required(s,task);
        var reasons=new ArrayList<String>();
        try{cleaning.requireServiceAvailable(s,task);}catch(ApiException e){reasons.add(e.getMessage());}
        if(!"CLOSED".equals(task.get("status"))||job.get("acceptance_snapshot")==null)reasons.add("本次清洁尚未完成正式验收");
        if(!Boolean.TRUE.equals(task.get("location_enabled")))reasons.add("房间位置已停用，请核对现场");
        var latest=db.queryForList("SELECT task_id FROM cleaning_jobs WHERE tenant_id=? AND property_id=? AND location_id=? ORDER BY reception_registration DESC NULLS LAST,configured_at DESC,task_id DESC LIMIT 1",s.actor().tenantId(),s.propertyId(),location);
        UUID latestId=(UUID)latest.getFirst().get("task_id");
        if(!id.equals(latestId))reasons.add("本房已有更新清洁作业，请核对最新作业");
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM tasks WHERE tenant_id=? AND property_id=? AND location_id=? AND category='CLEANING' AND id<>? AND status NOT IN ('CLOSED','CANCELLED'))",Boolean.class,s.actor().tenantId(),s.propertyId(),location,id)))reasons.add("本房还有未完成清洁任务");
        var findings=cleaning.blockers(s,task);if(!findings.isEmpty())reasons.add("本房有未消除清洁缺陷或重大隐患");
        var assets=db.queryForList("SELECT id,status,version FROM assets WHERE tenant_id=? AND property_id=? AND location_id=? ORDER BY id",s.actor().tenantId(),s.propertyId(),location);
        if(assets.stream().anyMatch(a->"OUT_OF_SERVICE".equals(a.get("status"))))reasons.add("本房仍有停用设备");
        long missing=db.queryForObject("SELECT count(*) FROM cleaning_supply_items WHERE task_id=? AND required_for_acceptance AND cleaning_supply_remaining(id)>0",Long.class,id);
        if(missing>0)reasons.add("本房交付必需品仍有缺货");
        long pending=db.queryForObject("SELECT (SELECT count(*) FROM cleaning_supply_placement_reversals WHERE task_id=? AND status='REVIEW')+(SELECT count(*) FROM cleaning_supply_missing_corrections WHERE task_id=? AND status='REVIEW')+(SELECT count(*) FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=? AND r.status='REVIEW')+(SELECT count(*) FROM material_omitted_reinstatements x JOIN material_omitted_reversals r ON r.id=x.reversal_id JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=? AND x.status='REVIEW')+(SELECT count(*) FROM cleaning_supply_reinstatements WHERE task_id=? AND status='REVIEW')",Long.class,id,id,id,id,id);
        if(pending>0)reasons.add("本房补物纠错仍待独立核实");
        boolean intact=true;
        try{evidence.requireJobIntact(s,id,((Number)job.get("round_number")).intValue());}catch(ApiException e){intact=false;reasons.add("原验收照片缺失或校验不一致，请联系管理者核对");}
        // Include resolved/new facts as well as live blockers. Fixing a new problem must not
        // silently make a reception made before that problem current again.
        String cleaningWatermark=db.queryForObject("SELECT encode(sha256(convert_to(COALESCE(string_agg(id::text||':'||version::text||':'||status,',' ORDER BY id),''),'UTF8')),'hex') FROM tasks WHERE tenant_id=? AND property_id=? AND location_id=? AND category='CLEANING'",String.class,s.actor().tenantId(),s.propertyId(),location);
        String findingWatermark=db.queryForObject("SELECT encode(sha256(convert_to(COALESCE(string_agg(f.id::text||':'||f.status||':'||x.version::text,',' ORDER BY f.id),''),'UTF8')),'hex') FROM findings f JOIN tasks x ON x.id=f.task_id LEFT JOIN inspections i ON i.id=f.inspection_id WHERE f.tenant_id=? AND f.property_id=? AND x.location_id=? AND (f.severity='CRITICAL' OR i.cleaning_task_id IS NOT NULL)",String.class,s.actor().tenantId(),s.propertyId(),location);
        String supplyWatermark=db.queryForObject("SELECT encode(sha256(convert_to(COALESCE(string_agg(v,',' ORDER BY v),''),'UTF8')),'hex') FROM (SELECT id::text||':'||status AS v FROM cleaning_supply_placement_reversals WHERE task_id=? UNION ALL SELECT id::text||':'||status FROM cleaning_supply_missing_corrections WHERE task_id=? UNION ALL SELECT r.id::text||':'||r.status FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=? UNION ALL SELECT x.id::text||':'||x.status FROM material_omitted_reinstatements x JOIN material_omitted_reversals r ON r.id=x.reversal_id JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=? UNION ALL SELECT id::text||':'||status FROM cleaning_supply_reinstatements WHERE task_id=?) changes",String.class,id,id,id,id,id);
        var source=new LinkedHashMap<String,Object>();source.put("schemaVersion","manual-cleaning-reception-v1");source.put("taskId",id);source.put("taskVersion",task.get("version"));source.put("locationId",location);source.put("locationVersion",task.get("location_version"));source.put("locationEnabled",task.get("location_enabled"));source.put("round",job.get("round_number"));source.put("cleaningType",job.get("cleaning_type"));source.put("originalSource",job.get("source_reference"));source.put("acceptanceSha256",job.get("acceptance_snapshot")==null?"":LoginRateLimiter.hash(job.get("acceptance_snapshot").toString()));source.put("latestJobId",latestId);source.put("cleaningWatermark",cleaningWatermark);source.put("findingWatermark",findingWatermark);source.put("supplyWatermark",supplyWatermark);source.put("assets",assets);source.put("requiredMissingItems",missing);source.put("pendingCorrections",pending);source.put("evidenceIntact",intact);source.put("blockers",reasons);
        return source;
    }
    String write(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
    String hash(Map<String,Object> source){return LoginRateLimiter.hash(write(source));}
    Map<String,Object> latest(Access.Scope s,UUID task){var rows=db.queryForList("SELECT r.id,r.previous_id,r.decision,r.source_sha256,r.source_reference,r.note,r.received_by,r.receiver_name,r.created_at FROM cleaning_receptions r WHERE r.tenant_id=? AND r.property_id=? AND r.task_id=? AND NOT EXISTS(SELECT 1 FROM cleaning_receptions n WHERE n.previous_id=r.id)",s.actor().tenantId(),s.propertyId(),task);return rows.isEmpty()?null:rows.getFirst();}
    Map<String,Object> view(Access.Scope s,UUID taskId,int page){
        if(page<0||page>10000)throw ApiException.invalid("无效页码");
        var task=task(s,taskId,false);var job=cleaning.required(s,task);var source=source(s,task);var latest=latest(s,taskId);String hash=hash(source);
        var records=db.queryForList("SELECT id,previous_id,decision,source_sha256,source_snapshot::text AS source_snapshot,source_reference,note,received_by,receiver_name,created_at FROM cleaning_receptions WHERE tenant_id=? AND property_id=? AND task_id=? ORDER BY created_at DESC,id DESC LIMIT 20 OFFSET ?",s.actor().tenantId(),s.propertyId(),taskId,page*20);
        for(var record:records)record.put("source_snapshot",cleaning.read(record.get("source_snapshot").toString()));
        long total=db.queryForObject("SELECT count(*) FROM cleaning_receptions WHERE tenant_id=? AND property_id=? AND task_id=?",Long.class,s.actor().tenantId(),s.propertyId(),taskId);
        var result=new LinkedHashMap<String,Object>();result.put("taskId",taskId);result.put("title",task.get("title"));result.put("locationName",task.get("location_name"));result.put("cleaningType",job.get("cleaning_type"));result.put("round",job.get("round_number"));result.put("originalSource",job.get("source_reference"));
        var acceptance=job.get("acceptance_snapshot")==null?Map.<String,Object>of():cleaning.read(job.get("acceptance_snapshot").toString());result.put("acceptance",Map.of("reviewer",Objects.toString(acceptance.get("reviewerName"),""),"acceptedAt",Objects.toString(acceptance.get("acceptedAt"),"")));
        result.put("source",source);result.put("sourceSha256",hash);result.put("latest",latest);result.put("records",records);result.put("total",total);result.put("pageSize",20);result.put("page",page);result.put("canOpenTask",s.manager());
        boolean independent=!s.actor().id().equals(task.get("assignee_id"))&&!s.actor().id().equals(task.get("submitted_by"));
        boolean ready=((List<?>)source.get("blockers")).isEmpty();boolean current=ready&&latest!=null&&"RECEIVED".equals(latest.get("decision"))&&hash.equals(latest.get("source_sha256"));
        result.put("state",current?"RECEIVED":latest!=null&&"RECEIVED".equals(latest.get("decision"))?"NEEDS_RECHECK":!ready?"BLOCKED":latest!=null?"DIFFERENCE":"PENDING");
        result.put("canRecord",receiver(s)&&independent&&"CLOSED".equals(task.get("status"))&&job.get("acceptance_snapshot")!=null);result.put("canReceive",receiver(s)&&independent&&ready&&!current);result.put("independent",independent);return result;
    }
}
