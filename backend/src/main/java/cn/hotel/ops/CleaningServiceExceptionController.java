package cn.hotel.ops;

import java.time.*;
import java.sql.Timestamp;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}")
class CleaningServiceExceptionController {
    private final Access access;private final CleaningWorkflow cleaning;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    CleaningServiceExceptionController(Access a,CleaningWorkflow c,JdbcTemplate d,Idempotency i,Journal j){access=a;cleaning=c;db=d;idem=i;journal=j;}
    record Report(@Min(0) int version,@NotBlank String kind,@NotBlank @Size(max=2000)String reason,@NotBlank @Size(max=200)String sourceReference,@NotNull Instant followupAt,@NotNull Instant escalationAt,@NotNull UUID responsibleId,@NotNull UUID escalationId){}
    record Resolve(@Min(0)int version,@NotBlank @Size(max=2000)String note,@NotNull Boolean confirmedContactAllowed){}
    @GetMapping("/tasks/{taskId}/cleaning/service-exceptions/contacts")
    Map<String,Object> contacts(@PathVariable UUID propertyId,@PathVariable UUID taskId){var s=access.scope(propertyId);cleaning.task(s,taskId,false);return Map.of("people",db.queryForList("SELECT u.id,u.display_name,m.role_code FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=? AND m.property_id=? AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('SUPERVISOR','MANAGER','HQ') ORDER BY u.display_name,u.id",s.actor().tenantId(),propertyId));}
    @GetMapping("/tasks/{taskId}/cleaning/service-exceptions") @Transactional(readOnly=true)
    Map<String,Object> history(@PathVariable UUID propertyId,@PathVariable UUID taskId,@RequestParam(defaultValue="0")int page){
        var s=access.scope(propertyId);cleaning.task(s,taskId,false);if(page<0||page>10000)throw ApiException.invalid("请核对页码");
        return Map.of("records",db.queryForList(select()+" WHERE e.task_id=? ORDER BY e.created_at DESC,e.id DESC LIMIT 20 OFFSET ?",taskId,page*20),"total",db.queryForObject("SELECT count(*) FROM cleaning_service_exceptions WHERE task_id=?",Long.class,taskId));
    }
    @GetMapping("/cleaning-service-exceptions") @Transactional(readOnly=true)
    Map<String,Object> queue(@PathVariable UUID propertyId,@RequestParam(defaultValue="0")int page){
        var s=access.scope(propertyId);if(page<0||page>10000)throw ApiException.invalid("请核对页码");
        String where=" WHERE e.tenant_id=? AND e.property_id=? AND e.status='OPEN' AND (? OR e.responsible_id=? OR e.escalation_id=? OR t.assignee_id=?)";
        Object[] args={s.actor().tenantId(),propertyId,s.manager(),s.actor().id(),s.actor().id(),s.actor().id()};
        var params=new ArrayList<>(Arrays.asList(args));params.add(page*20);
        return Map.of("records",db.queryForList(select()+where+" ORDER BY e.followup_at,e.id LIMIT 20 OFFSET ?",params.toArray()),"total",db.queryForObject("SELECT count(*) FROM cleaning_service_exception_current e JOIN tasks t ON t.id=e.task_id"+where,Long.class,args),"pageSize",20);
    }
    @PostMapping("/tasks/{taskId}/cleaning/service-exceptions") @Transactional
    Map<String,Object> report(@PathVariable UUID propertyId,@PathVariable UUID taskId,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader(value="X-Expected-Actor",required=false)UUID expected,@Valid @RequestBody Report r){
        var s=access.scope(propertyId);actor(s,expected);cleaning.task(s,taskId,false);
        return idem.execute(s,"CLEANING_SERVICE_EXCEPTION_"+taskId,key,r,()->{
            var t=cleaning.task(s,taskId,true);cleaning.version(t,r.version());var j=cleaning.required(s,t);
            if(!s.manager()&&!s.actor().id().equals(t.get("assignee_id")))throw ApiException.forbidden();
            if(!Boolean.TRUE.equals(j.get("active"))||!Set.of("IN_PROGRESS","REWORK","WAITING").contains(t.get("status")))throw ApiException.conflict("仅未提交验收的有效清洁可登记服务例外");
            if(!Set.of("DO_NOT_DISTURB","SERVICE_DECLINED").contains(r.kind()))throw ApiException.invalid("未知服务例外");
            Instant now=Instant.now();if(!r.followupAt().isAfter(now)||r.followupAt().isAfter(now.plus(Duration.ofHours(24)))||!r.escalationAt().isAfter(r.followupAt())||r.escalationAt().isAfter(now.plus(Duration.ofHours(48))))throw ApiException.invalid("跟进须在未来24小时内，升级须晚于跟进且在48小时内；到期不代表允许进入");
            if(r.responsibleId().equals(r.escalationId()))throw ApiException.invalid("跟进和升级责任人须不同");
            for(UUID id:List.of(r.responsibleId(),r.escalationId()).stream().sorted().toList()){
                var member=access.one("SELECT m.role_code FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.enabled WHERE m.tenant_id=? AND m.property_id=? AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) FOR SHARE OF m,u",s.actor().tenantId(),propertyId,id);
                if(!Set.of("MANAGER","SUPERVISOR","HQ").contains(member.get("role_code")))throw ApiException.invalid("请选择本店有效管理岗位承担跟进及升级");
            }
            cleaning.requireServiceAvailable(s,t);UUID id=UUID.randomUUID();
            db.update("INSERT INTO cleaning_service_exceptions(id,tenant_id,property_id,task_id,round_number,kind,reason,source_reference,followup_at,escalation_at,responsible_id,escalation_id,reported_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,taskId,j.get("round_number"),r.kind(),r.reason().trim(),r.sourceReference().trim(),Timestamp.from(r.followupAt()),Timestamp.from(r.escalationAt()),r.responsibleId(),r.escalationId(),s.actor().id());
            String note="服务例外："+r.reason().trim();db.update("UPDATE tasks SET status='WAITING',waiting_reason=?,version=version+1,updated_at=now() WHERE id=?",note,taskId);
            db.update("INSERT INTO task_events(id,tenant_id,property_id,task_id,actor_id,action,from_status,to_status,note) VALUES(?,?,?,?,?,'SERVICE_EXCEPTION',?,'WAITING',?)",UUID.randomUUID(),s.actor().tenantId(),propertyId,taskId,s.actor().id(),t.get("status"),note);
            journal.record(s,id,"CLEANING_SERVICE_EXCEPTION_REPORTED",Map.of("taskId",taskId,"kind",r.kind(),"followupAt",r.followupAt(),"escalationAt",r.escalationAt(),"responsibleId",r.responsibleId(),"escalationId",r.escalationId()));return Map.of("id",id,"status","OPEN","version",0);
        });
    }
    @PostMapping("/tasks/{taskId}/cleaning/service-exceptions/{id}/resolve") @Transactional
    Map<String,Object> resolve(@PathVariable UUID propertyId,@PathVariable UUID taskId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader(value="X-Expected-Actor",required=false)UUID expected,@Valid @RequestBody Resolve r){
        var s=access.scope(propertyId);actor(s,expected);s.requireManager();cleaning.task(s,taskId,false);
        return idem.execute(s,"CLEANING_SERVICE_RESOLVE_"+id,key,r,()->{
            var t=cleaning.task(s,taskId,true);var e=access.one("SELECT * FROM cleaning_service_exceptions WHERE tenant_id=? AND property_id=? AND task_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,taskId,id);
            if(!"OPEN".equals(e.get("status"))||!Objects.equals(e.get("version"),r.version()))throw ApiException.conflict("原服务例外已处理，请刷新");
            if(!Boolean.TRUE.equals(r.confirmedContactAllowed()))throw ApiException.invalid("请核对住客当前联系/服务许可及酒店规则；到期不能自行进入");
            db.update("UPDATE cleaning_service_exceptions SET status='RESOLVED',version=1,resolved_by=?,resolved_at=now(),resolution_note=? WHERE id=?",s.actor().id(),r.note().trim(),id);
            if(!Set.of("CLOSED","CANCELLED").contains(t.get("status")))db.update("UPDATE cleaning_jobs SET round_number=round_number+1,started_by=NULL,started_at=NULL WHERE task_id=?",taskId);
            cleaning.bump(taskId);journal.record(s,id,"CLEANING_SERVICE_EXCEPTION_RESOLVED",Map.of("taskId",taskId,"note",r.note().trim(),"freshRoundRequired",true));return Map.of("id",id,"status","RESOLVED","version",1);
        });
    }
    private String select(){return "SELECT e.*,t.title,t.location_id,l.name AS location_name,u.display_name AS responsible_name,x.display_name AS escalation_name,r.display_name AS reporter_name,(e.status='OPEN' AND e.followup_at<=now()) AS followup_due,(e.status='OPEN' AND e.escalation_at<=now()) AS escalation_due FROM cleaning_service_exception_current e JOIN tasks t ON t.id=e.task_id JOIN locations l ON l.id=t.location_id JOIN app_users u ON u.id=e.responsible_id JOIN app_users x ON x.id=e.escalation_id JOIN app_users r ON r.id=e.reported_by";}
    private void actor(Access.Scope s,UUID expected){if(expected!=null&&!expected.equals(s.actor().id()))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");}
}
