package cn.hotel.ops;

import java.math.*;
import java.text.Normalizer;
import java.time.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/purchase-bills")
class PurchaseBillController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ObjectMapper json;
    private static final String RESERVED="('SUBMITTED','DISPUTED','CONFIRMED')";
    PurchaseBillController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ObjectMapper json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Allocation(@NotNull UUID receiptId,@NotNull @DecimalMin("0.001") @Digits(integer=12,fraction=3) BigDecimal quantity){}
    record Content(@NotBlank @Size(max=200) String supplierName,@NotBlank @Size(max=100) String billNumber,@NotNull LocalDate billDate,@NotBlank @Size(max=1000) String evidenceReference,
        @NotNull @DecimalMin("0.001") @Digits(integer=12,fraction=3) BigDecimal quantity,@NotNull @DecimalMin("0") @Digits(integer=14,fraction=4) BigDecimal unitPrice,@NotNull @DecimalMin("0") @Digits(integer=28,fraction=2) BigDecimal amount,
        @NotEmpty @Size(max=50) List<@NotNull @Valid Allocation> allocations,@NotBlank @Size(max=2000) String note){}
    record Draft(@NotNull UUID purchaseId,@NotNull @Valid Content content){}
    record Edit(@Min(0) int version,@NotNull @Valid Content content){}
    record Decision(@Min(0) int version,@NotBlank @Size(max=2000) String note){}
    record Confirmation(@Min(0) int version,@NotNull @AssertTrue Boolean evidenceVerified,@NotNull Boolean acceptDifferences,@Size(max=2000) String varianceNote,@NotBlank @Size(max=2000) String note){}

    @GetMapping Map<String,Object> list(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireStock();var rows=db.queryForList(select()+" WHERE b.tenant_id=? AND b.property_id=? ORDER BY b.created_at DESC,b.id LIMIT 201",s.actor().tenantId(),propertyId);boolean truncated=rows.size()>200;
        return Map.of("records",truncated?rows.subList(0,200):rows,"truncated",truncated,"actorId",s.actor().id(),"canConfirm",s.catalogAdmin());
    }
    @GetMapping("/payables") Map<String,Object> payables(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireCatalogAdmin();var rows=db.queryForList(select()+" WHERE b.tenant_id=? AND b.property_id=? AND b.status='CONFIRMED' ORDER BY b.confirmed_at,b.id LIMIT 201",s.actor().tenantId(),propertyId);boolean truncated=rows.size()>200;return Map.of("records",truncated?rows.subList(0,200):rows,"truncated",truncated,"paymentIntegrated",false);
    }
    @GetMapping("/receipts") Map<String,Object> receipts(@PathVariable UUID propertyId,@RequestParam UUID purchaseId){
        var s=access.scope(propertyId);s.requireStock();purchase(s,purchaseId,false);
        var rows=db.queryForList("SELECT r.id,r.quantity,r.agreed_unit_price::text AS agreed_unit_price,r.delivery_reference,r.received_at,u.display_name AS receiver_name,COALESCE((SELECT sum(a.quantity) FROM purchase_bill_allocations a JOIN purchase_bills b ON b.id=a.bill_id WHERE a.receipt_id=r.id AND b.status IN "+RESERVED+"),0) AS reserved_quantity FROM purchase_receipts r JOIN app_users u ON u.id=r.receiver_id WHERE r.tenant_id=? AND r.property_id=? AND r.purchase_id=? ORDER BY r.received_at,r.id LIMIT 501",s.actor().tenantId(),propertyId,purchaseId);
        boolean truncated=rows.size()>500;return Map.of("records",truncated?rows.subList(0,500):rows,"truncated",truncated);
    }
    @GetMapping("/{id}") Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=access.scope(propertyId);s.requireStock();var b=access.one(select()+" WHERE b.tenant_id=? AND b.property_id=? AND b.id=?",s.actor().tenantId(),propertyId,id);
        b.put("allocations",allocations(s,id));return b;
    }
    @PostMapping @Transactional Map<String,Object> create(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Draft input){
        var s=live(propertyId);return idem.execute(s,"PURCHASE_BILL_CREATE",key,input,()->{
            var p=purchase(s,input.purchaseId(),true);Content c=validate(input.content());validateAllocations(s,input.purchaseId(),c.allocations());UUID id=UUID.randomUUID();
            db.update("INSERT INTO purchase_bills(id,tenant_id,property_id,purchase_id,supplier_name,supplier_key,bill_number,bill_number_key,bill_date,evidence_reference,quantity,unit_price,amount,note,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.purchaseId(),c.supplierName().trim(),canonical(c.supplierName()),c.billNumber().trim(),canonical(c.billNumber()),c.billDate(),c.evidenceReference().trim(),c.quantity(),c.unitPrice(),c.amount(),c.note().trim(),s.actor().id());
            insertAllocations(s,id,input.purchaseId(),c.allocations());journal.record(s,id,"PURCHASE_BILL_DRAFTED",Map.of("purchaseId",p.get("id"),"content",c));return result(id,0,"DRAFT");
        });
    }
    @PostMapping("/{id}/edit") @Transactional Map<String,Object> edit(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Edit input){
        var s=live(propertyId);return idem.execute(s,"PURCHASE_BILL_EDIT_"+id,key,input,()->{
            var b=locked(s,id,input.version());requireState(b,Set.of("DRAFT"));if(!s.actor().id().equals(b.get("created_by")))throw ApiException.forbidden();Content c=validate(input.content());UUID purchase=(UUID)b.get("purchase_id");validateAllocations(s,purchase,c.allocations());
            db.update("UPDATE purchase_bills SET supplier_name=?,supplier_key=?,bill_number=?,bill_number_key=?,bill_date=?,evidence_reference=?,quantity=?,unit_price=?,amount=?,note=?,version=version+1 WHERE id=?",c.supplierName().trim(),canonical(c.supplierName()),c.billNumber().trim(),canonical(c.billNumber()),c.billDate(),c.evidenceReference().trim(),c.quantity(),c.unitPrice(),c.amount(),c.note().trim(),id);
            db.update("DELETE FROM purchase_bill_allocations WHERE bill_id=?",id);insertAllocations(s,id,purchase,c.allocations());
            journal.record(s,id,"PURCHASE_BILL_EDITED",Map.of("before",b,"content",c,"version",input.version()+1));return result(id,input.version()+1,"DRAFT");
        });
    }
    @PostMapping("/{id}/submit") @Transactional Map<String,Object> submit(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);return idem.execute(s,"PURCHASE_BILL_SUBMIT_"+id,key,input,()->{
            var b=locked(s,id,input.version());requireState(b,Set.of("DRAFT"));if(!s.actor().id().equals(b.get("created_by")))throw ApiException.forbidden();UUID purchase=(UUID)b.get("purchase_id");var p=purchase(s,purchase,false);var lines=allocations(s,id);
            BigDecimal sum=lines.stream().map(a->(BigDecimal)a.get("quantity")).reduce(BigDecimal.ZERO,BigDecimal::add);if(sum.compareTo((BigDecimal)b.get("quantity"))!=0)throw ApiException.conflict("账单数量与分配的实际验收数量不一致，请补齐收货或核对原账单，不可匹配未收货量");
            for(var a:lines){BigDecimal reserved=db.queryForObject("SELECT COALESCE(sum(a.quantity),0) FROM purchase_bill_allocations a JOIN purchase_bills other ON other.id=a.bill_id WHERE a.receipt_id=? AND other.status IN "+RESERVED,BigDecimal.class,a.get("receipt_id"));if(reserved.add((BigDecimal)a.get("quantity")).compareTo((BigDecimal)a.get("receipt_quantity"))>0)throw ApiException.conflict("该批验收数量已被其他有效账单占用，请重新核对，未重复匹配");}
            Map<String,Object> variance=variance(b,p);boolean different=(Boolean)variance.get("different");String state=different?"DISPUTED":"SUBMITTED";
            db.update("UPDATE purchase_bills SET status=?,submitted_at=now(),order_snapshot=?::jsonb,variance=?::jsonb,version=version+1 WHERE id=?",state,encode(snapshot(p)),encode(variance),id);
            journal.record(s,id,"PURCHASE_BILL_SUBMITTED",Map.of("purchaseId",purchase,"orderSnapshot",snapshot(p),"variance",variance,"allocations",lines,"note",input.note().trim(),"version",input.version()+1));return result(id,input.version()+1,state);
        });
    }
    @PostMapping("/{id}/confirm") @Transactional Map<String,Object> confirm(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Confirmation input){
        var s=live(propertyId);s.requireCatalogAdmin();return idem.execute(s,"PURCHASE_BILL_CONFIRM_"+id,key,input,()->{
            var b=locked(s,id,input.version());requireState(b,Set.of("SUBMITTED","DISPUTED"));
            if(s.actor().id().equals(b.get("created_by"))||Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM purchase_bill_allocations a JOIN purchase_receipts r ON r.id=a.receipt_id WHERE a.bill_id=? AND r.receiver_id=?)",Boolean.class,id,s.actor().id())))throw ApiException.conflict("账单登记人、所匹配批次收货人不能自行复核，请由其他店长/HQ核对");
            if("DISPUTED".equals(b.get("status"))&&(!input.acceptDifferences()||input.varianceNote()==null||input.varianceNote().isBlank()))throw ApiException.conflict("存在供应商或价格差异，需明确接受差异并记录复核依据，不能覆盖原采购条款");
            db.update("UPDATE purchase_bills SET status='CONFIRMED',confirmed_by=?,confirmed_at=now(),confirmation_note=?,variance_note=?,evidence_verified=true,version=version+1 WHERE id=?",s.actor().id(),input.note().trim(),input.varianceNote()==null?null:input.varianceNote().trim(),id);
            journal.record(s,id,"PURCHASE_BILL_CONFIRMED",Map.of("purchaseId",b.get("purchase_id"),"amount",b.get("amount"),"variance",b.get("variance").toString(),"acceptDifferences",input.acceptDifferences(),"varianceNote",Objects.toString(input.varianceNote(),""),"note",input.note().trim(),"version",input.version()+1,"doesNotPay",true));return result(id,input.version()+1,"CONFIRMED");
        });
    }
    @PostMapping("/{id}/void") @Transactional Map<String,Object> voidBill(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);return idem.execute(s,"PURCHASE_BILL_VOID_"+id,key,input,()->{
            var b=locked(s,id,input.version());requireState(b,Set.of("DRAFT","SUBMITTED","DISPUTED","CONFIRMED"));if("CONFIRMED".equals(b.get("status")))s.requireCatalogAdmin();else if(!s.catalogAdmin()&&!s.actor().id().equals(b.get("created_by")))throw ApiException.forbidden();
            db.update("UPDATE purchase_bills SET status='VOID',voided_by=?,voided_at=now(),void_note=?,version=version+1 WHERE id=?",s.actor().id(),input.note().trim(),id);
            journal.record(s,id,"PURCHASE_BILL_VOIDED",Map.of("previousStatus",b.get("status"),"purchaseId",b.get("purchase_id"),"note",input.note().trim(),"version",input.version()+1,"doesNotReverseStockOrPayment",true));return result(id,input.version()+1,"VOID");
        });
    }
    private Access.Scope live(UUID p){var s=access.scope(p);s.requireStock();access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();return s;}
    private Map<String,Object> purchase(Access.Scope s,UUID id,boolean lock){var p=access.one("SELECT * FROM purchase_requests WHERE tenant_id=? AND property_id=? AND id=?"+(lock?" FOR UPDATE":""),s.actor().tenantId(),s.propertyId(),id);if(p.get("approved_by")==null)throw ApiException.conflict("仅已批准采购可以登记账单");return p;}
    private Map<String,Object> locked(Access.Scope s,UUID id,int version){var first=access.one("SELECT purchase_id FROM purchase_bills WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);purchase(s,(UUID)first.get("purchase_id"),true);var b=access.one("SELECT * FROM purchase_bills WHERE id=? FOR UPDATE",id);if(((Number)b.get("version")).intValue()!=version)throw ApiException.conflict("账单或匹配状态已变化，请刷新后核对");return b;}
    private Content validate(Content c){
        LocalDate today=LocalDate.now(ZoneId.of("Asia/Shanghai"));if(c.billDate().isAfter(today)||c.billDate().isBefore(LocalDate.of(2000,1,1)))throw ApiException.invalid("账单日期须在2000年至今天之间");
        if(c.amount().compareTo(c.quantity().multiply(c.unitPrice()).setScale(2,RoundingMode.HALF_UP))!=0)throw ApiException.invalid("账单金额须等于数量乘单价按人民币分四舍五入；税费运费拆分本轮不支持，请核对原凭证");
        if(c.allocations().stream().map(Allocation::receiptId).distinct().count()!=c.allocations().size())throw ApiException.invalid("同一验收批次只能分配一次");return c;
    }
    private void validateAllocations(Access.Scope s,UUID purchase,List<Allocation> allocations){for(var a:allocations){var r=access.one("SELECT quantity FROM purchase_receipts WHERE tenant_id=? AND property_id=? AND purchase_id=? AND id=?",s.actor().tenantId(),s.propertyId(),purchase,a.receiptId());if(a.quantity().compareTo((BigDecimal)r.get("quantity"))>0)throw ApiException.invalid("分配量不能超过该批实际验收数量");}}
    private void insertAllocations(Access.Scope s,UUID bill,UUID purchase,List<Allocation> allocations){for(var a:allocations)db.update("INSERT INTO purchase_bill_allocations(tenant_id,property_id,purchase_id,bill_id,receipt_id,quantity) VALUES(?,?,?,?,?,?)",s.actor().tenantId(),s.propertyId(),purchase,bill,a.receiptId(),a.quantity());}
    private List<Map<String,Object>> allocations(Access.Scope s,UUID id){return db.queryForList("SELECT a.receipt_id,a.quantity,r.quantity AS receipt_quantity,r.delivery_reference,r.receiver_id,u.display_name AS receiver_name,r.received_at FROM purchase_bill_allocations a JOIN purchase_receipts r ON r.id=a.receipt_id JOIN app_users u ON u.id=r.receiver_id WHERE a.tenant_id=? AND a.property_id=? AND a.bill_id=? ORDER BY a.receipt_id",s.actor().tenantId(),s.propertyId(),id);}
    private Map<String,Object> variance(Map<String,Object> b,Map<String,Object> p){BigDecimal price=(BigDecimal)b.get("unit_price"),original=(BigDecimal)p.get("agreed_unit_price"),amount=(BigDecimal)b.get("amount"),expected=((BigDecimal)b.get("quantity")).multiply(original).setScale(2,RoundingMode.HALF_UP);boolean supplier=!canonical(b.get("supplier_name").toString()).equals(canonical(p.get("supplier_name").toString()));return Map.of("different",supplier||price.compareTo(original)!=0||amount.compareTo(expected)!=0,"supplierMismatch",supplier,"unitPriceDifference",price.subtract(original).toPlainString(),"expectedAmount",expected.toPlainString(),"amountDifference",amount.subtract(expected).toPlainString());}
    private Map<String,Object> snapshot(Map<String,Object> p){return Map.of("purchaseId",p.get("id"),"supplierName",p.get("supplier_name"),"orderReference",p.get("order_reference"),"itemId",p.get("item_id"),"itemName",p.get("item_name"),"unit",p.get("unit"),"approvedQuantity",p.get("approved_quantity").toString(),"agreedUnitPrice",p.get("agreed_unit_price").toString(),"currency","CNY","priceBasis","TAX_INCLUDED_EX_FREIGHT");}
    private String canonical(String value){return Normalizer.normalize(value,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);}
    private void requireState(Map<String,Object> b,Set<String> allowed){if(!allowed.contains(b.get("status")))throw ApiException.conflict("当前账单状态不允许此操作；已提交原文不可改写，请作废后重新登记");}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
    private String encode(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
    private String select(){return "SELECT b.id,b.purchase_id,b.supplier_name,b.bill_number,b.bill_date::text AS bill_date,b.evidence_reference,b.quantity,b.unit_price::text AS unit_price,b.amount::text AS amount,b.note,b.created_by,b.created_at,b.version,b.status,b.submitted_at,b.order_snapshot::text AS order_snapshot,b.variance::text AS variance,b.confirmed_by,b.confirmed_at,b.confirmation_note,b.variance_note,b.evidence_verified,b.voided_at,b.void_note,p.item_name,p.unit,p.order_reference,p.supplier_name AS order_supplier_name,p.agreed_unit_price::text AS order_unit_price,u.display_name AS creator_name,c.display_name AS confirmer_name FROM purchase_bills b JOIN purchase_requests p ON p.id=b.purchase_id JOIN app_users u ON u.id=b.created_by LEFT JOIN app_users c ON c.id=b.confirmed_by";}
}
