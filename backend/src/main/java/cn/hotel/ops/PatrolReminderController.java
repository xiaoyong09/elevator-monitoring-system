package cn.hotel.ops;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/patrol-reminders")
class PatrolReminderController {
    private final PatrolWorkflow patrol;private final PatrolNotificationDispatch dispatch;private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    PatrolReminderController(PatrolWorkflow patrol,PatrolNotificationDispatch dispatch,Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.patrol=patrol;this.dispatch=dispatch;this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Policy(@Min(0) int version,@NotNull Boolean enabled,@Min(1) @Max(1440) int escalationMinutes,@NotBlank @Size(max=2000) String note){}
    record Note(@NotBlank @Size(max=2000) String note){}
    @GetMapping("/policy") Map<String,Object> policy(@PathVariable UUID propertyId){
        var s=patrol.scope(propertyId);var policies=db.queryForList("SELECT c.*,u.display_name AS approver_name FROM patrol_reminder_policies c JOIN app_users u ON u.id=c.approved_by WHERE c.tenant_id=? AND c.property_id=?",s.actor().tenantId(),propertyId);
        return Map.of("policy",policies.isEmpty()?Map.of("enabled",false,"version",0,"escalation_minutes",30):policies.getFirst(),"canConfigure",s.catalogAdmin());
    }
    @PostMapping("/policy") @Transactional Map<String,Object> save(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Policy r){
        var s=patrol.scope(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"PATROL_REMINDER_POLICY",key,r,()->{
            access.one("SELECT id FROM properties WHERE tenant_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId);
            var policies=db.queryForList("SELECT version FROM patrol_reminder_policies WHERE tenant_id=? AND property_id=? FOR UPDATE",s.actor().tenantId(),propertyId);int version=policies.isEmpty()?0:((Number)policies.getFirst().get("version")).intValue();
            if(version!=r.version())throw ApiException.conflict("巡视提醒规则已变化，请刷新");
            db.update("INSERT INTO patrol_reminder_policies(tenant_id,property_id,enabled,version,escalation_minutes,approved_by,approval_note) VALUES(?,?,?,?,?,?,?) ON CONFLICT(property_id) DO UPDATE SET enabled=EXCLUDED.enabled,version=EXCLUDED.version,escalation_minutes=EXCLUDED.escalation_minutes,approved_by=EXCLUDED.approved_by,approved_at=now(),approval_note=EXCLUDED.approval_note",s.actor().tenantId(),propertyId,r.enabled(),version+1,r.escalationMinutes(),s.actor().id(),r.note().trim());
            journal.record(s,propertyId,"PATROL_REMINDER_POLICY_APPROVED",Map.of("enabled",r.enabled(),"version",version+1,"escalationMinutes",r.escalationMinutes(),"note",r.note().trim()));return Map.of("version",version+1,"enabled",r.enabled());
        });
    }
    @GetMapping("/inbox") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> inbox(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int page){
        var s=patrol.scope(propertyId);page(page);
        long total=db.queryForObject("SELECT count(*) FROM patrol_notifications WHERE tenant_id=? AND property_id=? AND recipient_id=?",Long.class,s.actor().tenantId(),propertyId,s.actor().id());
        long unread=db.queryForObject("SELECT count(*) FROM patrol_notifications WHERE tenant_id=? AND property_id=? AND recipient_id=? AND read_at IS NULL",Long.class,s.actor().tenantId(),propertyId,s.actor().id());
        var rows=db.queryForList("SELECT n.id,n.read_at,n.acknowledged_at,n.created_at,r.id AS reminder_id,r.item_id,r.item_version,r.policy_version,r.level,r.due_at,r.recipient_id,p.title,p.id AS plan_id,x.location_snapshot->>'name' AS location_name FROM patrol_notifications n JOIN patrol_reminders r ON r.id=n.reminder_id JOIN patrol_items x ON x.id=r.item_id JOIN patrol_plans p ON p.id=x.plan_id WHERE n.tenant_id=? AND n.property_id=? AND n.recipient_id=? ORDER BY n.created_at DESC,n.id LIMIT 20 OFFSET ?",s.actor().tenantId(),propertyId,s.actor().id(),page*20);
        for(var row:rows){var source=reminder(s,(UUID)row.get("reminder_id"),false);row.put("inactiveReason",dispatch.inapplicable(source,false));row.put("receipts",receipts((UUID)row.get("id")));}
        return Map.of("records",rows,"unread",unread,"total",total,"page",page,"pageSize",20,"externalDeliveryConfigured",false);
    }
    @GetMapping("/deliveries") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> deliveries(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int page){
        var s=patrol.scope(propertyId);page(page);long total=db.queryForObject("SELECT count(*) FROM patrol_reminders WHERE tenant_id=? AND property_id=?",Long.class,s.actor().tenantId(),propertyId);
        var rows=db.queryForList("SELECT r.id,r.item_id,r.level,r.item_version,r.policy_version,r.recipient_id,r.due_at,r.created_at,u.display_name AS recipient_name,p.id AS plan_id,p.title,x.location_snapshot->>'name' AS location_name,o.id AS outbox_id,o.status,o.result_code,o.attempts,o.total_attempts,o.next_attempt_at,n.id AS notification_id,n.read_at,n.acknowledged_at FROM patrol_reminders r JOIN outbox o ON o.id=r.outbox_id JOIN patrol_items x ON x.id=r.item_id JOIN patrol_plans p ON p.id=x.plan_id JOIN app_users u ON u.id=r.recipient_id LEFT JOIN patrol_notifications n ON n.reminder_id=r.id WHERE r.tenant_id=? AND r.property_id=? ORDER BY r.created_at DESC,r.id LIMIT 20 OFFSET ?",s.actor().tenantId(),propertyId,page*20);
        for(var row:rows){row.put("attemptsHistory",db.queryForList("SELECT attempt_no,result,error_code,started_at,finished_at FROM notification_attempts WHERE outbox_id=? ORDER BY attempt_no",row.get("outbox_id")));row.put("receipts",row.get("notification_id")==null?List.of():receipts((UUID)row.get("notification_id")));}
        return Map.of("records",rows,"total",total,"page",page,"pageSize",20,"canRetry",s.catalogAdmin());
    }
    @PostMapping("/notifications/{id}/read") @Transactional Map<String,Object> read(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=patrol.scope(propertyId);var n=notification(s,id,true);int changed=db.update("UPDATE patrol_notifications SET read_at=now() WHERE id=? AND read_at IS NULL",id);
        if(changed==1)journal.record(s,id,"PATROL_NOTIFICATION_READ",Map.of("reminderId",n.get("reminder_id")));return Map.of("id",id,"read",true);
    }
    @PostMapping("/notifications/{id}/acknowledge") @Transactional Map<String,Object> acknowledge(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Note r){return receipt(propertyId,id,key,r,true);}
    @PostMapping("/notifications/{id}/follow-up") @Transactional Map<String,Object> followUp(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Note r){return receipt(propertyId,id,key,r,false);}
    private Map<String,Object> receipt(UUID propertyId,UUID id,String key,Note r,boolean acknowledge){
        var s=patrol.scope(propertyId);notification(s,id,false);
        return idem.execute(s,"PATROL_RECEIPT_"+(acknowledge?"ACK_":"FOLLOW_")+id,key,r,()->{
            var n=notification(s,id,true);var source=reminder(s,(UUID)n.get("reminder_id"),false);String inactive=dispatch.inapplicable(source,true);
            if(inactive!=null)throw ApiException.conflict("原提醒已不适用，请核对当前计划安排；原记录仍保留");
            if(acknowledge){if(n.get("acknowledged_at")!=null)throw ApiException.conflict("已经知悉，请另记跟进结果");db.update("UPDATE patrol_notifications SET read_at=COALESCE(read_at,now()),acknowledged_at=now() WHERE id=?",id);}else if(n.get("acknowledged_at")==null)throw ApiException.conflict("请先确认知悉，再记录跟进");
            UUID receipt=UUID.randomUUID();String action=acknowledge?"ACKNOWLEDGED":"FOLLOW_UP";
            db.update("INSERT INTO patrol_reminder_receipts(id,tenant_id,property_id,notification_id,actor_id,action,note) VALUES(?,?,?,?,?,?,?)",receipt,s.actor().tenantId(),propertyId,id,s.actor().id(),action,r.note().trim());journal.record(s,receipt,"PATROL_REMINDER_"+action,Map.of("notificationId",id,"note",r.note().trim(),"doesNotCompleteInspection",true));return Map.of("id",receipt,"completed",false);
        });
    }
    @PostMapping("/{id}/retry") @Transactional Map<String,Object> retry(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Note r){
        var s=patrol.scope(propertyId);s.requireCatalogAdmin();var source=reminder(s,id,false);
        return idem.execute(s,"PATROL_REMINDER_RETRY_"+id,key,r,()->{
            var outbox=access.one("SELECT status FROM outbox WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,source.get("outbox_id"));
            if(!"FAILED".equals(outbox.get("status")))throw ApiException.conflict("仅失败巡视提醒可以重排");if(dispatch.inapplicable(source,true)!=null)throw ApiException.conflict("原提醒已失效，不能重排；请核对当前安排和提醒规则");
            db.update("UPDATE outbox SET status='PENDING',attempts=0,next_attempt_at=now(),result_code=NULL,processed_at=NULL WHERE id=?",source.get("outbox_id"));journal.record(s,id,"PATROL_REMINDER_RETRY_REQUESTED",Map.of("note",r.note().trim()));return Map.of("id",id,"status","PENDING");
        });
    }
    private Map<String,Object> notification(Access.Scope s,UUID id,boolean lock){return access.one("SELECT * FROM patrol_notifications WHERE tenant_id=? AND property_id=? AND recipient_id=? AND id=?"+(lock?" FOR UPDATE":""),s.actor().tenantId(),s.propertyId(),s.actor().id(),id);}
    private Map<String,Object> reminder(Access.Scope s,UUID id,boolean lock){return access.one("SELECT * FROM patrol_reminders WHERE tenant_id=? AND property_id=? AND id=?"+(lock?" FOR SHARE":""),s.actor().tenantId(),s.propertyId(),id);}
    private List<Map<String,Object>> receipts(UUID notification){return db.queryForList("SELECT r.id,r.action,r.note,r.created_at,u.display_name AS actor_name FROM patrol_reminder_receipts r JOIN app_users u ON u.id=r.actor_id WHERE r.notification_id=? ORDER BY r.created_at,r.id",notification);}
    private void page(int page){if(page<0||page>10000)throw ApiException.invalid("请使用有效页码");}
}
