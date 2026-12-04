package cn.hotel.ops;

import java.math.BigDecimal;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/material-omitted-postings")
class MaterialOmittedPostingController {
    private final Access access;private final JdbcTemplate db;private final CleaningWorkflow json;private final MaterialResponsibility responsibility;private final Idempotency idem;private final Journal journal;
    MaterialOmittedPostingController(Access a,JdbcTemplate d,CleaningWorkflow c,MaterialResponsibility r,Idempotency i,Journal j){access=a;db=d;json=c;responsibility=r;idem=i;journal=j;}
    record Request(@NotNull UUID caseId,@NotBlank @Pattern(regexp="[a-f0-9]{64}")String sourceSha256,@NotBlank @Size(max=2000)String reason,@NotBlank @Size(max=200)String ledgerReference,@NotNull Boolean confirmedNotPreviouslyPosted){}
    record Decision(@Min(0)int version,@NotBlank @Size(max=2000)String note,@NotNull Boolean confirmedOriginalShortage){}
    private Access.Scope scope(UUID property){var s=access.scope(property);s.requireCatalogAdmin();return s;}
    private void actor(Access.Scope s,UUID actor){if(!s.actor().id().equals(actor))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam UUID caseId,@RequestParam(defaultValue="0")int page){var s=scope(propertyId);caseRow(s,caseId);if(page<0||page>10000)throw ApiException.invalid("请核对页码");
        var rows=db.queryForList("SELECT p.*,material_omitted_effective(p.id) AS effective_quantity,u.display_name AS requester_name,a.display_name AS decider_name FROM material_omitted_postings p JOIN app_users u ON u.id=p.requested_by LEFT JOIN app_users a ON a.id=p.decided_by WHERE p.tenant_id=? AND p.property_id=? AND p.case_id=? ORDER BY p.requested_at DESC,p.id DESC LIMIT 20 OFFSET ?",s.actor().tenantId(),propertyId,caseId,page*20);
        for(var row:rows){row.put("source",json.read(row.remove("source_content").toString()));row.put("canDecide",independent(s,row)&&"REVIEW".equals(row.get("status")));}
        return Map.of("records",rows,"total",db.queryForObject("SELECT count(*) FROM material_omitted_postings WHERE case_id=?",Long.class,caseId),"actorId",s.actor().id(),"pageSize",20);
    }
    @GetMapping("/source/{caseId}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> source(@PathVariable UUID propertyId,@PathVariable UUID caseId){var s=scope(propertyId);caseRow(s,caseId);String source=capture(caseId);return Map.of("source",json.read(source),"sourceSha256",hash(source));}
    @PostMapping @Transactional
    Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Request r){var s=scope(propertyId);actor(s,expected);caseRow(s,r.caseId());return idem.execute(s,"MATERIAL_OMITTED_REQUEST",key,r,()->{
        lock(s,r.caseId());if(!Boolean.TRUE.equals(r.confirmedNotPreviouslyPosted()))throw ApiException.invalid("请确认是已实际发生的漏记、未另记补送或扣账，并核对本次将扣原库位库存及减少原待补量");
        String source=capture(r.caseId());if(!hash(source).equals(r.sourceSha256()))throw ApiException.conflict("原事实、任务、库存或待补量已变化，请重新预览");var parsed=json.read(source);ready(parsed);
        if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM material_omitted_postings WHERE case_id=? AND status IN ('REVIEW','POSTED'))",Boolean.class,r.caseId()))throw ApiException.conflict("原漏记事实已有待处理或已入账申请，请先核对原结果");
        UUID id=UUID.randomUUID();db.update("INSERT INTO material_omitted_postings(id,tenant_id,property_id,case_id,plan_item_id,task_id,quantity,source_content,source_sha256,reason,ledger_reference,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,r.caseId(),UUID.fromString(parsed.get("planItemId").toString()),UUID.fromString(parsed.get("taskId").toString()),new BigDecimal(parsed.get("quantity").toString()).intValueExact(),source,hash(source),r.reason().trim(),r.ledgerReference().trim(),s.actor().id());
        journal.record(s,id,"MATERIAL_OMITTED_REQUESTED",Map.of("caseId",r.caseId(),"sourceSha256",hash(source),"ledgerReference",r.ledgerReference().trim()));return Map.of("id",id,"status","REVIEW","version",0);
    });}
    @PostMapping("/{id}/{action}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Decision r){var s=scope(propertyId);actor(s,expected);var first=row(s,id);authorize(s,first,action);return idem.execute(s,"MATERIAL_OMITTED_"+action+"_"+id,key,r,()->{
        lock(s,(UUID)first.get("case_id"));var p=access.one("SELECT * FROM material_omitted_postings WHERE id=? FOR UPDATE",id);authorize(s,p,action);if(!"REVIEW".equals(p.get("status"))||!Objects.equals(p.get("version"),r.version()))throw ApiException.conflict("原漏记入账已处理，请刷新核对原结果");UUID movement=null;
        if("approve".equals(action)){
            if(!Boolean.TRUE.equals(r.confirmedOriginalShortage()))throw ApiException.invalid("请确认原缺货余量、实际漏记及未重复扣账");String current=capture((UUID)p.get("case_id"));if(!hash(current).equals(p.get("source_sha256")))throw ApiException.conflict("原事实、任务、库位、实盘或待补量已变化，请退回后重新核对");var source=json.read(current);ready(source);
            UUID item=UUID.fromString(source.get("itemId").toString()),store=UUID.fromString(source.get("storeId").toString());
            if(db.update("UPDATE stock_balances SET quantity=quantity-?,version=version+1 WHERE item_id=? AND location_id=? AND quantity>=?",p.get("quantity"),item,store,p.get("quantity"))!=1)throw ApiException.conflict("原获配库位库存不足，本次未入账");
            movement=UUID.randomUUID();db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,kind,quantity,reference_unit_price,note,actor_id,entered_quantity,entered_unit,conversion_factor) VALUES(?,?,?,?,?,'CONSUME',?,?,?,?,?,?,1)",movement,s.actor().tenantId(),propertyId,item,store,p.get("quantity"),new BigDecimal(source.get("referencePrice").toString()),"已核对漏记补物入账；非新补送；事实单 "+p.get("case_id")+"；入账单 "+id,s.actor().id(),p.get("quantity"),source.get("unit"));
            journal.record(s,movement,"STOCK_OMITTED_PLACEMENT",Map.of("postingId",id,"caseId",p.get("case_id"),"taskId",p.get("task_id"),"quantity",p.get("quantity"),"actualAt",source.get("actualAt"),"purpose","OMITTED_ROOM_PLACEMENT_NOT_NEW_DELIVERY"));
        }
        String status=switch(action){case "approve"->"POSTED";case "reject"->"REJECTED";case "cancel"->"CANCELLED";default->throw ApiException.invalid("未知漏记入账动作");};
        db.update("UPDATE material_omitted_postings SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=?,movement_id=? WHERE id=?",status,s.actor().id(),r.note().trim(),movement,id);
        var source=json.read(p.get("source_content").toString());journal.record(s,id,"MATERIAL_OMITTED_"+status,Map.of("caseId",p.get("case_id"),"sourceSha256",p.get("source_sha256"),"movementId",Objects.toString(movement,"NONE"),"actualAt",source.get("actualAt"),"ledgerReference",p.get("ledger_reference"),"note",r.note().trim()));
        if("POSTED".equals(status))json.bump((UUID)p.get("task_id"));return Map.of("id",id,"status",status,"version",1,"movementId",Objects.toString(movement,"NONE"));
    });}
    @GetMapping("/{id}/commands/{action}/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> receipt(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);authorize(s,row(s,id),action);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(s,"MATERIAL_OMITTED_"+action+"_"+id,key));}
    private Map<String,Object> caseRow(Access.Scope s,UUID id){var c=access.one("SELECT * FROM material_correction_cases WHERE id=? AND tenant_id=? AND property_id=?",id,s.actor().tenantId(),s.propertyId());if(!"OMITTED_PLACEMENT".equals(c.get("kind"))||!"VERIFIED".equals(c.get("status")))throw ApiException.conflict("仅已独立核对的实际补物漏记事实可申请入账");return c;}
    private Map<String,Object> row(Access.Scope s,UUID id){return access.one("SELECT * FROM material_omitted_postings WHERE id=? AND tenant_id=? AND property_id=?",id,s.actor().tenantId(),s.propertyId());}
    private boolean independent(Access.Scope s,Map<String,Object> p){var source=p.get("source") instanceof Map<?,?>?(Map<?,?>)p.get("source"):json.read(p.get("source_content").toString());return !new HashSet<>(List.of(p.get("requested_by").toString(),source.get("caseRequesterId").toString(),source.get("caseVerifierId").toString(),source.get("originalActorId").toString())).contains(s.actor().id().toString());}
    private void authorize(Access.Scope s,Map<String,Object> p,String action){if(!Set.of("approve","reject","cancel").contains(action))throw ApiException.invalid("未知漏记入账动作");if(!"cancel".equals(action)&&!independent(s,p))throw ApiException.conflict("原记录人、事实申请／核对人及入账申请人不能批准或退回自己的漏记入账");}
    private String capture(UUID id){String source=db.queryForObject("SELECT material_omitted_source(?)",String.class,id);if(source==null)throw ApiException.conflict("原漏记事实缺少有效首次补物及原批准清单");return source;}
    private void ready(Map<String,Object> s){if("CANCELLED".equals(s.get("taskStatus")))throw ApiException.conflict("已取消任务不能补记入账");if(Boolean.TRUE.equals(s.get("countBlocked")))throw ApiException.conflict("实际发生后已有批准实盘，不能重复扣库存；请先保留影子事实并关联实盘核对");if(!Boolean.TRUE.equals(s.get("itemEnabled"))||!Boolean.TRUE.equals(s.get("storeEnabled")))throw ApiException.conflict("原物料或库位已停用");if(java.time.Instant.parse(s.get("actualAt").toString()).isBefore(java.time.Instant.parse(s.get("planApprovedAt").toString())))throw ApiException.conflict("实际漏记时间早于原批准清单，请先核对原凭证");BigDecimal q=new BigDecimal(s.get("quantity").toString());if(q.compareTo(new BigDecimal(s.get("remaining").toString()))>0)throw ApiException.conflict("漏记数量超过原缺货待补余量，须先核对原缺货事实，不能当作额外补送");if(q.compareTo(new BigDecimal(s.get("balance").toString()))>0)throw ApiException.conflict("原获配库位库存不足，请核对原账实差异，本次不入账");}
    private void lock(Access.Scope s,UUID id){var c=caseRow(s,id);var p=access.one("SELECT p.item_id,p.task_id,s.store_id FROM cleaning_supply_items p JOIN cleaning_supply_plans s ON s.task_id=p.task_id WHERE p.id=?",c.get("source_id"));responsibility.supplyTask(s,(UUID)p.get("task_id"),true);db.queryForList("SELECT cart_id FROM material_cart_custodies WHERE cart_id=? FOR UPDATE",p.get("store_id"));access.one("SELECT id FROM items WHERE id=? FOR SHARE",p.get("item_id"));access.one("SELECT id FROM locations WHERE id=? FOR UPDATE",p.get("store_id"));db.update("INSERT INTO stock_balances(tenant_id,property_id,item_id,location_id,quantity) VALUES(?,?,?,?,0) ON CONFLICT DO NOTHING",s.actor().tenantId(),s.propertyId(),p.get("item_id"),p.get("store_id"));access.one("SELECT quantity FROM stock_balances WHERE item_id=? AND location_id=? FOR UPDATE",p.get("item_id"),p.get("store_id"));}
    private String hash(String source){return PhotoEvidenceStorage.hash(source.getBytes(java.nio.charset.StandardCharsets.UTF_8));}
}
