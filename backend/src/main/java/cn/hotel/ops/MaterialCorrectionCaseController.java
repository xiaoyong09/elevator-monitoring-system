package cn.hotel.ops;

import java.math.BigDecimal;
import java.time.*;
import java.sql.Timestamp;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

/** Evidence workflow while the hotel's existing stock ledger remains authoritative. */
@RestController
@RequestMapping("/api/properties/{propertyId}/material-correction-cases")
class MaterialCorrectionCaseController {
    private final Access access;private final JdbcTemplate db;private final CleaningWorkflow json;private final MaterialResponsibility responsibility;private final Idempotency idem;private final Journal journal;
    MaterialCorrectionCaseController(Access a,JdbcTemplate d,CleaningWorkflow c,MaterialResponsibility r,Idempotency i,Journal j){access=a;db=d;json=c;responsibility=r;idem=i;journal=j;}
    record Request(@NotBlank String kind,@NotNull UUID sourceId,@NotBlank @Pattern(regexp="[a-f0-9]{64}")String sourceSha256,@NotNull @DecimalMin("0.001") @DecimalMax("1000") @Digits(integer=12,fraction=3)BigDecimal quantity,@NotNull Instant actualAt,@NotBlank @Size(max=2000)String reason,@NotBlank @Size(max=2000)String evidence,@NotNull Boolean confirmedShadowOnly){}
    record Decision(@Min(0)int version,@NotBlank @Size(max=2000)String note,@Size(max=200)String mainLedgerReference){}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(defaultValue="0")int page){var s=scope(propertyId);if(page<0||page>10000)throw ApiException.invalid("请核对页码");String where=" WHERE c.tenant_id=? AND c.property_id=? AND (? OR c.requested_by=?)";var rows=db.queryForList("SELECT c.*,u.display_name AS requester_name,r.display_name AS decider_name FROM material_correction_cases c JOIN app_users u ON u.id=c.requested_by LEFT JOIN app_users r ON r.id=c.decided_by"+where+" ORDER BY c.requested_at DESC,c.id DESC LIMIT 20 OFFSET ?",s.actor().tenantId(),propertyId,s.catalogAdmin(),s.actor().id(),page*20);for(var row:rows){row.put("source",json.read(row.get("source_content").toString()));row.remove("source_content");}return Map.of("records",rows,"total",db.queryForObject("SELECT count(*) FROM material_correction_cases c"+where,Long.class,s.actor().tenantId(),propertyId,s.catalogAdmin(),s.actor().id()),"postingMode","SHADOW_ONLY","canReview",s.catalogAdmin(),"actorId",s.actor().id());}
    @GetMapping("/return-sources") @Transactional(readOnly=true)
    Map<String,Object> returnSources(@PathVariable UUID propertyId,@RequestParam(defaultValue="0")int page){var s=scope(propertyId);s.requireStock();if(page<0||page>10000)throw ApiException.invalid("请核对页码");return Map.of("records",db.queryForList("SELECT m.id,m.quantity,m.created_at,i.name AS item_name,i.unit,a.name AS from_name,b.name AS to_name FROM stock_movements m JOIN items i ON i.id=m.item_id JOIN locations a ON a.id=m.from_location_id JOIN locations b ON b.id=m.to_location_id WHERE m.tenant_id=? AND m.property_id=? AND m.kind='RETURN' ORDER BY m.created_at DESC,m.id DESC LIMIT 20 OFFSET ?",s.actor().tenantId(),propertyId,page*20),"total",db.queryForObject("SELECT count(*) FROM stock_movements WHERE tenant_id=? AND property_id=? AND kind='RETURN'",Long.class,s.actor().tenantId(),propertyId));}
    @GetMapping("/source/{kind}/{sourceId}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> source(@PathVariable UUID propertyId,@PathVariable String kind,@PathVariable UUID sourceId){var s=scope(propertyId);String content=capture(s,kind,sourceId,false);return Map.of("source",json.read(content),"sourceSha256",hash(content));}
    @PostMapping @Transactional
    Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Request r){var s=scope(propertyId);capture(s,r.kind(),r.sourceId(),false);return idem.execute(s,"MATERIAL_CASE_REQUEST",key,r,()->{
        if(!Boolean.TRUE.equals(r.confirmedShadowOnly()))throw ApiException.invalid("请确认本单仅核对事实，不自动回写库存；酒店现有主账继续保留");
        Instant now=Instant.now();if(r.actualAt().isAfter(now)||r.actualAt().isBefore(now.minus(Duration.ofDays(366))))throw ApiException.invalid("实际时间须为过去一年内，不用登记时间伪造实际发生时间");
        String content=capture(s,r.kind(),r.sourceId(),true);if(!hash(content).equals(r.sourceSha256()))throw ApiException.conflict("原来源已变化，请重新核对后申请");var source=json.read(content);
        if("RETURN_FACT".equals(r.kind())&&r.quantity().add(new BigDecimal(source.get("priorVerifiedQuantity").toString())).compareTo(new BigDecimal(source.get("originalQuantity").toString()))>0)throw ApiException.invalid("多记退库纠错不能超过原退库量");
        if("OMITTED_PLACEMENT".equals(r.kind())&&r.quantity().stripTrailingZeros().scale()>0)throw ApiException.invalid("客用品漏记补录须为整件数量");
        if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM material_correction_cases WHERE property_id=? AND kind=? AND source_id=? AND status='REVIEW')",Boolean.class,propertyId,r.kind(),r.sourceId()))throw ApiException.conflict("原来源已有待核对事实单");
        UUID id=UUID.randomUUID();db.update("INSERT INTO material_correction_cases(id,tenant_id,property_id,kind,source_id,quantity,actual_at,source_content,source_sha256,reason,evidence,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,r.kind(),r.sourceId(),r.quantity(),Timestamp.from(r.actualAt()),content,hash(content),r.reason().trim(),r.evidence().trim(),s.actor().id());journal.record(s,id,"MATERIAL_CORRECTION_CASE_REQUESTED",Map.of("kind",r.kind(),"sourceId",r.sourceId(),"quantity",r.quantity(),"actualAt",r.actualAt(),"sourceSha256",hash(content),"postingMode","SHADOW_ONLY"));return Map.of("id",id,"status","REVIEW","version",0,"postingMode","SHADOW_ONLY");
    });}
    @PostMapping("/{id}/{action}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Decision r){var s=scope(propertyId);var first=row(s,id);authorize(s,first,action);return idem.execute(s,"MATERIAL_CASE_"+action+"_"+id,key,r,()->{
        var c=access.one("SELECT * FROM material_correction_cases WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);authorize(s,c,action);if(!"REVIEW".equals(c.get("status"))||!Objects.equals(c.get("version"),r.version()))throw ApiException.conflict("事实单已处理，请刷新");
        if("verify".equals(action)){
            if(r.mainLedgerReference()==null||r.mainLedgerReference().isBlank())throw ApiException.invalid("请填写酒店现有主账的核对/待处理凭单编号，不表示已完成过账");
            if(!hash(capture(s,c.get("kind").toString(),(UUID)c.get("source_id"),true)).equals(c.get("source_sha256")))throw ApiException.conflict("原事实来源已变化，请退回后重提");
        }
        String status=switch(action){case "verify"->"VERIFIED";case "reject"->"REJECTED";case "cancel"->"CANCELLED";default->throw ApiException.invalid("未知事实核对动作");};
        db.update("UPDATE material_correction_cases SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=?,main_ledger_reference=? WHERE id=?",status,s.actor().id(),r.note().trim(),r.mainLedgerReference(),id);journal.record(s,id,"MATERIAL_CORRECTION_CASE_"+status,Map.of("sourceSha256",c.get("source_sha256"),"note",r.note().trim(),"mainLedgerReference",Objects.toString(r.mainLedgerReference(),"NONE"),"postingMode","SHADOW_ONLY","stockPosted",false));return Map.of("id",id,"status",status,"version",1,"postingMode","SHADOW_ONLY","stockPosted",false);
    });}
    private Access.Scope scope(UUID property){var s=access.scope(property);if(!Set.of("STAFF","SUPERVISOR","MANAGER","HQ","STOREKEEPER").contains(s.role()))throw ApiException.forbidden();return s;}
    private String capture(Access.Scope s,String kind,UUID id,boolean lock){
        var source=new LinkedHashMap<String,Object>();source.put("kind",kind);source.put("sourceId",id);source.put("propertyId",s.propertyId());source.put("postingMode","SHADOW_ONLY");
        if("RETURN_FACT".equals(kind)){
            s.requireStock();var m=access.one("SELECT m.id,m.item_id,m.from_location_id,m.to_location_id,m.quantity,m.actor_id,m.created_at,m.source_movement_id,i.name AS item_name,i.unit FROM stock_movements m JOIN items i ON i.id=m.item_id WHERE m.tenant_id=? AND m.property_id=? AND m.id=? AND m.kind='RETURN'"+(lock?" FOR SHARE OF m":""),s.actor().tenantId(),s.propertyId(),id);
            source.put("originalQuantity",m.get("quantity"));source.put("priorVerifiedQuantity",db.queryForObject("SELECT COALESCE(sum(quantity),0) FROM material_correction_cases WHERE property_id=? AND kind='RETURN_FACT' AND source_id=? AND status='VERIFIED'",BigDecimal.class,s.propertyId(),id));source.put("originalActorId",m.get("actor_id"));source.put("original",m);source.put("itemName",m.get("item_name"));
        }else if("OMITTED_PLACEMENT".equals(kind)){
            var p=access.one("SELECT id,task_id,item_id,item_name,unit,suggested_quantity FROM cleaning_supply_items WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);var t=responsibility.supplyTask(s,(UUID)p.get("task_id"),lock);if(!s.catalogAdmin()&&!s.actor().id().equals(responsibility.responsible(t)))throw ApiException.forbidden();
            var initial=db.queryForList("SELECT actor_id FROM cleaning_supply_receipts WHERE task_id=? AND kind='INITIAL'",t.get("id"));if(initial.isEmpty())throw ApiException.conflict("请先核对原首次补物记录，再登记漏记事实");source.put("originalActorId",initial.getFirst().get("actor_id"));source.put("taskVersion",t.get("version"));source.put("taskId",t.get("id"));source.put("itemName",p.get("item_name"));source.put("plan",p);source.put("remaining",responsibility.outstanding((UUID)t.get("id")));
        }else throw ApiException.invalid("未知物资事实纠错类型");return json.write(source);
    }
    private Map<String,Object> row(Access.Scope s,UUID id){var c=access.one("SELECT * FROM material_correction_cases WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);if(!s.catalogAdmin()&&!s.actor().id().equals(c.get("requested_by")))throw ApiException.missing();return c;}
    private void authorize(Access.Scope s,Map<String,Object> c,String action){if(!Set.of("verify","reject","cancel").contains(action))throw ApiException.invalid("未知事实核对动作");if("cancel".equals(action)){if(!s.catalogAdmin()&&!s.actor().id().equals(c.get("requested_by")))throw ApiException.forbidden();}else {s.requireCatalogAdmin();var source=json.read(c.get("source_content").toString());if(s.actor().id().equals(c.get("requested_by"))||s.actor().id().toString().equals(Objects.toString(source.get("originalActorId"),"")))throw ApiException.conflict("申请人和原记录人不能独立核对自己的事实纠错");}}
    private String hash(String value){return PhotoEvidenceStorage.hash(value.getBytes(java.nio.charset.StandardCharsets.UTF_8));}
}
