package cn.hotel.ops;

import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/tasks/{taskId}/cleaning/service-exceptions/{id}/followups")
class CleaningServiceFollowupController {
    private final Access access;private final CleaningWorkflow cleaning;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    CleaningServiceFollowupController(Access a,CleaningWorkflow c,JdbcTemplate d,Idempotency i,Journal j){access=a;cleaning=c;db=d;idem=i;journal=j;}
    record Followup(@Min(0)int routeVersion,@NotBlank String action,@NotBlank String outcome,@NotNull Instant actualAt,@NotBlank @Size(max=2000)String note,UUID responsibleId,UUID escalationId,Instant followupAt,Instant escalationAt){}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> history(@PathVariable UUID propertyId,@PathVariable UUID taskId,@PathVariable UUID id,@RequestParam(defaultValue="0")int page){var s=access.scope(propertyId);cleaning.task(s,taskId,false);original(s,taskId,id);if(page<0||page>10000)throw ApiException.invalid("请核对页码");var rows=db.queryForList("SELECT c.*,u.display_name AS actor_name FROM cleaning_service_contacts c JOIN app_users u ON u.id=c.actor_id WHERE c.exception_id=? ORDER BY c.route_version DESC LIMIT 20 OFFSET ?",id,page*20);for(var row:rows){row.put("before",cleaning.read(row.remove("before_content").toString()));row.put("after",cleaning.read(row.remove("after_content").toString()));}return Map.of("records",rows,"total",db.queryForObject("SELECT count(*) FROM cleaning_service_contacts WHERE exception_id=?",Long.class,id));}
    @PostMapping @Transactional
    Map<String,Object> record(@PathVariable UUID propertyId,@PathVariable UUID taskId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Followup r){
        var s=access.scope(propertyId);s.requireManager();if(!s.actor().id().equals(expected))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");cleaning.task(s,taskId,false);original(s,taskId,id);
        return idem.execute(s,"CLEANING_SERVICE_FOLLOWUP_"+id,key,r,()->{
            cleaning.task(s,taskId,true);var e=original(s,taskId,id);if(!"OPEN".equals(e.get("status")))throw ApiException.conflict("例外已解除，不能继续改排或补联系记录");
            if(!Set.of("CONTACT","REASSIGN").contains(r.action()))throw ApiException.invalid("未知服务跟进动作");
            Instant now=Instant.now();if(r.actualAt().isAfter(now)||r.actualAt().isBefore(((Timestamp)e.get("created_at")).toInstant()))throw ApiException.invalid("实际联系时间须在原例外登记后且不晚于当前时间");
            var current=access.one("SELECT * FROM cleaning_service_exception_current WHERE id=?",id);if(!Objects.equals(current.get("route_version"),r.routeVersion()))throw ApiException.conflict("跟进责任已更新，请重新读取原记录");
            UUID responsible=(UUID)current.get("responsible_id"),escalation=(UUID)current.get("escalation_id");Instant followup=((Timestamp)current.get("followup_at")).toInstant(),due=((Timestamp)current.get("escalation_at")).toInstant();
            if("REASSIGN".equals(r.action())){
                if(!"RESPONSIBILITY_CHANGED".equals(r.outcome())||r.responsibleId()==null||r.escalationId()==null||r.followupAt()==null||r.escalationAt()==null||r.responsibleId().equals(r.escalationId()))throw ApiException.invalid("改排须明确两位不同责任人和新的人工联系期限");
                if(!r.followupAt().isAfter(now)||r.followupAt().isAfter(now.plus(Duration.ofHours(24)))||!r.escalationAt().isAfter(r.followupAt())||r.escalationAt().isAfter(now.plus(Duration.ofHours(48))))throw ApiException.invalid("改排跟进须在24小时内，升级须更晚且在48小时内；到期不代表允许进入");
                for(UUID person:List.of(r.responsibleId(),r.escalationId()).stream().sorted().toList())access.one("SELECT m.user_id FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=? AND m.property_id=? AND m.user_id=? AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('SUPERVISOR','MANAGER','HQ') FOR SHARE OF m,u",s.actor().tenantId(),propertyId,person);
                responsible=r.responsibleId();escalation=r.escalationId();followup=r.followupAt();due=r.escalationAt();
            }else if(!Set.of("NO_ANSWER","STILL_DECLINED","CONTACT_RECORDED").contains(r.outcome())||r.responsibleId()!=null||r.escalationId()!=null||r.followupAt()!=null||r.escalationAt()!=null)throw ApiException.invalid("联系记录只记录实际结果，改排责任请使用独立改排动作");
            String before=cleaning.write(route(current)),after=cleaning.write(Map.of("responsibleId",responsible,"escalationId",escalation,"followupAt",followup.toString(),"escalationAt",due.toString(),"routeVersion",r.routeVersion()+1,"responsibleName",name(responsible),"escalationName",name(escalation)));UUID event=UUID.randomUUID();
            if(r.routeVersion()==0)db.update("INSERT INTO cleaning_service_routes(exception_id,responsible_id,escalation_id,followup_at,escalation_at,version) VALUES(?,?,?,?,?,1)",id,responsible,escalation,Timestamp.from(followup),Timestamp.from(due));else db.update("UPDATE cleaning_service_routes SET responsible_id=?,escalation_id=?,followup_at=?,escalation_at=?,version=version+1 WHERE exception_id=? AND version=?",responsible,escalation,Timestamp.from(followup),Timestamp.from(due),id,r.routeVersion());
            String hash=PhotoEvidenceStorage.hash((before+"\n"+after).getBytes(java.nio.charset.StandardCharsets.UTF_8));db.update("INSERT INTO cleaning_service_contacts(id,tenant_id,property_id,exception_id,route_version,action,outcome,actual_at,actor_id,note,before_content,after_content,evidence_sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",event,s.actor().tenantId(),propertyId,id,r.routeVersion()+1,r.action(),r.outcome(),Timestamp.from(r.actualAt()),s.actor().id(),r.note().trim(),before,after,hash);
            cleaning.bump(taskId);journal.record(s,event,"CLEANING_SERVICE_FOLLOWUP_RECORDED",Map.of("exceptionId",id,"taskId",taskId,"action",r.action(),"outcome",r.outcome(),"routeVersion",r.routeVersion()+1,"evidenceSha256",hash,"doesNotResolve",true));return Map.of("id",event,"routeVersion",r.routeVersion()+1,"exceptionStatus","OPEN");
        });
    }
    private Map<String,Object> original(Access.Scope s,UUID task,UUID id){return access.one("SELECT * FROM cleaning_service_exceptions WHERE tenant_id=? AND property_id=? AND task_id=? AND id=?",s.actor().tenantId(),s.propertyId(),task,id);}
    private Map<String,Object> route(Map<String,Object> e){return Map.of("responsibleId",e.get("responsible_id"),"escalationId",e.get("escalation_id"),"followupAt",((Timestamp)e.get("followup_at")).toInstant().toString(),"escalationAt",((Timestamp)e.get("escalation_at")).toInstant().toString(),"routeVersion",e.get("route_version"),"responsibleName",name((UUID)e.get("responsible_id")),"escalationName",name((UUID)e.get("escalation_id")));}
    private String name(UUID id){return db.queryForObject("SELECT display_name FROM app_users WHERE id=?",String.class,id);}
}
