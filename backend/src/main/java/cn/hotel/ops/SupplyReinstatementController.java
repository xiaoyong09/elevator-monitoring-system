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

@RestController @RequestMapping("/api/properties/{propertyId}/supply-reinstatements")
class SupplyReinstatementController {
    private final Access access;private final JdbcTemplate db;private final CleaningWorkflow json;private final MaterialResponsibility responsibility;private final Idempotency idem;private final Journal journal;
    SupplyReinstatementController(Access a,JdbcTemplate d,CleaningWorkflow j,MaterialResponsibility r,Idempotency i,Journal log){access=a;db=d;json=j;responsibility=r;idem=i;journal=log;}
    record Request(@NotNull UUID reversalId,@NotNull @Min(1) @Max(1000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class)Integer quantity,
        @NotNull @Min(0) @Max(1000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class)Integer shortageQuantity,
        @NotBlank @Pattern(regexp="[a-f0-9]{64}")String sourceSha256,@NotBlank @Size(max=2000)String reason,@NotBlank @Size(max=2000)String evidence,
        @NotBlank @Size(max=200)String ledgerReference,@NotNull Boolean confirmedOriginalPlacement,
        @com.fasterxml.jackson.annotation.JsonInclude(com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL)UUID absorbedCountId){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class)Integer version,@NotBlank @Size(max=2000)String note,@NotNull Boolean confirmedTreatment){}
    private Access.Scope scope(UUID p){var s=access.scope(p);s.requireCatalogAdmin();return s;}
    private void actor(Access.Scope s,UUID expected){if(!s.actor().id().equals(expected))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请核对原请求");}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam UUID reversalId,@RequestParam(defaultValue="0")int page){var s=scope(propertyId);var original=reversal(s,reversalId);HistoryQueryController.validate(page,"");
        var rows=db.queryForList("SELECT x.*,u.display_name AS requester_name,a.display_name AS decider_name FROM cleaning_supply_reinstatements x JOIN app_users u ON u.id=x.requested_by LEFT JOIN app_users a ON a.id=x.decided_by WHERE x.tenant_id=? AND x.property_id=? AND x.reversal_id=? ORDER BY x.requested_at DESC,x.id DESC LIMIT 20 OFFSET ?",s.actor().tenantId(),propertyId,reversalId,page*20);
        for(var row:rows){row.put("source",json.read(row.remove("source_content").toString()));row.put("canDecide","REVIEW".equals(row.get("status"))&&independent(s,row));}
        return Map.of("records",rows,"total",db.queryForObject("SELECT count(*) FROM cleaning_supply_reinstatements WHERE reversal_id=?",Long.class,reversalId),"pageSize",20,"actorId",s.actor().id(),"reversalEffective",db.queryForObject("SELECT cleaning_supply_reversal_effective(?)",Long.class,original.get("id")));
    }
    @GetMapping("/source/{reversalId}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> source(@PathVariable UUID propertyId,@PathVariable UUID reversalId,@RequestParam(defaultValue="false")boolean linkCount){var s=scope(propertyId);reversal(s,reversalId);String content=capture(reversalId,linkCount);return Map.of("source",json.read(content),"sourceSha256",hash(content));}
    @PostMapping @Transactional
    Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Request r){var s=scope(propertyId);actor(s,expected);reversal(s,r.reversalId());return idem.execute(s,"SUPPLY_REINSTATEMENT_REQUEST",key,r,()->{
        var original=lock(s,r.reversalId());if(!Boolean.TRUE.equals(r.confirmedOriginalPlacement()))throw ApiException.invalid("须明确确认原冲正过量，恢复原真实补放，不是新增补送");
        String content=capture(r.reversalId(),r.absorbedCountId()!=null);if(!hash(content).equals(r.sourceSha256()))throw ApiException.conflict("原冲正、任务、库存或待补已变化，请重新预览");var source=json.read(content);ready(source,r.quantity(),r.shortageQuantity());
        if(r.absorbedCountId()!=null&&!r.absorbedCountId().toString().equals(((Map<?,?>)source.get("countBoundary")).get("id")))throw ApiException.conflict("须关联原库位最新且符合时间边界的实盘");
        if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_supply_reinstatements WHERE reversal_id=? AND status='REVIEW') OR EXISTS(SELECT 1 FROM cleaning_supply_placement_reversals WHERE receipt_line_id=? AND status='REVIEW')",Boolean.class,r.reversalId(),original.get("receipt_line_id")))throw ApiException.conflict("原行已有待处理冲正或恢复，请先核对");
        UUID id=UUID.randomUUID();db.update("INSERT INTO cleaning_supply_reinstatements(id,tenant_id,property_id,task_id,reversal_id,quantity,shortage_quantity,source_content,source_sha256,reason,evidence,ledger_reference,requested_by,absorbed_count_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,original.get("task_id"),r.reversalId(),r.quantity(),r.shortageQuantity(),content,hash(content),r.reason().trim(),r.evidence().trim(),r.ledgerReference().trim(),s.actor().id(),r.absorbedCountId());
        journal.record(s,id,"SUPPLY_REINSTATEMENT_REQUESTED",Map.of("reversalId",r.reversalId(),"quantity",r.quantity(),"reduceMissing",r.shortageQuantity(),"sourceSha256",hash(content)));return Map.of("id",id,"status","REVIEW","version",0);
    });}
    @PostMapping("/{id}/{action}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Decision r){var s=scope(propertyId);actor(s,expected);var first=row(s,id);authorize(s,first,action);return idem.execute(s,"SUPPLY_REINSTATEMENT_"+action+"_"+id,key,r,()->{
        var original=lock(s,(UUID)first.get("reversal_id"));var x=access.one("SELECT * FROM cleaning_supply_reinstatements WHERE id=? FOR UPDATE",id);authorize(s,x,action);if(!"REVIEW".equals(x.get("status"))||!Objects.equals(x.get("version"),r.version()))throw ApiException.conflict("原恢复已处理，请核对原结果");UUID movement=null;
        if("approve".equals(action)){
            if(!Boolean.TRUE.equals(r.confirmedTreatment()))throw ApiException.invalid("须确认原净补放、待补和实盘处理方式");
            String content=capture((UUID)x.get("reversal_id"),x.get("absorbed_count_id")!=null);if(!hash(content).equals(x.get("source_sha256")))throw ApiException.conflict("原冲正、任务、责任、库存、待补或实盘已变化，请退回重提");var source=json.read(content);ready(source,((Number)x.get("quantity")).intValue(),((Number)x.get("shortage_quantity")).intValue());
            if(x.get("absorbed_count_id")==null){UUID item=UUID.fromString(source.get("itemId").toString()),store=UUID.fromString(source.get("storeId").toString());
                if(db.update("UPDATE stock_balances SET quantity=quantity-?,version=version+1 WHERE item_id=? AND location_id=? AND quantity>=?",x.get("quantity"),item,store,x.get("quantity"))!=1)throw ApiException.conflict("原库位库存不足，本次未扣账");movement=UUID.randomUUID();
                db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,kind,quantity,reference_unit_price,note,actor_id,entered_quantity,entered_unit,conversion_factor) VALUES(?,?,?,?,?,'SUPPLY_REINSTATEMENT',?,?,?,?,?,?,1)",movement,s.actor().tenantId(),propertyId,item,store,x.get("quantity"),new BigDecimal(source.get("referencePrice").toString()),"原补物误记冲正过量恢复；非新补送；原冲正 "+x.get("reversal_id")+"；恢复单 "+id,s.actor().id(),x.get("quantity"),source.get("unit"));
                journal.record(s,movement,"STOCK_SUPPLY_REINSTATEMENT",Map.of("reinstatementId",id,"reversalId",x.get("reversal_id"),"quantity",x.get("quantity"),"notNewDelivery",true));
            }
        }
        String state=switch(action){case "approve"->"APPROVED";case "reject"->"REJECTED";case "cancel"->"CANCELLED";default->throw ApiException.invalid("未知恢复动作");};
        db.update("UPDATE cleaning_supply_reinstatements SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=?,movement_id=? WHERE id=?",state,s.actor().id(),r.note().trim(),movement,id);
        journal.record(s,id,"SUPPLY_REINSTATEMENT_"+state,Map.of("reversalId",x.get("reversal_id"),"quantity",x.get("quantity"),"reduceMissing",x.get("shortage_quantity"),"sourceSha256",x.get("source_sha256"),"movementId",Objects.toString(movement,"NONE"),"absorbedCountId",Objects.toString(x.get("absorbed_count_id"),"NONE"),"ledgerReference",x.get("ledger_reference"),"note",r.note().trim()));
        if("APPROVED".equals(state))json.bump((UUID)original.get("task_id"));return Map.of("id",id,"status",state,"version",1,"movementId",Objects.toString(movement,"NONE"));
    });}
    @GetMapping("/{id}/commands/{action}/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> receipt(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);authorize(s,row(s,id),action);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(s,"SUPPLY_REINSTATEMENT_"+action+"_"+id,key));}
    @GetMapping("/commands/request/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> requestReceipt(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(s,"SUPPLY_REINSTATEMENT_REQUEST",key));}
    @PostMapping("/{id}/commands/{action}/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> stopDecision(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);authorize(s,row(s,id),action);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.cancelOperation(s,"SUPPLY_REINSTATEMENT_"+action+"_"+id,key));}
    @PostMapping("/commands/request/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> stopRequest(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.cancelOperation(s,"SUPPLY_REINSTATEMENT_REQUEST",key));}
    private Map<String,Object> reversal(Access.Scope s,UUID id){var r=access.one("SELECT * FROM cleaning_supply_placement_reversals WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);if(!"APPROVED".equals(r.get("status")))throw ApiException.conflict("仅已批准原补物冲正可另立恢复");return r;}
    private Map<String,Object> row(Access.Scope s,UUID id){return access.one("SELECT * FROM cleaning_supply_reinstatements WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);}
    private Map<String,Object> lock(Access.Scope s,UUID id){var r=reversal(s,id);responsibility.supplyTask(s,(UUID)r.get("task_id"),true);var source=json.read(r.get("source_content").toString());UUID store=UUID.fromString(source.get("storeId").toString()),item=UUID.fromString(source.get("itemId").toString());
        access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),s.propertyId(),s.actor().id());scope(s.propertyId());
        db.queryForList("SELECT cart_id FROM material_cart_custodies WHERE cart_id=? FOR UPDATE",store);access.one("SELECT id FROM items WHERE id=? FOR SHARE",item);access.one("SELECT id FROM locations WHERE id=? FOR UPDATE",store);access.one("SELECT quantity FROM stock_balances WHERE item_id=? AND location_id=? FOR UPDATE",item,store);access.one("SELECT id FROM cleaning_supply_placement_reversals WHERE id=? FOR UPDATE",id);return r;}
    private boolean independent(Access.Scope s,Map<String,Object> row){var source=row.get("source") instanceof Map<?,?>?(Map<?,?>)row.get("source"):json.read(row.get("source_content").toString());var excluded=new HashSet<String>();excluded.add(row.get("requested_by").toString());for(String k:List.of("originalActorId","reversalRequesterId","reversalApproverId"))excluded.add(source.get(k).toString());for(String k:List.of("countBoundary","reversalCount"))if(source.get(k) instanceof Map<?,?> n){excluded.add(n.get("counterId").toString());excluded.add(n.get("approvedBy").toString());}return !excluded.contains(s.actor().id().toString());}
    private void authorize(Access.Scope s,Map<String,Object> row,String action){if(!Set.of("approve","reject","cancel").contains(action))throw ApiException.invalid("未知恢复动作");if(!"cancel".equals(action)&&!independent(s,row))throw ApiException.conflict("原补物记录、冲正申请/批准、本次申请及关联实盘参与人不能自审恢复");}
    private String capture(UUID id,boolean link){String source=db.queryForObject("SELECT cleaning_supply_reinstatement_source(?,?)",String.class,id,link);if(source==null)throw ApiException.conflict("原冲正或库存来源不完整");return source;}
    private void ready(Map<String,Object> s,int q,int missing){
        if("CANCELLED".equals(s.get("status"))||!Boolean.TRUE.equals(s.get("itemEnabled"))||!Boolean.TRUE.equals(s.get("storeEnabled")))throw ApiException.conflict("原任务已取消或物料/库位已停用");
        int residual=number(s,"reversalEffective"),residualMissing=number(s,"reversalMissing");if(q>residual||missing>q||missing>number(s,"remaining"))throw ApiException.conflict("恢复量超过原冲正余量或当前待补");
        if("SUPPLEMENT".equals(s.get("receiptKind"))){if(missing!=q)throw ApiException.invalid("原补送恢复必须减少同量原待补");}
        else{if(missing>residualMissing||q-missing>residual-residualMissing)throw ApiException.conflict("恢复待补和非缺货份额须分别在原冲正余量内");if(number(s,"reversalRestoreMissing")>0&&!Objects.equals(s.get("missingRevision"),s.get("reversalMissingRevision")))throw ApiException.conflict("原冲正恢复的缺货已被后续更正重定，须另核对原凭单，不能沿用旧缺货份额");if(number(s,"currentMissing")-missing+number(s,"effectiveInitialPlaced")+q>number(s,"approvedLimit"))throw ApiException.conflict("恢复后超出原批准补物范围");}
        if(Boolean.TRUE.equals(s.get("linkCount"))){if(!(s.get("countBoundary") instanceof Map<?,?> n)||n.get("countedAt")==null||Instant.parse(n.get("countedAt").toString()).isBefore(Instant.parse(s.get("stockBoundaryAt").toString())))throw ApiException.conflict("须关联最新且实际清点不早于原库存影响的实盘");}
        else{if(Boolean.TRUE.equals(s.get("countBlocked"))||s.get("reversalCount")!=null)throw ApiException.conflict("库存已由实盘重定，禁止重复扣库存；须关联最新实盘");if(BigDecimal.valueOf(q).compareTo(new BigDecimal(s.get("balance").toString()))>0)throw ApiException.conflict("原库位库存不足，本次不扣账");}
    }
    private int number(Map<String,Object> s,String key){return new BigDecimal(s.get(key).toString()).intValueExact();}
    private String hash(String s){return PhotoEvidenceStorage.hash(s.getBytes(java.nio.charset.StandardCharsets.UTF_8));}
}
