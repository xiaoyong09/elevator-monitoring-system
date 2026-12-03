package cn.hotel.ops;

import java.time.*;
import java.util.*;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

/** Paged endpoints preserve the array-shaped legacy APIs used by older integrations. */
@RestController @RequestMapping("/api/properties/{propertyId}")
class OperationalQueryController {
    private final Access access;private final JdbcTemplate db;private final ObjectMapper json;private final CleaningEvidence evidence;
    OperationalQueryController(Access access,JdbcTemplate db,ObjectMapper json,CleaningEvidence evidence){this.access=access;this.db=db;this.json=json;this.evidence=evidence;}
    private static final Set<String> TASK_STATUSES=Set.of("ALL","ACTIVE","PENDING_CONFIRMATION","OPEN","IN_PROGRESS","WAITING","REVIEW","REWORK","CLOSED","CANCELLED");
    private static final Set<String> CATEGORIES=Set.of("ALL","SERVICE","CLEANING","QUALITY","SAFETY","MAINTENANCE");
    private static final ZoneId ZONE=ZoneId.of("Asia/Shanghai");
    @GetMapping("/task-records") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> tasks(@PathVariable UUID propertyId,@RequestParam(defaultValue="ACTIVE")String status,@RequestParam(defaultValue="ALL")String category,@RequestParam(defaultValue="")String search,@RequestParam(required=false)LocalDate start,@RequestParam(required=false)LocalDate end,@RequestParam(defaultValue="0")int page){
        var s=access.scope(propertyId);validate(page,search,start,end);
        if(!TASK_STATUSES.contains(status)||!CATEGORIES.contains(category))throw ApiException.invalid("未知任务状态或类别");
        var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId));String where=taskVisible(s,args);
        if("ACTIVE".equals(status))where+=" AND t.status NOT IN ('CLOSED','CANCELLED')";else if(!"ALL".equals(status)){where+=" AND t.status=?";args.add(status);}
        if(!"ALL".equals(category)){where+=" AND t.category=?";args.add(category);}
        where+=dates("t",start,end,args);where+=search("t.title||' '||l.name",search,args);
        String from=" FROM tasks t JOIN locations l ON l.id=t.location_id LEFT JOIN app_users u ON u.id=t.assignee_id"+where;
        long total=db.queryForObject("SELECT count(*)"+from,Long.class,args.toArray());args.add(page*20);
        var records=db.queryForList("SELECT t.*,l.name AS location_name,u.display_name AS assignee_name"+from+" ORDER BY t.created_at DESC,t.id DESC LIMIT 20 OFFSET ?",args.toArray());
        return result(records,total,page);
    }
    @GetMapping("/workbench-records") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> workbench(@PathVariable UUID propertyId,@RequestParam(defaultValue="all")String filter,@RequestParam(defaultValue="")String search,@RequestParam(required=false)LocalDate start,@RequestParam(required=false)LocalDate end,@RequestParam(defaultValue="0")int page){
        var s=access.scope(propertyId);validate(page,search,start,end);if(!Set.of("all","mine","unassigned","review","overdue","waiting").contains(filter))throw ApiException.invalid("未知待办筛选");
        var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId));String where=taskVisible(s,args);
        var counts=db.queryForMap("SELECT count(*) FILTER(WHERE t.status='OPEN') AS unassigned,count(*) FILTER(WHERE t.status='REVIEW') AS awaiting_review,count(*) FILTER(WHERE t.status='WAITING') AS waiting,count(*) FILTER(WHERE t.status NOT IN ('CLOSED','CANCELLED') AND t.due_at<now()) AS overdue,count(*) FILTER(WHERE t.status NOT IN ('CLOSED','CANCELLED')) AS total_open FROM tasks t"+where,args.toArray());
        where+=" AND t.status NOT IN ('CLOSED','CANCELLED')";
        switch(filter){case "mine"-> {where+=" AND t.assignee_id=?";args.add(s.actor().id());}case "unassigned"->where+=" AND t.status='OPEN'";case "review"->where+=" AND t.status='REVIEW'";case "overdue"->where+=" AND t.due_at<now()";case "waiting"->where+=" AND t.status='WAITING'";default->{}}
        where+=dates("t",start,end,args);where+=search("t.title||' '||l.name",search,args);
        String from=" FROM tasks t JOIN locations l ON l.id=t.location_id LEFT JOIN app_users u ON u.id=t.assignee_id"+where;
        long total=db.queryForObject("SELECT count(*)"+from,Long.class,args.toArray());args.add(page*20);
        var queue=db.queryForList("SELECT t.id,t.title,t.status,t.priority,t.version,t.assignee_id,t.submitted_by,t.due_at,t.due_at<now() AS overdue,l.name AS location_name,u.display_name AS assignee_name"+from+" ORDER BY CASE t.priority WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END,t.due_at,t.id LIMIT 20 OFFSET ?",args.toArray());
        var result=result(queue,total,page);result.put("queue",queue);result.put("counts",counts);result.put("updatedAt",Instant.now());return result;
    }
    @GetMapping("/inspection-records") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> inspections(@PathVariable UUID propertyId,@RequestParam(defaultValue="ALL")String status,@RequestParam(defaultValue="ALL")String mode,@RequestParam(defaultValue="")String search,@RequestParam(required=false)LocalDate start,@RequestParam(required=false)LocalDate end,@RequestParam(defaultValue="0")int page){
        var s=access.scope(propertyId);validate(page,search,start,end);
        if(!Set.of("ALL","REVIEW","ACCEPTED").contains(status)||!Set.of("ALL","ROUTINE","SELF","SPOT").contains(mode))throw ApiException.invalid("未知检查状态或方式");
        var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId));String where=" WHERE i.tenant_id=? AND i.property_id=?";
        if(!s.manager()){where+=" AND i.inspector_id=?";args.add(s.actor().id());}
        if(!"ALL".equals(status)){where+=" AND i.status=?";args.add(status);}if(!"ALL".equals(mode)){where+=" AND i.mode=?";args.add(mode);}
        where+=dates("i",start,end,args);where+=search("COALESCE(i.template_snapshot->>'title','')||' '||l.name||' '||u.display_name",search,args);
        String from=" FROM inspections i JOIN locations l ON l.id=i.location_id JOIN app_users u ON u.id=i.inspector_id LEFT JOIN app_users r ON r.id=i.reviewed_by LEFT JOIN tasks ct ON ct.id=i.cleaning_task_id LEFT JOIN patrol_items pi ON pi.id=i.patrol_item_id LEFT JOIN patrol_plans pp ON pp.id=pi.plan_id"+where;
        long total=db.queryForObject("SELECT count(*)"+from,Long.class,args.toArray());args.add(page*20);
        var records=db.queryForList("SELECT i.id,i.patrol_item_id,pp.title AS patrol_plan_title,i.status,i.mode,i.created_at,i.reviewed_at,i.reviewed_by,i.review_note,r.display_name AS reviewer,i.cleaning_task_id,i.cleaning_round,ct.title AS cleaning_task_title,i.template_version,i.results::text AS results,i.template_snapshot::text AS template_snapshot,i.template_snapshot->>'title' AS title,i.template_snapshot->>'kind' AS kind,l.name AS location_name,u.display_name AS inspector"+from+" ORDER BY i.created_at DESC,i.id DESC LIMIT 20 OFFSET ?",args.toArray());
        for(var row:records){try{row.put("results",json.readValue(row.get("results").toString(),new TypeReference<List<Map<String,Object>>>(){}));row.put("template_snapshot",json.readValue(row.get("template_snapshot").toString(),Map.class));}catch(Exception e){throw new IllegalStateException(e);}row.put("photos",evidence.photos(s,(UUID)row.get("id")));}
        return result(records,total,page);
    }
    private String taskVisible(Access.Scope s,List<Object> args){String where=" WHERE t.tenant_id=? AND t.property_id=?";if(!s.manager()){where+=" AND (t.created_by=? OR t.assignee_id=?)";args.add(s.actor().id());args.add(s.actor().id());}return where;}
    private String dates(String alias,LocalDate start,LocalDate end,List<Object> args){String sql="";if(start!=null){sql+=" AND "+alias+".created_at>=?";args.add(java.sql.Timestamp.from(start.atStartOfDay(ZONE).toInstant()));}if(end!=null){sql+=" AND "+alias+".created_at<?";args.add(java.sql.Timestamp.from(end.plusDays(1).atStartOfDay(ZONE).toInstant()));}return sql;}
    private String search(String expression,String value,List<Object> args){if(value.isBlank())return "";args.add(value.trim());return " AND position(lower(?) in lower("+expression+"))>0";}
    private void validate(int page,String search,LocalDate start,LocalDate end){if(page<0||page>10000||search.length()>100||start!=null&&end!=null&&end.isBefore(start)||start!=null&&(start.getYear()<1970||start.getYear()>2200)||end!=null&&(end.getYear()<1970||end.getYear()>2200))throw ApiException.invalid("请使用有效日期、页码及最多100字的搜索内容");}
    private Map<String,Object> result(List<Map<String,Object>> records,long total,int page){var result=new LinkedHashMap<String,Object>();result.put("records",records);result.put("total",total);result.put("page",page);result.put("pageSize",20);result.put("timezone","Asia/Shanghai");return result;}
}
