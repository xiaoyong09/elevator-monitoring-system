package cn.hotel.ops;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/material-omitted-reinstatements")
class MaterialOmittedReinstatementController {
    private final Access access;private final JdbcTemplate db;private final CleaningWorkflow json;private final MaterialResponsibility responsibility;private final Idempotency idem;private final Journal journal;
    MaterialOmittedReinstatementController(Access a,JdbcTemplate d,CleaningWorkflow c,MaterialResponsibility r,Idempotency i,Journal j){access=a;db=d;json=c;responsibility=r;idem=i;journal=j;}
    record Request(@NotNull UUID reversalId,@NotNull @Min(1) @Max(1000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class)Integer quantity,
        @NotBlank @Pattern(regexp="[a-f0-9]{64}")String sourceSha256,@NotBlank @Size(max=2000)String reason,@NotBlank @Size(max=2000)String evidence,
        @NotBlank @Size(max=200)String ledgerReference,@NotNull Boolean confirmedOriginalPlacement,
        @com.fasterxml.jackson.annotation.JsonInclude(com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL)UUID absorbedCountId){}
    record Decision(@Min(0)int version,@NotBlank @Size(max=2000)String note,@NotNull Boolean confirmedTreatment){}
    private Access.Scope scope(UUID property){var s=access.scope(property);s.requireCatalogAdmin();return s;}
    private void actor(Access.Scope s,UUID actor){if(!s.actor().id().equals(actor))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam UUID reversalId,@RequestParam(defaultValue="0")int page){var s=scope(propertyId);reversal(s,reversalId);if(page<0||page>10000)throw ApiException.invalid("请核对页码");
        var rows=db.queryForList("SELECT r.*,u.display_name AS requester_name,a.display_name AS decider_name FROM material_omitted_reinstatements r JOIN app_users u ON u.id=r.requested_by LEFT JOIN app_users a ON a.id=r.decided_by WHERE r.tenant_id=? AND r.property_id=? AND r.reversal_id=? ORDER BY r.requested_at DESC,r.id DESC LIMIT 20 OFFSET ?",s.actor().tenantId(),propertyId,reversalId,page*20);
        for(var row:rows){row.put("source",json.read(row.remove("source_content").toString()));row.put("canDecide",independent(s,row)&&"REVIEW".equals(row.get("status")));}
        return Map.of("records",rows,"total",db.queryForObject("SELECT count(*) FROM material_omitted_reinstatements WHERE reversal_id=?",Long.class,reversalId),"actorId",s.actor().id(),"pageSize",20,"reversalEffective",db.queryForObject("SELECT material_omitted_reversal_effective(?)",Long.class,reversalId));
    }
    @GetMapping("/source/{reversalId}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> source(@PathVariable UUID propertyId,@PathVariable UUID reversalId,@RequestParam(defaultValue="false")boolean linkCount){var s=scope(propertyId);reversal(s,reversalId);String source=capture(reversalId,linkCount);return Map.of("source",json.read(source),"sourceSha256",hash(source));}
    @PostMapping @Transactional
    Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Request r){var s=scope(propertyId);actor(s,expected);reversal(s,r.reversalId());return idem.execute(s,"MATERIAL_OMITTED_REINSTATEMENT_REQUEST",key,r,()->{
        lock(s,r.reversalId());if(!Boolean.TRUE.equals(r.confirmedOriginalPlacement()))throw ApiException.invalid("请明确确认原纠正多冲回，恢复原真实补放并减少同量待补；不是新补送");
        String source=capture(r.reversalId(),r.absorbedCountId()!=null);if(!hash(source).equals(r.sourceSha256()))throw ApiException.conflict("原入账、库存、待补量或实盘已变化，请重新预览");var parsed=json.read(source);ready(parsed,r.quantity());
        if(r.absorbedCountId()!=null&&!r.absorbedCountId().toString().equals(((Map<?,?>)parsed.get("countBoundary")).get("id")))throw ApiException.conflict("须明确关联原库位最新后续已批准实盘");
        if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM material_omitted_reinstatements x JOIN material_omitted_reversals previous ON previous.id=x.reversal_id WHERE previous.posting_id=? AND x.status='REVIEW') OR EXISTS(SELECT 1 FROM material_omitted_reversals WHERE posting_id=? AND status='REVIEW')",Boolean.class,reversal(s,r.reversalId()).get("posting_id"),reversal(s,r.reversalId()).get("posting_id")))throw ApiException.conflict("原入账已有待处理纠正，请核对原申请");
        UUID id=UUID.randomUUID();db.update("INSERT INTO material_omitted_reinstatements(id,tenant_id,property_id,reversal_id,quantity,source_content,source_sha256,reason,evidence,ledger_reference,requested_by,absorbed_count_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,r.reversalId(),r.quantity(),source,hash(source),r.reason().trim(),r.evidence().trim(),r.ledgerReference().trim(),s.actor().id(),r.absorbedCountId());
        journal.record(s,id,"MATERIAL_OMITTED_REINSTATEMENT_REQUESTED",Map.of("reversalId",r.reversalId(),"quantity",r.quantity(),"sourceSha256",hash(source),"absorbedCountId",Objects.toString(r.absorbedCountId(),"NONE")));return Map.of("id",id,"status","REVIEW","version",0);
    });}
    @PostMapping("/{id}/{action}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Decision r){var s=scope(propertyId);actor(s,expected);var first=row(s,id);authorize(s,first,action);return idem.execute(s,"MATERIAL_OMITTED_REINSTATEMENT_"+action+"_"+id,key,r,()->{
        var p=lock(s,(UUID)first.get("reversal_id"));var c=access.one("SELECT * FROM material_omitted_reinstatements WHERE id=? FOR UPDATE",id);authorize(s,c,action);if(!"REVIEW".equals(c.get("status"))||!Objects.equals(c.get("version"),r.version()))throw ApiException.conflict("原纠正已处理，请刷新原结果");UUID movement=null;
        if("approve".equals(action)){
            if(!Boolean.TRUE.equals(r.confirmedTreatment()))throw ApiException.invalid("请确认恢复原净补放、减少待补及原实盘处理方式");String current=capture((UUID)c.get("reversal_id"),c.get("absorbed_count_id")!=null);if(!hash(current).equals(c.get("source_sha256")))throw ApiException.conflict("原入账、任务、库存或实盘已变化，请退回后重新核对");var source=json.read(current);ready(source,((Number)c.get("quantity")).intValue());
            if(c.get("absorbed_count_id")==null){
                UUID item=UUID.fromString(source.get("itemId").toString()),store=UUID.fromString(source.get("storeId").toString());
                if(db.update("UPDATE stock_balances SET quantity=quantity-?,version=version+1 WHERE item_id=? AND location_id=? AND quantity>=?",c.get("quantity"),item,store,c.get("quantity"))!=1)throw ApiException.conflict("原库位库存不足，本次没有恢复入账");movement=UUID.randomUUID();
                db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,kind,quantity,reference_unit_price,note,actor_id,entered_quantity,entered_unit,conversion_factor) VALUES(?,?,?,?,?,'OMITTED_REINSTATEMENT',?,?,?,?,?,?,1)",movement,s.actor().tenantId(),propertyId,item,store,c.get("quantity"),new BigDecimal(source.get("referencePrice").toString()),"已批准漏记纠正的误纠正恢复；非新补送；原纠正 "+c.get("reversal_id")+"；纠正单 "+id,s.actor().id(),c.get("quantity"),source.get("unit"));
                journal.record(s,movement,"STOCK_OMITTED_REINSTATEMENT",Map.of("reinstatementId",id,"reversalId",c.get("reversal_id"),"quantity",c.get("quantity"),"notNewDelivery",true));
            }
        }
        String status=switch(action){case "approve"->"APPROVED";case "reject"->"REJECTED";case "cancel"->"CANCELLED";default->throw ApiException.invalid("未知纠正动作");};
        db.update("UPDATE material_omitted_reinstatements SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=?,movement_id=? WHERE id=?",status,s.actor().id(),r.note().trim(),movement,id);
        journal.record(s,id,"MATERIAL_OMITTED_REINSTATEMENT_"+status,Map.of("reversalId",c.get("reversal_id"),"quantity",c.get("quantity"),"reduceMissing",c.get("quantity"),"sourceSha256",c.get("source_sha256"),"movementId",Objects.toString(movement,"NONE"),"absorbedCountId",Objects.toString(c.get("absorbed_count_id"),"NONE"),"ledgerReference",c.get("ledger_reference"),"note",r.note().trim()));
        if("APPROVED".equals(status))json.bump((UUID)p.get("task_id"));return Map.of("id",id,"status",status,"version",1,"movementId",Objects.toString(movement,"NONE"));
    });}
    @GetMapping("/{id}/commands/{action}/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> receipt(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);authorize(s,row(s,id),action);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(s,"MATERIAL_OMITTED_REINSTATEMENT_"+action+"_"+id,key));}
    private Map<String,Object> reversal(Access.Scope s,UUID id){var p=access.one("SELECT * FROM material_omitted_reversals WHERE id=? AND tenant_id=? AND property_id=?",id,s.actor().tenantId(),s.propertyId());if(!"APPROVED".equals(p.get("status")))throw ApiException.conflict("仅已批准漏记纠正可另立误纠正恢复");return p;}
    private Map<String,Object> row(Access.Scope s,UUID id){return access.one("SELECT * FROM material_omitted_reinstatements WHERE id=? AND tenant_id=? AND property_id=?",id,s.actor().tenantId(),s.propertyId());}
    private boolean independent(Access.Scope s,Map<String,Object> p){var source=p.get("source") instanceof Map<?,?>?(Map<?,?>)p.get("source"):json.read(p.get("source_content").toString());var excluded=new HashSet<>(List.of(p.get("requested_by").toString()));for(String key:List.of("originalRequesterId","originalApproverId","caseRequesterId","caseVerifierId","originalActorId","reversalRequesterId","reversalApproverId"))excluded.add(source.get(key).toString());for(String side:List.of("countBoundary","reversalCount","postingCount")){if(source.get(side) instanceof Map<?,?> count){excluded.add(count.get("counterId").toString());excluded.add(count.get("approvedBy").toString());}}return !excluded.contains(s.actor().id().toString());}
    private void authorize(Access.Scope s,Map<String,Object> p,String action){if(!Set.of("approve","reject","cancel").contains(action))throw ApiException.invalid("未知纠正动作");if(!"cancel".equals(action)&&!independent(s,p))throw ApiException.conflict("原事实、原入账、原纠正、本次申请及各关联实盘参与人不能自审恢复");}
    private String capture(UUID id,boolean linked){String source=db.queryForObject("SELECT material_omitted_reinstatement_source(?,?)",String.class,id,linked);if(source==null)throw ApiException.conflict("原已入账漏记来源不完整");return source;}
    private void ready(Map<String,Object> s,int q){if("CANCELLED".equals(s.get("taskStatus")))throw ApiException.conflict("原任务已取消，请另核对账实差异");if(!Boolean.TRUE.equals(s.get("itemEnabled"))||!Boolean.TRUE.equals(s.get("storeEnabled")))throw ApiException.conflict("原物料或库位已停用");if(q>new BigDecimal(s.get("reversalEffective").toString()).intValueExact())throw ApiException.conflict("恢复数量超过原纠正尚未恢复的数量");if(q>new BigDecimal(s.get("remaining").toString()).intValueExact())throw ApiException.conflict("当前待补不足，可能已另记实际补送，须先核对原清单");if(!Boolean.TRUE.equals(s.get("linkCount"))&&BigDecimal.valueOf(q).compareTo(new BigDecimal(s.get("balance").toString()))>0)throw ApiException.conflict("原库位库存不足，本次不扣账");if(Boolean.TRUE.equals(s.get("linkCount"))){if(!(s.get("countBoundary") instanceof Map<?,?> count)||count.get("countedAt")==null||Instant.parse(count.get("countedAt").toString()).isBefore(Instant.parse(s.get("stockBoundaryAt").toString())))throw ApiException.conflict("请关联符合原扣账或实盘吸收时间边界的最新已批准实盘");}else if(Boolean.TRUE.equals(s.get("countBlocked")))throw ApiException.conflict("原纠正已由实盘重定，禁止重复扣库存；请明确关联最新实盘");}
    private Map<String,Object> lock(Access.Scope s,UUID id){var r=reversal(s,id);var p=access.one("SELECT * FROM material_omitted_postings WHERE id=?",r.get("posting_id"));var source=json.read(p.get("source_content").toString());UUID item=UUID.fromString(source.get("itemId").toString()),store=UUID.fromString(source.get("storeId").toString());responsibility.supplyTask(s,(UUID)p.get("task_id"),true);db.queryForList("SELECT cart_id FROM material_cart_custodies WHERE cart_id=? FOR UPDATE",store);access.one("SELECT id FROM items WHERE id=? FOR SHARE",item);access.one("SELECT id FROM locations WHERE id=? FOR UPDATE",store);access.one("SELECT quantity FROM stock_balances WHERE item_id=? AND location_id=? FOR UPDATE",item,store);access.one("SELECT id FROM material_omitted_postings WHERE id=? FOR UPDATE",p.get("id"));access.one("SELECT id FROM material_omitted_reversals WHERE id=? FOR UPDATE",id);return p;}
    private String hash(String source){return PhotoEvidenceStorage.hash(source.getBytes(java.nio.charset.StandardCharsets.UTF_8));}
}
