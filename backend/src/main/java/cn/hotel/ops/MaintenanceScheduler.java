package cn.hotel.ops;

import java.time.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class MaintenanceScheduler {
    private final JdbcTemplate db;private final ObjectMapper json;private final TransactionTemplate tx;
    MaintenanceScheduler(JdbcTemplate db,ObjectMapper json,PlatformTransactionManager manager){this.db=db;this.json=json;tx=new TransactionTemplate(manager);}
    int scan(){
        var candidates=db.queryForList("SELECT id,next_due_at FROM maintenance_plans WHERE status='APPROVED' AND next_due_at<=now() AND next_attempt_at<=now() ORDER BY next_attempt_at,next_due_at,id LIMIT 100");
        int generated=0;
        for(var candidate:candidates)try{Integer count=tx.execute(status->generate((UUID)candidate.get("id")));generated+=count==null?0:count;}catch(Exception failure){
            UUID id=(UUID)candidate.get("id");LoggerFactory.getLogger(getClass()).warn("Maintenance dispatch failed plan={} code=GENERATION_FAILED",id);
            // Recheck after obtaining the lock: another worker may already have advanced/stopped it.
            tx.executeWithoutResult(status->{var rows=db.queryForList("SELECT id FROM maintenance_plans WHERE id=? AND status='APPROVED' AND next_due_at=? FOR UPDATE",id,candidate.get("next_due_at"));if(!rows.isEmpty())db.update("UPDATE maintenance_plans SET last_attempt_at=now(),last_error_code='GENERATION_FAILED',next_attempt_at=now()+interval '60 seconds' WHERE id=?",id);});
        }
        return generated;
    }
    int generate(UUID id){
        var rows=db.queryForList("SELECT * FROM maintenance_plans WHERE id=? AND status='APPROVED' AND next_due_at<=now() AND next_attempt_at<=now() FOR UPDATE SKIP LOCKED",id);
        if(rows.isEmpty())return 0;var plan=rows.getFirst();
        Instant scheduled=((java.sql.Timestamp)plan.get("next_due_at")).toInstant();
        if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM maintenance_occurrences WHERE plan_id=? AND scheduled_at=?)",Boolean.class,id,java.sql.Timestamp.from(scheduled))){advance(plan,scheduled);return 0;}
        var assets=db.queryForList("SELECT a.id,a.location_id,a.name,a.code,a.status FROM assets a WHERE a.tenant_id=? AND a.property_id=? AND a.id=?",plan.get("tenant_id"),plan.get("property_id"),plan.get("asset_id"));
        if(assets.isEmpty())return blocked(plan,"ASSET_UNAVAILABLE");var asset=assets.getFirst();
        var locations=db.queryForList("SELECT id,name,enabled FROM locations WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",plan.get("tenant_id"),plan.get("property_id"),asset.get("location_id"));
        var current=db.queryForList("SELECT id,name,code,status,location_id FROM assets WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",plan.get("tenant_id"),plan.get("property_id"),plan.get("asset_id"));
        if(current.isEmpty()||!"ACTIVE".equals(current.getFirst().get("status"))||!current.getFirst().get("location_id").equals(asset.get("location_id")))return blocked(plan,"ASSET_UNAVAILABLE");
        if(locations.isEmpty()||!Boolean.TRUE.equals(locations.getFirst().get("enabled")))return blocked(plan,"LOCATION_UNAVAILABLE");
        asset=current.getFirst();var location=locations.getFirst();UUID task=UUID.randomUUID();
        Map<String,Object> snapshot=new LinkedHashMap<>();
        for(String key:List.of("title","instructions","interval_days","completion_hours","priority","approved_by","approved_at","approval_note"))snapshot.put(key,plan.get(key));
        snapshot.put("asset_id",asset.get("id"));snapshot.put("asset_code",asset.get("code"));snapshot.put("asset_name",asset.get("name"));snapshot.put("location_id",location.get("id"));snapshot.put("location_name",location.get("name"));snapshot.put("scheduled_at",scheduled);
        Instant deadline=scheduled.plus(Duration.ofHours(((Number)plan.get("completion_hours")).longValue()));
        String title="维保 · "+plan.get("title");
        String description="设备："+asset.get("code")+" · "+asset.get("name")+"\n计划执行："+scheduled.atZone(ZoneId.of("Asia/Shanghai"))+"\n作业要求：\n"+plan.get("instructions");
        db.update("INSERT INTO tasks(id,tenant_id,property_id,location_id,asset_id,title,description,category,priority,status,created_by,creation_executor,due_at,unassigned_since) VALUES(?,?,?,?,?,?,?,'MAINTENANCE',?,'OPEN',NULL,'SYSTEM',?,now())",task,plan.get("tenant_id"),plan.get("property_id"),location.get("id"),asset.get("id"),title,description,plan.get("priority"),java.sql.Timestamp.from(deadline));
        db.update("INSERT INTO maintenance_occurrences(id,tenant_id,property_id,plan_id,scheduled_at,task_id,plan_snapshot) VALUES(?,?,?,?,?,?,?::jsonb)",UUID.randomUUID(),plan.get("tenant_id"),plan.get("property_id"),id,java.sql.Timestamp.from(scheduled),task,write(snapshot));
        db.update("INSERT INTO task_events(id,tenant_id,property_id,task_id,actor_id,executor,action,to_status,note) VALUES(?,?,?,?,NULL,'SYSTEM','MAINTENANCE_GENERATED','OPEN',?)",UUID.randomUUID(),plan.get("tenant_id"),plan.get("property_id"),task,"按已批准维保计划生成本期任务，等待分派；不表示已作业");
        String payload=write(Map.of("planId",id,"scheduledAt",scheduled,"version",0,"executor","SYSTEM"));
        db.update("INSERT INTO audit_events(id,tenant_id,property_id,actor_id,executor,object_id,action,details) VALUES(?,?,?,NULL,'SYSTEM',?,'TASK_CREATED',?::jsonb)",UUID.randomUUID(),plan.get("tenant_id"),plan.get("property_id"),task,payload);
        db.update("INSERT INTO outbox(id,tenant_id,property_id,object_id,event_type,payload) VALUES(?,?,?,?,'TASK_CREATED',?::jsonb)",UUID.randomUUID(),plan.get("tenant_id"),plan.get("property_id"),task,payload);
        advance(plan,scheduled);return 1;
    }
    private void advance(Map<String,Object> plan,Instant scheduled){
        Instant next=scheduled.atZone(ZoneId.of("Asia/Shanghai")).plusDays(((Number)plan.get("interval_days")).longValue()).toInstant();
        db.update("UPDATE maintenance_plans SET next_due_at=?,last_attempt_at=now(),last_error_code=NULL,next_attempt_at=now() WHERE id=?",java.sql.Timestamp.from(next),plan.get("id"));
    }
    private int blocked(Map<String,Object> plan,String code){db.update("UPDATE maintenance_plans SET last_attempt_at=now(),last_error_code=?,next_attempt_at=now()+interval '60 seconds' WHERE id=?",code,plan.get("id"));return 0;}
    private String write(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
}
