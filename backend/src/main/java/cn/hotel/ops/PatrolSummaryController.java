package cn.hotel.ops;

import java.time.*;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.*;
import org.springframework.transaction.annotation.*;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/patrol-summaries")
class PatrolSummaryController {
    private final PatrolWorkflow patrol;private final PatrolSummarySource sources;private final SummaryAiGateway gateway;private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final TransactionTemplate tx;
    PatrolSummaryController(PatrolWorkflow patrol,PatrolSummarySource sources,SummaryAiGateway gateway,Access access,JdbcTemplate db,Idempotency idem,Journal journal,PlatformTransactionManager manager){this.patrol=patrol;this.sources=sources;this.gateway=gateway;this.access=access;this.db=db;this.idem=idem;this.journal=journal;tx=new TransactionTemplate(manager);}
    record Create(@NotNull UUID planId,@NotNull Boolean useAi){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class)Integer version,@NotBlank @Size(max=2000)String note,@Size(max=10000)String finalText){}
    @GetMapping("/capability") Map<String,Object> capability(@PathVariable UUID propertyId){var s=patrol.scope(propertyId);return Map.of("configured",gateway.configured(),"canUseAi",s.catalogAdmin(),"mode","SOURCE_SELECTION_ONLY","maxAiAttemptsPerDay",20,"maxSelectedPoints",10,"voiceConfigured",false);}
    @PostMapping @Transactional Map<String,Object> create(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Create r){
        var s=patrol.scope(propertyId);if(r.useAi())s.requireCatalogAdmin();patrol.plan(s,r.planId(),false);
        return idem.execute(s,"PATROL_SUMMARY_CREATE",key,r,()->{
            // Serialize snapshot creation with planned execution/assignment; repeatable-read capture is one SQL statement.
            patrol.plan(s,r.planId(),true);Instant asOf=Instant.now().truncatedTo(java.time.temporal.ChronoUnit.MICROS);var snapshot=sources.capture(s,r.planId(),asOf);UUID id=UUID.randomUUID();
            db.update("INSERT INTO patrol_summaries(id,tenant_id,property_id,plan_id,created_by,as_of,use_ai,source_content,source_sha256) VALUES(?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,r.planId(),s.actor().id(),java.sql.Timestamp.from(asOf),r.useAi(),snapshot.content(),snapshot.hash());journal.record(s,id,"PATROL_SUMMARY_PREPARED",Map.of("planId",r.planId(),"sourceSha256",snapshot.hash(),"useAi",r.useAi()));return Map.of("id",id,"version",0,"status","PREPARED");
        });
    }
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam UUID planId,@RequestParam(defaultValue="0")int page){
        var s=patrol.scope(propertyId);patrol.plan(s,planId,false);if(page<0||page>10000)throw ApiException.invalid("请使用有效页码");
        return Map.of("records",db.queryForList("SELECT a.id,a.status,a.version,a.created_at,a.as_of,a.use_ai,a.result_mode,a.failure_code,a.created_by,u.display_name AS creator_name FROM patrol_summaries a JOIN app_users u ON u.id=a.created_by WHERE a.tenant_id=? AND a.property_id=? AND a.plan_id=? ORDER BY a.created_at DESC,a.id DESC LIMIT 10 OFFSET ?",s.actor().tenantId(),propertyId,planId,page*10),"total",db.queryForObject("SELECT count(*) FROM patrol_summaries WHERE plan_id=?",Long.class,planId),"pageSize",10);
    }
    @GetMapping("/{id}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){return detail(patrol.scope(propertyId),id);}
    private Map<String,Object> detail(Access.Scope s,UUID id){var row=summary(s,id,false);var snapshot=patrol.read(row.get("source_content").toString());row.put("sources",sources.sources(snapshot));row.put("selected_source_ids",row.get("selected_source_ids")==null?List.of():patrol.readItems(row.get("selected_source_ids").toString()));row.put("sourceCurrent",current(s,row));row.put("canEdit",s.actor().id().equals(row.get("created_by")));row.put("creator_name",db.queryForObject("SELECT display_name FROM app_users WHERE id=?",String.class,row.get("created_by")));return row;}
    @PostMapping("/{id}/generate") Map<String,Object> generate(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key){
        idem.validateKey(key);var s=patrol.scope(propertyId);var first=summary(s,id,false);if(!s.actor().id().equals(first.get("created_by")))throw ApiException.forbidden();if(Boolean.TRUE.equals(first.get("use_ai")))s.requireCatalogAdmin();
        var claim=tx.execute(status->{
            // Reserve at most one network attempt, release all database locks before external I/O.
            if(Boolean.TRUE.equals(first.get("use_ai")))access.one("SELECT id FROM properties WHERE id=? FOR UPDATE",propertyId);
            var row=summary(s,id,true);
            if("RUNNING".equals(row.get("status"))&&((java.sql.Timestamp)row.get("lease_until")).toInstant().isBefore(Instant.now())){finish(s,row,new SummaryAiGateway.Result(List.of(),"ATTEMPT_INTERRUPTED",null,null),0);return Map.of("run",false);}
            if(!"PREPARED".equals(row.get("status")))return Map.of("run",false);
            if(!current(s,row))throw ApiException.conflict("原巡视记录已变化，请重新保存当前来源，不能为旧记录启动生成");
            boolean quota=Boolean.TRUE.equals(row.get("use_ai"))&&db.queryForObject("SELECT count(*) FROM patrol_summaries WHERE property_id=? AND use_ai AND started_at>now()-interval '24 hours'",Integer.class,propertyId)>=20;
            db.update("UPDATE patrol_summaries SET status='RUNNING',version=version+1,started_at=now(),lease_until=now()+interval '30 seconds',provider_model=?,prompt_version=? WHERE id=?",Boolean.TRUE.equals(row.get("use_ai"))?gateway.model():"NONE",SummaryAiGateway.PROMPT_VERSION,id);
            journal.record(s,id,"PATROL_SUMMARY_STARTED",Map.of("useAi",row.get("use_ai"),"model",Boolean.TRUE.equals(row.get("use_ai"))?gateway.model():"NONE","promptVersion",SummaryAiGateway.PROMPT_VERSION));
            row=summary(s,id,false);if(quota){finish(s,row,new SummaryAiGateway.Result(List.of(),"STORE_LIMIT",null,null),0);return Map.of("run",false);}return Map.of("run",true,"row",row);
        });
        if(Boolean.TRUE.equals(claim.get("run"))){
            var row=(Map<String,Object>)claim.get("row");long start=System.nanoTime();var result=Boolean.TRUE.equals(row.get("use_ai"))?gateway.select(sources.sources(patrol.read(row.get("source_content").toString()))):new SummaryAiGateway.Result(List.of(),null,null,null);
            long elapsed=(System.nanoTime()-start)/1_000_000;tx.executeWithoutResult(status->{var latest=summary(s,id,true);if("RUNNING".equals(latest.get("status")))finish(s,latest,result,elapsed);});
        }
        // Recheck the live role after waiting for the provider; revocation never exposes a late draft.
        var live=patrol.scope(propertyId);return tx.execute(status->detail(live,id));
    }
    private void finish(Access.Scope s,Map<String,Object> row,SummaryAiGateway.Result result,long elapsed){
        var snapshot=patrol.read(row.get("source_content").toString());boolean ai=Boolean.TRUE.equals(row.get("use_ai"))&&result.error()==null&&!result.selected().isEmpty();List<String> selected=ai?result.selected():sources.fallback(snapshot);String original=sources.render(snapshot,selected),mode=ai?"AI_SELECTION":"RULE_BASED";
        db.update("UPDATE patrol_summaries SET status='DRAFT',version=version+1,finished_at=now(),result_mode=?,failure_code=?,selected_source_ids=?::jsonb,original_text=?,latency_ms=?,input_tokens=?,output_tokens=? WHERE id=?",mode,result.error(),patrol.write(selected),original,elapsed,result.inputTokens(),result.outputTokens(),row.get("id"));
        journal.record(s,(UUID)row.get("id"),"PATROL_SUMMARY_GENERATED",Map.of("mode",mode,"failureCode",result.error()==null?"NONE":result.error(),"latencyMs",elapsed,"sourceSha256",row.get("source_sha256")));
    }
    @PostMapping("/{id}/{action}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Decision r){
        var s=patrol.scope(propertyId);var first=summary(s,id,false);if(!s.actor().id().equals(first.get("created_by")))throw ApiException.forbidden();if(!Set.of("confirm","discard").contains(action))throw ApiException.invalid("未知摘要处理动作");
        return idem.execute(s,"PATROL_SUMMARY_"+action+"_"+id,key,r,()->{
            UUID plan=(UUID)first.get("plan_id");patrol.plan(s,plan,true);
            if("confirm".equals(action)){
                // Plan locking already serializes new checks, assignment and exception writes. Existing
                // remediation and independent review use their own rows; lock those before comparing.
                db.queryForList("SELECT t.id FROM tasks t JOIN findings f ON f.task_id=t.id JOIN inspections i ON i.id=f.inspection_id JOIN patrol_items x ON x.id=i.patrol_item_id WHERE x.plan_id=? ORDER BY t.id FOR SHARE OF t",plan);
                db.queryForList("SELECT f.id FROM findings f JOIN inspections i ON i.id=f.inspection_id JOIN patrol_items x ON x.id=i.patrol_item_id WHERE x.plan_id=? ORDER BY f.id FOR SHARE OF f",plan);
                db.queryForList("SELECT i.id FROM inspections i JOIN patrol_items x ON x.id=i.patrol_item_id WHERE x.plan_id=? ORDER BY i.id FOR SHARE OF i",plan);
            }
            var row=summary(s,id,true);if(((Number)row.get("version")).intValue()!=r.version())throw ApiException.conflict("摘要已变化，请刷新");
            if("confirm".equals(action)){
                if(!"DRAFT".equals(row.get("status")))throw ApiException.conflict("仅已生成待核对摘要可确认");if(r.finalText()==null||r.finalText().isBlank())throw ApiException.invalid("请核对并填写最终摘要");if(!current(s,row))throw ApiException.conflict("原巡视记录已变化，请保留旧摘要并重新生成当前来源");
                db.update("UPDATE patrol_summaries SET status='CONFIRMED',version=version+1,final_text=?,correction_note=?,decided_at=now() WHERE id=?",r.finalText().trim(),r.note().trim(),id);
            }else{if(!Set.of("PREPARED","DRAFT").contains(row.get("status")))throw ApiException.conflict("仅未开始或已生成的摘要可弃用，正在调用时请等待");db.update("UPDATE patrol_summaries SET status='DISCARDED',version=version+1,correction_note=?,decided_at=now() WHERE id=?",r.note().trim(),id);}
            journal.record(s,id,"PATROL_SUMMARY_"+("confirm".equals(action)?"CONFIRMED":"DISCARDED"),Map.of("note",r.note().trim(),"doesNotCompleteInspection",true,"sourceSha256",row.get("source_sha256")));return Map.of("id",id,"version",r.version()+1,"status","confirm".equals(action)?"CONFIRMED":"DISCARDED");
        });
    }
    private boolean current(Access.Scope s,Map<String,Object> row){return sources.capture(s,(UUID)row.get("plan_id"),((java.sql.Timestamp)row.get("as_of")).toInstant()).hash().equals(row.get("source_sha256"));}
    private Map<String,Object> summary(Access.Scope s,UUID id,boolean lock){return access.one("SELECT * FROM patrol_summaries WHERE tenant_id=? AND property_id=? AND id=?"+(lock?" FOR UPDATE":""),s.actor().tenantId(),s.propertyId(),id);}
}
