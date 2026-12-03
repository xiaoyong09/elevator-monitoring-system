package cn.hotel.ops;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
class CleaningSupplyQueueController {
    private final Access access;private final JdbcTemplate db;
    CleaningSupplyQueueController(Access access,JdbcTemplate db){this.access=access;this.db=db;}
    @GetMapping("/api/properties/{propertyId}/cleaning-supply-shortages")
    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(defaultValue="0")int page){
        var s=access.scope(propertyId);if(page<0||page>10000)throw ApiException.invalid("请使用有效页码");
        String from=" FROM cleaning_supply_items p JOIN tasks t ON t.id=p.task_id JOIN cleaning_supply_plans c ON c.task_id=t.id JOIN locations room ON room.id=t.location_id JOIN locations store ON store.id=c.store_id LEFT JOIN material_supply_responsibilities assigned ON assigned.task_id=t.id LEFT JOIN app_users u ON u.id=CASE WHEN t.status='CLOSED' THEN COALESCE(assigned.responsible_id,t.assignee_id) ELSE t.assignee_id END JOIN LATERAL(SELECT cleaning_supply_remaining(p.id) AS remaining) q ON true WHERE p.tenant_id=? AND p.property_id=? AND q.remaining>0 AND t.status<>'CANCELLED'";
        List<Object> parameters=new ArrayList<>(List.of(s.actor().tenantId(),propertyId));if(!s.manager()){from+=" AND CASE WHEN t.status='CLOSED' THEN COALESCE(assigned.responsible_id,t.assignee_id) ELSE t.assignee_id END=?";parameters.add(s.actor().id());}
        long total=db.queryForObject("SELECT count(*)"+from,Long.class,parameters.toArray());parameters.add(page*20);
        var rows=db.queryForList("SELECT p.id,p.task_id,p.item_name,p.unit,p.required_for_acceptance,q.remaining,t.title,t.status,room.name AS room_name,store.name AS store_name,u.display_name AS assignee_name"+from+" ORDER BY p.required_for_acceptance DESC,t.due_at,p.id LIMIT 20 OFFSET ?",parameters.toArray());return Map.of("records",rows,"total",total,"pageSize",20);
    }
}
