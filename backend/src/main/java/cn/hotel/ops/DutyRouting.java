package cn.hotel.ops;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class DutyRouting {
    private final JdbcTemplate db;
    DutyRouting(JdbcTemplate db){this.db=db;}
    void recipients(Map<String,Object> task,int level,UUID attempt,Set<UUID> recipients){
        var shifts=db.queryForList("SELECT * FROM duty_shifts WHERE tenant_id=? AND property_id=? AND status='APPROVED' AND starts_at<=now() AND ends_at>now() ORDER BY starts_at FOR SHARE",task.get("tenant_id"),task.get("property_id"));
        if(shifts.isEmpty())throw new NotificationDispatch.DeliveryFailure("NO_ACTIVE_DUTY_SHIFT");
        if(shifts.size()!=1)throw new NotificationDispatch.DeliveryFailure("AMBIGUOUS_DUTY_SHIFT");
        var shift=shifts.getFirst();UUID contact=(UUID)shift.get(level==1?"primary_contact":"secondary_contact");
        if(!eligible(task,shift,contact,true))throw new NotificationDispatch.DeliveryFailure("DUTY_CONTACT_UNAVAILABLE");
        recipients.add(contact);
        UUID worker=(UUID)task.get("assignee_id");
        if(worker!=null&&eligible(task,shift,worker,false))recipients.add(worker);
        db.update("UPDATE notification_attempts SET duty_shift_id=?,duty_contact_id=? WHERE id=?",shift.get("id"),contact,attempt);
    }
    private boolean eligible(Map<String,Object> task,Map<String,Object> shift,UUID user,boolean manager){
        return db.queryForObject("SELECT EXISTS(SELECT 1 FROM duty_shift_members sm JOIN memberships m ON m.tenant_id=sm.tenant_id AND m.property_id=sm.property_id AND m.user_id=sm.user_id JOIN app_users u ON u.id=sm.user_id AND u.tenant_id=sm.tenant_id WHERE sm.tenant_id=? AND sm.property_id=? AND sm.shift_id=? AND sm.user_id=? AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now())"+(manager?" AND m.role_code IN ('MANAGER','SUPERVISOR','HQ')":"")+")",Boolean.class,task.get("tenant_id"),task.get("property_id"),shift.get("id"),user);
    }
}
