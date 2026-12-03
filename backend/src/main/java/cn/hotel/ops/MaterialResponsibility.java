package cn.hotel.ops;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class MaterialResponsibility {
    private final Access access;private final JdbcTemplate db;private final CleaningWorkflow cleaning;
    MaterialResponsibility(Access access,JdbcTemplate db,CleaningWorkflow cleaning){this.access=access;this.db=db;this.cleaning=cleaning;}
    UUID responsible(Map<String,Object> task){var rows=db.queryForList("SELECT responsible_id FROM material_supply_responsibilities WHERE task_id=?",task.get("id"));return "CLOSED".equals(task.get("status"))&&!rows.isEmpty()?(UUID)rows.getFirst().get("responsible_id"):(UUID)task.get("assignee_id");}
    UUID delegation(Map<String,Object> task){if(!"CLOSED".equals(task.get("status")))return null;var rows=db.queryForList("SELECT last_handover_id FROM material_supply_responsibilities WHERE task_id=?",task.get("id"));return rows.isEmpty()?null:(UUID)rows.getFirst().get("last_handover_id");}
    Map<String,Object> supplyTask(Access.Scope s,UUID id,boolean lock){
        var task=access.one("SELECT * FROM tasks WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        visible(s,task);if(!"CLEANING".equals(task.get("category")))throw ApiException.invalid("仅客房清洁支持本房补物");
        if(lock){cleaning.lockLocation(s,(UUID)task.get("location_id"));task=access.one("SELECT * FROM tasks WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);visible(s,task);}return task;
    }
    private void visible(Access.Scope s,Map<String,Object> task){if(!s.manager()&&!Objects.equals(task.get("assignee_id"),s.actor().id())&&!Objects.equals(task.get("created_by"),s.actor().id())&&!("CLOSED".equals(task.get("status"))&&Objects.equals(responsible(task),s.actor().id())))throw ApiException.missing();}
    void requireCartHolder(Access.Scope s,UUID store){var rows=db.queryForList("SELECT holder_id FROM material_cart_custodies WHERE cart_id=? FOR SHARE",store);if(!rows.isEmpty()&&rows.getFirst().get("holder_id")!=null&&!Objects.equals(rows.getFirst().get("holder_id"),s.actor().id()))throw ApiException.conflict("原工作车当前由其他人员保管，请先完成本人接车核对；任务批准不代替交车");}
    long outstanding(UUID task){return db.queryForObject("SELECT COALESCE(sum(q.remaining),0) FROM cleaning_supply_items p JOIN LATERAL(SELECT cleaning_supply_remaining(p.id) AS remaining) q ON true WHERE p.task_id=?",Long.class,task);}
}
