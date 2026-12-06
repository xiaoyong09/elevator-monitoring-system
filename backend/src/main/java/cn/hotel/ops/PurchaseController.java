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
@RequestMapping("/api/properties/{propertyId}/purchases")
class PurchaseController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    PurchaseController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Request(@NotNull UUID itemId,@NotNull UUID locationId,@NotNull @DecimalMin("0.001") @Digits(integer=12,fraction=3) BigDecimal quantity,@NotBlank @Size(max=2000) String purpose,@NotNull LocalDate expectedDate){}
    record Edit(@Min(0) int version,@NotNull @Valid Request request,@NotBlank @Size(max=1000) String note){}
    record Decision(@Min(0) int version,@NotBlank @Size(max=2000) String note){}
    record Approval(@Min(0) int version,@NotNull @DecimalMin("0.001") @Digits(integer=12,fraction=3) BigDecimal quantity,@NotBlank @Size(max=200) String supplierName,@NotBlank @Size(max=100) String orderReference,@NotBlank @Size(max=300) String budgetReference,@NotNull @DecimalMin("0") @Digits(integer=14,fraction=4) BigDecimal unitPrice,@NotBlank @Size(max=2000) String note){}
    record Receipt(@Min(0) int version,@NotNull @DecimalMin("0.001") @Digits(integer=12,fraction=3) BigDecimal quantity,@NotBlank @Size(max=150) String deliveryReference,@NotBlank @Size(max=2000) String note){}

    @GetMapping Map<String,Object> list(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),propertyId));String visible="";if(!s.stock()){visible=" AND p.requester_id=?";args.add(s.actor().id());}
        var rows=db.queryForList(select(s)+" WHERE p.tenant_id=? AND p.property_id=?"+visible+" ORDER BY p.created_at DESC,p.id LIMIT 201",args.toArray());boolean truncated=rows.size()>200;
        return Map.of("records",truncated?rows.subList(0,200):rows,"truncated",truncated,"actorId",s.actor().id(),"canApprove",s.catalogAdmin(),"canReceive",s.stock());
    }
    @GetMapping("/records") @Transactional(readOnly=true,isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    Map<String,Object> records(@PathVariable UUID propertyId,@RequestParam(defaultValue="ALL")String status,@RequestParam(defaultValue="")String search,@RequestParam(defaultValue="0")int page){
        var s=access.scope(propertyId);HistoryQueryController.validate(page,search);
        if(!Set.of("ALL","DRAFT","SUBMITTED","RETURNED","APPROVED","PART_RECEIVED","RECEIVED","CANCELLED","CLOSED").contains(status))throw ApiException.invalid("未知采购状态");
        var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId));String where=" WHERE p.tenant_id=? AND p.property_id=?";
        if(!s.stock()){where+=" AND p.requester_id=?";args.add(s.actor().id());}
        if(!"ALL".equals(status)){where+=" AND p.status=?";args.add(status);}if(!search.isBlank()){where+=" AND position(lower(?) in lower(p.purpose||' '||p.item_name||' '||p.item_code||' '||p.id::text))>0";args.add(search.trim());}
        long total=db.queryForObject("SELECT count(*) FROM purchase_requests p"+where,Long.class,args.toArray());args.add(page*20);
        var out=HistoryQueryController.result(db.queryForList(select(s)+where+" ORDER BY p.created_at DESC,p.id DESC LIMIT 20 OFFSET ?",args.toArray()),total,page);out.put("actorId",s.actor().id());out.put("canApprove",s.catalogAdmin());out.put("canReceive",s.stock());return out;
    }
    @GetMapping("/{id}") Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=access.scope(propertyId);var row=access.one(select(s)+" WHERE p.tenant_id=? AND p.property_id=? AND p.id=?",s.actor().tenantId(),propertyId,id);visible(s,row);
        String price=s.stock()?",r.agreed_unit_price::text AS agreed_unit_price,(r.quantity*r.agreed_unit_price)::text AS agreed_value":"";
        row.put("receipts",db.queryForList("SELECT r.id,r.quantity,r.delivery_reference,r.note,r.received_at,r.movement_id,u.display_name AS receiver_name"+price+" FROM purchase_receipts r JOIN app_users u ON u.id=r.receiver_id WHERE r.tenant_id=? AND r.property_id=? AND r.purchase_id=? ORDER BY r.received_at,r.id",s.actor().tenantId(),propertyId,id));return row;
    }
    @PostMapping @Transactional Map<String,Object> create(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=live(propertyId);
        return idem.execute(s,"PURCHASE_CREATE",key,input,()->{
            var item=catalog(s,input);UUID id=UUID.randomUUID();
            db.update("INSERT INTO purchase_requests(id,tenant_id,property_id,item_id,location_id,item_name,item_code,unit,requested_quantity,purpose,expected_date,requester_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.itemId(),input.locationId(),item.get("name"),item.get("code"),item.get("unit"),input.quantity(),input.purpose().trim(),input.expectedDate(),s.actor().id());
            journal.record(s,id,"PURCHASE_DRAFT_CREATED",Map.of("itemId",input.itemId(),"locationId",input.locationId(),"quantity",input.quantity(),"purpose",input.purpose().trim(),"expectedDate",input.expectedDate()));return result(id,0,"DRAFT");
        });
    }
    @PostMapping("/{id}/edit") @Transactional Map<String,Object> edit(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Edit input){
        var s=live(propertyId);
        return idem.execute(s,"PURCHASE_EDIT_"+id,key,input,()->{
            var p=locked(s,id,input.version());owner(s,p);state(p,Set.of("DRAFT","RETURNED"));var r=input.request();var item=catalog(s,r);
            db.update("UPDATE purchase_requests SET item_id=?,location_id=?,item_name=?,item_code=?,unit=?,requested_quantity=?,purpose=?,expected_date=?,version=version+1 WHERE id=?",r.itemId(),r.locationId(),item.get("name"),item.get("code"),item.get("unit"),r.quantity(),r.purpose().trim(),r.expectedDate(),id);
            journal.record(s,id,"PURCHASE_DRAFT_EDITED",Map.of("before",Map.of("itemId",p.get("item_id"),"locationId",p.get("location_id"),"quantity",p.get("requested_quantity"),"purpose",p.get("purpose"),"expectedDate",p.get("expected_date")),"after",r,"note",input.note().trim()));return result(id,input.version()+1,p.get("status").toString());
        });
    }
    @PostMapping("/{id}/submit") @Transactional Map<String,Object> submit(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);return idem.execute(s,"PURCHASE_SUBMIT_"+id,key,input,()->{
            var p=locked(s,id,input.version());owner(s,p);state(p,Set.of("DRAFT","RETURNED"));enabledItem(s,(UUID)p.get("item_id"));store(s,(UUID)p.get("location_id"));
            db.update("UPDATE purchase_requests SET status='SUBMITTED',submitted_at=now(),version=version+1 WHERE id=?",id);journal.record(s,id,"PURCHASE_SUBMITTED",Map.of("version",input.version()+1,"note",input.note().trim()));return result(id,input.version()+1,"SUBMITTED");
        });
    }
    @PostMapping("/{id}/return") @Transactional Map<String,Object> returnRequest(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);s.requireCatalogAdmin();return idem.execute(s,"PURCHASE_RETURN_"+id,key,input,()->{
            var p=locked(s,id,input.version());state(p,Set.of("SUBMITTED"));if(s.actor().id().equals(p.get("requester_id")))throw ApiException.conflict("请由不同管理者审核本人申请");
            db.update("UPDATE purchase_requests SET status='RETURNED',review_note=?,version=version+1 WHERE id=?",input.note().trim(),id);journal.record(s,id,"PURCHASE_RETURNED",Map.of("version",input.version()+1,"note",input.note().trim()));return result(id,input.version()+1,"RETURNED");
        });
    }
    @PostMapping("/{id}/approve") @Transactional Map<String,Object> approve(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Approval input){
        var s=live(propertyId);s.requireCatalogAdmin();return idem.execute(s,"PURCHASE_APPROVE_"+id,key,input,()->{
            var p=locked(s,id,input.version());state(p,Set.of("SUBMITTED"));if(s.actor().id().equals(p.get("requester_id")))throw ApiException.conflict("申请人与批准人必须不同");
            if(input.quantity().compareTo((BigDecimal)p.get("requested_quantity"))>0)throw ApiException.invalid("批准数量不能超过申请数量，请退回重新核对需求");enabledItem(s,(UUID)p.get("item_id"));store(s,(UUID)p.get("location_id"));
            db.update("UPDATE purchase_requests SET status='APPROVED',approved_quantity=?,supplier_name=?,order_reference=?,budget_reference=?,agreed_unit_price=?,approved_by=?,approved_at=now(),approval_note=?,version=version+1 WHERE id=?",input.quantity(),input.supplierName().trim(),input.orderReference().trim(),input.budgetReference().trim(),input.unitPrice(),s.actor().id(),input.note().trim(),id);
            journal.record(s,id,"PURCHASE_APPROVED",Map.of("quantity",input.quantity(),"supplier",input.supplierName().trim(),"orderReference",input.orderReference().trim(),"budgetReference",input.budgetReference().trim(),"unitPrice",input.unitPrice(),"currency","CNY","priceBasis","TAX_INCLUDED_EX_FREIGHT","note",input.note().trim(),"version",input.version()+1));return result(id,input.version()+1,"APPROVED");
        });
    }
    @PostMapping("/{id}/receive") @Transactional Map<String,Object> receive(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Receipt input){
        var s=live(propertyId);s.requireStock();return idem.execute(s,"PURCHASE_RECEIVE_"+id,key,input,()->{
            var p=locked(s,id,input.version());state(p,Set.of("APPROVED","PART_RECEIVED"));if(s.actor().id().equals(p.get("approved_by")))throw ApiException.conflict("批准人与验收收货人必须不同，请由另一库存岗位验收");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM purchase_receipts WHERE purchase_id=? AND delivery_reference=?)",Boolean.class,id,input.deliveryReference().trim())))throw ApiException.conflict("该到货验收编号已登记，请查阅原记录，不可重复入库");
            BigDecimal total=((BigDecimal)p.get("received_quantity")).add(input.quantity());if(total.compareTo((BigDecimal)p.get("approved_quantity"))>0)throw ApiException.conflict("累计验收超过批准数量，未产生库存变化");
            UUID itemId=(UUID)p.get("item_id"),location=(UUID)p.get("location_id");var item=enabledItem(s,itemId);store(s,location);
            db.update("INSERT INTO stock_balances(tenant_id,property_id,item_id,location_id,quantity) VALUES(?,?,?,?,0) ON CONFLICT DO NOTHING",s.actor().tenantId(),propertyId,itemId,location);
            var balance=access.one("SELECT quantity FROM stock_balances WHERE item_id=? AND location_id=? FOR UPDATE",itemId,location);BigDecimal next=((BigDecimal)balance.get("quantity")).add(input.quantity());if(next.precision()-next.scale()>15)throw ApiException.conflict("入库后余额超过库存范围");
            UUID receipt=UUID.randomUUID(),movement=UUID.randomUUID();String nextState=total.compareTo((BigDecimal)p.get("approved_quantity"))==0?"RECEIVED":"PART_RECEIVED";
            db.update("UPDATE stock_balances SET quantity=quantity+?,version=version+1 WHERE item_id=? AND location_id=?",input.quantity(),itemId,location);
            // Existing stock reports retain reference-price semantics. Agreed order price is a separate receipt fact.
            db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,to_location_id,kind,quantity,reference_unit_price,note,actor_id,entered_quantity,entered_unit,conversion_factor,purchase_id) VALUES(?,?,?,?,?,'RECEIPT',?,?,?,?,?,?,1,?)",movement,s.actor().tenantId(),propertyId,itemId,location,input.quantity(),item.get("reference_price"),input.note().trim(),s.actor().id(),input.quantity(),item.get("unit"),id);
            db.update("INSERT INTO purchase_receipts(id,tenant_id,property_id,purchase_id,quantity,agreed_unit_price,delivery_reference,note,receiver_id,movement_id) VALUES(?,?,?,?,?,?,?,?,?,?)",receipt,s.actor().tenantId(),propertyId,id,input.quantity(),p.get("agreed_unit_price"),input.deliveryReference().trim(),input.note().trim(),s.actor().id(),movement);
            db.update("UPDATE purchase_requests SET received_quantity=?,status=?,version=version+1 WHERE id=?",total,nextState,id);
            journal.record(s,movement,"STOCK_RECEIPT",Map.of("purchaseId",id,"receiptId",receipt,"quantity",input.quantity(),"itemId",itemId,"note",input.note().trim()));
            journal.record(s,id,"PURCHASE_RECEIVED",Map.of("receiptId",receipt,"movementId",movement,"quantity",input.quantity(),"cumulativeQuantity",total,"agreedUnitPrice",p.get("agreed_unit_price"),"deliveryReference",input.deliveryReference().trim(),"note",input.note().trim(),"version",input.version()+1));
            return Map.of("id",id,"receiptId",receipt,"movementId",movement,"version",input.version()+1,"status",nextState,"receivedQuantity",total);
        });
    }
    @PostMapping("/{id}/end") @Transactional Map<String,Object> end(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);return idem.execute(s,"PURCHASE_END_"+id,key,input,()->{
            var p=locked(s,id,input.version());String next;
            if(Set.of("DRAFT","SUBMITTED","RETURNED").contains(p.get("status"))){if(!s.catalogAdmin())owner(s,p);next="CANCELLED";}
            else {s.requireCatalogAdmin();state(p,Set.of("APPROVED","PART_RECEIVED"));next="CLOSED";}
            db.update("UPDATE purchase_requests SET status=?,ended_by=?,ended_at=now(),end_note=?,version=version+1 WHERE id=?",next,s.actor().id(),input.note().trim(),id);
            journal.record(s,id,"PURCHASE_"+next,Map.of("receivedQuantity",p.get("received_quantity"),"note",input.note().trim(),"version",input.version()+1,"doesNotReverseStock",true));return result(id,input.version()+1,next);
        });
    }
    private Access.Scope live(UUID p){var s=access.scope(p);access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());return access.scope(p);}
    private Map<String,Object> locked(Access.Scope s,UUID id,int version){var p=access.one("SELECT * FROM purchase_requests WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);visible(s,p);if(((Number)p.get("version")).intValue()!=version)throw ApiException.conflict("采购申请或收货进度已变化，请刷新后核对");return p;}
    private void visible(Access.Scope s,Map<String,Object> p){if(!s.stock()&&!s.actor().id().equals(p.get("requester_id")))throw ApiException.missing();}
    private void owner(Access.Scope s,Map<String,Object> p){if(!s.actor().id().equals(p.get("requester_id")))throw ApiException.forbidden();}
    private void state(Map<String,Object> p,Set<String> allowed){if(!allowed.contains(p.get("status")))throw ApiException.conflict("当前采购状态不允许此操作");}
    private Map<String,Object> catalog(Access.Scope s,Request r){LocalDate today=LocalDate.now(ZoneId.of("Asia/Shanghai"));if(r.expectedDate().isBefore(today)||r.expectedDate().isAfter(today.plusDays(366)))throw ApiException.invalid("期望到货日期须在今天至未来366天以内");var item=enabledItem(s,r.itemId());store(s,r.locationId());return item;}
    private Map<String,Object> enabledItem(Access.Scope s,UUID id){var i=access.one("SELECT name,code,unit,reference_price,enabled FROM items WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),s.propertyId(),id);if(!Boolean.TRUE.equals(i.get("enabled")))throw ApiException.conflict("物料已停用，请核对采购与收货安排");return i;}
    private void store(Access.Scope s,UUID id){if(!"STORE".equals(access.location(s,id).get("kind")))throw ApiException.invalid("采购收货只允许入本店启用库位");}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
    private String select(Access.Scope s){return "SELECT p.id,p.item_id,p.location_id,p.item_name,p.item_code,p.unit,p.requested_quantity,p.received_quantity,p.approved_quantity,p.purpose,p.expected_date::text AS expected_date,p.requester_id,p.status,p.version,p.created_at,p.submitted_at,p.review_note,p.approved_by,p.approved_at,p.end_note,p.ended_at,u.display_name AS requester_name,l.name AS location_name,a.display_name AS approver_name"+(s.stock()?",p.approval_note,p.supplier_name,p.order_reference,p.budget_reference,p.agreed_unit_price::text AS agreed_unit_price,p.currency,p.price_basis,(p.approved_quantity*p.agreed_unit_price)::text AS agreed_order_value":"")+" FROM purchase_requests p JOIN app_users u ON u.id=p.requester_id JOIN locations l ON l.id=p.location_id LEFT JOIN app_users a ON a.id=p.approved_by";}
}
