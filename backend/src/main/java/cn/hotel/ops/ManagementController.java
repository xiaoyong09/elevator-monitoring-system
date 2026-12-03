package cn.hotel.ops;

import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
class ManagementController {
    private final JdbcTemplate db;private final Access access;private final Journal journal;private final OperatingDenominatorService denominators;private final GroupReferenceValuation groupValuation;private final ConsumptionReviewService consumptionReviews;private final ComparisonScopeService comparisonScopes;
    ManagementController(JdbcTemplate db,Access access,Journal journal,OperatingDenominatorService denominators,GroupReferenceValuation groupValuation,ConsumptionReviewService consumptionReviews,ComparisonScopeService comparisonScopes){this.db=db;this.access=access;this.journal=journal;this.denominators=denominators;this.groupValuation=groupValuation;this.consumptionReviews=consumptionReviews;this.comparisonScopes=comparisonScopes;}
    record Control(@NotBlank @Size(max=3000)String note){}
    record Asset(@NotNull UUID locationId,@NotBlank @Size(max=150)String name,@NotBlank @Size(max=60)String code,@Size(max=200)String model,LocalDate warrantyUntil){}
    @GetMapping("/api/properties/{propertyId}/findings") List<Map<String,Object>> findings(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireManager();
        return db.queryForList("SELECT f.*,t.title,t.category,t.status AS task_status,t.created_at,t.due_at,l.name AS location_name,u.display_name AS assignee_name FROM findings f JOIN tasks t ON t.id=f.task_id JOIN locations l ON l.id=t.location_id LEFT JOIN app_users u ON u.id=t.assignee_id WHERE f.tenant_id=? AND f.property_id=? ORDER BY CASE WHEN f.status='RESOLVED' THEN 1 ELSE 0 END,t.created_at DESC LIMIT 200",s.actor().tenantId(),propertyId);
    }
    @PostMapping("/api/properties/{propertyId}/findings/{id}/control") @Transactional Map<String,Object> control(@PathVariable UUID propertyId,@PathVariable UUID id,@Valid @RequestBody Control r){
        var s=access.scope(propertyId);s.requireManager();
        int n=db.update("UPDATE findings SET status='TEMPORARY_CONTROL',control_note=? WHERE tenant_id=? AND property_id=? AND id=? AND status IN ('OPEN','TEMPORARY_CONTROL')",r.note().trim(),s.actor().tenantId(),propertyId,id);
        if(n!=1)throw ApiException.conflict("问题不存在、不可访问或已经消除");
        journal.record(s,id,"FINDING_CONTROLLED",Map.of("note",r.note().trim()));return Map.of("id",id,"status","TEMPORARY_CONTROL");
    }
    @GetMapping("/api/properties/{propertyId}/assets") List<Map<String,Object>> assets(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);
        return db.queryForList("SELECT a.*,l.name AS location_name,(SELECT count(*) FROM tasks t WHERE t.asset_id=a.id AND t.status NOT IN ('CLOSED','CANCELLED')) AS open_tasks FROM assets a JOIN locations l ON l.id=a.location_id WHERE a.tenant_id=? AND a.property_id=? ORDER BY a.code",s.actor().tenantId(),propertyId);
    }
    @PostMapping("/api/properties/{propertyId}/assets") @Transactional Map<String,Object> createAsset(@PathVariable UUID propertyId,@Valid @RequestBody Asset r){
        var s=access.scope(propertyId);if(!s.manager()&&!"ENGINEER".equals(s.role()))throw ApiException.forbidden();
        access.location(s,r.locationId());UUID id=UUID.randomUUID();
        db.update("INSERT INTO assets(id,tenant_id,property_id,location_id,name,code,model,warranty_until) VALUES(?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,r.locationId(),r.name().trim(),r.code().trim(),r.model()==null?"":r.model().trim(),r.warrantyUntil());
        journal.record(s,id,"ASSET_CREATED",Map.of("code",r.code(),"name",r.name()));return Map.of("id",id);
    }
    @GetMapping("/api/properties/{propertyId}/dashboard") Map<String,Object> dashboard(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireManager();
        var counts=db.queryForMap("SELECT count(*) FILTER(WHERE status NOT IN ('CLOSED','CANCELLED')) AS open_tasks,count(*) FILTER(WHERE status='REVIEW') AS awaiting_review,count(*) FILTER(WHERE due_at<now() AND status NOT IN ('CLOSED','CANCELLED')) AS overdue_tasks,count(*) FILTER(WHERE status='CLOSED') AS closed_tasks FROM tasks WHERE tenant_id=? AND property_id=?",s.actor().tenantId(),propertyId);
        counts.put("unresolved_findings",db.queryForObject("SELECT count(*) FROM findings WHERE tenant_id=? AND property_id=? AND status<>'RESOLVED'",Long.class,s.actor().tenantId(),propertyId));
        counts.put("critical_findings",db.queryForObject("SELECT count(*) FROM findings WHERE tenant_id=? AND property_id=? AND severity='CRITICAL' AND status<>'RESOLVED'",Long.class,s.actor().tenantId(),propertyId));
        return Map.of("counts",counts,"queue",db.queryForList("SELECT t.id,t.title,t.status,t.priority,t.due_at,l.name AS location_name FROM tasks t JOIN locations l ON l.id=t.location_id WHERE t.tenant_id=? AND t.property_id=? AND t.status NOT IN ('CLOSED','CANCELLED') ORDER BY CASE t.priority WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END,t.due_at LIMIT 8",s.actor().tenantId(),propertyId),"updatedAt",Instant.now(),"metricVersion","core-v1");
    }
    @GetMapping("/api/reports/comparison") @Transactional(readOnly=true,isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    Map<String,Object> comparison(@RequestParam(required=false)LocalDate start,@RequestParam(required=false)LocalDate end){
        if(end==null)end=LocalDate.now(ZoneId.of("Asia/Shanghai"));if(start==null)start=end.minusDays(29);
        if(start.isAfter(end)||java.time.temporal.ChronoUnit.DAYS.between(start,end)>365)throw ApiException.invalid("日期范围应在366天以内");
        var a=access.actor();
        var properties=db.queryForList("SELECT p.id,p.name,p.room_count FROM properties p JOIN memberships m ON m.property_id=p.id AND m.tenant_id=p.tenant_id WHERE m.tenant_id=? AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','SUPERVISOR','HQ') ORDER BY p.code",a.tenantId(),a.id());
        if(properties.isEmpty())throw ApiException.forbidden();
        var startTs=java.sql.Timestamp.from(start.atStartOfDay(ZoneId.of("Asia/Shanghai")).toInstant());
        var endTs=java.sql.Timestamp.from(end.plusDays(1).atStartOfDay(ZoneId.of("Asia/Shanghai")).toInstant());
        var scopeCache=new HashMap<UUID,Map<String,Object>>();
        for(var property:properties){
            UUID id=(UUID)property.get("id");
            property.put("unresolvedFindings",db.queryForObject("SELECT count(*) FROM findings WHERE tenant_id=? AND property_id=? AND status<>'RESOLVED'",Long.class,a.tenantId(),id));
            property.put("overdueTasks",db.queryForObject("SELECT count(*) FROM tasks WHERE tenant_id=? AND property_id=? AND status NOT IN ('CLOSED','CANCELLED') AND due_at<now()",Long.class,a.tenantId(),id));
            property.put("consumption",db.queryForList("SELECT i.code,i.name,i.unit,sum(m.effective_quantity) AS quantity,sum(m.effective_quantity*m.reference_unit_price) AS reference_amount FROM effective_consumption_movements m JOIN items i ON i.id=m.item_id WHERE m.tenant_id=? AND m.property_id=? AND m.effective_quantity>0 AND m.created_at>=? AND m.created_at<? GROUP BY i.code,i.name,i.unit ORDER BY i.code",a.tenantId(),id,startTs,endTs));
            property.put("referenceConsumption",db.queryForObject("SELECT COALESCE(sum(effective_quantity*reference_unit_price),0) FROM effective_consumption_movements WHERE tenant_id=? AND property_id=? AND effective_quantity>0 AND created_at>=? AND created_at<?",BigDecimal.class,a.tenantId(),id,startTs,endTs));
            var denominator=denominators.summary(a.tenantId(),id,start,end);
            var valuation=groupValuation.summary(a.tenantId(),id,start,end,access.scope(id).catalogAdmin());property.put("groupValuation",valuation);
            property.put("operatingDenominator",denominator);
            property.put("occupiedRoomNights",denominator.get("occupiedRoomNights"));
            // Occupied room-nights include zero-rate occupied rooms; they are not sold room-nights.
            property.put("soldRoomNights",null);property.put("perRoomNight",null);
            var reasons=new ArrayList<String>();
            if(!"COMPLETE".equals(denominator.get("coverage")))reasons.add("营业日分母未完整核对");
            if("COMPLETE".equals(denominator.get("coverage"))&&((Number)denominator.get("occupiedRoomNights")).longValue()==0)reasons.add("区间入住间夜为零，不能作除数");
            if(!Boolean.TRUE.equals(valuation.get("financeVisible")))reasons.add("当前岗位不展示集团价格核对结果");
            else if(!Boolean.TRUE.equals(valuation.get("complete")))reasons.add("集团基准价未统一");
            var consumptionReview=consumptionReviews.summary(a.tenantId(),id,start,end);property.put("consumptionReview",consumptionReview);
            if(!Boolean.TRUE.equals(consumptionReview.get("current")))reasons.add("STALE".equals(consumptionReview.get("state"))?"源耗用变化，原完整性核对已失效":"耗用登记完整性未验收");
            var comparisonScope=comparisonScopes.summary(id,start,end,scopeCache);property.put("comparisonScope",comparisonScope);
            if(!Boolean.TRUE.equals(comparisonScope.get("current")))reasons.add("STALE".equals(comparisonScope.get("state"))?"门店可比较范围依据已变化":"房型、服务与经营条件尚未核对");
            boolean evidenceReady=reasons.isEmpty();reasons.add("管理参考重估不等于实际成本，单位成本与排名未开放");
            property.put("comparisonReadiness",Map.of("ready",false,"evidenceReady",evidenceReady,"reasons",reasons));
        }
        return Map.of("start",start,"end",end,"timezone","Asia/Shanghai","properties",properties,"updatedAt",Instant.now(),"metricVersion","consumption-reference-v6",
            "qualityNotes",List.of("耗用按原登记日期及当前已独立核实冲正后的净量计算；内部调拨、实物退库和盘点差异不计耗用，原流水与冲正另行保留。期间完整性只采用同起止日期、独立核对且源未变化的声明；期初库存和线下原件完整性仍需核验，不能自动当成全部真实耗用。","原金额保留各店流水参考价；另列按当前已批集团价格重估的金额和覆盖情况，不改原流水，非采购实际成本，不用于排名。","入住间夜与去重清洁房数仅统计逐日独立核对的有效记录；缺日总分母为空，零与缺失分开。即使完整仍须核对统一价格、耗用完整性及门店条件，不计算单位成本或排名。","未消除问题和逾期任务是当前存量，不受耗用日期筛选影响。"));
    }
}
