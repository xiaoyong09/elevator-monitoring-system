package cn.hotel.ops;

import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class TaskReminderScheduler {
    private final JdbcTemplate db;private final ObjectMapper json;private final TransactionTemplate tx;
    TaskReminderScheduler(JdbcTemplate db,ObjectMapper json,PlatformTransactionManager manager){this.db=db;this.json=json;this.tx=new TransactionTemplate(manager);}
    int scan(){
        int generated=0;
        for(var source:db.queryForList("SELECT tenant_id,property_id FROM notification_policies WHERE enabled ORDER BY property_id")){
            Integer count=tx.execute(status->{
                var policies=db.queryForList("SELECT * FROM notification_policies WHERE tenant_id=? AND property_id=? AND enabled FOR SHARE",source.get("tenant_id"),source.get("property_id"));
                if(policies.isEmpty())return 0;var policy=policies.getFirst();int result=0;
                String threshold="CASE priority WHEN 'CRITICAL' THEN ? WHEN 'HIGH' THEN ? WHEN 'NORMAL' THEN ? ELSE ? END";
                var tasks=db.queryForList("SELECT * FROM tasks t WHERE tenant_id=? AND property_id=? AND status NOT IN ('CLOSED','CANCELLED') AND EXISTS(SELECT 1 FROM (VALUES('UNASSIGNED',1),('UNASSIGNED',2),('OVERDUE',1),('OVERDUE',2)) AS target(kind,level) WHERE NOT EXISTS(SELECT 1 FROM task_reminders r WHERE r.task_id=t.id AND r.routing_version=t.routing_version AND r.policy_version=? AND r.kind=target.kind AND r.level=target.level) AND ((target.kind='UNASSIGNED' AND status='OPEN' AND assignee_id IS NULL AND unassigned_since<=now()-make_interval(mins=>("+threshold+")+(target.level-1)*?)) OR (target.kind='OVERDUE' AND due_at<=now()-make_interval(mins=>(target.level-1)*?)))) ORDER BY due_at,id LIMIT 200 FOR UPDATE SKIP LOCKED",source.get("tenant_id"),source.get("property_id"),policy.get("version"),policy.get("critical_minutes"),policy.get("high_minutes"),policy.get("normal_minutes"),policy.get("low_minutes"),policy.get("escalation_minutes"),policy.get("escalation_minutes"));
                for(var task:tasks){
                    if("OPEN".equals(task.get("status"))&&task.get("assignee_id")==null){
                        int minutes=((Number)policy.get(task.get("priority").toString().toLowerCase(Locale.ROOT)+"_minutes")).intValue();
                        for(int level=1;level<=2;level++)if(due((UUID)task.get("id"),"unassigned_since",minutes+(level-1)*((Number)policy.get("escalation_minutes")).intValue()))result+=generate(task,policy,"UNASSIGNED",level);
                    }
                    for(int level=1;level<=2;level++)if(due((UUID)task.get("id"),"due_at",(level-1)*((Number)policy.get("escalation_minutes")).intValue()))result+=generate(task,policy,"OVERDUE",level);
                }
                return result;
            });
            if(count!=null)generated+=count;
        }
        return generated;
    }
    private boolean due(UUID task,String field,int minutes){return Boolean.TRUE.equals(db.queryForObject("SELECT "+field+"<=now()-make_interval(mins=>?) FROM tasks WHERE id=?",Boolean.class,minutes,task));}
    private int generate(Map<String,Object> task,Map<String,Object> policy,String kind,int level){
        if(db.queryForObject("SELECT count(*) FROM task_reminders WHERE task_id=? AND routing_version=? AND policy_version=? AND kind=? AND level=?",Integer.class,task.get("id"),task.get("routing_version"),policy.get("version"),kind,level)>0)return 0;
        UUID event=UUID.randomUUID();String payload;
        try{payload=json.writeValueAsString(Map.of("kind",kind,"level",level,"routingVersion",task.get("routing_version"),"policyVersion",policy.get("version")));}catch(Exception e){throw new IllegalStateException(e);}
        db.update("INSERT INTO outbox(id,tenant_id,property_id,object_id,event_type,payload) VALUES(?,?,?,?,'TASK_REMINDER',?::jsonb)",event,task.get("tenant_id"),task.get("property_id"),task.get("id"),payload);
        db.update("INSERT INTO task_reminders(id,tenant_id,property_id,task_id,routing_version,kind,level,policy_version,outbox_id) VALUES(?,?,?,?,?,?,?,?,?)",UUID.randomUUID(),task.get("tenant_id"),task.get("property_id"),task.get("id"),task.get("routing_version"),kind,level,policy.get("version"),event);
        return 1;
    }
}
