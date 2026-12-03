package cn.hotel.ops;

import java.time.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class PatrolReminderScheduler {
    private final JdbcTemplate db;private final ObjectMapper json;private final TransactionTemplate tx;private final PatrolReminderClock clock;
    PatrolReminderScheduler(JdbcTemplate db,ObjectMapper json,PlatformTransactionManager manager,PatrolReminderClock clock){this.db=db;this.json=json;this.clock=clock;tx=new TransactionTemplate(manager);}
    int scan(){
        var now=java.sql.Timestamp.from(clock.now());int generated=0;
        var candidates=db.queryForList("SELECT x.id FROM patrol_items x JOIN patrol_plans p ON p.id=x.plan_id JOIN patrol_reminder_policies c ON c.property_id=x.property_id AND c.tenant_id=x.tenant_id WHERE p.status='APPROVED' AND c.enabled AND p.due_at<? AND NOT EXISTS(SELECT 1 FROM inspections i WHERE i.patrol_item_id=x.id) AND EXISTS(SELECT 1 FROM (VALUES(1),(2)) level(n) WHERE p.due_at+make_interval(mins=>(level.n-1)*c.escalation_minutes)<=? AND NOT EXISTS(SELECT 1 FROM patrol_reminders r WHERE r.item_id=x.id AND r.item_version=x.version AND r.policy_version=c.version AND r.level=level.n)) ORDER BY p.due_at,x.id LIMIT 200",now,now);
        for(var candidate:candidates){Integer count=tx.execute(status->generate((UUID)candidate.get("id")));if(count!=null)generated+=count;}return generated;
    }
    private int generate(UUID item){
        var first=db.queryForList("SELECT plan_id FROM patrol_items WHERE id=?",item);if(first.isEmpty())return 0;
        var plans=db.queryForList("SELECT * FROM patrol_plans WHERE id=? AND status='APPROVED' FOR UPDATE",first.getFirst().get("plan_id"));if(plans.isEmpty())return 0;var p=plans.getFirst();
        var x=db.queryForMap("SELECT * FROM patrol_items WHERE id=? FOR UPDATE",item);
        var policies=db.queryForList("SELECT * FROM patrol_reminder_policies WHERE tenant_id=? AND property_id=? AND enabled FOR SHARE",x.get("tenant_id"),x.get("property_id"));if(policies.isEmpty())return 0;var policy=policies.getFirst();
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM inspections WHERE patrol_item_id=?)",Boolean.class,item)))return 0;
        Instant due=((java.sql.Timestamp)p.get("due_at")).toInstant(),now=clock.now();int count=0;
        for(int level=1;level<=2;level++){
            if(now.isBefore(due.plus(Duration.ofMinutes((level-1)*((Number)policy.get("escalation_minutes")).longValue()))))continue;
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM patrol_reminders WHERE item_id=? AND item_version=? AND policy_version=? AND level=?)",Boolean.class,item,x.get("version"),policy.get("version"),level)))continue;
            UUID id=UUID.randomUUID(),outbox=UUID.randomUUID(),recipient=(UUID)(level==1?x.get("assignee_id"):p.get("approved_by"));
            var snapshot=new LinkedHashMap<String,Object>();snapshot.put("planId",p.get("id"));snapshot.put("planTitle",p.get("title"));snapshot.put("itemId",item);snapshot.put("location",read(x.get("location_snapshot").toString()));snapshot.put("itemVersion",x.get("version"));snapshot.put("policyVersion",policy.get("version"));snapshot.put("escalationMinutes",policy.get("escalation_minutes"));snapshot.put("dueAt",due);snapshot.put("evaluatedAt",now);snapshot.put("level",level);snapshot.put("recipientId",recipient);snapshot.put("assigneeId",x.get("assignee_id"));snapshot.put("approverId",p.get("approved_by"));
            String payload=write(Map.of("reminderId",id,"itemVersion",x.get("version"),"policyVersion",policy.get("version"),"level",level));
            db.update("INSERT INTO outbox(id,tenant_id,property_id,object_id,event_type,payload) VALUES(?,?,?,?,'PATROL_OVERDUE_REMINDER',?::jsonb)",outbox,x.get("tenant_id"),x.get("property_id"),item,payload);
            db.update("INSERT INTO patrol_reminders(id,tenant_id,property_id,item_id,item_version,policy_version,level,recipient_id,due_at,source_snapshot,outbox_id) VALUES(?,?,?,?,?,?,?,?,?,?::jsonb,?)",id,x.get("tenant_id"),x.get("property_id"),item,x.get("version"),policy.get("version"),level,recipient,p.get("due_at"),write(snapshot),outbox);
            db.update("INSERT INTO audit_events(id,tenant_id,property_id,actor_id,executor,object_id,action,details) VALUES(?,?,?,NULL,'SYSTEM',?,'PATROL_OVERDUE_REMINDER',?::jsonb)",UUID.randomUUID(),x.get("tenant_id"),x.get("property_id"),item,payload);count++;
        }
        return count;
    }
    private String write(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
    private Map<String,Object> read(String value){try{return json.readValue(value,Map.class);}catch(Exception e){throw new IllegalStateException(e);}}
}
