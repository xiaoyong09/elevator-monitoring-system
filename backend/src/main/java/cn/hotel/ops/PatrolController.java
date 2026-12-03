package cn.hotel.ops;

import java.time.*;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/patrol-plans")
class PatrolController {
    private final PatrolWorkflow patrol;private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    PatrolController(PatrolWorkflow patrol,Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.patrol=patrol;this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Point(@NotNull UUID locationId,@NotNull UUID assigneeId){}
    record Draft(@NotBlank @Size(max=150) String title,@NotNull Instant startsAt,@NotNull Instant dueAt,@NotBlank String basis,@NotBlank @Size(max=2000) String purpose,@NotBlank String mode,@NotNull UUID templateId,@NotEmpty @Size(max=50) List<@NotNull @Valid Point> points){}
    record Decision(@Min(0) int version,@NotBlank @Size(max=2000) String note){}
    record Assignment(@Min(0) int version,@NotNull UUID assigneeId,@NotBlank @Size(max=2000) String note){}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam LocalDate start,@RequestParam LocalDate end,@RequestParam(defaultValue="0") int page){
        var s=patrol.scope(propertyId);if(end.isBefore(start)||java.time.temporal.ChronoUnit.DAYS.between(start,end)>31||page<0||page>10000)throw ApiException.invalid("查询期间最多32天，请使用有效页码");
        var zone=ZoneId.of("Asia/Shanghai");var from=java.sql.Timestamp.from(start.atStartOfDay(zone).toInstant());var until=java.sql.Timestamp.from(end.plusDays(1).atStartOfDay(zone).toInstant());
        long total=db.queryForObject("SELECT count(*) FROM patrol_plans WHERE tenant_id=? AND property_id=? AND starts_at<? AND due_at>=?",Long.class,s.actor().tenantId(),propertyId,until,from);
        var records=db.queryForList("SELECT p.*,u.display_name AS creator_name,a.display_name AS approver_name FROM patrol_plans p JOIN app_users u ON u.id=p.created_by LEFT JOIN app_users a ON a.id=p.approved_by WHERE p.tenant_id=? AND p.property_id=? AND p.starts_at<? AND p.due_at>=? ORDER BY p.starts_at DESC,p.id LIMIT 20 OFFSET ?",s.actor().tenantId(),propertyId,until,from,page*20);
        for(var p:records){p.remove("template_snapshot");p.put("counts",patrol.counts(patrol.items(s,(UUID)p.get("id"))));}
        return Map.of("records",records,"page",page,"total",total,"pageSize",20,"timezone","Asia/Shanghai");
    }
    @GetMapping("/{id}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){return patrol.detail(patrol.scope(propertyId),id);}
    @PostMapping @Transactional Map<String,Object> create(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Draft r){
        var s=patrol.scope(propertyId);
        return idem.execute(s,"PATROL_DRAFT",key,r,()->{
            if(!Set.of("FIXED","RISK").contains(r.basis()))throw ApiException.invalid("请选择固定巡视或风险重点巡视；本轮不生成随机样本");
            Instant now=Instant.now();if(!r.dueAt().isAfter(now)||!r.dueAt().isAfter(r.startsAt())||r.startsAt().isBefore(now.minus(Duration.ofMinutes(5)))||r.startsAt().isAfter(now.plus(Duration.ofDays(31)))||Duration.between(r.startsAt(),r.dueAt()).compareTo(Duration.ofDays(7))>0)throw ApiException.invalid("计划应从当前或未来31天内开始、7天内完成，不支持事后补造已过期计划");
            if(r.points().stream().map(Point::locationId).distinct().count()!=r.points().size())throw ApiException.invalid("同一巡视计划的应查点位不能重复");
            var template=patrol.template(s,r.templateId(),r.mode());var places=new HashMap<UUID,Map<String,Object>>();
            for(var point:r.points().stream().sorted(Comparator.comparing(p->p.locationId().toString())).toList())places.put(point.locationId(),access.location(s,point.locationId()));
            for(var point:r.points().stream().sorted(Comparator.comparing(p->p.assigneeId().toString())).toList())patrol.eligible(s,point.assigneeId(),template,places.get(point.locationId()).get("kind").toString(),r.mode(),r.dueAt(),true);
            UUID id=UUID.randomUUID();db.update("INSERT INTO patrol_plans(id,tenant_id,property_id,title,starts_at,due_at,basis,purpose,mode,template_id,template_snapshot,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?::jsonb,?)",id,s.actor().tenantId(),propertyId,r.title().trim(),java.sql.Timestamp.from(r.startsAt()),java.sql.Timestamp.from(r.dueAt()),r.basis(),r.purpose().trim(),r.mode(),r.templateId(),patrol.write(template),s.actor().id());
            for(var point:r.points()){var place=places.get(point.locationId());db.update("INSERT INTO patrol_items(id,tenant_id,property_id,plan_id,location_id,location_snapshot,original_assignee_id,assignee_id) VALUES(?,?,?,?,?,?::jsonb,?,?)",UUID.randomUUID(),s.actor().tenantId(),propertyId,id,point.locationId(),patrol.write(Map.of("id",point.locationId(),"name",place.get("name"),"kind",place.get("kind"))),point.assigneeId(),point.assigneeId());}
            journal.record(s,id,"PATROL_PLAN_CREATED",Map.of("title",r.title().trim(),"startsAt",r.startsAt(),"dueAt",r.dueAt(),"expected",r.points().size(),"basis",r.basis()));return Map.of("id",id,"version",0,"status","DRAFT");
        });
    }
    @PostMapping("/{id}/approve") @Transactional Map<String,Object> approve(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Decision r){
        var s=patrol.scope(propertyId);s.requireCatalogAdmin();patrol.plan(s,id,false);
        return idem.execute(s,"PATROL_APPROVE_"+id,key,r,()->{
            var p=patrol.plan(s,id,true);version(p,r.version());if(!"DRAFT".equals(p.get("status")))throw ApiException.conflict("仅草稿计划可批准");if(s.actor().id().equals(p.get("created_by")))throw ApiException.conflict("巡视计划须由另一店长或总部人员核对批准");
            Instant due=((java.sql.Timestamp)p.get("due_at")).toInstant();if(!due.isAfter(Instant.now()))throw ApiException.conflict("计划已过原期限，不能补批成有效巡视");
            var template=patrol.read(p.get("template_snapshot").toString());for(var x:patrol.items(s,id)){var location=access.one("SELECT kind,enabled FROM locations WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,x.get("location_id"));if(!Boolean.TRUE.equals(location.get("enabled")))throw ApiException.conflict("原应查点位已停用，请取消草稿并重新安排");patrol.eligible(s,(UUID)x.get("assignee_id"),template,location.get("kind").toString(),p.get("mode").toString(),due,true);}
            db.update("UPDATE patrol_plans SET status='APPROVED',approved_by=?,approved_at=now(),approval_note=?,version=version+1 WHERE id=?",s.actor().id(),r.note().trim(),id);journal.record(s,id,"PATROL_PLAN_APPROVED",Map.of("note",r.note().trim(),"version",r.version()+1));return Map.of("id",id,"version",r.version()+1,"status","APPROVED");
        });
    }
    @PostMapping("/{id}/cancel") @Transactional Map<String,Object> cancel(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Decision r){
        var s=patrol.scope(propertyId);s.requireCatalogAdmin();patrol.plan(s,id,false);
        return idem.execute(s,"PATROL_CANCEL_"+id,key,r,()->{var p=patrol.plan(s,id,true);version(p,r.version());if("CANCELLED".equals(p.get("status")))throw ApiException.conflict("该巡视计划已取消");db.update("UPDATE patrol_plans SET status='CANCELLED',cancelled_by=?,cancelled_at=now(),cancellation_note=?,version=version+1 WHERE id=?",s.actor().id(),r.note().trim(),id);journal.record(s,id,"PATROL_PLAN_CANCELLED",Map.of("note",r.note().trim(),"version",r.version()+1));return Map.of("id",id,"version",r.version()+1,"status","CANCELLED");});
    }
    @PostMapping("/items/{itemId}/missing-note") @Transactional Map<String,Object> missing(@PathVariable UUID propertyId,@PathVariable UUID itemId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Decision r){
        var s=patrol.scope(propertyId);patrol.item(s,itemId,false);
        return idem.execute(s,"PATROL_MISSING_NOTE_"+itemId,key,r,()->{var x=patrol.item(s,itemId,true);version(x,r.version());var p=patrol.plan(s,(UUID)x.get("plan_id"),false);if(!"APPROVED".equals(p.get("status"))||patrol.hasInspection(itemId))throw ApiException.conflict("仅未提交检查的有效计划点位可记录未查原因");if(!s.actor().id().equals(x.get("assignee_id")))s.requireCatalogAdmin();event(s,itemId,"MISSING_NOTE",r.note(),null,null);journal.record(s,itemId,"PATROL_MISSING_NOTE",Map.of("note",r.note().trim(),"doesNotCompleteInspection",true));return Map.of("id",itemId,"recorded",true,"completed",false);});
    }
    @PostMapping("/items/{itemId}/reassign") @Transactional Map<String,Object> reassign(@PathVariable UUID propertyId,@PathVariable UUID itemId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Assignment r){
        var s=patrol.scope(propertyId);s.requireCatalogAdmin();patrol.item(s,itemId,false);
        return idem.execute(s,"PATROL_REASSIGN_"+itemId,key,r,()->{var x=patrol.item(s,itemId,true);version(x,r.version());var p=patrol.plan(s,(UUID)x.get("plan_id"),false);if(!"APPROVED".equals(p.get("status"))||patrol.hasInspection(itemId))throw ApiException.conflict("仅有效且尚未提交的巡视点位可改派");if(r.assigneeId().equals(x.get("assignee_id")))throw ApiException.invalid("请选择不同执行人");var location=access.one("SELECT kind FROM locations WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,x.get("location_id"));var due=((java.sql.Timestamp)p.get("due_at")).toInstant();patrol.eligible(s,r.assigneeId(),patrol.read(p.get("template_snapshot").toString()),location.get("kind").toString(),p.get("mode").toString(),due.isAfter(Instant.now())?due:null,true);db.update("UPDATE patrol_items SET assignee_id=?,version=version+1 WHERE id=?",r.assigneeId(),itemId);event(s,itemId,"REASSIGNED",r.note(),(UUID)x.get("assignee_id"),r.assigneeId());journal.record(s,itemId,"PATROL_ITEM_REASSIGNED",Map.of("previousAssignee",x.get("assignee_id"),"assigneeId",r.assigneeId(),"note",r.note().trim(),"version",r.version()+1));return Map.of("id",itemId,"version",r.version()+1);});
    }
    private void event(Access.Scope s,UUID item,String action,String note,UUID previous,UUID next){db.update("INSERT INTO patrol_item_events(id,tenant_id,property_id,item_id,action,actor_id,note,previous_assignee,next_assignee) VALUES(?,?,?,?,?,?,?,?,?)",UUID.randomUUID(),s.actor().tenantId(),s.propertyId(),item,action,s.actor().id(),note.trim(),previous,next);}
    private void version(Map<String,Object> row,int version){if(((Number)row.get("version")).intValue()!=version)throw ApiException.conflict("巡视计划或点位已变化，请刷新");}
}
