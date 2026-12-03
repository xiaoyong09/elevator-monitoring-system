package cn.hotel.ops;

import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class PatrolNotificationDispatch {
    private final JdbcTemplate db;private final PatrolReminderClock clock;
    PatrolNotificationDispatch(JdbcTemplate db,PatrolReminderClock clock){this.db=db;this.clock=clock;}
    NotificationDispatch.Outcome route(Map<String,Object> event){
        var reminders=db.queryForList("SELECT * FROM patrol_reminders WHERE tenant_id=? AND property_id=? AND outbox_id=? AND item_id=?",event.get("tenant_id"),event.get("property_id"),event.get("id"),event.get("object_id"));
        if(reminders.isEmpty())throw new NotificationDispatch.DeliveryFailure("INVALID_PATROL_REMINDER");var r=reminders.getFirst();
        String reason=inapplicable(r,true);if(reason!=null)return new NotificationDispatch.Outcome("SKIPPED",reason);
        var users=db.queryForList("SELECT m.role_code FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=? AND m.property_id=? AND m.user_id=? AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>?) FOR SHARE OF m,u",r.get("tenant_id"),r.get("property_id"),r.get("recipient_id"),java.sql.Timestamp.from(clock.now()));
        Set<String> roles=((Number)r.get("level")).intValue()==1?Set.of("SUPERVISOR","MANAGER","HQ"):Set.of("MANAGER","HQ");
        if(users.isEmpty()||!roles.contains(users.getFirst().get("role_code")))throw new NotificationDispatch.DeliveryFailure("PATROL_RECIPIENT_UNAVAILABLE");
        db.update("INSERT INTO patrol_notifications(id,tenant_id,property_id,reminder_id,recipient_id) VALUES(?,?,?,?,?) ON CONFLICT(reminder_id) DO NOTHING",UUID.randomUUID(),r.get("tenant_id"),r.get("property_id"),r.get("id"),r.get("recipient_id"));
        return new NotificationDispatch.Outcome("LOCAL_READY","PATROL_INBOX_AVAILABLE");
    }
    String inapplicable(Map<String,Object> r,boolean lock){
        var parents=db.queryForList("SELECT p.status,p.approved_by,p.due_at,x.version,x.assignee_id FROM patrol_items x JOIN patrol_plans p ON p.id=x.plan_id WHERE x.tenant_id=? AND x.property_id=? AND x.id=?"+(lock?" FOR SHARE OF p,x":""),r.get("tenant_id"),r.get("property_id"),r.get("item_id"));
        if(parents.isEmpty())return "PATROL_SOURCE_UNAVAILABLE";var p=parents.getFirst();
        var policies=db.queryForList("SELECT enabled,version,escalation_minutes FROM patrol_reminder_policies WHERE tenant_id=? AND property_id=?"+(lock?" FOR SHARE":""),r.get("tenant_id"),r.get("property_id"));
        if(policies.isEmpty()||!Boolean.TRUE.equals(policies.getFirst().get("enabled"))||!Objects.equals(policies.getFirst().get("version"),r.get("policy_version")))return "PATROL_POLICY_CHANGED";
        if(!"APPROVED".equals(p.get("status"))||!Objects.equals(p.get("version"),r.get("item_version"))||Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM inspections WHERE patrol_item_id=?)",Boolean.class,r.get("item_id"))))return "PATROL_NO_LONGER_MISSING";
        int level=((Number)r.get("level")).intValue();Object recipient=level==1?p.get("assignee_id"):p.get("approved_by");
        if(!Objects.equals(recipient,r.get("recipient_id")))return "PATROL_RESPONSIBILITY_CHANGED";
        Instant due=((java.sql.Timestamp)p.get("due_at")).toInstant();
        if(clock.now().isBefore(due.plus(Duration.ofMinutes((level-1)*((Number)policies.getFirst().get("escalation_minutes")).longValue()))))return "PATROL_NOT_DUE";
        return null;
    }
}
