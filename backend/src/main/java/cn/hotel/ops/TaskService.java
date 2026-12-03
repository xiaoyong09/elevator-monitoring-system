package cn.hotel.ops;

import java.time.*;
import java.util.*;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
class TaskService {
    private final JdbcTemplate db;private final Access access;private final Journal journal;private final Idempotency idem;private final SafetyReview safety;private final CleaningWorkflow cleaning;
    TaskService(JdbcTemplate db,Access access,Journal journal,Idempotency idem,SafetyReview safety,CleaningWorkflow cleaning) {this.db=db;this.access=access;this.journal=journal;this.idem=idem;this.safety=safety;this.cleaning=cleaning;}
    record Create(@NotNull UUID locationId, UUID assetId, @NotBlank @Size(max=200) String title,
        @NotBlank @Size(max=5000) String description,@NotBlank String category,@NotBlank String priority,@NotNull Instant dueAt) {}
    record Transition(@Min(0) int version,@NotBlank String action,@NotBlank @Size(max=3000) String note, UUID assigneeId) {}
    private static final Set<String> CATEGORIES=Set.of("SERVICE","CLEANING","QUALITY","SAFETY","MAINTENANCE");
    private static final Set<String> PRIORITIES=Set.of("LOW","NORMAL","HIGH","CRITICAL");
    List<Map<String,Object>> list(UUID propertyId) {
        var s=access.scope(propertyId);
        String sql=select()+" WHERE t.tenant_id=? AND t.property_id=?";
        if(s.manager()) return db.queryForList(sql+" ORDER BY t.created_at DESC LIMIT 200",s.actor().tenantId(),propertyId);
        return db.queryForList(sql+" AND (t.created_by=? OR t.assignee_id=?) ORDER BY t.created_at DESC LIMIT 200",s.actor().tenantId(),propertyId,s.actor().id(),s.actor().id());
    }
    Map<String,Object> detail(UUID propertyId,UUID taskId) {
        var s=access.scope(propertyId);var t=access.one(select()+" WHERE t.tenant_id=? AND t.property_id=? AND t.id=?",s.actor().tenantId(),propertyId,taskId);
        requireVisible(s,t);
        t.put("events",db.queryForList("SELECT e.action,e.from_status,e.to_status,e.note,e.created_at,COALESCE(u.display_name,'系统') AS actor FROM task_events e LEFT JOIN app_users u ON u.id=e.actor_id WHERE e.tenant_id=? AND e.property_id=? AND e.task_id=? ORDER BY e.created_at,e.id",s.actor().tenantId(),propertyId,taskId));
        var maintenance=db.queryForList("SELECT plan_id,scheduled_at,plan_snapshot::text AS plan_snapshot FROM maintenance_occurrences WHERE tenant_id=? AND property_id=? AND task_id=?",s.actor().tenantId(),propertyId,taskId);
        if(!maintenance.isEmpty())t.put("maintenance",maintenance.getFirst());
        return t;
    }
    @Transactional Map<String,Object> create(UUID propertyId,String key,Create r) {
        var s=access.scope(propertyId);
        return idem.execute(s,"TASK_CREATE",key,r,()->{
            if(!CATEGORIES.contains(r.category())||!PRIORITIES.contains(r.priority()))throw ApiException.invalid("未知任务类别或优先级");
            // Serialize new room findings with cleaning acceptance before inspecting current blockers.
            cleaning.lockLocation(s,r.locationId());
            access.location(s,r.locationId());
            if(r.assetId()!=null)access.one("SELECT id FROM assets WHERE tenant_id=? AND property_id=? AND id=? AND location_id=?",s.actor().tenantId(),propertyId,r.assetId(),r.locationId());
            if(r.dueAt().isAfter(Instant.now().plus(Duration.ofDays(366))))throw ApiException.invalid("任务期限超过允许范围");
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO tasks(id,tenant_id,property_id,location_id,asset_id,title,description,category,priority,status,created_by,due_at,unassigned_since) VALUES(?,?,?,?,?,?,?,?,?,'OPEN',?,?,now())",
                id,s.actor().tenantId(),propertyId,r.locationId(),r.assetId(),r.title().trim(),r.description().trim(),r.category(),r.priority(),s.actor().id(),java.sql.Timestamp.from(r.dueAt()));
            if(Set.of("SAFETY","QUALITY").contains(r.category())){
                String severity=switch(r.priority()){case "CRITICAL"->"CRITICAL";case "HIGH"->"HIGH";case "NORMAL"->"MEDIUM";default->"LOW";};
                db.update("INSERT INTO findings(id,tenant_id,property_id,task_id,severity) VALUES(?,?,?,?,?)",UUID.randomUUID(),s.actor().tenantId(),propertyId,id,severity);
            }
            event(s,id,"CREATE",null,"OPEN","创建报事");journal.record(s,id,"TASK_CREATED",Map.of("title",r.title(),"status","OPEN","version",0));
            return Map.of("id",id,"status","OPEN","version",0);
        });
    }
    @Transactional Map<String,Object> transition(UUID propertyId,UUID id,String key,Transition r) {
        var s=access.scope(propertyId);
        return idem.execute(s,"TASK_TRANSITION_"+id,key,r,()->{
            cleaning.lockIfCleaning(s,id);
            UUID target="ASSIGN".equals(r.action())?r.assigneeId():"CLAIM".equals(r.action())?s.actor().id():null;
            String targetRole=null;
            if(target!=null){
                access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),target);
                targetRole=access.one("SELECT role_code FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND (valid_until IS NULL OR valid_until>now()) FOR SHARE",s.actor().tenantId(),propertyId,target).get("role_code").toString();
            }
            var t=access.one("SELECT * FROM tasks WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
            requireVisible(s,t);
            if(((Number)t.get("version")).intValue()!=r.version())throw ApiException.conflict("任务已被更新，请刷新后操作");
            String from=t.get("status").toString(),to;
            UUID assignee=(UUID)t.get("assignee_id");
            switch(r.action()){
                case "ASSIGN" -> {
                    s.requireManager(); requireState(from,Set.of("OPEN","IN_PROGRESS","WAITING","REWORK"));
                    if(r.assigneeId()==null)throw ApiException.invalid("请选择接单人");
                    if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM maintenance_occurrences WHERE task_id=?)",Boolean.class,id)&&!Set.of("ENGINEER","MANAGER","SUPERVISOR","HQ").contains(targetRole))throw ApiException.invalid("计划维保任务需分派给工程或管理岗位，并由酒店核对专业资格");
                    access.one("SELECT m.user_id FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=? AND m.property_id=? AND m.user_id=? AND u.enabled AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) FOR SHARE OF m",s.actor().tenantId(),propertyId,r.assigneeId());
                    assignee=r.assigneeId();to="IN_PROGRESS";
                }
                case "CLAIM" -> {
                    requireState(from,Set.of("OPEN"));
                    if("MAINTENANCE".equals(t.get("category"))&&!s.manager()&&!"ENGINEER".equals(s.role()))throw ApiException.forbidden();
                    assignee=s.actor().id();to="IN_PROGRESS";
                }
                case "WAIT" -> {requireWorker(s,assignee);requireState(from,Set.of("IN_PROGRESS","REWORK"));to="WAITING";}
                case "RESUME" -> {requireWorker(s,assignee);requireState(from,Set.of("WAITING","REWORK"));to="IN_PROGRESS";}
                case "SUBMIT" -> {requireWorker(s,assignee);requireState(from,Set.of("IN_PROGRESS","REWORK"));to="REVIEW";}
                case "ACCEPT" -> {
                    s.requireManager();requireState(from,Set.of("REVIEW"));
                    if(s.actor().id().equals(assignee)||s.actor().id().equals(t.get("submitted_by")))throw ApiException.conflict("处理人、提交人与验收人必须不同，请由其他主管复核");
                    safety.requireAcceptance(t,s.actor().id());
                    to="CLOSED";
                    db.update("UPDATE findings SET status='RESOLVED',resolution_note=?,resolved_by=?,resolved_at=now() WHERE tenant_id=? AND property_id=? AND task_id=?",r.note().trim(),s.actor().id(),s.actor().tenantId(),propertyId,id);
                }
                case "REJECT" -> {s.requireManager();requireState(from,Set.of("REVIEW"));to="REWORK";}
                case "CANCEL" -> {
                    s.requireManager();requireState(from,Set.of("OPEN","IN_PROGRESS","WAITING","REWORK"));
                    if("SAFETY".equals(t.get("category"))||"QUALITY".equals(t.get("category")))throw ApiException.conflict("检查问题必须整改并复核，不能通过取消消除");to="CANCELLED";
                }
                default -> throw ApiException.invalid("未知任务操作");
            }
            cleaning.beforeTransition(s,t,r.action());
            cleaning.afterTransition(s,t,r.action(),assignee,r.note().trim());
            db.update("UPDATE tasks SET status=?,assignee_id=?,version=version+1,updated_at=now(),closed_at=CASE WHEN ?='CLOSED' THEN now() ELSE closed_at END,waiting_reason=CASE WHEN ?='WAITING' THEN ? ELSE NULL END WHERE id=? AND tenant_id=? AND property_id=?",
                to,assignee,to,to,r.note(),id,s.actor().tenantId(),propertyId);
            if("SUBMIT".equals(r.action()))db.update("UPDATE tasks SET submitted_by=? WHERE tenant_id=? AND property_id=? AND id=?",s.actor().id(),s.actor().tenantId(),propertyId,id);
            if(Set.of("ASSIGN","CLAIM","SUBMIT","REJECT").contains(r.action()))db.update("UPDATE tasks SET safety_reviewer_id=NULL WHERE id=?",id);
            if(Set.of("ASSIGN","CLAIM").contains(r.action()))db.update("UPDATE tasks SET routing_version=routing_version+1,unassigned_since=NULL WHERE id=?",id);
            event(s,id,r.action(),from,to,r.note().trim());
            journal.record(s,id,"TASK_"+r.action(),Map.of("from",from,"to",to,"note",r.note().trim(),"version",r.version()+1));
            return Map.of("id",id,"status",to,"version",r.version()+1);
        });
    }
    private void event(Access.Scope s,UUID task,String action,String from,String to,String note){
        db.update("INSERT INTO task_events(id,tenant_id,property_id,task_id,actor_id,action,from_status,to_status,note) VALUES(?,?,?,?,?,?,?,?,?)",
            UUID.randomUUID(),s.actor().tenantId(),s.propertyId(),task,s.actor().id(),action,from,to,note);
    }
    private void requireVisible(Access.Scope s,Map<String,Object> t){
        if(!s.manager()&&!s.actor().id().equals(t.get("created_by"))&&!s.actor().id().equals(t.get("assignee_id")))throw ApiException.missing();
    }
    private void requireWorker(Access.Scope s,UUID assignee){if(!s.manager()&&!s.actor().id().equals(assignee))throw ApiException.forbidden();}
    private void requireState(String current,Set<String> allowed){if(!allowed.contains(current))throw ApiException.conflict("当前状态不允许此操作");}
    private String select(){return "SELECT t.*,l.name AS location_name,u.display_name AS assignee_name,f.id AS finding_id,f.severity,f.status AS finding_status,i.inspector_id AS inspection_inspector_id,r.display_name AS safety_reviewer_name FROM tasks t JOIN locations l ON l.id=t.location_id LEFT JOIN app_users u ON u.id=t.assignee_id LEFT JOIN findings f ON f.task_id=t.id LEFT JOIN inspections i ON i.id=f.inspection_id LEFT JOIN app_users r ON r.id=t.safety_reviewer_id";}
}
