package cn.hotel.ops;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
class SafetyReview {
    private final JdbcTemplate db;
    SafetyReview(JdbcTemplate db){this.db=db;}
    boolean required(Map<String,Object> task){return "SAFETY".equals(task.get("category"))&&Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM findings WHERE tenant_id=? AND property_id=? AND task_id=? AND severity='CRITICAL')",Boolean.class,task.get("tenant_id"),task.get("property_id"),task.get("id")));}
    boolean independent(Map<String,Object> task,UUID reviewer){
        if(reviewer==null||reviewer.equals(task.get("assignee_id"))||reviewer.equals(task.get("submitted_by")))return false;
        return !Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM findings f JOIN inspections i ON i.id=f.inspection_id AND i.tenant_id=f.tenant_id AND i.property_id=f.property_id WHERE f.tenant_id=? AND f.property_id=? AND f.task_id=? AND i.inspector_id=?)",Boolean.class,task.get("tenant_id"),task.get("property_id"),task.get("id"),reviewer));
    }
    boolean eligible(Map<String,Object> task,UUID reviewer){
        return independent(task,reviewer)&&Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM memberships m JOIN app_users u ON u.tenant_id=m.tenant_id AND u.id=m.user_id WHERE m.tenant_id=? AND m.property_id=? AND m.user_id=? AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','SUPERVISOR','HQ'))",Boolean.class,task.get("tenant_id"),task.get("property_id"),reviewer));
    }
    void requireAcceptance(Map<String,Object> task,UUID actor){
        if(required(task)&&(!actor.equals(task.get("safety_reviewer_id"))||!eligible(task,actor)))throw ApiException.conflict("重大安全隐患须由店长或总部指定的独立复核人验收，不能由其他管理者代替");
    }
    UUID recipient(Map<String,Object> task){
        UUID reviewer=(UUID)task.get("safety_reviewer_id");
        if(reviewer==null)throw new NotificationDispatch.DeliveryFailure("NO_DESIGNATED_SAFETY_REVIEWER");
        if(!eligible(task,reviewer))throw new NotificationDispatch.DeliveryFailure("SAFETY_REVIEWER_UNAVAILABLE");
        return reviewer;
    }
}
