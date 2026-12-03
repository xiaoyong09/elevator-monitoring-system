package cn.hotel.ops;

import java.time.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class PatrolWorkflow {
    private final Access access;private final JdbcTemplate db;private final ObjectMapper json;private final InspectionScope scopes;
    PatrolWorkflow(Access access,JdbcTemplate db,ObjectMapper json,InspectionScope scopes){this.access=access;this.db=db;this.json=json;this.scopes=scopes;}
    Access.Scope scope(UUID property){var s=access.scope(property);s.requireManager();return s;}
    Map<String,Object> plan(Access.Scope s,UUID id,boolean lock){return access.one("SELECT p.*,u.display_name AS creator_name,a.display_name AS approver_name,template_snapshot::text AS template_snapshot FROM patrol_plans p JOIN app_users u ON u.id=p.created_by LEFT JOIN app_users a ON a.id=p.approved_by WHERE p.tenant_id=? AND p.property_id=? AND p.id=?"+(lock?" FOR UPDATE OF p":""),s.actor().tenantId(),s.propertyId(),id);}
    Map<String,Object> item(Access.Scope s,UUID id,boolean lock){
        var x=access.one("SELECT * FROM patrol_items WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        if(lock){plan(s,(UUID)x.get("plan_id"),true);x=access.one("SELECT * FROM patrol_items WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);}return x;
    }
    Map<String,Object> template(Access.Scope s,UUID id,String mode){
        var first=access.one("SELECT series_id FROM inspection_templates WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        access.one("SELECT id FROM inspection_template_series WHERE id=? FOR SHARE",first.get("series_id"));
        var t=access.one("SELECT * FROM inspection_templates WHERE id=?",id);
        if(!Boolean.TRUE.equals(t.get("published")))throw ApiException.conflict("请使用当前已发布检查标准");
        var rules=scopes.read(t.get("applicability"));
        if(!Set.of("ROUTINE","SPOT").contains(mode)||!rules.modes().contains(mode))throw ApiException.invalid("巡视计划需采用标准允许的日常或主管抽检方式");
        var items=readItems(t.get("items").toString());if(items.stream().anyMatch(q->Boolean.TRUE.equals(q.get("photoRequired"))))throw ApiException.invalid("本轮巡视暂不支持清洁作业专用的必要照片标准");
        return Map.of("id",id,"title",t.get("title"),"kind",t.get("kind"),"version",t.get("version"),"items",items,"applicability",rules);
    }
    void eligible(Access.Scope s,UUID user,Map<String,Object> template,String locationKind,String mode,Instant until,boolean lock){
        var row=access.one("SELECT m.role_code,m.valid_until FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=? AND m.property_id=? AND m.user_id=? AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now())"+(lock?" FOR SHARE OF m,u":""),s.actor().tenantId(),s.propertyId(),user);
        String role=row.get("role_code").toString();if(!Set.of("SUPERVISOR","MANAGER","HQ").contains(role))throw ApiException.invalid("巡视执行人需当前主管、店长或总部岗位");
        scopes.require(scopes.read(write(template.get("applicability"))),new Access.Scope(s.actor(),s.propertyId(),role),locationKind,mode);
        if(until!=null&&row.get("valid_until")!=null&&!((java.sql.Timestamp)row.get("valid_until")).toInstant().isAfter(until))throw ApiException.invalid("执行人当前授权需覆盖原巡视期限");
    }
    Map<String,Object> validateSubmission(Access.Scope s,UUID itemId,Integer version,UUID template,int templateVersion,UUID location,String mode){
        s.requireManager();var x=item(s,itemId,true);var p=plan(s,(UUID)x.get("plan_id"),false);
        if(version==null)throw ApiException.invalid("巡视检查需要当前点位版本");
        if(((Number)x.get("version")).intValue()!=version)throw ApiException.conflict("巡视安排已变更，请刷新后执行");
        if(!"APPROVED".equals(p.get("status")))throw ApiException.conflict("仅已批准且未取消的巡视可执行");
        if(((java.sql.Timestamp)p.get("starts_at")).toInstant().isAfter(Instant.now()))throw ApiException.conflict("尚未到计划开始时间");
        if(!s.actor().id().equals(x.get("assignee_id")))throw ApiException.forbidden();
        if(!template.equals(p.get("template_id"))||templateVersion!=((Number)read(p.get("template_snapshot").toString()).get("version")).intValue()||!location.equals(x.get("location_id"))||!Objects.equals(mode,p.get("mode")))throw ApiException.conflict("请使用本计划固定的位置、方式及标准版本");
        if(hasInspection(itemId))throw ApiException.conflict("该应查点位已有检查记录，不能重复覆盖");
        eligible(s,s.actor().id(),read(p.get("template_snapshot").toString()),access.location(s,location).get("kind").toString(),mode,null,false);
        return x;
    }
    boolean hasInspection(UUID item){return Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM inspections WHERE patrol_item_id=?)",Boolean.class,item));}
    List<Map<String,Object>> items(Access.Scope s,UUID plan){
        return db.queryForList("SELECT x.*,EXISTS(SELECT 1 FROM patrol_exceptions e WHERE e.item_id=x.id AND e.item_version=x.version AND e.status='REVIEW' AND p.status='APPROVED' AND i.id IS NULL) AS exception_pending,EXISTS(SELECT 1 FROM patrol_exceptions e WHERE e.item_id=x.id AND e.item_version=x.version AND e.status='CONFIRMED' AND p.status='APPROVED' AND i.id IS NULL) AS exception_confirmed,x.location_snapshot::text AS location_snapshot,x.location_snapshot->>'name' AS location_name,u.display_name AS assignee_name,o.display_name AS original_assignee_name,i.id AS inspection_id,i.status AS inspection_status,i.created_at AS inspected_at,i.reviewed_at,r.display_name AS reviewer,i.review_note,p.due_at,CASE WHEN i.id IS NOT NULL THEN i.created_at>p.due_at ELSE now()>p.due_at END AS late,CASE WHEN i.status='ACCEPTED' THEN 'ACCEPTED' WHEN i.id IS NOT NULL THEN 'REVIEW' WHEN p.status='CANCELLED' THEN 'CANCELLED' WHEN p.status='DRAFT' THEN 'DRAFT' WHEN now()>p.due_at THEN 'OVERDUE' WHEN now()<p.starts_at THEN 'SCHEDULED' ELSE 'PENDING' END AS execution_state FROM patrol_items x JOIN patrol_plans p ON p.id=x.plan_id JOIN app_users u ON u.id=x.assignee_id JOIN app_users o ON o.id=x.original_assignee_id LEFT JOIN inspections i ON i.patrol_item_id=x.id LEFT JOIN app_users r ON r.id=i.reviewed_by WHERE x.tenant_id=? AND x.property_id=? AND x.plan_id=? ORDER BY x.location_snapshot->>'name',x.id",s.actor().tenantId(),s.propertyId(),plan);
    }
    Map<String,Object> detail(Access.Scope s,UUID id){
        var p=plan(s,id,false);p.put("template_snapshot",read(p.get("template_snapshot").toString()));var points=items(s,id);
        for(var x:points){x.put("events",db.queryForList("SELECT e.*,u.display_name AS actor_name FROM patrol_item_events e JOIN app_users u ON u.id=e.actor_id WHERE e.item_id=? ORDER BY e.created_at,e.id",x.get("id")));if(x.get("inspection_id")!=null){var inspection=access.one("SELECT i.*,i.results::text AS results,i.template_snapshot::text AS template_snapshot,u.display_name AS inspector,r.display_name AS reviewer,x.location_snapshot->>'name' AS location_name FROM inspections i JOIN patrol_items x ON x.id=i.patrol_item_id JOIN app_users u ON u.id=i.inspector_id LEFT JOIN app_users r ON r.id=i.reviewed_by WHERE i.id=?",x.get("inspection_id"));inspection.put("results",readItems(inspection.get("results").toString()));inspection.put("template_snapshot",read(inspection.get("template_snapshot").toString()));x.put("inspection",inspection);x.put("findings",db.queryForList("SELECT t.id,t.title,t.status,f.status AS finding_status FROM findings f JOIN tasks t ON t.id=f.task_id WHERE f.inspection_id=? ORDER BY t.created_at",x.get("inspection_id")));}}
        return Map.of("plan",p,"items",points,"counts",counts(points));
    }
    Map<String,Object> counts(List<Map<String,Object>> points){
        long inspected=points.stream().filter(x->x.get("inspection_id")!=null).count(),accepted=points.stream().filter(x->"ACCEPTED".equals(x.get("inspection_status"))).count();
        return Map.of("exceptionPending",points.stream().filter(x->Boolean.TRUE.equals(x.get("exception_pending"))).count(),"exceptionConfirmed",points.stream().filter(x->Boolean.TRUE.equals(x.get("exception_confirmed"))).count(),"expected",points.size(),"inspected",inspected,"accepted",accepted,"missing",points.stream().filter(x->"OVERDUE".equals(x.get("execution_state"))).count(),"lateInspected",points.stream().filter(x->x.get("inspection_id")!=null&&Boolean.TRUE.equals(x.get("late"))).count(),"cancelled",points.stream().filter(x->"CANCELLED".equals(x.get("execution_state"))).count());
    }
    Map<String,Object> read(String value){try{return json.readValue(value,Map.class);}catch(Exception e){throw new IllegalStateException(e);}}
    List<Map<String,Object>> readItems(String value){try{return json.readValue(value,List.class);}catch(Exception e){throw new IllegalStateException(e);}}
    String write(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
}
