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
@RequestMapping("/api/properties/{propertyId}/material-return-postings")
class MaterialReturnPostingController {
    private final Access access;private final JdbcTemplate db;private final CleaningWorkflow json;private final Idempotency idem;private final Journal journal;
    MaterialReturnPostingController(Access a,JdbcTemplate d,CleaningWorkflow j,Idempotency i,Journal log){access=a;db=d;json=j;idem=i;journal=log;}
    record Request(@NotNull UUID caseId,@NotBlank @Pattern(regexp="[a-f0-9]{64}")String sourceSha256,@NotBlank @Size(max=2000)String reason,@NotBlank @Size(max=200)String ledgerReference,@NotNull Boolean confirmedInternalPosting){}
    record Decision(@Min(0)int version,@NotBlank @Size(max=2000)String note,@NotNull Boolean confirmedOriginalPath){}
    private Access.Scope scope(UUID p){var s=access.scope(p);s.requireStock();return s;}
    private void actor(Access.Scope s,UUID expected){if(!s.actor().id().equals(expected))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(required=false)UUID caseId,@RequestParam(defaultValue="0")int page){
        var s=scope(propertyId);if(page<0||page>10000)throw ApiException.invalid("请核对页码");String where=" WHERE p.tenant_id=? AND p.property_id=?";var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId));if(caseId!=null){where+=" AND p.case_id=?";args.add(caseId);}
        long total=db.queryForObject("SELECT count(*) FROM material_return_postings p"+where,Long.class,args.toArray());args.add(page*20);
        var rows=db.queryForList("SELECT p.*,u.display_name AS requester_name,a.display_name AS decider_name FROM material_return_postings p JOIN app_users u ON u.id=p.requested_by LEFT JOIN app_users a ON a.id=p.decided_by"+where+" ORDER BY p.requested_at DESC,p.id DESC LIMIT 20 OFFSET ?",args.toArray());
        for(var r:rows){r.put("source",json.read(r.remove("source_content").toString()));r.put("canDecide",s.catalogAdmin()&&independent(s,r)&&"REVIEW".equals(r.get("status")));}
        return Map.of("records",rows,"total",total,"pageSize",20,"canRequest",s.catalogAdmin(),"actorId",s.actor().id());
    }
    @GetMapping("/source/{caseId}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> source(@PathVariable UUID propertyId,@PathVariable UUID caseId){var s=scope(propertyId);s.requireCatalogAdmin();String content=capture(s,caseId);return Map.of("source",json.read(content),"sourceSha256",hash(content));}
    @PostMapping @Transactional
    Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Request r){
        var s=scope(propertyId);s.requireCatalogAdmin();actor(s,expected);caseRow(s,r.caseId());
        return idem.execute(s,"MATERIAL_RETURN_POST_REQUEST",key,r,()->{
            lock(s,r.caseId());if(!Boolean.TRUE.equals(r.confirmedInternalPosting()))throw ApiException.invalid("请明确确认本次将调整本站库存，酒店主账须按凭单另行核对");
            String content=capture(s,r.caseId());if(!hash(content).equals(r.sourceSha256()))throw ApiException.conflict("库存、原退库或盘点已变化，请重新核对预览");var parsed=json.read(content);requireReady(parsed);
            if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM material_return_postings WHERE case_id=? AND status IN ('REVIEW','POSTED'))",Boolean.class,r.caseId()))throw ApiException.conflict("原事实已有待处理或已完成入账，不能重复调整");
            UUID id=UUID.randomUUID();db.update("INSERT INTO material_return_postings(id,tenant_id,property_id,case_id,source_content,source_sha256,requested_by,reason,ledger_reference) VALUES(?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,r.caseId(),content,hash(content),s.actor().id(),r.reason().trim(),r.ledgerReference().trim());journal.record(s,id,"MATERIAL_RETURN_POST_REQUESTED",Map.of("caseId",r.caseId(),"sourceSha256",hash(content),"ledgerReference",r.ledgerReference().trim()));return Map.of("id",id,"status","REVIEW","version",0);
        });
    }
    @PostMapping("/{id}/{action}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Decision r){
        var s=scope(propertyId);s.requireCatalogAdmin();actor(s,expected);var first=row(s,id);authorize(s,first,action);
        return idem.execute(s,"MATERIAL_RETURN_POST_"+action+"_"+id,key,r,()->{
            lock(s,(UUID)first.get("case_id"));var p=access.one("SELECT * FROM material_return_postings WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);authorize(s,p,action);
            if(!"REVIEW".equals(p.get("status"))||!Objects.equals(p.get("version"),r.version()))throw ApiException.conflict("原入账申请已处理，请核对原结果");UUID movement=null;
            if("approve".equals(action)){
                if(!Boolean.TRUE.equals(r.confirmedOriginalPath()))throw ApiException.invalid("请核对原路径、原价格、实盘边界与酒店主账处理凭单");String current=capture(s,(UUID)p.get("case_id"));if(!hash(current).equals(p.get("source_sha256")))throw ApiException.conflict("原退库、库存或实盘已变化，旧申请须退回重提");var source=json.read(current);requireReady(source);
                UUID original=UUID.fromString(source.get("returnId").toString()),item=UUID.fromString(source.get("itemId").toString()),from=UUID.fromString(source.get("debitLocationId").toString()),to=UUID.fromString(source.get("creditLocationId").toString());BigDecimal quantity=new BigDecimal(source.get("quantity").toString());
                if(db.update("UPDATE stock_balances SET quantity=quantity-?,version=version+1 WHERE item_id=? AND location_id=? AND quantity>=?",quantity,item,from,quantity)!=1)throw ApiException.conflict("原接收库位库存不足，本次没有调整");
                db.update("UPDATE stock_balances SET quantity=quantity+?,version=version+1 WHERE item_id=? AND location_id=?",quantity,item,to);var originalRow=access.one("SELECT reference_unit_price,entered_unit FROM stock_movements WHERE id=?",original);movement=UUID.randomUUID();
                db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,to_location_id,kind,quantity,reference_unit_price,note,actor_id,entered_quantity,entered_unit,conversion_factor,source_movement_id) VALUES(?,?,?,?,?,?,'RETURN_REVERSAL',?,?,?,?,?,?,1,?)",movement,s.actor().tenantId(),propertyId,item,from,to,quantity,originalRow.get("reference_unit_price"),"原退库多记受控冲回；事实单 "+p.get("case_id")+"；入账单 "+id,s.actor().id(),quantity,source.get("unit"),original);
                journal.record(s,movement,"STOCK_RETURN_REVERSAL",Map.of("postingId",id,"caseId",p.get("case_id"),"originalReturnId",original,"quantity",quantity,"doesNotChangeConsumption",true));
            }
            String status=switch(action){case "approve"->"POSTED";case "reject"->"REJECTED";case "cancel"->"CANCELLED";default->throw ApiException.invalid("未知入账动作");};
            db.update("UPDATE material_return_postings SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=?,movement_id=? WHERE id=?",status,s.actor().id(),r.note().trim(),movement,id);
            journal.record(s,id,"MATERIAL_RETURN_"+status,Map.of("caseId",p.get("case_id"),"sourceSha256",p.get("source_sha256"),"movementId",Objects.toString(movement,"NONE"),"ledgerReference",p.get("ledger_reference"),"note",r.note().trim()));return Map.of("id",id,"status",status,"version",1,"movementId",Objects.toString(movement,"NONE"));
        });
    }
    @GetMapping("/{id}/commands/{action}/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> receipt(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);s.requireCatalogAdmin();actor(s,expected);var p=row(s,id);authorize(s,p,action);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(s,"MATERIAL_RETURN_POST_"+action+"_"+id,key));}
    private Map<String,Object> caseRow(Access.Scope s,UUID id){var c=access.one("SELECT * FROM material_correction_cases WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);if(!"RETURN_FACT".equals(c.get("kind"))||!"VERIFIED".equals(c.get("status")))throw ApiException.conflict("仅已独立核对的原退库多记事实可申请入账");return c;}
    private Map<String,Object> row(Access.Scope s,UUID id){return access.one("SELECT * FROM material_return_postings WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);}
    private boolean independent(Access.Scope s,Map<String,Object> p){var source=p.get("source") instanceof Map?(Map<?,?>)p.get("source"):json.read(p.get("source_content").toString());return !new HashSet<>(List.of(p.get("requested_by").toString(),source.get("caseRequesterId").toString(),source.get("caseVerifierId").toString(),source.get("originalActorId").toString())).contains(s.actor().id().toString());}
    private void authorize(Access.Scope s,Map<String,Object> p,String action){if(!Set.of("approve","reject","cancel").contains(action))throw ApiException.invalid("未知入账动作");if(!"cancel".equals(action)&&!independent(s,p))throw ApiException.conflict("原退库记录人、事实申请/核对人及入账申请人不能批准或退回自己的入账");}
    private void requireReady(Map<String,Object> source){if(Boolean.TRUE.equals(source.get("countBlocked")))throw ApiException.conflict("两端库位已有后续批准实盘，不能直接冲回，请先保留影子记录并关联实盘核对");if(!Boolean.TRUE.equals(source.get("itemEnabled"))||!Boolean.TRUE.equals(source.get("locationsEnabled")))throw ApiException.conflict("原物料或原库位已停用");if(new BigDecimal(source.get("quantity").toString()).compareTo(new BigDecimal(source.get("effectiveReturnQuantity").toString()))>0)throw ApiException.conflict("原退库当前有效量不足");if(new BigDecimal(source.get("debitBalance").toString()).compareTo(new BigDecimal(source.get("quantity").toString()))<0)throw ApiException.conflict("原接收库位当前余额不足，不能产生负库存");}
    private String capture(Access.Scope s,UUID id){
        var c=caseRow(s,id);var m=access.one("SELECT m.*,i.name AS item_name,i.enabled AS item_enabled,a.name AS from_name,a.enabled AS from_enabled,a.kind AS from_kind,b.name AS to_name,b.enabled AS to_enabled,b.kind AS to_kind FROM stock_movements m JOIN items i ON i.id=m.item_id JOIN locations a ON a.id=m.from_location_id JOIN locations b ON b.id=m.to_location_id WHERE m.tenant_id=? AND m.property_id=? AND m.id=? AND m.kind='RETURN'",s.actor().tenantId(),s.propertyId(),c.get("source_id"));
        var debit=balance(m.get("item_id"),m.get("to_location_id"));var credit=balance(m.get("item_id"),m.get("from_location_id"));var result=new LinkedHashMap<String,Object>();result.put("format","verified-return-posting-v1");result.put("caseId",id);result.put("caseSha256",c.get("source_sha256"));result.put("caseRequesterId",c.get("requested_by"));result.put("caseVerifierId",c.get("decided_by"));result.put("originalActorId",m.get("actor_id"));result.put("returnId",m.get("id"));result.put("transferId",m.get("source_movement_id"));result.put("itemId",m.get("item_id"));result.put("itemName",m.get("item_name"));result.put("unit",((Map<?,?>)json.read(c.get("source_content").toString()).get("original")).get("unit"));result.put("quantity",c.get("quantity"));result.put("actualAt",c.get("actual_at").toString());result.put("effectiveReturnQuantity",db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,m.get("id")));result.put("debitLocationId",m.get("to_location_id"));result.put("debitLocationName",m.get("to_name"));result.put("creditLocationId",m.get("from_location_id"));result.put("creditLocationName",m.get("from_name"));result.put("debitBalance",debit.get("quantity"));result.put("debitVersion",debit.get("version"));result.put("creditBalance",credit.get("quantity"));result.put("creditVersion",credit.get("version"));result.put("referencePrice",m.get("reference_unit_price"));result.put("itemEnabled",m.get("item_enabled"));result.put("locationsEnabled",Boolean.TRUE.equals(m.get("from_enabled"))&&Boolean.TRUE.equals(m.get("to_enabled"))&&"STORE".equals(m.get("from_kind"))&&"STORE".equals(m.get("to_kind")));result.put("countBlocked",db.queryForObject("SELECT EXISTS(SELECT 1 FROM stock_counts WHERE tenant_id=? AND property_id=? AND item_id=? AND location_id IN (?,?) AND status='APPROVED' AND approved_at>=?)",Boolean.class,s.actor().tenantId(),s.propertyId(),m.get("item_id"),m.get("from_location_id"),m.get("to_location_id"),m.get("created_at")));return json.write(result);
    }
    private Map<String,Object> balance(Object item,Object location){var rows=db.queryForList("SELECT quantity,version FROM stock_balances WHERE item_id=? AND location_id=?",item,location);return rows.isEmpty()?Map.of("quantity",BigDecimal.ZERO,"version",0):rows.getFirst();}
    private void lock(Access.Scope s,UUID id){var c=caseRow(s,id);var m=access.one("SELECT * FROM stock_movements WHERE id=? AND tenant_id=? AND property_id=?",c.get("source_id"),s.actor().tenantId(),s.propertyId());var locations=new TreeSet<UUID>(List.of((UUID)m.get("from_location_id"),(UUID)m.get("to_location_id")));for(UUID l:locations)db.queryForList("SELECT cart_id FROM material_cart_custodies WHERE cart_id=? FOR UPDATE",l);access.one("SELECT id FROM items WHERE id=? FOR SHARE",m.get("item_id"));access.one("SELECT id FROM stock_movements WHERE id=? FOR UPDATE",m.get("source_movement_id"));access.one("SELECT id FROM stock_movements WHERE id=? FOR UPDATE",m.get("id"));for(UUID l:locations){access.one("SELECT id FROM locations WHERE id=? FOR UPDATE",l);db.update("INSERT INTO stock_balances(tenant_id,property_id,item_id,location_id,quantity) VALUES(?,?,?,?,0) ON CONFLICT DO NOTHING",s.actor().tenantId(),s.propertyId(),m.get("item_id"),l);access.one("SELECT quantity FROM stock_balances WHERE item_id=? AND location_id=? FOR UPDATE",m.get("item_id"),l);}}
    private String hash(String text){return PhotoEvidenceStorage.hash(text.getBytes(java.nio.charset.StandardCharsets.UTF_8));}
}
