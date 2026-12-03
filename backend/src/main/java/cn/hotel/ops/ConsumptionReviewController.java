package cn.hotel.ops;

import java.time.LocalDate;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/consumption-reviews")
class ConsumptionReviewController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ConsumptionReviewService service;
    ConsumptionReviewController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ConsumptionReviewService service){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.service=service;}
    record Request(@NotNull LocalDate start,@NotNull LocalDate end,@NotBlank @Size(max=2000) String scopeDescription,
        @NotBlank @Size(max=1000) String sourceReference,@NotBlank @Size(max=2000) String note,
        @NotBlank @Pattern(regexp="[a-f0-9]{64}") String expectedSourceSha256,@NotNull Boolean reconciled,@NotNull Boolean confirmedZero){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotBlank @Size(max=2000) String note){}
    @GetMapping("/preview") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> preview(@PathVariable UUID propertyId,@RequestParam LocalDate start,@RequestParam LocalDate end){
        var s=scope(propertyId);var range=service.range(start,end);var capture=service.capture(s.actor().tenantId(),propertyId,range.start(),range.end());
        return Map.of("start",range.start(),"end",range.end(),"sourceSha256",capture.hash(),"sourceCount",capture.count(),"tooLarge",capture.tooLarge(),"metricVersion",ConsumptionReviewService.VERSION,"records",first(capture.content(),0,20),"hasMore",capture.count()>20);
    }
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(required=false) LocalDate start,@RequestParam(required=false) LocalDate end,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=scope(propertyId);var range=service.range(start,end);page(offset,limit);
        var rows=db.queryForList("SELECT r.*,u.display_name AS requester_name,a.display_name AS decider_name,v.display_name AS voider_name FROM consumption_period_reviews r JOIN app_users u ON u.id=r.requested_by LEFT JOIN app_users a ON a.id=r.decided_by LEFT JOIN app_users v ON v.id=r.voided_by WHERE r.tenant_id=? AND r.property_id=? AND r.start_date=? AND r.end_date=? ORDER BY r.requested_at DESC,r.id LIMIT ? OFFSET ?",s.actor().tenantId(),propertyId,range.start(),range.end(),limit+1,offset);
        for(var row:rows){row.put("canDecide",s.catalogAdmin()&&!s.actor().id().equals(row.get("requested_by"))&&!service.sourceActor(row,s.actor().id()));row.remove("source_content");}
        return Map.of("records",rows.size()>limit?rows.subList(0,limit):rows,"hasMore",rows.size()>limit,"actorId",s.actor().id(),"summary",service.summary(s.actor().tenantId(),propertyId,range.start(),range.end()));
    }
    @GetMapping("/{id}/sources") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> sources(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=scope(propertyId);page(offset,limit);var record=access.one("SELECT * FROM consumption_period_reviews WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);
        return Map.of("records",first(record.get("source_content").toString(),offset,limit),"hasMore",offset+limit<((Number)record.get("source_count")).intValue(),"sourceSha256",record.get("source_sha256"),"sourceCount",record.get("source_count"),"metricVersion",ConsumptionReviewService.VERSION);
    }
    @PostMapping @Transactional
    Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=live(propertyId);var range=service.range(input.start(),input.end());
        return idem.execute(s,"CONSUMPTION_REVIEW_REQUEST",key,input,()->{
            serialize(s,range);
            if(!Boolean.TRUE.equals(input.reconciled()))throw ApiException.invalid("请先核对声明范围内原领用/退回凭证，补齐遗漏后再提交");
            var capture=service.capture(s.actor().tenantId(),propertyId,range.start(),range.end());
            if(capture.tooLarge())throw ApiException.conflict("期间耗用超过2000笔，请缩小范围；不保存截断清单");
            if(!input.expectedSourceSha256().equals(capture.hash()))throw ApiException.conflict("预览后源耗用清单已变化，请刷新预览重新核对");
            if(capture.count()==0&&!Boolean.TRUE.equals(input.confirmedZero()))throw ApiException.invalid("无登记耗用须明确核对零耗用原凭证，不能把未登记当零");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM consumption_period_reviews WHERE tenant_id=? AND property_id=? AND start_date=? AND end_date=? AND status IN ('REVIEW','APPROVED'))",Boolean.class,s.actor().tenantId(),propertyId,range.start(),range.end())))throw ApiException.conflict("相同期间已有待核对或已通过记录，请先处理或独立作废后重新核对");
            UUID id=UUID.randomUUID();db.update("INSERT INTO consumption_period_reviews(id,tenant_id,property_id,start_date,end_date,scope_description,source_reference,request_note,source_content,source_sha256,source_count,confirmed_zero,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,range.start(),range.end(),input.scopeDescription().trim(),input.sourceReference().trim(),input.note().trim(),capture.content(),capture.hash(),capture.count(),input.confirmedZero(),s.actor().id());
            journal.record(s,id,"CONSUMPTION_REVIEW_REQUESTED",Map.of("start",range.start(),"end",range.end(),"sourceSha256",capture.hash(),"sourceCount",capture.count(),"scopeDescription",input.scopeDescription().trim(),"sourceReference",input.sourceReference().trim(),"note",input.note().trim(),"confirmedZero",input.confirmedZero(),"metricVersion",ConsumptionReviewService.VERSION));return result(id,0,"REVIEW");
        });
    }
    @PostMapping("/{id}/{action:approve|reject|cancel|void}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);if(!action.equals("cancel"))s.requireCatalogAdmin();
        return idem.execute(s,"CONSUMPTION_REVIEW_"+action+"_"+id,key,input,()->{
            var initial=access.one("SELECT * FROM consumption_period_reviews WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);
            var range=new ConsumptionReviewService.Range(((java.sql.Date)initial.get("start_date")).toLocalDate(),((java.sql.Date)initial.get("end_date")).toLocalDate());serialize(s,range);
            var record=access.one("SELECT * FROM consumption_period_reviews WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
            if(((Number)record.get("version")).intValue()!=input.version())throw ApiException.conflict("核对状态已变化，请刷新确认");
            String status;
            if(action.equals("void")){
                independent(s,record);if(!"APPROVED".equals(record.get("status")))throw ApiException.conflict("仅已通过核对可独立作废");status="VOID";
                db.update("UPDATE consumption_period_reviews SET status='VOID',version=2,voided_by=?,voided_at=now(),void_note=? WHERE id=?",s.actor().id(),input.note().trim(),id);
            }else{
                if(!"REVIEW".equals(record.get("status")))throw ApiException.conflict("原核对已处理，不可覆盖结论");
                if(action.equals("cancel")){if(!s.actor().id().equals(record.get("requested_by")))throw ApiException.forbidden();status="CANCELLED";}
                else{independent(s,record);status=action.equals("approve")?"APPROVED":"REJECTED";}
                if(action.equals("approve")){var current=service.capture(s.actor().tenantId(),propertyId,range.start(),range.end());if(current.tooLarge()||!current.hash().equals(record.get("source_sha256")))throw ApiException.conflict("保存后源耗用已变化，不能批准旧清单；请取消或记录未通过后重新核对");}
                db.update("UPDATE consumption_period_reviews SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=? WHERE id=?",status,s.actor().id(),input.note().trim(),id);
            }
            journal.record(s,id,"CONSUMPTION_REVIEW_"+status,Map.of("start",range.start(),"end",range.end(),"sourceSha256",record.get("source_sha256"),"sourceCount",record.get("source_count"),"version",input.version()+1,"note",input.note().trim(),"metricVersion",ConsumptionReviewService.VERSION));return result(id,input.version()+1,status);
        });
    }
    private void independent(Access.Scope s,Map<String,Object> r){if(s.actor().id().equals(r.get("requested_by"))||service.sourceActor(r,s.actor().id()))throw ApiException.conflict("核对申请人及所含耗用登记人不能自审或自行作废，请其他店长/HQ独立核对");}
    private Access.Scope scope(UUID p){var s=access.scope(p);s.requireStock();return s;}
    private Access.Scope live(UUID p){var s=scope(p);access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());return scope(p);}
    private void serialize(Access.Scope s,ConsumptionReviewService.Range range){db.queryForList("SELECT pg_advisory_xact_lock(hashtextextended(?,0))",s.actor().tenantId()+"/"+s.propertyId()+"/consumption/"+range.start()+"/"+range.end());}
    private List<com.fasterxml.jackson.databind.JsonNode> first(String content,int offset,int limit){var array=service.decode(content);var result=new ArrayList<com.fasterxml.jackson.databind.JsonNode>();for(int i=Math.min(offset,array.size());i<Math.min(offset+limit,array.size());i++)result.add(array.get(i));return result;}
    private void page(int offset,int limit){if(offset<0||offset>2000||limit<1||limit>100)throw ApiException.invalid("每页1至100条，起点0至2000");}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
}
