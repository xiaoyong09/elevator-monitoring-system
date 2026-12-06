package cn.hotel.ops;

import java.math.BigDecimal;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController @RequestMapping("/api/properties/{propertyId}/return-reinstatements")
class ReturnReinstatementController {
    private final Access access;private final JdbcTemplate db;private final CleaningWorkflow json;private final Idempotency idem;private final Journal journal;
    ReturnReinstatementController(Access a,JdbcTemplate d,CleaningWorkflow j,Idempotency i,Journal log){access=a;db=d;json=j;idem=i;journal=log;}
    record Request(@NotNull UUID postingId,@NotNull @DecimalMin("0.001") @Digits(integer=12,fraction=3)BigDecimal quantity,
        @NotBlank @Pattern(regexp="[a-f0-9]{64}")String sourceSha256,@NotBlank @Size(max=2000)String reason,@NotBlank @Size(max=2000)String evidence,
        @NotBlank @Size(max=200)String ledgerReference,@NotNull Boolean confirmedOriginalReturn,UUID receivingCountId,UUID sendingCountId){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class)Integer version,@NotBlank @Size(max=2000)String note,@NotNull Boolean confirmedTreatment){}
    private Access.Scope scope(UUID p){var s=access.scope(p);s.requireCatalogAdmin();return s;}
    private void actor(Access.Scope s,UUID id){if(!s.actor().id().equals(id))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请核对原请求");}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(required=false)UUID postingId,@RequestParam(defaultValue="0")int page,@RequestParam(defaultValue="ALL")String status){
        var s=scope(propertyId);HistoryQueryController.validate(page,"");if(!Set.of("ALL","REVIEW","APPROVED","REJECTED","CANCELLED").contains(status))throw ApiException.invalid("请核对恢复状态");
        var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId));String where=" WHERE x.tenant_id=? AND x.property_id=?";if(postingId!=null){posting(s,postingId);where+=" AND x.posting_id=?";args.add(postingId);}if(!"ALL".equals(status)){where+=" AND x.status=?";args.add(status);}
        long total=db.queryForObject("SELECT count(*) FROM material_return_reinstatements x"+where,Long.class,args.toArray());args.add(page*20);
        var rows=db.queryForList("SELECT x.*,u.display_name AS requester_name,a.display_name AS decider_name FROM material_return_reinstatements x JOIN app_users u ON u.id=x.requested_by LEFT JOIN app_users a ON a.id=x.decided_by"+where+" ORDER BY x.requested_at DESC,x.id DESC LIMIT 20 OFFSET ?",args.toArray());for(var row:rows)enrich(s,row);
        return Map.of("records",rows,"total",total,"pageSize",20,"actorId",s.actor().id());
    }
    @GetMapping("/source/{postingId}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> source(@PathVariable UUID propertyId,@PathVariable UUID postingId){var s=scope(propertyId);posting(s,postingId);String content=capture(postingId);return Map.of("source",json.read(content),"sourceSha256",hash(content));}
    @PostMapping @Transactional
    Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Request r){var s=scope(propertyId);actor(s,expected);posting(s,r.postingId());return idem.execute(s,"RETURN_REINSTATEMENT_REQUEST",key,r,()->{
        lock(s,r.postingId());if(!Boolean.TRUE.equals(r.confirmedOriginalReturn()))throw ApiException.invalid("须确认原纠正过量、原退库真实发生；本次不是新实物退库");String content=capture(r.postingId());if(!hash(content).equals(r.sourceSha256()))throw ApiException.conflict("原退库、原纠正、可退余量、库存或实盘已变化，请重新预览");var source=json.read(content);ready(content,r.quantity());
        if(!Objects.equals(count(source,"receivingCount"),r.receivingCountId())||!Objects.equals(count(source,"sendingCount"),r.sendingCountId()))throw ApiException.conflict("须分别明确关联原两端各自最新且覆盖实际库存影响的实盘");pending(source);
        UUID id=UUID.randomUUID();db.update("INSERT INTO material_return_reinstatements(id,tenant_id,property_id,posting_id,quantity,source_content,source_sha256,reason,evidence,ledger_reference,requested_by,receiving_count_id,sending_count_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,r.postingId(),r.quantity(),content,hash(content),r.reason().trim(),r.evidence().trim(),r.ledgerReference().trim(),s.actor().id(),r.receivingCountId(),r.sendingCountId());journal.record(s,id,"MATERIAL_RETURN_REINSTATEMENT_REQUESTED",Map.of("postingId",r.postingId(),"quantity",r.quantity(),"sourceSha256",hash(content)));return Map.of("id",id,"status","REVIEW","version",0);
    });}
    @PostMapping("/{id}/{action}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader("X-Expected-Actor")UUID expected,@Valid @RequestBody Decision r){var s=scope(propertyId);actor(s,expected);var first=row(s,id);authorize(s,first,action);return idem.execute(s,"RETURN_REINSTATEMENT_"+action+"_"+id,key,r,()->{
        lock(s,(UUID)first.get("posting_id"));var x=access.one("SELECT * FROM material_return_reinstatements WHERE id=? FOR UPDATE",id);authorize(s,x,action);if(!"REVIEW".equals(x.get("status"))||!Objects.equals(x.get("version"),r.version()))throw ApiException.conflict("原恢复已处理，请核对原结果");UUID movement=null;
        if("approve".equals(action)){
            if(!Boolean.TRUE.equals(r.confirmedTreatment()))throw ApiException.invalid("须确认原真实退库、逐端实盘和库存影响");String content=capture((UUID)x.get("posting_id"));if(!hash(content).equals(x.get("source_sha256")))throw ApiException.conflict("原退库、原纠正、可退余量、库存或实盘已变化，请退回重提");ready(content,(BigDecimal)x.get("quantity"));var source=json.read(content);
            UUID item=UUID.fromString(source.get("itemId").toString());UUID from=x.get("sending_count_id")==null?UUID.fromString(source.get("sendingLocationId").toString()):null,to=x.get("receiving_count_id")==null?UUID.fromString(source.get("receivingLocationId").toString()):null;
            if(from!=null&&db.update("UPDATE stock_balances SET quantity=quantity-?,version=version+1 WHERE item_id=? AND location_id=? AND quantity>=?",x.get("quantity"),item,from,x.get("quantity"))!=1)throw ApiException.conflict("原工作车余额不足，本次未扣账");if(to!=null)db.update("UPDATE stock_balances SET quantity=quantity+?,version=version+1 WHERE item_id=? AND location_id=?",x.get("quantity"),item,to);
            if(from!=null||to!=null){movement=UUID.randomUUID();db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,to_location_id,kind,quantity,reference_unit_price,note,actor_id,entered_quantity,entered_unit,conversion_factor,source_movement_id) VALUES(?,?,?,?,?,?,'RETURN_REINSTATEMENT',?,?,?,?,?,?,1,?)",movement,s.actor().tenantId(),propertyId,item,from,to,x.get("quantity"),new BigDecimal(source.get("referencePrice").toString()),"原退库纠正过量恢复；非新实物退库；原纠正 "+x.get("posting_id")+"；恢复单 "+id,s.actor().id(),x.get("quantity"),source.get("unit"),UUID.fromString(source.get("returnId").toString()));journal.record(s,movement,"STOCK_RETURN_REINSTATEMENT",Map.of("reinstatementId",id,"postingId",x.get("posting_id"),"quantity",x.get("quantity"),"notNewPhysicalReturn",true));}
        }
        String status=switch(action){case "approve"->"APPROVED";case "reject"->"REJECTED";case "cancel"->"CANCELLED";default->throw ApiException.invalid("未知退库恢复动作");};
        db.update("UPDATE material_return_reinstatements SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=?,movement_id=? WHERE id=?",status,s.actor().id(),r.note().trim(),movement,id);journal.record(s,id,"MATERIAL_RETURN_REINSTATEMENT_"+status,Map.of("postingId",x.get("posting_id"),"quantity",x.get("quantity"),"sourceSha256",x.get("source_sha256"),"movementId",Objects.toString(movement,"NONE"),"receivingCountId",Objects.toString(x.get("receiving_count_id"),"NONE"),"sendingCountId",Objects.toString(x.get("sending_count_id"),"NONE"),"ledgerReference",x.get("ledger_reference"),"note",r.note().trim()));return Map.of("id",id,"status",status,"version",1,"movementId",Objects.toString(movement,"NONE"));
    });}
    @GetMapping("/{id}/commands/{action}/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> receipt(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);authorize(s,row(s,id),action);return privateResult(idem.operationReceipt(s,"RETURN_REINSTATEMENT_"+action+"_"+id,key));}
    @PostMapping("/{id}/commands/{action}/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> stopDecision(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);authorize(s,row(s,id),action);return privateResult(idem.cancelOperation(s,"RETURN_REINSTATEMENT_"+action+"_"+id,key));}
    @GetMapping("/commands/request/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> requestReceipt(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);return privateResult(idem.operationReceipt(s,"RETURN_REINSTATEMENT_REQUEST",key));}
    @PostMapping("/commands/request/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> stopRequest(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID expected){var s=scope(propertyId);actor(s,expected);return privateResult(idem.cancelOperation(s,"RETURN_REINSTATEMENT_REQUEST",key));}
    private ResponseEntity<Map<String,Object>> privateResult(Map<String,Object> value){return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(value);}
    private Map<String,Object> posting(Access.Scope s,UUID id){var p=access.one("SELECT * FROM material_return_postings WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);if(!"POSTED".equals(p.get("status")))throw ApiException.conflict("仅原已批准退库纠正可申请恢复");return p;}
    private Map<String,Object> row(Access.Scope s,UUID id){return access.one("SELECT * FROM material_return_reinstatements WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);}
    private String capture(UUID id){String c=db.queryForObject("SELECT material_return_reinstatement_source(?)",String.class,id);if(c==null)throw ApiException.conflict("原退库来源不完整");return c;}
    private void ready(String content,BigDecimal q){if(!Boolean.TRUE.equals(db.queryForObject("SELECT material_return_reinstatement_ready(?::jsonb,?)",Boolean.class,content,q)))throw ApiException.conflict("原纠正余量、原调拨可退余量、原工作车余额或逐端实盘时间边界不满足；不得重复调整实盘端或超退");}
    private boolean independent(Access.Scope s,Map<String,Object> x){Object saved=x.get("source_content");String content=saved==null?json.write(x.get("source")):saved.toString();return Boolean.TRUE.equals(db.queryForObject("SELECT material_return_reinstatement_independent(?::jsonb,?,?)",Boolean.class,content,x.get("requested_by"),s.actor().id()));}
    private void authorize(Access.Scope s,Map<String,Object> x,String action){if(!Set.of("approve","reject","cancel").contains(action))throw ApiException.invalid("未知退库恢复动作");if(!"cancel".equals(action)&&!independent(s,x))throw ApiException.conflict("原退库、事实核对、纠正申请/批准、本次申请及原/当前实盘全部参与人不能自审恢复");}
    private void pending(Map<String,Object> source){if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM material_return_reinstatements x JOIN material_return_postings p ON p.id=x.posting_id JOIN material_correction_cases c ON c.id=p.case_id WHERE c.source_id=? AND x.status='REVIEW') OR EXISTS(SELECT 1 FROM material_return_postings p JOIN material_correction_cases c ON c.id=p.case_id WHERE c.source_id=? AND p.status='REVIEW')",Boolean.class,UUID.fromString(source.get("returnId").toString()),UUID.fromString(source.get("returnId").toString())))throw ApiException.conflict("原退库已有待处理纠正或恢复，请先核对");}
    private UUID count(Map<String,Object> source,String key){return source.get(key) instanceof Map<?,?> n?UUID.fromString(n.get("id").toString()):null;}
    private void enrich(Access.Scope s,Map<String,Object> row){String saved=row.remove("source_content").toString(),live=capture((UUID)row.get("posting_id"));row.put("source",json.read(saved));row.put("currentSource",json.read(live));boolean review="REVIEW".equals(row.get("status")),same=hash(live).equals(row.get("source_sha256"));row.put("canDecide",review&&independent(s,row));row.put("canApprove",review&&same&&independent(s,row)&&Boolean.TRUE.equals(db.queryForObject("SELECT material_return_reinstatement_ready(?::jsonb,?)",Boolean.class,live,row.get("quantity"))));row.put("sourceChanged",review&&!same);}
    private void lock(Access.Scope s,UUID id){var p=posting(s,id);var m=access.one("SELECT m.* FROM stock_movements m JOIN material_correction_cases c ON c.source_id=m.id WHERE c.id=?",p.get("case_id"));
        access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),s.propertyId(),s.actor().id());scope(s.propertyId());
        var locations=new TreeSet<UUID>(List.of((UUID)m.get("from_location_id"),(UUID)m.get("to_location_id")));for(UUID l:locations)db.queryForList("SELECT cart_id FROM material_cart_custodies WHERE cart_id=? FOR UPDATE",l);access.one("SELECT id FROM items WHERE id=? FOR SHARE",m.get("item_id"));access.one("SELECT id FROM stock_movements WHERE id=? FOR UPDATE",m.get("source_movement_id"));access.one("SELECT id FROM stock_movements WHERE id=? FOR UPDATE",m.get("id"));
        for(UUID l:locations){access.one("SELECT id FROM locations WHERE id=? FOR UPDATE",l);access.one("SELECT quantity FROM stock_balances WHERE item_id=? AND location_id=? FOR UPDATE",m.get("item_id"),l);}access.one("SELECT id FROM material_return_postings WHERE id=? FOR UPDATE",id);
    }
    private String hash(String text){return PhotoEvidenceStorage.hash(text.getBytes(java.nio.charset.StandardCharsets.UTF_8));}
}
