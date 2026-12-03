package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.*;
import jakarta.validation.Valid;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/reports/linen")
class LinenReportController {
    private final LinenReportService service;private final Access access;private final Journal journal;private final com.fasterxml.jackson.databind.ObjectMapper json;
    LinenReportController(LinenReportService service,Access access,Journal journal,com.fasterxml.jackson.databind.ObjectMapper json){this.service=service;this.access=access;this.journal=journal;this.json=json;}
    record Export(LocalDate start,LocalDate end,UUID propertyId){}
    @GetMapping("/metrics") Map<String,Object> metrics(){return service.dictionary();}
    @GetMapping("/grouped") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> grouped(@RequestParam(required=false) LocalDate start,@RequestParam(required=false) LocalDate end,@RequestParam(required=false) UUID propertyId){return service.grouped(service.range(start,end),propertyId);}
    @GetMapping("/grouped/members") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> members(@RequestParam(required=false) LocalDate start,@RequestParam(required=false) LocalDate end,@RequestParam(required=false) UUID propertyId,@RequestParam(required=false) UUID groupSpecId,@RequestParam(defaultValue="false") boolean unmapped){return service.members(service.range(start,end),propertyId,groupSpecId,unmapped);}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> summary(@RequestParam(required=false) LocalDate start,@RequestParam(required=false) LocalDate end,@RequestParam(required=false) UUID propertyId){return service.report(service.range(start,end),propertyId);}
    @GetMapping("/batches") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> batches(@RequestParam UUID propertyId,@RequestParam(required=false) UUID specId,@RequestParam(required=false) LocalDate start,@RequestParam(required=false) LocalDate end,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="50") int limit){return service.batches(service.range(start,end),propertyId,specId,offset,limit);}
    @GetMapping("/batches/{id}/sources") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> sources(@PathVariable UUID id,@RequestParam UUID propertyId){return service.detail(propertyId,id);}
    @PostMapping("/export") @Transactional(isolation=Isolation.REPEATABLE_READ)
    ResponseEntity<byte[]> export(@Valid @RequestBody Export input){
        var range=service.range(input.start(),input.end());var properties=service.properties(input.propertyId());var actor=access.actor();
        access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",actor.tenantId(),actor.id());
        for(var p:properties){access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",actor.tenantId(),p.get("id"),actor.id());access.scope((UUID)p.get("id")).requireManager();}
        var report=service.report(range,input.propertyId());if(Boolean.TRUE.equals(report.get("truncated")))throw ApiException.conflict("导出超过200组门店/规格，请缩小日期或选择单店，未导出不完整报表");
        var csv=new StringBuilder("\uFEFF");row(csv,List.of("门店编码","门店","本店规格ID","规格编码","规格名称","原批次","原送洗","原实收","原合格","原待处理","原未收","其中结案短缺","后续改善","实际处置","当前质量未解决","其中返洗在途","其中已批待处置","其中报损待批","其中质量待复核","财务可见","有效账单匹配件","原合格未匹配件","待付款候选金额CNY","差异待复核金额CNY","原送洗开始","原送洗结束","指标版本","生成时间"));
        @SuppressWarnings("unchecked") var records=(List<Map<String,Object>>)report.get("records");
        for(var r:records){var spec=specification(r.get("specification").toString());var cells=new ArrayList<Object>(List.of(r.get("property_code"),r.get("property_name"),r.get("spec_id"),spec.get("code"),spec.get("name")));for(String code:LinenReportService.COUNTS)cells.add(r.get(code));boolean visible=Boolean.TRUE.equals(r.get("financeVisible"));cells.add(visible?"是":"无权限");@SuppressWarnings("unchecked") var f=(Map<String,Object>)r.get("finance");for(String k:List.of("matched_accepted_quantity","unmatched_accepted_quantity","confirmed_bill_amount","disputed_bill_amount"))cells.add(visible?f.get(k):"无权限");cells.addAll(List.of(report.get("start"),report.get("end"),report.get("metricVersion"),report.get("observedAt")));row(csv,cells);}
        for(var note:service.notes())row(csv,List.of("口径说明",note));
        UUID exportId=UUID.randomUUID();for(var p:properties){UUID pid=(UUID)p.get("id");journal.record(access.scope(pid),exportId,"LINEN_REPORT_EXPORTED",Map.of("metricVersion",LinenReportService.VERSION,"start",range.start(),"end",range.end(),"dateBasis","ORIGINAL_SENT_DATE","stateBasis","CURRENT_AT_GENERATION","rows",records.stream().filter(r->pid.equals(r.get("property_id"))).count(),"financeIncluded",Set.of("MANAGER","HQ").contains(p.get("role_code"))));}
        return ResponseEntity.ok().contentType(new MediaType("text","csv",StandardCharsets.UTF_8)).cacheControl(CacheControl.noStore()).header("Content-Disposition","attachment; filename=\"linen-cohort.csv\"").body(csv.toString().getBytes(StandardCharsets.UTF_8));
    }
    private Map<?,?> specification(String value){try{return json.readValue(value,Map.class);}catch(Exception e){throw new IllegalStateException(e);}}
    private void row(StringBuilder out,List<?> cells){for(int i=0;i<cells.size();i++){if(i>0)out.append(',');String v=String.valueOf(cells.get(i)),leading=v.stripLeading();if(!leading.isEmpty()&&"=+-@\t\r\n".indexOf(leading.charAt(0))>=0||v.startsWith("\t")||v.startsWith("\r")||v.startsWith("\n"))v="'"+v;out.append('"').append(v.replace("\"","\"\"")).append('"');}out.append("\r\n");}
}
