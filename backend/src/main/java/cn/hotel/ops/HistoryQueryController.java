package cn.hotel.ops;

import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

/** Complete history alongside the legacy bounded array endpoints. */
@RestController @RequestMapping("/api/properties/{propertyId}")
class HistoryQueryController {
    private final Access access; private final JdbcTemplate db;
    HistoryQueryController(Access access,JdbcTemplate db){this.access=access;this.db=db;}
    @GetMapping("/notification-records") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> inbox(@PathVariable UUID propertyId,@RequestParam(defaultValue="ALL")String status,@RequestParam(defaultValue="")String search,@RequestParam(defaultValue="0")int page){
        var s=access.scope(propertyId);validate(page,search);if(!Set.of("ALL","UNREAD","UNACKNOWLEDGED").contains(status))throw ApiException.invalid("未知通知筛选");
        var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId,s.actor().id()));String where=" WHERE n.tenant_id=? AND n.property_id=? AND n.recipient_id=?";
        if(!s.manager()){where+=" AND (t.created_by=? OR t.assignee_id=?)";args.add(s.actor().id());args.add(s.actor().id());}
        long unread=db.queryForObject("SELECT count(*) FROM inbox_notifications n JOIN tasks t ON t.tenant_id=n.tenant_id AND t.property_id=n.property_id AND t.id=n.task_id"+where+" AND n.read_at IS NULL",Long.class,args.toArray());
        if("UNREAD".equals(status))where+=" AND n.read_at IS NULL";if("UNACKNOWLEDGED".equals(status))where+=" AND n.acknowledged_at IS NULL";
        if(!search.isBlank()){where+=" AND position(lower(?) in lower(t.title||' '||l.name||' '||n.kind))>0";args.add(search.trim());}
        String from=" FROM inbox_notifications n JOIN tasks t ON t.tenant_id=n.tenant_id AND t.property_id=n.property_id AND t.id=n.task_id JOIN locations l ON l.id=t.location_id"+where;
        long total=db.queryForObject("SELECT count(*)"+from,Long.class,args.toArray());args.add(page*20);
        var out=result(db.queryForList("SELECT n.id,n.task_id,n.kind,n.created_at,n.read_at,n.acknowledged_at,t.title,t.status AS task_status,l.name AS location_name"+from+" ORDER BY n.created_at DESC,n.id DESC LIMIT 20 OFFSET ?",args.toArray()),total,page);out.put("unread",unread);return out;
    }
    @GetMapping("/notification-delivery-records") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> deliveries(@PathVariable UUID propertyId,@RequestParam(defaultValue="ALL")String status,@RequestParam(defaultValue="")String search,@RequestParam(defaultValue="0")int page){
        var s=access.scope(propertyId);s.requireManager();validate(page,search);
        if(!Set.of("ALL","PENDING","PROCESSING","LOCAL_READY","FAILED","SKIPPED").contains(status))throw ApiException.invalid("未知投递状态");
        var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId));String where=" WHERE o.tenant_id=? AND o.property_id=? AND o.event_type IN ('TASK_CREATED','TASK_ASSIGN','TASK_CLAIM','TASK_SUBMIT','TASK_REJECT','TASK_ACCEPT','TASK_CANCEL','TASK_WAIT','TASK_RESUME','TASK_ACCESS_HANDOVER','TASK_REMINDER','TASK_SAFETY_REVIEWER','TASK_HANDOVER_ACCEPTED')";
        if(!"ALL".equals(status)){where+=" AND o.status=?";args.add(status);}if(!search.isBlank()){where+=" AND position(lower(?) in lower(t.title||' '||o.event_type||' '||coalesce(o.result_code,'')))>0";args.add(search.trim());}
        String from=" FROM outbox o JOIN tasks t ON t.tenant_id=o.tenant_id AND t.property_id=o.property_id AND t.id=o.object_id"+where;
        long total=db.queryForObject("SELECT count(*)"+from,Long.class,args.toArray());args.add(page*20);
        var out=result(db.queryForList("SELECT o.id,o.object_id AS task_id,o.event_type,o.status,o.attempts,o.total_attempts,o.result_code,o.created_at,o.next_attempt_at,o.processed_at,t.title"+from+" ORDER BY o.created_at DESC,o.id DESC LIMIT 20 OFFSET ?",args.toArray()),total,page);out.put("canRetry",s.catalogAdmin());return out;
    }
    static void validate(int page,String search){if(page<0||page>10000||search.length()>100)throw ApiException.invalid("页码须在0至10000之间，搜索最多100字");}
    static Map<String,Object> result(List<Map<String,Object>> rows,long total,int page){var r=new LinkedHashMap<String,Object>();r.put("records",rows);r.put("total",total);r.put("page",page);r.put("pageSize",20);return r;}
}
