package cn.hotel.ops;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/tasks/{id}/cleaning")
class CleaningController {
    private final CleaningWorkflow cleaning;private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    CleaningController(CleaningWorkflow cleaning,Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.cleaning=cleaning;this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Setup(@Min(0) int version,@NotBlank String cleaningType,@NotBlank @Size(max=200) String sourceReference,@NotNull UUID selfTemplateId,@NotNull UUID spotTemplateId){}
    record Start(@Min(0) int version){}
    @GetMapping @Transactional(readOnly=true,isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){var s=access.scope(propertyId);return cleaning.view(s,cleaning.task(s,id,false));}
    @PostMapping @Transactional Map<String,Object> setup(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Setup r){
        var s=access.scope(propertyId);s.requireManager();cleaning.task(s,id,false);
        return idem.execute(s,"CLEANING_SETUP_"+id,key,r,()->{
            var t=cleaning.task(s,id,true);cleaning.version(t,r.version());
            if(!Set.of("OPEN","IN_PROGRESS","REWORK").contains(t.get("status")))throw ApiException.conflict("仅尚未提交验收的清洁任务可登记作业");
            if(cleaning.job(s,id)!=null)throw ApiException.conflict("本任务已登记作业，类型、来源和标准保留原记录");
            if(!Set.of("CHECKOUT","STAYOVER","DEEP","PUBLIC").contains(r.cleaningType()))throw ApiException.invalid("未知清洁类型");
            var location=access.location(s,(UUID)t.get("location_id"));
            if("PUBLIC".equals(r.cleaningType())?!"PUBLIC".equals(location.get("kind")):!"ROOM".equals(location.get("kind")))throw ApiException.invalid("客房清洁需选择客房，公区清洁需选择公共区域");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_jobs WHERE tenant_id=? AND property_id=? AND location_id=? AND active)",Boolean.class,s.actor().tenantId(),propertyId,t.get("location_id"))))throw ApiException.conflict("本位置已有未结束清洁作业，请先核对原任务");
            var self=cleaning.template(s,r.selfTemplateId(),"SELF",location.get("kind").toString());var spot=cleaning.template(s,r.spotTemplateId(),"SPOT",location.get("kind").toString());
            db.update("INSERT INTO cleaning_jobs(task_id,tenant_id,property_id,location_id,cleaning_type,source_reference,self_template_id,spot_template_id,self_template_snapshot,spot_template_snapshot,configured_by) VALUES(?,?,?,?,?,?,?,?,?::jsonb,?::jsonb,?)",id,s.actor().tenantId(),propertyId,t.get("location_id"),r.cleaningType(),r.sourceReference().trim(),r.selfTemplateId(),r.spotTemplateId(),cleaning.write(self),cleaning.write(spot),s.actor().id());
            cleaning.bump(id);journal.record(s,id,"CLEANING_CONFIGURED",Map.of("cleaningType",r.cleaningType(),"sourceReference",r.sourceReference().trim(),"selfTemplate",self,"spotTemplate",spot));
            return Map.of("id",id,"version",r.version()+1,"round",1);
        });
    }
    @PostMapping("/start") @Transactional Map<String,Object> start(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader(value="X-Expected-Actor",required=false)UUID expectedActor,@Valid @RequestBody Start r){
        if(expectedActor!=null&&!expectedActor.equals(access.actor().id()))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");
        var s=access.scope(propertyId);cleaning.task(s,id,false);
        return idem.execute(s,"CLEANING_START_"+id,key,r,()->{
            var t=cleaning.task(s,id,true);cleaning.version(t,r.version());var j=cleaning.required(s,t);cleaning.requireServiceAvailable(s,t);
            if(!s.actor().id().equals(t.get("assignee_id")))throw ApiException.forbidden();
            if(!Set.of("IN_PROGRESS","REWORK").contains(t.get("status")))throw ApiException.conflict("请先接单或恢复清洁处理");
            cleaning.requireSelfScope(s,t,j);
            if(s.actor().id().equals(j.get("started_by")))throw ApiException.conflict("本轮已登记实际开工");
            int round=((Number)j.get("round_number")).intValue()+(j.get("started_at")==null?0:1);
            db.update("UPDATE cleaning_jobs SET round_number=?,started_by=?,started_at=now() WHERE task_id=?",round,s.actor().id(),id);cleaning.bump(id);
            db.update("INSERT INTO task_events(id,tenant_id,property_id,task_id,actor_id,action,from_status,to_status,note) VALUES(?,?,?,?,?,'CLEANING_START',?,?,?)",UUID.randomUUID(),s.actor().tenantId(),propertyId,id,s.actor().id(),t.get("status"),t.get("status"),"登记第"+round+"轮实际开工");
            journal.record(s,id,"CLEANING_STARTED",Map.of("round",round));return Map.of("id",id,"version",r.version()+1,"round",round);
        });
    }
}
