package cn.hotel.ops;

import java.time.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/maintenance")
class MaintenanceController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ObjectMapper json;
    MaintenanceController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ObjectMapper json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Plan(@NotNull UUID assetId,@NotBlank @Size(max=150) String title,@NotBlank @Size(max=3000) String instructions,
        @Min(1) @Max(366) int intervalDays,@Min(1) @Max(720) int completionHours,@NotNull Instant firstDueAt,
        @NotBlank String priority,@NotBlank @Size(max=1000) String note){}
    record Stop(@Min(0) int version,@NotBlank @Size(max=1000) String note){}
    @GetMapping Map<String,Object> list(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);
        var plans=s.manager()?db.queryForList("SELECT p.*,(p.next_due_at<=now()) AS awaiting_generation,a.code AS asset_code,a.name AS asset_name,l.name AS location_name,u.display_name AS approver FROM maintenance_plans p JOIN assets a ON a.id=p.asset_id JOIN locations l ON l.id=a.location_id JOIN app_users u ON u.id=p.approved_by WHERE p.tenant_id=? AND p.property_id=? ORDER BY p.status,p.next_due_at,p.id LIMIT 201",s.actor().tenantId(),propertyId):new ArrayList<Map<String,Object>>();
        boolean plansTruncated=plans.size()>200;if(plansTruncated)plans=new ArrayList<>(plans.subList(0,200));
        List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),propertyId));String visible="";if(!s.manager()){visible=" AND t.assignee_id=?";args.add(s.actor().id());}
        var work=db.queryForList("SELECT o.id,o.plan_id,o.scheduled_at,o.created_at,o.plan_snapshot::text AS plan_snapshot,o.task_id,t.title,t.status,t.version,t.due_at,t.assignee_id,t.submitted_by,u.display_name AS assignee_name FROM maintenance_occurrences o JOIN tasks t ON t.tenant_id=o.tenant_id AND t.property_id=o.property_id AND t.id=o.task_id LEFT JOIN app_users u ON u.id=t.assignee_id WHERE o.tenant_id=? AND o.property_id=?"+visible+" ORDER BY o.scheduled_at DESC,o.id LIMIT 201",args.toArray());
        boolean workTruncated=work.size()>200;if(workTruncated)work=new ArrayList<>(work.subList(0,200));
        for(var row:work)try{row.put("plan_snapshot",json.readValue(row.get("plan_snapshot").toString(),Map.class));}catch(Exception e){throw new IllegalStateException(e);}
        return Map.of("plans",plans,"occurrences",work,"canConfigure",s.catalogAdmin(),"manager",s.manager(),"plansTruncated",plansTruncated,"workTruncated",workTruncated,"timezone","Asia/Shanghai");
    }
    @PostMapping("/plans") @Transactional Map<String,Object> approve(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Plan input){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"MAINTENANCE_PLAN_APPROVE",key,input,()->{
            Instant now=Instant.now();
            if(input.firstDueAt().isBefore(now.minus(Duration.ofDays(366)))||input.firstDueAt().isAfter(now.plus(Duration.ofDays(366)))||!Set.of("LOW","NORMAL","HIGH","CRITICAL").contains(input.priority()))throw ApiException.invalid("首次执行时间需在前后366天内，且优先级有效");
            // Read location before locking, then follow location-before-asset order used by dispatch.
            var identity=access.one("SELECT location_id FROM assets WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,input.assetId());access.location(s,(UUID)identity.get("location_id"));
            var asset=access.one("SELECT status,location_id FROM assets WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),propertyId,input.assetId());
            if(!"ACTIVE".equals(asset.get("status"))||!identity.get("location_id").equals(asset.get("location_id")))throw ApiException.conflict("设备不在用或位置已变化，请核对后批准");
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO maintenance_plans(id,tenant_id,property_id,asset_id,title,instructions,interval_days,completion_hours,priority,first_due_at,next_due_at,approved_by,approval_note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.assetId(),input.title().trim(),input.instructions().trim(),input.intervalDays(),input.completionHours(),input.priority(),java.sql.Timestamp.from(input.firstDueAt()),java.sql.Timestamp.from(input.firstDueAt()),s.actor().id(),input.note());
            journal.record(s,id,"MAINTENANCE_PLAN_APPROVED",Map.of("assetId",input.assetId(),"title",input.title().trim(),"instructions",input.instructions().trim(),"intervalDays",input.intervalDays(),"completionHours",input.completionHours(),"firstDueAt",input.firstDueAt(),"priority",input.priority(),"note",input.note()));
            return Map.of("id",id,"status","APPROVED","version",0);
        });
    }
    @PostMapping("/plans/{id}/stop") @Transactional Map<String,Object> stop(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Stop input){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"MAINTENANCE_PLAN_STOP_"+id,key,input,()->{
            var plan=access.one("SELECT status,version FROM maintenance_plans WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
            if(!"APPROVED".equals(plan.get("status"))||((Number)plan.get("version")).intValue()!=input.version())throw ApiException.conflict("计划已停用或版本变化，请刷新核对");
            db.update("UPDATE maintenance_plans SET status='STOPPED',version=version+1,stopped_by=?,stopped_at=now(),stop_note=? WHERE id=?",s.actor().id(),input.note(),id);
            journal.record(s,id,"MAINTENANCE_PLAN_STOPPED",Map.of("version",input.version()+1,"note",input.note(),"existingTasksPreserved",true));
            return Map.of("id",id,"status","STOPPED","version",input.version()+1);
        });
    }
}
