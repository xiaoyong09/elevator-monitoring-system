package cn.hotel.ops;

import java.util.*;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class NotificationDispatch {
    static final int MAX_ATTEMPTS=5;
    private static final Set<String> EVENTS=Set.of("TASK_CREATED","TASK_ASSIGN","TASK_CLAIM","TASK_SUBMIT","TASK_REJECT","TASK_ACCEPT","TASK_CANCEL","TASK_WAIT","TASK_RESUME","TASK_ACCESS_HANDOVER","TASK_REMINDER","TASK_SAFETY_REVIEWER","TASK_HANDOVER_ACCEPTED","PATROL_OVERDUE_REMINDER");
    private final JdbcTemplate db;private final ObjectMapper json;private final LocalInboxDelivery delivery;private final DutyRouting duty;private final SafetyReview safety;private final TransactionTemplate tx;private final PatrolNotificationDispatch patrol;
    NotificationDispatch(JdbcTemplate db,ObjectMapper json,LocalInboxDelivery delivery,DutyRouting duty,SafetyReview safety,PlatformTransactionManager manager,PatrolNotificationDispatch patrol){this.db=db;this.json=json;this.delivery=delivery;this.duty=duty;this.safety=safety;this.tx=new TransactionTemplate(manager);this.patrol=patrol;}
    record Lease(UUID event,UUID token){}
    record Outcome(String status,String code){}
    static boolean supported(String type){return EVENTS.contains(type);}
    static class DeliveryFailure extends RuntimeException {final String code;DeliveryFailure(String code){super(code);this.code=code;}}

    int runBatch(int limit){
        int processed=0;
        for(int i=0;i<limit;i++){
            Lease lease=claim();if(lease==null)break;
            process(lease);processed++;
        }
        return processed;
    }
    void runEvent(UUID id){Lease lease=claim(id);if(lease!=null)process(lease);}
    Lease claim(){return claim(null);}
    private Lease claim(UUID requestedEvent){return tx.execute(status->{
        var args=new ArrayList<Object>();args.add(MAX_ATTEMPTS);if(requestedEvent!=null)args.add(requestedEvent);
        var rows=db.queryForList("SELECT * FROM outbox WHERE ((status IN ('PENDING','FAILED') AND attempts<? AND next_attempt_at<=now()) OR (status='PROCESSING' AND lease_until<now()))"+(requestedEvent==null?"":" AND id=?")+" ORDER BY next_attempt_at,created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED",args.toArray());
        if(rows.isEmpty())return null;
        var event=rows.getFirst();UUID id=(UUID)event.get("id");
        if("PROCESSING".equals(event.get("status")))db.update("UPDATE notification_attempts SET result='ABANDONED',error_code='LEASE_EXPIRED',finished_at=now() WHERE id=? AND result='PROCESSING'",event.get("lease_id"));
        if(((Number)event.get("attempts")).intValue()>=MAX_ATTEMPTS){db.update("UPDATE outbox SET status='FAILED',result_code='LEASE_EXPIRED',lease_id=NULL,lease_until=NULL WHERE id=?",id);return new Lease(id,null);}
        UUID token=UUID.randomUUID();int attempt=((Number)event.get("total_attempts")).intValue()+1;
        db.update("UPDATE outbox SET status='PROCESSING',attempts=attempts+1,total_attempts=total_attempts+1,lease_id=?,lease_until=now()+interval '30 seconds',result_code=NULL WHERE id=?",token,id);
        db.update("INSERT INTO notification_attempts(id,tenant_id,property_id,outbox_id,attempt_no,result) VALUES(?,?,?,?,?,'PROCESSING')",token,event.get("tenant_id"),event.get("property_id"),id,attempt);
        return new Lease(id,token);
    });}
    void process(Lease lease){
        if(lease.token()==null)return;
        try{tx.executeWithoutResult(status->{
            var rows=db.queryForList("SELECT * FROM outbox WHERE id=? AND lease_id=? AND status='PROCESSING' FOR UPDATE",lease.event(),lease.token());
            if(rows.isEmpty())return;
            var outcome=route(rows.getFirst());
            db.update("UPDATE outbox SET status=?,result_code=?,processed_at=now(),lease_id=NULL,lease_until=NULL WHERE id=?",outcome.status(),outcome.code(),lease.event());
            db.update("UPDATE notification_attempts SET result=?,error_code=?,finished_at=now() WHERE id=?",outcome.status(),outcome.code(),lease.token());
        });}catch(Exception failure){
            String code=failure instanceof DeliveryFailure typed?typed.code:"LOCAL_INBOX_UNAVAILABLE";
            LoggerFactory.getLogger(getClass()).warn("Notification dispatch failed event={} code={}",lease.event(),code);
            tx.executeWithoutResult(status->{
                var rows=db.queryForList("SELECT attempts FROM outbox WHERE id=? AND lease_id=? AND status='PROCESSING' FOR UPDATE",lease.event(),lease.token());
                if(rows.isEmpty())return;
                int attempts=((Number)rows.getFirst().get("attempts")).intValue();int delay=Math.min(300,5*(1<<(attempts-1)));
                db.update("UPDATE outbox SET status='FAILED',result_code=?,next_attempt_at=now()+make_interval(secs=>?),lease_id=NULL,lease_until=NULL WHERE id=?",code,delay,lease.event());
                db.update("UPDATE notification_attempts SET result=?,error_code=?,finished_at=now() WHERE id=?",attempts>=MAX_ATTEMPTS?"FAILED":"RETRY",code,lease.token());
            });
        }
    }
    private Outcome route(Map<String,Object> event){
        String type=event.get("event_type").toString();if(!EVENTS.contains(type))return new Outcome("SKIPPED","NON_NOTIFICATION_EVENT");
        if("PATROL_OVERDUE_REMINDER".equals(type))return patrol.route(event);
        Map<String,Object> payload;
        try{payload=json.readValue(event.get("payload").toString(),new TypeReference<>(){});}catch(Exception e){throw new DeliveryFailure("INVALID_EVENT");}
        var tasks=db.queryForList("SELECT * FROM tasks WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",event.get("tenant_id"),event.get("property_id"),event.get("object_id"));
        if(tasks.isEmpty())return new Outcome("SKIPPED","TASK_UNAVAILABLE");
        var task=tasks.getFirst();String state=task.get("status").toString();
        boolean dutyRouting=false;int reminderLevel=0;
        if(!"TASK_REMINDER".equals(type)){
            Object version=payload.get("version");
            if(!(version instanceof Number))throw new DeliveryFailure("INVALID_EVENT");
            if(((Number)version).intValue()!=((Number)task.get("version")).intValue())return new Outcome("SKIPPED","STALE_TASK_EVENT");
        }else{
            if(!(payload.get("routingVersion") instanceof Number route)||!(payload.get("policyVersion") instanceof Number policyVersion)||!(payload.get("kind") instanceof String kind)||!Set.of("UNASSIGNED","OVERDUE").contains(kind)||!(payload.get("level") instanceof Number level)||level.intValue()<1||level.intValue()>2)throw new DeliveryFailure("INVALID_EVENT");
            var policies=db.queryForList("SELECT * FROM notification_policies WHERE tenant_id=? AND property_id=? FOR SHARE",event.get("tenant_id"),event.get("property_id"));
            if(policies.isEmpty()||!Boolean.TRUE.equals(policies.getFirst().get("enabled"))||((Number)policies.getFirst().get("version")).intValue()!=policyVersion.intValue())return new Outcome("SKIPPED","POLICY_CHANGED");
            if(route.intValue()!=((Number)task.get("routing_version")).intValue()||Set.of("CLOSED","CANCELLED").contains(state)||"UNASSIGNED".equals(kind)&&(!"OPEN".equals(state)||task.get("assignee_id")!=null))return new Outcome("SKIPPED","REMINDER_NO_LONGER_APPLIES");
            if("OVERDUE".equals(kind)&&!db.queryForObject("SELECT due_at<now() FROM tasks WHERE id=?",Boolean.class,task.get("id")))return new Outcome("SKIPPED","REMINDER_NO_LONGER_APPLIES");
            dutyRouting=Boolean.TRUE.equals(policies.getFirst().get("duty_routing"));reminderLevel=level.intValue();
        }
        Set<UUID> recipients=new LinkedHashSet<>();
        String kind=type;
        switch(type){
            case "TASK_CREATED","TASK_ACCESS_HANDOVER","TASK_WAIT" -> managers(task,recipients,false);
            case "TASK_ASSIGN","TASK_CLAIM","TASK_REJECT","TASK_RESUME" -> add(recipients,task.get("assignee_id"));
            case "TASK_HANDOVER_ACCEPTED" -> {add(recipients,task.get("assignee_id"));managers(task,recipients,false);}
            case "TASK_SUBMIT" -> {if(safety.required(task))recipients.add(safety.recipient(task));else managers(task,recipients,true);}
            case "TASK_SAFETY_REVIEWER" -> {if(!"REVIEW".equals(state)||!safety.required(task))return new Outcome("SKIPPED","STALE_TASK_EVENT");recipients.add(safety.recipient(task));}
            case "TASK_ACCEPT","TASK_CANCEL" -> {add(recipients,task.get("created_by"));add(recipients,task.get("assignee_id"));}
            case "TASK_REMINDER" -> {
                if(dutyRouting)duty.recipients(task,reminderLevel,(UUID)event.get("lease_id"),recipients);
                else{managers(task,recipients,false);add(recipients,task.get("assignee_id"));}
                kind=payload.get("kind")+"_L"+payload.get("level");
            }
            default -> {return new Outcome("SKIPPED","NON_NOTIFICATION_EVENT");}
        }
        int delivered=0;
        for(UUID recipient:recipients){
            var membership=db.queryForList("SELECT m.role_code FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=? AND m.property_id=? AND m.user_id=? AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now())",task.get("tenant_id"),task.get("property_id"),recipient);
            if(membership.isEmpty())continue;
            boolean manager=Set.of("MANAGER","SUPERVISOR","HQ").contains(membership.getFirst().get("role_code").toString());
            if(!manager&&!recipient.equals(task.get("assignee_id"))&&!recipient.equals(task.get("created_by")))continue;
            delivery.deliver((UUID)event.get("id"),(UUID)task.get("tenant_id"),(UUID)task.get("property_id"),(UUID)task.get("id"),recipient,kind);delivered++;
        }
        if(delivered==0)throw new DeliveryFailure("NO_ELIGIBLE_RECIPIENT");
        return new Outcome("LOCAL_READY","INBOX_AVAILABLE");
    }
    private void managers(Map<String,Object> task,Set<UUID> recipients,boolean review){
        var users=db.queryForList("SELECT m.user_id FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=? AND m.property_id=? AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','SUPERVISOR','HQ')",task.get("tenant_id"),task.get("property_id"));
        for(var user:users){UUID id=(UUID)user.get("user_id");if(!review||!id.equals(task.get("assignee_id"))&&!id.equals(task.get("submitted_by")))recipients.add(id);}
    }
    private void add(Set<UUID> values,Object value){if(value!=null)values.add((UUID)value);}
}
