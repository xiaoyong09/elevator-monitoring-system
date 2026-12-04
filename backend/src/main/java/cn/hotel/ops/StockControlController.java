package cn.hotel.ops;

import java.math.BigDecimal;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}")
class StockControlController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    StockControlController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Unit(@NotNull UUID itemId,@NotBlank @Size(max=20) String name,@NotNull @DecimalMin("0.000001") @Digits(integer=12,fraction=6) BigDecimal factor,@NotBlank @Size(max=1000) String note){}
    record Start(@NotNull UUID itemId,@NotNull UUID locationId){}
    record Count(@Min(0) int version,@NotNull @DecimalMin("0") @Digits(integer=12,fraction=3) BigDecimal countedQuantity,@NotBlank @Size(max=2000) String note){}
    record Decision(@Min(0) int version,@NotBlank @Size(max=2000) String note){}
    @PostMapping("/item-units") @Transactional Map<String,Object> unit(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Unit input){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"ITEM_UNIT_CREATE",key,input,()->{
            var item=access.one("SELECT unit,enabled FROM items WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),propertyId,input.itemId());
            if(!Boolean.TRUE.equals(item.get("enabled"))||input.name().trim().equals(item.get("unit")))throw ApiException.invalid("物料需启用，包装单位不能与基本单位相同");
            UUID id=UUID.randomUUID();db.update("INSERT INTO item_units(id,tenant_id,property_id,item_id,name,factor,approved_by,approval_note) VALUES(?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.itemId(),input.name().trim(),input.factor(),s.actor().id(),input.note());
            journal.record(s,id,"ITEM_UNIT_APPROVED",Map.of("itemId",input.itemId(),"name",input.name().trim(),"factor",input.factor(),"note",input.note()));return Map.of("id",id);
        });
    }
    @GetMapping("/stock-return-sources") List<Map<String,Object>> returns(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireStock();
        return db.queryForList("SELECT m.id,m.item_id,m.from_location_id,m.to_location_id,m.quantity,m.created_at,i.name AS item_name,i.unit,a.name AS from_name,b.name AS to_name,stock_transfer_returned(m.id) AS returned_quantity,COALESCE((SELECT sum(r.quantity) FROM stock_movements r WHERE r.source_movement_id=m.id AND r.kind='RETURN'),0) AS recorded_returned_quantity FROM stock_movements m JOIN items i ON i.id=m.item_id JOIN locations a ON a.id=m.from_location_id JOIN locations b ON b.id=m.to_location_id WHERE m.tenant_id=? AND m.property_id=? AND m.kind='TRANSFER' ORDER BY m.created_at DESC,m.id LIMIT 200",s.actor().tenantId(),propertyId);
    }
    @GetMapping("/stock-counts") Map<String,Object> list(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireStock();
        var rows=db.queryForList("SELECT c.*,i.name AS item_name,i.unit,l.name AS location_name,u.display_name AS counter_name,a.display_name AS approver_name,c.counted_quantity-c.book_quantity AS difference FROM stock_counts c JOIN items i ON i.id=c.item_id JOIN locations l ON l.id=c.location_id JOIN app_users u ON u.id=c.counter_id LEFT JOIN app_users a ON a.id=c.approved_by WHERE c.tenant_id=? AND c.property_id=? ORDER BY c.created_at DESC,c.id LIMIT 201",s.actor().tenantId(),propertyId);
        boolean truncated=rows.size()>200;return Map.of("records",truncated?rows.subList(0,200):rows,"truncated",truncated,"canApprove",s.catalogAdmin(),"actorId",s.actor().id());
    }
    @PostMapping("/stock-counts") @Transactional Map<String,Object> start(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Start input){
        var s=access.scope(propertyId);s.requireStock();
        return idem.execute(s,"STOCK_COUNT_START",key,input,()->{
            lockItem(s,input.itemId());store(s,input.locationId());var balance=balance(s,input.itemId(),input.locationId());UUID id=UUID.randomUUID();
            db.update("INSERT INTO stock_counts(id,tenant_id,property_id,item_id,location_id,book_quantity,book_version,counter_id) VALUES(?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.itemId(),input.locationId(),balance.get("quantity"),balance.get("version"),s.actor().id());
            journal.record(s,id,"STOCK_COUNT_STARTED",Map.of("itemId",input.itemId(),"locationId",input.locationId(),"bookQuantity",balance.get("quantity"),"bookVersion",balance.get("version")));return Map.of("id",id,"version",0,"status","DRAFT");
        });
    }
    @PostMapping("/stock-counts/{id}/submit") @Transactional Map<String,Object> submit(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Count input){
        var s=access.scope(propertyId);s.requireStock();
        return idem.execute(s,"STOCK_COUNT_SUBMIT_"+id,key,input,()->{
            var count=count(s,id,input.version());
            if(!"DRAFT".equals(count.get("status"))||!s.actor().id().equals(count.get("counter_id")))throw ApiException.conflict("仅原盘点人可提交当前草稿");
            db.update("UPDATE stock_counts SET counted_quantity=?,count_note=?,counted_at=now(),status='REVIEW',version=version+1 WHERE id=?",input.countedQuantity(),input.note(),id);
            journal.record(s,id,"STOCK_COUNT_SUBMITTED",Map.of("countedQuantity",input.countedQuantity(),"note",input.note()));return Map.of("id",id,"version",input.version()+1,"status","REVIEW");
        });
    }
    @PostMapping("/stock-counts/{id}/approve") @Transactional Map<String,Object> approve(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"STOCK_COUNT_APPROVE_"+id,key,input,()->{
            var count=count(s,id,input.version());
            if(!"REVIEW".equals(count.get("status"))||s.actor().id().equals(count.get("counter_id")))throw ApiException.conflict("需由不同的店长或总部审核已提交盘点，不能自行批准");
            UUID item=(UUID)count.get("item_id"),location=(UUID)count.get("location_id");var catalog=lockItem(s,item);store(s,location);var balance=balance(s,item,location);
            if(!balance.get("version").equals(count.get("book_version"))||((BigDecimal)balance.get("quantity")).compareTo((BigDecimal)count.get("book_quantity"))!=0)throw ApiException.conflict("盘点期间库存已变化，请撤销原盘点并重新实盘，不能覆盖新流水");
            BigDecimal delta=((BigDecimal)count.get("counted_quantity")).subtract((BigDecimal)count.get("book_quantity"));UUID movement=null;
            if(delta.signum()!=0){
                movement=UUID.randomUUID();String kind=delta.signum()>0?"COUNT_GAIN":"COUNT_LOSS";
                db.update("UPDATE stock_balances SET quantity=quantity+?,version=version+1 WHERE item_id=? AND location_id=?",delta,item,location);
                db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,to_location_id,kind,quantity,reference_unit_price,note,actor_id,entered_quantity,entered_unit,conversion_factor) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)",movement,s.actor().tenantId(),propertyId,item,delta.signum()<0?location:null,delta.signum()>0?location:null,kind,delta.abs(),catalog.get("reference_price"),input.note(),s.actor().id(),delta.abs(),catalog.get("unit"));
                journal.record(s,movement,"STOCK_"+kind,Map.of("countId",id,"delta",delta,"note",input.note()));
            }
            db.update("UPDATE stock_counts SET status='APPROVED',version=version+1,approved_by=?,approved_at=now(),approval_note=?,movement_id=? WHERE id=?",s.actor().id(),input.note(),movement,id);
            journal.record(s,id,"STOCK_COUNT_APPROVED",Map.of("difference",delta,"movementId",Objects.toString(movement,"NONE"),"note",input.note()));return Map.of("id",id,"status","APPROVED","version",input.version()+1,"difference",delta);
        });
    }
    @PostMapping("/stock-counts/{id}/cancel") @Transactional Map<String,Object> cancel(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=access.scope(propertyId);s.requireStock();return idem.execute(s,"STOCK_COUNT_CANCEL_"+id,key,input,()->{
            var count=count(s,id,input.version());if(!Set.of("DRAFT","REVIEW").contains(count.get("status"))||!s.catalogAdmin()&&!s.actor().id().equals(count.get("counter_id")))throw ApiException.conflict("只能由原盘点人或店长撤销未过账的盘点");
            db.update("UPDATE stock_counts SET status='CANCELLED',version=version+1,approval_note=? WHERE id=?",input.note(),id);journal.record(s,id,"STOCK_COUNT_CANCELLED",Map.of("note",input.note()));return Map.of("id",id,"version",input.version()+1,"status","CANCELLED");
        });
    }
    private Map<String,Object> count(Access.Scope s,UUID id,int version){var result=access.one("SELECT * FROM stock_counts WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);if(((Number)result.get("version")).intValue()!=version)throw ApiException.conflict("盘点版本已变化，请刷新");return result;}
    private Map<String,Object> lockItem(Access.Scope s,UUID item){var result=access.one("SELECT unit,reference_price,enabled FROM items WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),s.propertyId(),item);if(!Boolean.TRUE.equals(result.get("enabled")))throw ApiException.conflict("物料已停用");return result;}
    private void store(Access.Scope s,UUID location){if(!"STORE".equals(access.location(s,location).get("kind")))throw ApiException.invalid("盘点必须使用库位");}
    private Map<String,Object> balance(Access.Scope s,UUID item,UUID location){db.update("INSERT INTO stock_balances(tenant_id,property_id,item_id,location_id,quantity) VALUES(?,?,?,?,0) ON CONFLICT DO NOTHING",s.actor().tenantId(),s.propertyId(),item,location);return access.one("SELECT quantity,version FROM stock_balances WHERE tenant_id=? AND property_id=? AND item_id=? AND location_id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),item,location);}
}
