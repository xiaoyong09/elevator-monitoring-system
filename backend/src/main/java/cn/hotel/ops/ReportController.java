package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.*;
import jakarta.validation.Valid;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
class ReportController {
    private final ManagementController management;private final Access access;private final Journal journal;private final JdbcTemplate db;
    ReportController(ManagementController m,Access a,Journal j,JdbcTemplate d){management=m;access=a;journal=j;db=d;}
    record Range(LocalDate start,LocalDate end){}
    @PostMapping("/api/reports/comparison/export")
    @Transactional(isolation=Isolation.REPEATABLE_READ)
    ResponseEntity<byte[]> export(@Valid @RequestBody Range range){
        var report=management.comparison(range.start(),range.end());
        StringBuilder csv=new StringBuilder("\uFEFF");
        row(csv,List.of("门店","耗用基准金额","当前未消除问题","当前逾期任务","入住间夜（完整已核对）","单位间夜成本","分母已核对天数","分母应有天数","分母缺失日期","去重清洁房数（完整已核对）","可比较性限制","分母指标版本","耗用开始","耗用结束","指标版本","生成时间","当前集团重估金额（完整覆盖）","集团有价流水数","集团全部耗用流水数","集团有价部分金额","集团价格口径","期间耗用核对状态","期间耗用核对ID","核对清单SHA256","门店范围状态","门店范围ID","门店范围依据SHA256","定义范围内证据就绪"));
        @SuppressWarnings("unchecked") var properties=(List<Map<String,Object>>)report.get("properties");
        for(var property:properties){
            UUID id=(UUID)property.get("id");var scope=access.scope(id);
            @SuppressWarnings("unchecked") var denominator=(Map<String,Object>)property.get("operatingDenominator");
            @SuppressWarnings("unchecked") var readiness=(Map<String,Object>)property.get("comparisonReadiness");
            @SuppressWarnings("unchecked") var valuation=(Map<String,Object>)property.get("groupValuation");
            @SuppressWarnings("unchecked") var consumptionReview=(Map<String,Object>)property.get("consumptionReview");
            @SuppressWarnings("unchecked") var comparisonScope=(Map<String,Object>)property.get("comparisonScope");
            row(csv,List.of(property.get("name"),property.get("referenceConsumption"),property.get("unresolvedFindings"),property.get("overdueTasks"),Objects.toString(denominator.get("occupiedRoomNights"),"缺失：期间未完整核对"),"条件不足不计算",denominator.get("approvedDays"),denominator.get("expectedDays"),denominator.get("missingDates"),Objects.toString(denominator.get("cleanedRooms"),"缺失：期间未完整核对"),readiness.get("reasons"),denominator.get("metricVersion"),report.get("start"),report.get("end"),report.get("metricVersion"),report.get("updatedAt"),Objects.toString(valuation.get("amount"),Boolean.TRUE.equals(valuation.get("financeVisible"))?"覆盖不足不计算":"当前岗位受限"),Objects.toString(valuation.get("pricedMovementCount"),"受限"),Objects.toString(valuation.get("movementCount"),"受限"),Objects.toString(valuation.get("pricedPartialAmount"),"受限"),valuation.get("valuationVersion"),consumptionReview.get("state"),Objects.toString(consumptionReview.get("reviewId"),"无同期间有效记录"),Objects.toString(consumptionReview.get("sourceSha256"),"无"),comparisonScope.get("state"),Objects.toString(comparisonScope.get("scopeId"),"无可访问记录"),Objects.toString(comparisonScope.get("evidenceSha256"),"无"),readiness.get("evidenceReady")));
            var exportDetails=new LinkedHashMap<String,Object>(Map.of("start",report.get("start"),"end",report.get("end"),"metricVersion",report.get("metricVersion"),"rows",1,"denominatorMetricVersion",OperatingDenominatorService.VERSION,"approvedDays",denominator.get("approvedDays"),"expectedDays",denominator.get("expectedDays"),"approvedDenominatorIds",((List<?>)denominator.get("approvedRecords")).stream().map(r->((Map<?,?>)r).get("id")).toList()));
            exportDetails.put("groupValuationVersion",GroupReferenceValuation.VERSION);
            exportDetails.put("groupPriceIds",valuation.getOrDefault("priceIds",List.of()));
            exportDetails.put("groupPriceCoverage",valuation.get("coverage"));
            exportDetails.put("consumptionReviewId",consumptionReview.get("reviewId"));
            exportDetails.put("consumptionReviewState",consumptionReview.get("state"));
            exportDetails.put("consumptionSourceSha256",consumptionReview.get("sourceSha256"));
            exportDetails.put("comparisonScopeId",comparisonScope.get("scopeId"));exportDetails.put("comparisonScopeState",comparisonScope.get("state"));exportDetails.put("comparisonScopeEvidenceSha256",comparisonScope.get("evidenceSha256"));
            journal.record(scope,UUID.randomUUID(),"COMPARISON_EXPORTED",exportDetails);
        }
        row(csv,List.of("口径说明","按原登记日期计当前已核实冲正后的净耗用；原量与冲正保留；内部调拨/退库/盘点不计耗用；金额按各笔流转基准价计算，集团重估金额按本次当前已批价格另列，覆盖不足不作完整金额，非采购实际成本。当前问题存量不受耗用日期筛选影响。"));
        return ResponseEntity.ok().contentType(new MediaType("text","csv",StandardCharsets.UTF_8)).cacheControl(CacheControl.noStore()).header("Content-Disposition","attachment; filename=\"hotel-comparison.csv\"").body(csv.toString().getBytes(StandardCharsets.UTF_8));
    }
    @GetMapping("/api/properties/{propertyId}/reports/consumption")
    Map<String,Object> consumption(@PathVariable UUID propertyId,@RequestParam LocalDate start,@RequestParam LocalDate end){
        var scope=access.scope(propertyId);scope.requireManager();
        if(start.isAfter(end)||java.time.temporal.ChronoUnit.DAYS.between(start,end)>365)throw ApiException.invalid("日期范围应在366天以内");
        var zone=java.time.ZoneId.of("Asia/Shanghai");
        var rows=db.queryForList("SELECT m.id,m.created_at,m.kind AS source_kind,m.effective_quantity AS quantity,m.quantity AS original_quantity,m.reversed_quantity,m.correction_count,m.corrections::text AS corrections,m.reference_unit_price,m.effective_quantity*m.reference_unit_price AS reference_amount,m.note,i.code,i.name,i.unit,l.name AS from_name,u.display_name AS actor FROM effective_consumption_movements m JOIN items i ON i.id=m.item_id JOIN locations l ON l.id=m.from_location_id JOIN app_users u ON u.id=m.actor_id WHERE m.tenant_id=? AND m.property_id=? AND m.kind IN ('CONSUME','COUNTED_CONSUME') AND m.created_at>=? AND m.created_at<? ORDER BY m.created_at DESC,m.id LIMIT 1001",scope.actor().tenantId(),propertyId,java.sql.Timestamp.from(start.atStartOfDay(zone).toInstant()),java.sql.Timestamp.from(end.plusDays(1).atStartOfDay(zone).toInstant()));
        boolean truncated=rows.size()>1000;
        return Map.of("records",truncated?rows.subList(0,1000):rows,"truncated",truncated,"metricVersion","consumption-reference-v2");
    }
    private void row(StringBuilder out,List<?> cells){
        for(int i=0;i<cells.size();i++){
            if(i>0)out.append(',');String value=String.valueOf(cells.get(i));
            // Prevent spreadsheet formula injection even if a property name is untrusted.
            String leading=value.stripLeading();
            if(!leading.isEmpty()&&"=+-@\t\r\n".indexOf(leading.charAt(0))>=0||value.startsWith("\t")||value.startsWith("\r")||value.startsWith("\n"))value="'"+value;
            out.append('"').append(value.replace("\"","\"\"")).append('"');
        }
        out.append("\r\n");
    }
}
