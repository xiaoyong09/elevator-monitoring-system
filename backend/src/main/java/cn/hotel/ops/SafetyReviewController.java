package cn.hotel.ops;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/tasks/{id}/safety-reviewer")
class SafetyReviewController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final SafetyReview safety;
    SafetyReviewController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,SafetyReview safety){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.safety=safety;}
    record Designation(@Min(0) int version,@NotNull UUID reviewerId,@NotBlank @Size(max=2000) String note){}
    @PostMapping @Transactional Map<String,Object> designate(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Designation input){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"SAFETY_REVIEWER_"+id,key,input,()->{
            access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),input.reviewerId());
            access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND (valid_until IS NULL OR valid_until>now()) AND role_code IN ('MANAGER','SUPERVISOR','HQ') FOR SHARE",s.actor().tenantId(),propertyId,input.reviewerId());
            var task=access.one("SELECT * FROM tasks WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
            if(!safety.required(task)||!"REVIEW".equals(task.get("status"))||((Number)task.get("version")).intValue()!=input.version())throw ApiException.conflict("仅当前版本、待验收的重大安全隐患可指定复核人，请刷新");
            if(!safety.independent(task,input.reviewerId()))throw ApiException.conflict("复核人必须独立于处理人、实际提交人及原检查人");
            db.update("UPDATE tasks SET safety_reviewer_id=?,version=version+1,updated_at=now() WHERE id=?",input.reviewerId(),id);
            db.update("INSERT INTO task_events(id,tenant_id,property_id,task_id,actor_id,action,from_status,to_status,note) VALUES(?,?,?,?,?,'SAFETY_REVIEWER','REVIEW','REVIEW',?)",UUID.randomUUID(),s.actor().tenantId(),propertyId,id,s.actor().id(),input.note());
            journal.record(s,id,"TASK_SAFETY_REVIEWER",Map.of("reviewerId",input.reviewerId(),"previousReviewerId",Objects.toString(task.get("safety_reviewer_id"),"NONE"),"version",input.version()+1,"note",input.note()));
            return Map.of("id",id,"version",input.version()+1,"reviewerId",input.reviewerId());
        });
    }
}
