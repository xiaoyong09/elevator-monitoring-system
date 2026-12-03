package cn.hotel.ops;

import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class TaskHandover {
    private final JdbcTemplate db;private final ObjectMapper json;
    TaskHandover(JdbcTemplate db,ObjectMapper json){this.db=db;this.json=json;}
    /** Caller locks target user first; all task events, versions, audit and outbox commit together. */
    int release(UUID tenant,UUID actor,UUID user,UUID property,String note){
        String sql="SELECT id,property_id,status,version FROM tasks WHERE tenant_id=? AND assignee_id=? AND status NOT IN ('CLOSED','CANCELLED')";
        var tasks=property==null?db.queryForList(sql+" ORDER BY id FOR UPDATE",tenant,user):db.queryForList(sql+" AND property_id=? ORDER BY id FOR UPDATE",tenant,user,property);
        String executor=actor==null?"SYSTEM":"USER";
        for(var task:tasks){
            UUID store=(UUID)task.get("property_id"),id=(UUID)task.get("id");
            db.update("UPDATE tasks SET assignee_id=NULL,submitted_by=NULL,safety_reviewer_id=NULL,status='OPEN',waiting_reason=NULL,version=version+1,routing_version=routing_version+1,unassigned_since=now(),updated_at=now() WHERE id=?",id);
            db.update("INSERT INTO task_events(id,tenant_id,property_id,task_id,actor_id,executor,action,from_status,to_status,note) VALUES(?,?,?,?,?,?,'ACCESS_HANDOVER',?,'OPEN',?)",UUID.randomUUID(),tenant,store,id,actor,executor,task.get("status"),"人员撤权或授权到期，退回待分派；"+note);
            String payload;
            try{payload=json.writeValueAsString(Map.of("previousAssignee",user,"previousStatus",task.get("status"),"executor",executor,"note",note,"version",((Number)task.get("version")).intValue()+1));}catch(Exception e){throw new IllegalStateException(e);}
            db.update("INSERT INTO audit_events(id,tenant_id,property_id,actor_id,executor,object_id,action,details) VALUES(?,?,?,?,?,?,'TASK_ACCESS_HANDOVER',?::jsonb)",UUID.randomUUID(),tenant,store,actor,executor,id,payload);
            db.update("INSERT INTO outbox(id,tenant_id,property_id,object_id,event_type,payload) VALUES(?,?,?,?,'TASK_ACCESS_HANDOVER',?::jsonb)",UUID.randomUUID(),tenant,store,id,payload);
        }
        return tasks.size();
    }
}
