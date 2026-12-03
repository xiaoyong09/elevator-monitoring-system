package cn.hotel.ops;

import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/handovers")
class ShiftHandoverController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ObjectMapper json;
    private static final Set<String> TRANSFERABLE=Set.of("IN_PROGRESS","WAITING","REWORK");
    ShiftHandoverController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ObjectMapper json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Offer(@NotNull UUID taskId,@Min(0) int taskVersion,@NotNull UUID shiftId,@NotNull UUID recipientId,@NotBlank @Size(max=2000) String note){}
    record Decision(@Min(0) int version,@NotBlank @Size(max=2000) String note){}

    @GetMapping Map<String,Object> list(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),propertyId));
        String visible="";if(!s.manager()){visible=" AND (h.sender_id=? OR h.recipient_id=?)";args.add(s.actor().id());args.add(s.actor().id());}
        var rows=db.queryForList("SELECT h.*,h.snapshot::text AS task_snapshot,u.display_name AS sender_name,r.display_name AS recipient_name,o.display_name AS offered_by_name,d.title AS shift_title,d.starts_at,d.ends_at,d.status AS shift_status,t.version AS current_task_version,t.status AS current_task_status,t.assignee_id AS current_assignee_id FROM task_handovers h JOIN app_users u ON u.id=h.sender_id JOIN app_users r ON r.id=h.recipient_id JOIN app_users o ON o.id=h.offered_by JOIN duty_shifts d ON d.id=h.shift_id JOIN tasks t ON t.id=h.task_id WHERE h.tenant_id=? AND h.property_id=?"+visible+" ORDER BY (h.status='PENDING') DESC,h.offered_at DESC,h.id LIMIT 201",args.toArray());
        boolean truncated=rows.size()>200;if(truncated)rows=new ArrayList<>(rows.subList(0,200));
        // The designated recipient sees the offered snapshot, not unrelated task details or photos.
        for(var row:rows)row.remove("snapshot");
        return Map.of("records",rows,"actorId",s.actor().id(),"manager",s.manager(),"truncated",truncated);
    }
    @GetMapping("/context") Map<String,Object> context(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),propertyId));
        String visible="";if(!s.manager()){visible=" AND t.assignee_id=?";args.add(s.actor().id());}
        var tasks=db.queryForList("SELECT t.id,t.title,t.status,t.version,t.category,t.priority,t.due_at,t.waiting_reason,t.assignee_id,u.display_name AS assignee_name,l.name AS location_name,f.status AS finding_status,f.severity,f.control_note,h.id AS pending_handover_id FROM tasks t JOIN locations l ON l.id=t.location_id LEFT JOIN app_users u ON u.id=t.assignee_id LEFT JOIN findings f ON f.task_id=t.id LEFT JOIN task_handovers h ON h.task_id=t.id AND h.status='PENDING' WHERE t.tenant_id=? AND t.property_id=? AND t.status NOT IN ('CLOSED','CANCELLED')"+visible+" ORDER BY CASE t.priority WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END,t.due_at,t.id LIMIT 201",args.toArray());
        boolean truncated=tasks.size()>200;if(truncated)tasks=new ArrayList<>(tasks.subList(0,200));
        // Only eligible members of a current or forthcoming approved group can be proposed.
        var people=db.queryForList("SELECT d.id AS shift_id,d.title AS shift_title,d.starts_at,d.ends_at,u.id AS user_id,u.display_name,m.role_code FROM duty_shifts d JOIN duty_shift_members sm ON sm.shift_id=d.id JOIN app_users u ON u.id=sm.user_id AND u.tenant_id=sm.tenant_id JOIN memberships m ON m.tenant_id=sm.tenant_id AND m.property_id=sm.property_id AND m.user_id=sm.user_id WHERE d.tenant_id=? AND d.property_id=? AND d.status='APPROVED' AND d.ends_at>now() AND d.starts_at<=now()+interval '24 hours' AND u.enabled AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>=d.ends_at) ORDER BY d.starts_at,u.display_name,u.id LIMIT 500",s.actor().tenantId(),propertyId);
        return Map.of("tasks",tasks,"candidates",people,"truncated",truncated);
    }
    @PostMapping @Transactional Map<String,Object> offer(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Offer input){
        var s=access.scope(propertyId);
        return idem.execute(s,"HANDOVER_OFFER",key,input,()->{
            var preview=access.one("SELECT assignee_id FROM tasks WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,input.taskId());
            UUID original=(UUID)preview.get("assignee_id");
            if(!s.manager()&&!s.actor().id().equals(original))throw ApiException.forbidden();
            // All user FKs must be locked before the task: revocation locks a user then releases tasks.
            var participants=new TreeSet<UUID>(List.of(s.actor().id(),input.recipientId()));if(original!=null)participants.add(original);
            for(UUID user:participants)access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),user);
            String role=recipient(s,input.recipientId());
            shift(s,input.shiftId(),input.recipientId(),false);
            var task=task(s,input.taskId());
            UUID sender=(UUID)task.get("assignee_id");
            if(!Objects.equals(original,sender))throw ApiException.conflict("任务责任人已变化，请刷新后重新提出交接");
            if(!s.manager()&&!s.actor().id().equals(sender))throw ApiException.forbidden();
            if(sender==null||!TRANSFERABLE.contains(task.get("status")))throw ApiException.conflict("仅已分派且处理中、等待条件或返工任务可以交接；待验收任务请先完成复核");
            if(((Number)task.get("version")).intValue()!=input.taskVersion())throw ApiException.conflict("任务已变化，请刷新交班清单后重新核对");
            if(sender.equals(input.recipientId()))throw ApiException.invalid("接班人必须与原处理人不同");
            requireEngineer(task,role);
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM task_handovers WHERE task_id=? AND status='PENDING')",Boolean.class,input.taskId())))throw ApiException.conflict("该任务已有待承接交接，请先处理或撤回");
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO task_handovers(id,tenant_id,property_id,task_id,shift_id,sender_id,offered_by,recipient_id,task_version,snapshot,offer_note) VALUES(?,?,?,?,?,?,?,?,?,?::jsonb,?)",id,s.actor().tenantId(),propertyId,input.taskId(),input.shiftId(),sender,s.actor().id(),input.recipientId(),input.taskVersion(),encode(task),input.note().trim());
            journal.record(s,id,"HANDOVER_OFFERED",Map.of("taskId",input.taskId(),"taskVersion",input.taskVersion(),"senderId",sender,"recipientId",input.recipientId(),"shiftId",input.shiftId(),"note",input.note().trim(),"doesNotReassign",true));
            return Map.of("id",id,"status","PENDING","version",0);
        });
    }
    @PostMapping("/{id}/{action}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=access.scope(propertyId);
        if(!Set.of("accept","decline","withdraw").contains(action))throw ApiException.invalid("未知交接操作");
        return idem.execute(s,"HANDOVER_"+action+"_"+id,key,input,()->{
            // Identity, shift, handover, task, finding: never lock a task before its target user.
            var preview=access.one("SELECT recipient_id,shift_id FROM task_handovers WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);
            String role=null;if("accept".equals(action)){role=recipient(s,(UUID)preview.get("recipient_id"));shift(s,(UUID)preview.get("shift_id"),(UUID)preview.get("recipient_id"),true);}
            var h=access.one("SELECT * FROM task_handovers WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
            if("withdraw".equals(action)){if(!s.manager()&&!s.actor().id().equals(h.get("sender_id")))throw ApiException.forbidden();}
            else if(!s.actor().id().equals(h.get("recipient_id")))throw ApiException.forbidden();
            if(!"PENDING".equals(h.get("status"))||((Number)h.get("version")).intValue()!=input.version())throw ApiException.conflict("交接已被处理，请刷新后查看");
            String status=switch(action){case "accept"->"ACCEPTED";case "decline"->"DECLINED";default->"WITHDRAWN";};
            Integer acceptedVersion=null;
            if("accept".equals(action)){
                var task=task(s,(UUID)h.get("task_id"));
                if(!h.get("sender_id").equals(task.get("assignee_id"))||!TRANSFERABLE.contains(task.get("status"))||!h.get("task_version").equals(task.get("version"))||!snapshotMatches(h,task))throw ApiException.conflict("任务或隐患措施已变化，不能按旧交接承接；请原处理人撤回后重新交接");
                requireEngineer(task,role);acceptedVersion=((Number)task.get("version")).intValue()+1;
                db.update("UPDATE tasks SET assignee_id=?,version=version+1,routing_version=routing_version+1,safety_reviewer_id=NULL,updated_at=now() WHERE id=?",s.actor().id(),task.get("id"));
                db.update("INSERT INTO task_events(id,tenant_id,property_id,task_id,actor_id,action,from_status,to_status,note) VALUES(?,?,?,?,?,'SHIFT_HANDOVER',?,?,?)",UUID.randomUUID(),s.actor().tenantId(),propertyId,task.get("id"),s.actor().id(),task.get("status"),task.get("status"),"逐项承接交班："+input.note().trim()+"；交接记录 "+id);
                journal.record(s,(UUID)task.get("id"),"TASK_HANDOVER_ACCEPTED",Map.of("handoverId",id,"previousAssignee",h.get("sender_id"),"assigneeId",s.actor().id(),"version",acceptedVersion,"status",task.get("status"),"note",input.note().trim()));
            }
            db.update("UPDATE task_handovers SET status=?,version=version+1,decided_by=?,decided_at=now(),decision_note=?,accepted_task_version=? WHERE id=?",status,s.actor().id(),input.note().trim(),acceptedVersion,id);
            journal.record(s,id,"HANDOVER_"+status,Map.of("taskId",h.get("task_id"),"note",input.note().trim(),"version",input.version()+1));
            return Map.of("id",id,"status",status,"version",input.version()+1);
        });
    }
    private String recipient(Access.Scope s,UUID user){
        access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),user);
        return access.one("SELECT role_code FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND (valid_until IS NULL OR valid_until>now()) FOR SHARE",s.actor().tenantId(),s.propertyId(),user).get("role_code").toString();
    }
    private void shift(Access.Scope s,UUID id,UUID user,boolean current){
        var d=access.one("SELECT status,starts_at,ends_at FROM duty_shifts WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),s.propertyId(),id);
        // Statement clock is evaluated after waiting on the shift lock.
        if(!Boolean.TRUE.equals(db.queryForObject("SELECT status='APPROVED' AND ends_at>clock_timestamp() AND starts_at<=clock_timestamp()+make_interval(hours=>?) FROM duty_shifts WHERE id=?",Boolean.class,current?0:24,id)))throw ApiException.conflict(current?"接班班次尚未开始、已结束或已撤销，不能承接":"请选择未来24小时内开始且仍有效的已批准班次");
        access.one("SELECT user_id FROM duty_shift_members WHERE tenant_id=? AND property_id=? AND shift_id=? AND user_id=?",s.actor().tenantId(),s.propertyId(),id,user);
        if(!Boolean.TRUE.equals(db.queryForObject("SELECT valid_until IS NULL OR valid_until>=? FROM memberships WHERE property_id=? AND user_id=?",Boolean.class,d.get("ends_at"),s.propertyId(),user)))throw ApiException.conflict("接班人授权不能覆盖班次结束，请先核对人员安排");
    }
    private Map<String,Object> task(Access.Scope s,UUID id){
        var t=access.one("SELECT t.id,t.title,t.description,t.status,t.version,t.category,t.priority,t.assignee_id,t.due_at,t.waiting_reason,l.name AS location_name FROM tasks t JOIN locations l ON l.id=t.location_id WHERE t.tenant_id=? AND t.property_id=? AND t.id=? FOR UPDATE OF t",s.actor().tenantId(),s.propertyId(),id);
        var f=db.queryForList("SELECT status AS finding_status,severity,control_note FROM findings WHERE tenant_id=? AND property_id=? AND task_id=? FOR SHARE",s.actor().tenantId(),s.propertyId(),id);if(!f.isEmpty())t.putAll(f.getFirst());return t;
    }
    private void requireEngineer(Map<String,Object> task,String role){if("MAINTENANCE".equals(task.get("category"))&&!Set.of("ENGINEER","MANAGER","SUPERVISOR","HQ").contains(role))throw ApiException.invalid("工程维修交接需工程或管理岗位，并由酒店核对专业资格");}
    private String encode(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
    private boolean snapshotMatches(Map<String,Object> h,Map<String,Object> task){try{var old=json.readTree(h.get("snapshot").toString());var now=json.readTree(encode(task));return old.equals(now);}catch(Exception e){throw new IllegalStateException(e);}}
}
