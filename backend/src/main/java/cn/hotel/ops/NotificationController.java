package cn.hotel.ops;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}")
class NotificationController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    NotificationController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Policy(@Min(0) int version,@NotNull Boolean enabled,
        @Min(1) @Max(1440) int lowMinutes,@Min(1) @Max(1440) int normalMinutes,@Min(1) @Max(1440) int highMinutes,
        @Min(1) @Max(1440) int criticalMinutes,@Min(1) @Max(1440) int escalationMinutes,Boolean dutyRouting,@NotBlank @Size(max=1000) String note){}
    record Note(@NotBlank @Size(max=1000) String note){}

    @GetMapping("/workbench") Map<String,Object> workbench(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),propertyId));
        String visible=taskVisibility(s,"t",args);
        String where=" WHERE t.tenant_id=? AND t.property_id=?"+visible;
        var counts=db.queryForMap("SELECT count(*) FILTER(WHERE t.status='OPEN') AS unassigned,count(*) FILTER(WHERE t.status='REVIEW') AS awaiting_review,count(*) FILTER(WHERE t.status='WAITING') AS waiting,count(*) FILTER(WHERE t.status NOT IN ('CLOSED','CANCELLED') AND t.due_at<now()) AS overdue,count(*) FILTER(WHERE t.status NOT IN ('CLOSED','CANCELLED')) AS total_open FROM tasks t"+where,args.toArray());
        var queue=db.queryForList("SELECT t.id,t.title,t.status,t.priority,t.version,t.assignee_id,t.submitted_by,t.due_at,t.due_at<now() AS overdue,l.name AS location_name,u.display_name AS assignee_name FROM tasks t JOIN locations l ON l.id=t.location_id LEFT JOIN app_users u ON u.id=t.assignee_id"+where+" AND t.status NOT IN ('CLOSED','CANCELLED') ORDER BY CASE t.priority WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END,t.due_at,t.id LIMIT 200",args.toArray());
        return Map.of("counts",counts,"queue",queue,"unread",unread(s),"updatedAt",java.time.Instant.now(),"externalDeliveryConfigured",false);
    }
    @GetMapping("/notifications") Map<String,Object> inbox(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),propertyId,s.actor().id()));
        String visible=taskVisibility(s,"t",args);
        var rows=db.queryForList("SELECT n.id,n.task_id,n.kind,n.created_at,n.read_at,n.acknowledged_at,t.title,t.status AS task_status,l.name AS location_name FROM inbox_notifications n JOIN tasks t ON t.id=n.task_id AND t.tenant_id=n.tenant_id AND t.property_id=n.property_id JOIN locations l ON l.id=t.location_id WHERE n.tenant_id=? AND n.property_id=? AND n.recipient_id=?"+visible+" ORDER BY n.created_at DESC,n.id LIMIT 100",args.toArray());
        return Map.of("records",rows,"unread",unread(s),"channel","LOCAL_INBOX","externalDeliveryConfigured",false);
    }
    @PostMapping("/notifications/{id}/read") @Transactional Map<String,Object> read(@PathVariable UUID propertyId,@PathVariable UUID id){return mark(propertyId,id,false);}
    @PostMapping("/notifications/{id}/acknowledge") @Transactional Map<String,Object> acknowledge(@PathVariable UUID propertyId,@PathVariable UUID id){return mark(propertyId,id,true);}
    private Map<String,Object> mark(UUID propertyId,UUID id,boolean acknowledge){
        var s=access.scope(propertyId);List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),propertyId,s.actor().id(),id));
        String visible=taskVisibility(s,"t",args);
        access.one("SELECT n.id FROM inbox_notifications n JOIN tasks t ON t.tenant_id=n.tenant_id AND t.property_id=n.property_id AND t.id=n.task_id WHERE n.tenant_id=? AND n.property_id=? AND n.recipient_id=? AND n.id=?"+visible+" FOR UPDATE OF n",args.toArray());
        String column=acknowledge?"acknowledged_at":"read_at";
        int changed=db.update("UPDATE inbox_notifications SET "+column+"=now()"+(acknowledge?",read_at=COALESCE(read_at,now())":"")+" WHERE id=? AND "+column+" IS NULL",id);
        if(changed>0)db.update("INSERT INTO audit_events(id,tenant_id,property_id,actor_id,object_id,action,details) VALUES(?,?,?,?,?,?,?::jsonb)",UUID.randomUUID(),s.actor().tenantId(),propertyId,s.actor().id(),id,acknowledge?"NOTIFICATION_ACKNOWLEDGED":"NOTIFICATION_READ","{\"channel\":\"LOCAL_INBOX\",\"doesNotClaimTask\":true}");
        return Map.of("id",id,"read",true,"acknowledged",Boolean.TRUE.equals(db.queryForObject("SELECT acknowledged_at IS NOT NULL FROM inbox_notifications WHERE id=?",Boolean.class,id)));
    }
    @GetMapping("/notification-policy") Map<String,Object> policy(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireManager();
        var rows=db.queryForList("SELECT * FROM notification_policies WHERE tenant_id=? AND property_id=?",s.actor().tenantId(),propertyId);
        Map<String,Object> policy=rows.isEmpty()?Map.of("enabled",false,"version",0,"low_minutes",30,"normal_minutes",15,"high_minutes",5,"critical_minutes",1,"escalation_minutes",30,"duty_routing",false):rows.getFirst();
        return Map.of("canConfigure",s.catalogAdmin(),"policy",policy,"externalDeliveryConfigured",false);
    }
    @PostMapping("/notification-policy") @Transactional Map<String,Object> updatePolicy(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Policy input){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        if(input.criticalMinutes()>input.highMinutes()||input.highMinutes()>input.normalMinutes()||input.normalMinutes()>input.lowMinutes())throw ApiException.invalid("越紧急的任务，未接单等待时间不能更长");
        return idem.execute(s,"NOTIFICATION_POLICY",key,input,()->{
            db.update("INSERT INTO notification_policies(tenant_id,property_id) VALUES(?,?) ON CONFLICT DO NOTHING",s.actor().tenantId(),propertyId);
            var policy=access.one("SELECT version,duty_routing FROM notification_policies WHERE tenant_id=? AND property_id=? FOR UPDATE",s.actor().tenantId(),propertyId);
            if(((Number)policy.get("version")).intValue()!=input.version())throw ApiException.conflict("提醒规则已修改，请刷新后重新审核");
            boolean dutyRouting=input.dutyRouting()==null?Boolean.TRUE.equals(policy.get("duty_routing")):input.dutyRouting();
            db.update("UPDATE notification_policies SET enabled=?,version=version+1,low_minutes=?,normal_minutes=?,high_minutes=?,critical_minutes=?,escalation_minutes=?,duty_routing=?,approved_by=?,approved_at=now(),approval_note=? WHERE tenant_id=? AND property_id=?",input.enabled(),input.lowMinutes(),input.normalMinutes(),input.highMinutes(),input.criticalMinutes(),input.escalationMinutes(),dutyRouting,s.actor().id(),input.note(),s.actor().tenantId(),propertyId);
            journal.record(s,propertyId,"NOTIFICATION_POLICY_APPROVED",Map.of("enabled",input.enabled(),"version",input.version()+1,"lowMinutes",input.lowMinutes(),"normalMinutes",input.normalMinutes(),"highMinutes",input.highMinutes(),"criticalMinutes",input.criticalMinutes(),"escalationMinutes",input.escalationMinutes(),"dutyRouting",dutyRouting,"note",input.note()));
            return Map.of("version",input.version()+1,"enabled",input.enabled());
        });
    }
    @GetMapping("/notification-deliveries") Map<String,Object> deliveries(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireManager();
        var rows=db.queryForList("SELECT o.id,o.object_id AS task_id,o.event_type,o.status,o.attempts,o.total_attempts,o.result_code,o.created_at,o.next_attempt_at,o.processed_at,t.title FROM outbox o JOIN tasks t ON t.id=o.object_id AND t.tenant_id=o.tenant_id AND t.property_id=o.property_id WHERE o.tenant_id=? AND o.property_id=? AND o.event_type IN ('TASK_CREATED','TASK_ASSIGN','TASK_CLAIM','TASK_SUBMIT','TASK_REJECT','TASK_ACCEPT','TASK_CANCEL','TASK_WAIT','TASK_RESUME','TASK_ACCESS_HANDOVER','TASK_REMINDER','TASK_SAFETY_REVIEWER','TASK_HANDOVER_ACCEPTED') ORDER BY o.created_at DESC,o.id LIMIT 100",s.actor().tenantId(),propertyId);
        return Map.of("records",rows,"maxAttempts",NotificationDispatch.MAX_ATTEMPTS,"canRetry",s.catalogAdmin(),"externalDeliveryConfigured",false);
    }
    @GetMapping("/notification-deliveries/{id}/attempts") List<Map<String,Object>> attempts(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=access.scope(propertyId);s.requireManager();
        access.one("SELECT id FROM outbox WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);
        return db.queryForList("SELECT a.attempt_no,a.result,a.error_code AS result_code,a.started_at,a.finished_at,a.duty_shift_id,d.title AS duty_shift_title,u.display_name AS duty_contact_name FROM notification_attempts a LEFT JOIN duty_shifts d ON d.id=a.duty_shift_id LEFT JOIN app_users u ON u.id=a.duty_contact_id WHERE a.tenant_id=? AND a.property_id=? AND a.outbox_id=? ORDER BY a.attempt_no",s.actor().tenantId(),propertyId,id);
    }
    @PostMapping("/notification-deliveries/{id}/retry") @Transactional Map<String,Object> retry(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Note note){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"NOTIFICATION_RETRY_"+id,key,note,()->{
            var event=access.one("SELECT status,event_type FROM outbox WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
            if(!NotificationDispatch.supported(event.get("event_type").toString()))throw ApiException.conflict("该事件不属于任务通知，不能从此入口重试");
            if(!"FAILED".equals(event.get("status")))throw ApiException.conflict("仅失败的通知可以重新排队");
            db.update("UPDATE outbox SET status='PENDING',attempts=0,next_attempt_at=now(),result_code=NULL,processed_at=NULL WHERE id=?",id);
            journal.record(s,id,"NOTIFICATION_RETRY_REQUESTED",Map.of("note",note.note()));return Map.of("id",id,"status","PENDING");
        });
    }
    private String taskVisibility(Access.Scope s,String alias,List<Object> args){
        if(s.manager())return "";args.add(s.actor().id());args.add(s.actor().id());return " AND ("+alias+".created_by=? OR "+alias+".assignee_id=?)";
    }
    private long unread(Access.Scope s){
        List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),s.propertyId(),s.actor().id()));String visible=taskVisibility(s,"t",args);
        return db.queryForObject("SELECT count(*) FROM inbox_notifications n JOIN tasks t ON t.id=n.task_id AND t.tenant_id=n.tenant_id AND t.property_id=n.property_id WHERE n.tenant_id=? AND n.property_id=? AND n.recipient_id=? AND n.read_at IS NULL"+visible,Long.class,args.toArray());
    }
}
