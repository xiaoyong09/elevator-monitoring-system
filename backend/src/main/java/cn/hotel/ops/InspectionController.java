package cn.hotel.ops;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.annotation.JsonInclude;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}")
class InspectionController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ObjectMapper json;private final TaskService tasks;private final InspectionScope scopes;private final CleaningWorkflow cleaning;private final CleaningEvidence evidence;private final PatrolWorkflow patrol;private final InspectionCommandAccess commands;
    InspectionController(Access a,JdbcTemplate d,Idempotency i,Journal j,ObjectMapper o,TaskService t,InspectionScope scopes,CleaningWorkflow cleaning,CleaningEvidence evidence,PatrolWorkflow patrol,InspectionCommandAccess commands){access=a;db=d;idem=i;journal=j;json=o;tasks=t;this.scopes=scopes;this.cleaning=cleaning;this.evidence=evidence;this.patrol=patrol;this.commands=commands;}
    record Result(@NotBlank String key,Boolean passed,@JsonInclude(JsonInclude.Include.NON_NULL) @Size(max=40) String outcome,@JsonInclude(JsonInclude.Include.NON_NULL) @Size(max=2000) String reason,@Size(max=2000) String note,@JsonInclude(JsonInclude.Include.NON_NULL) @Size(max=3) List<@NotNull UUID> photoIds){}
    record Submit(@NotNull UUID templateId,@Min(1) int templateVersion,@NotNull UUID locationId,@NotEmpty @Size(max=50) List<@NotNull @Valid Result> results,String mode,@JsonInclude(JsonInclude.Include.NON_NULL) UUID cleaningTaskId,@JsonInclude(JsonInclude.Include.NON_NULL) @Min(1) Integer cleaningRound,@JsonInclude(JsonInclude.Include.NON_NULL) @Min(0) Integer cleaningTaskVersion,@JsonInclude(JsonInclude.Include.NON_NULL) UUID patrolItemId,@JsonInclude(JsonInclude.Include.NON_NULL) @Min(0) Integer patrolItemVersion){}
    record Review(@NotBlank @Size(max=2000) String note){}
    @GetMapping("/inspection-templates") List<Map<String,Object>> templates(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);var rows=db.queryForList("SELECT id,title,kind,version,items::text AS items,applicability::text AS applicability FROM inspection_templates WHERE tenant_id=? AND property_id=? AND published ORDER BY title",s.actor().tenantId(),propertyId);
        rows.removeIf(row->!scopes.roleAllowed(scopes.read(row.get("applicability")),s));
        for(var row:rows){row.put("items",read(row.get("items").toString()));row.put("applicability",scopes.read(row.get("applicability")));}return rows;
    }
    @GetMapping("/inspections") List<Map<String,Object>> list(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);
        String sql="SELECT i.id,i.patrol_item_id,pp.title AS patrol_plan_title,i.status,i.mode,i.created_at,i.reviewed_at,i.reviewed_by,i.review_note,r.display_name AS reviewer,i.cleaning_task_id,i.cleaning_round,ct.title AS cleaning_task_title,i.template_version,i.results::text AS results,i.template_snapshot::text AS template_snapshot,i.template_snapshot->>'title' AS title,i.template_snapshot->>'kind' AS kind,l.name AS location_name,u.display_name AS inspector FROM inspections i JOIN locations l ON l.id=i.location_id JOIN app_users u ON u.id=i.inspector_id LEFT JOIN app_users r ON r.id=i.reviewed_by LEFT JOIN tasks ct ON ct.id=i.cleaning_task_id LEFT JOIN patrol_items pi ON pi.id=i.patrol_item_id LEFT JOIN patrol_plans pp ON pp.id=pi.plan_id WHERE i.tenant_id=? AND i.property_id=?";
        var rows=s.manager()?db.queryForList(sql+" ORDER BY i.created_at DESC LIMIT 100",s.actor().tenantId(),propertyId):db.queryForList(sql+" AND i.inspector_id=? ORDER BY i.created_at DESC LIMIT 100",s.actor().tenantId(),propertyId,s.actor().id());
        for(var row:rows){row.put("results",read(row.get("results").toString()));row.put("photos",evidence.photos(s,(UUID)row.get("id")));try{row.put("template_snapshot",json.readValue(row.get("template_snapshot").toString(),Map.class));}catch(Exception e){throw new IllegalStateException(e);}}return rows;
    }
    @PostMapping("/inspections") @Transactional Map<String,Object> submit(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader(value="X-Expected-Actor",required=false)UUID expectedActor,@Valid @RequestBody Submit r){
        if(expectedActor!=null&&!expectedActor.equals(access.actor().id()))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");
        var s=access.scope(propertyId);
        if(r.patrolItemId()!=null)s.requireManager();
        commands.receiptVisible(s,idem.operationReceipt(s,"INSPECTION_SUBMIT",key));
        return idem.execute(s,"INSPECTION_SUBMIT",key,r,()->{
            cleaning.lockLocation(s,r.locationId());cleaning.requireServiceAvailable(s,Map.of("location_id",r.locationId()));
            if(r.patrolItemId()!=null&&r.cleaningTaskId()!=null)throw ApiException.invalid("检查只能关联一个执行来源");
            if(r.patrolItemId()!=null)patrol.validateSubmission(s,r.patrolItemId(),r.patrolItemVersion(),r.templateId(),r.templateVersion(),r.locationId(),r.mode());
            else if(r.patrolItemVersion()!=null)throw ApiException.invalid("巡视点位版本须关联原计划点位");
            Map<String,Object> cleaningTask=null;
            if(r.cleaningTaskId()!=null){
                cleaningTask=cleaning.task(s,r.cleaningTaskId(),true);
                cleaning.validateInspection(s,cleaningTask,r.templateId(),r.templateVersion(),r.locationId(),r.mode(),r.cleaningRound(),r.cleaningTaskVersion());
            }else if(r.cleaningRound()!=null||r.cleaningTaskVersion()!=null)throw ApiException.invalid("清洁轮次和版本须关联清洁任务");
            var identity=access.one("SELECT series_id FROM inspection_templates WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,r.templateId());
            access.one("SELECT id FROM inspection_template_series WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),propertyId,identity.get("series_id"));
            var template=access.one("SELECT * FROM inspection_templates WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,r.templateId());
            if(cleaningTask==null&&r.patrolItemId()==null&&!Boolean.TRUE.equals(template.get("published")))throw ApiException.conflict("该模板尚未发布或已被新标准替换，请重新加载");
            if(((Number)template.get("version")).intValue()!=r.templateVersion())throw ApiException.conflict("检查标准已变化，请重新加载");
            var location=access.location(s,r.locationId());String mode=r.mode()==null?"ROUTINE":r.mode();var rules=scopes.read(template.get("applicability"));scopes.require(rules,s,location.get("kind").toString(),mode);
            List<Map<String,Object>> questions=read(template.get("items").toString());
            Set<String> expected=new HashSet<>();questions.forEach(q->expected.add(q.get("key").toString()));
            Set<String> actual=new HashSet<>();r.results().forEach(x->actual.add(x.key()));
            if(!actual.equals(expected)||actual.size()!=r.results().size())throw ApiException.invalid("必须逐项提交当前检查模板，不能漏项或重复");
            UUID id=UUID.randomUUID();
            List<Map<String,Object>> normalized=new ArrayList<>();
            for(Result result:r.results()){
                var question=questions.stream().filter(q->q.get("key").equals(result.key())).findFirst().orElseThrow();
                if(result.outcome()==null&&result.passed()==null)throw ApiException.invalid("每个检查项必须明确选择结果");
                String outcome=result.outcome()==null?(Boolean.TRUE.equals(result.passed())?"PASS":"FAIL"):result.outcome().trim().toUpperCase(Locale.ROOT);
                if(!Set.of("PASS","FAIL","NOT_CHECKABLE","NOT_APPLICABLE").contains(outcome))throw ApiException.invalid("未知检查结果");
                boolean passed="PASS".equals(outcome);
                if(result.passed()!=null&&result.passed()!=passed)throw ApiException.invalid("检查结果与合格标记不一致");
                String reason=Objects.toString(result.reason(),"").trim(),note=Objects.toString(result.note(),"").trim();
                boolean exception=Set.of("NOT_CHECKABLE","NOT_APPLICABLE").contains(outcome);
                if(exception&&r.patrolItemId()!=null)throw ApiException.invalid("计划巡视的无法执行事项请从原点位登记异常与补查安排，不能作为已查提交");
                if(exception&&reason.isBlank())throw ApiException.invalid("不可检查或不适用必须填写原因");
                if(!exception&&("FAIL".equals(outcome)||Boolean.TRUE.equals(question.get("noteRequired")))&&note.isBlank())throw ApiException.invalid("不合格项目及要求观察说明的项目必须填写现场说明");
                var normalizedResult=new LinkedHashMap<String,Object>();normalizedResult.put("key",result.key());normalizedResult.put("passed",passed);normalizedResult.put("outcome",outcome);normalizedResult.put("reason",reason);normalizedResult.put("note",note);if(result.photoIds()!=null)normalizedResult.put("photoIds",result.photoIds());normalized.add(normalizedResult);
            }
            String snapshot=write(Map.of("title",template.get("title"),"kind",template.get("kind"),"version",r.templateVersion(),"items",questions,"applicability",rules,"mode",mode));
            List<Result> normalizedResults=normalized.stream().map(x->new Result((String)x.get("key"),(Boolean)x.get("passed"),(String)x.get("outcome"),(String)x.get("reason"),(String)x.get("note"),(List<UUID>)x.get("photoIds"))).toList();
            evidence.validate(s,r.cleaningTaskId(),r.cleaningRound(),mode,questions,normalizedResults);
            db.update("INSERT INTO inspections(id,tenant_id,property_id,template_id,template_version,location_id,inspector_id,results,template_snapshot,mode,cleaning_task_id,cleaning_round,patrol_item_id,created_at) VALUES(?,?,?,?,?,?,?,?::jsonb,?::jsonb,?,?,?,?,statement_timestamp())",id,s.actor().tenantId(),propertyId,r.templateId(),r.templateVersion(),r.locationId(),s.actor().id(),write(normalized),snapshot,mode,r.cleaningTaskId(),r.cleaningRound(),r.patrolItemId());
            evidence.link(s,id,normalizedResults);
            List<UUID> defects=new ArrayList<>();
            for(Result result:normalizedResults)if("FAIL".equals(result.outcome())){
                var question=questions.stream().filter(q->q.get("key").equals(result.key())).findFirst().orElseThrow();
                String title=question.get("label").toString();
                String priority=Objects.toString(question.get("failurePriority"),"HIGH");
                var created=tasks.create(propertyId,"inspection_"+id+"_"+result.key(),new TaskService.Create(r.locationId(),null,title,result.note(),template.get("kind").toString(),priority,java.time.Instant.now().plusSeconds(7200)));
                UUID taskId=UUID.fromString(created.get("id").toString());defects.add(taskId);
                db.update("UPDATE findings SET inspection_id=? WHERE tenant_id=? AND property_id=? AND task_id=?",id,s.actor().tenantId(),propertyId,taskId);
            }
            journal.record(s,id,"INSPECTION_SUBMITTED",Map.of("templateVersion",r.templateVersion(),"mode",mode,"defects",defects));
            if(cleaningTask!=null)cleaning.bump(r.cleaningTaskId());
            if(r.patrolItemId()!=null)journal.record(s,r.patrolItemId(),"PATROL_INSPECTION_SUBMITTED",Map.of("inspectionId",id,"actualTime",java.time.Instant.now()));
            return Map.of("id",id,"status","REVIEW","defectTasks",defects);
        });
    }
    @PostMapping("/inspections/{id}/review") @Transactional Map<String,Object> review(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader(value="X-Expected-Actor",required=false)UUID expectedActor,@Valid @RequestBody Review r){
        if(expectedActor!=null&&!expectedActor.equals(access.actor().id()))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");
        var s=access.scope(propertyId);s.requireManager();commands.visible(s,id);
        return idem.execute(s,"INSPECTION_REVIEW_"+id,key,r,()->{
        var cleaningTask=cleaning.inspectionTask(s,id);
        var inspection=access.one("SELECT * FROM inspections WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
        if(cleaningTask!=null){
            var job=cleaning.required(s,cleaningTask);
            if(!Boolean.TRUE.equals(job.get("active"))||!Objects.equals(job.get("round_number"),inspection.get("cleaning_round")))throw ApiException.conflict("该检查属于已结束或旧轮清洁，请核对当前轮次");
        }
        if(s.actor().id().equals(inspection.get("inspector_id")))throw ApiException.conflict("检查人与复核人必须不同");
        if(!"REVIEW".equals(inspection.get("status")))throw ApiException.conflict("该检查已复核");
        Long unresolved=db.queryForObject("SELECT count(*) FROM findings WHERE tenant_id=? AND property_id=? AND inspection_id=? AND status<>'RESOLVED'",Long.class,s.actor().tenantId(),propertyId,id);
        if(unresolved!=null&&unresolved>0)throw ApiException.conflict("仍有未消除问题，请先完成整改与验收");
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM inspections i,jsonb_array_elements(i.results) r WHERE i.tenant_id=? AND i.property_id=? AND i.id=? AND r->>'outcome' IN ('NOT_CHECKABLE','NOT_APPLICABLE'))",Boolean.class,s.actor().tenantId(),propertyId,id)))throw ApiException.conflict("检查含不可检查或不适用项目，不能独立复核为通过，请重新检查或按现场规则处理");
        evidence.requireIntact(s,id);
        db.update("UPDATE inspections SET status='ACCEPTED',reviewed_by=?,review_note=?,reviewed_at=now() WHERE id=? AND tenant_id=? AND property_id=?",s.actor().id(),r.note().trim(),id,s.actor().tenantId(),propertyId);
        if(cleaningTask!=null)cleaning.bump((UUID)cleaningTask.get("id"));
        journal.record(s,id,"INSPECTION_REVIEWED",Map.of("note",r.note().trim()));return Map.of("id",id,"status","ACCEPTED");
        });
    }
    private List<Map<String,Object>> read(String s){try{return json.readValue(s,new TypeReference<>(){});}catch(Exception e){throw new IllegalStateException(e);}}
    private String write(Object x){try{return json.writeValueAsString(x);}catch(Exception e){throw new IllegalStateException(e);}}
}
