package cn.hotel.ops;

import java.math.BigDecimal;
import java.util.*;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
class StockService {
    private final JdbcTemplate db;private final Access access;private final Idempotency idem;private final Journal journal;
    StockService(JdbcTemplate db,Access access,Idempotency idem,Journal journal){this.db=db;this.access=access;this.idem=idem;this.journal=journal;}
    record Movement(@NotNull UUID itemId,UUID fromLocationId,UUID toLocationId,@NotBlank String kind,
        @NotNull @DecimalMin("0.001") @Digits(integer=12,fraction=3) BigDecimal quantity,@NotBlank @Size(max=2000) String note,
        @com.fasterxml.jackson.annotation.JsonInclude(com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL) UUID unitId,
        @com.fasterxml.jackson.annotation.JsonInclude(com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL) UUID sourceMovementId){}
    Map<String,Object> list(UUID propertyId){
        var s=access.scope(propertyId);
        String fields=s.stock()?",i.reference_price":"";
        var items=db.queryForList("SELECT i.id,i.code,i.name,i.unit,i.minimum_quantity,i.enabled"+fields+",COALESCE(sum(b.quantity),0) AS total_quantity FROM items i LEFT JOIN stock_balances b ON b.item_id=i.id WHERE i.tenant_id=? AND i.property_id=? GROUP BY i.id ORDER BY i.code",s.actor().tenantId(),propertyId);
        var balances=db.queryForList("SELECT b.item_id,b.location_id,b.quantity,b.version,l.name AS location_name FROM stock_balances b JOIN locations l ON l.id=b.location_id WHERE b.tenant_id=? AND b.property_id=? ORDER BY l.name",s.actor().tenantId(),propertyId);
        var units=db.queryForList("SELECT id,item_id,name,factor FROM item_units WHERE tenant_id=? AND property_id=? ORDER BY name",s.actor().tenantId(),propertyId);
        return Map.of("items",items,"balances",balances,"units",units,"canWrite",s.stock(),"canConfigure",s.catalogAdmin());
    }
    List<Map<String,Object>> history(UUID propertyId){
        var s=access.scope(propertyId);s.requireStock();
        return db.queryForList("SELECT m.*,i.name AS item_name,i.unit,u.display_name AS actor,lf.name AS from_name,lt.name AS to_name FROM stock_movements m JOIN items i ON i.id=m.item_id JOIN app_users u ON u.id=m.actor_id LEFT JOIN locations lf ON lf.id=m.from_location_id LEFT JOIN locations lt ON lt.id=m.to_location_id WHERE m.tenant_id=? AND m.property_id=? ORDER BY m.created_at DESC LIMIT 100",s.actor().tenantId(),propertyId);
    }
    @Transactional Map<String,Object> move(UUID propertyId,String key,Movement r){
        var s=access.scope(propertyId);s.requireStock();return moveWithinScope(s,key,r);
    }
    // Internal narrow entry point: caller verifies the designated recipient and accepted cart issue.
    Map<String,Object> receiveCart(Access.Scope s,String key,Movement r){if(!"TRANSFER".equals(r.kind()))throw ApiException.invalid("领物仅可沿原路径调拨");return moveWithinScope(s,key,r);}
    // Only the independent reconciliation approval may invoke this; public writes still require stock role.
    Map<String,Object> returnCart(Access.Scope s,String key,Movement r){if(!"RETURN".equals(r.kind()))throw ApiException.invalid("未用退库须关联原领物");return moveWithinScope(s,key,r);}
    private Map<String,Object> moveWithinScope(Access.Scope s,String key,Movement r){
        UUID propertyId=s.propertyId();
        if(!Set.of("RECEIPT","TRANSFER","CONSUME","RETURN").contains(r.kind()))throw ApiException.invalid("未知库存操作");
        if("RETURN".equals(r.kind())!=(r.sourceMovementId()!=null))throw ApiException.invalid("退库必须关联原调拨；其他动作不能填写退库来源");
        if(("RECEIPT".equals(r.kind())&&(r.fromLocationId()!=null||r.toLocationId()==null))||
           ("CONSUME".equals(r.kind())&&(r.fromLocationId()==null||r.toLocationId()!=null))||
           (Set.of("TRANSFER","RETURN").contains(r.kind())&&(r.fromLocationId()==null||r.toLocationId()==null||r.fromLocationId().equals(r.toLocationId()))))throw ApiException.invalid("请检查来源和目标库位");
        List<UUID> locations=new ArrayList<>();if(r.fromLocationId()!=null)locations.add(r.fromLocationId());if(r.toLocationId()!=null)locations.add(r.toLocationId());
        locations.sort(Comparator.naturalOrder());
        return idem.execute(s,"STOCK_MOVE",key,r,()->{
            var item=access.one("SELECT id,unit,reference_price,enabled FROM items WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),propertyId,r.itemId());
            if(!Boolean.TRUE.equals(item.get("enabled")))throw ApiException.conflict("该物料已停用，不能登记新流水");
            BigDecimal factor=BigDecimal.ONE;String unit=item.get("unit").toString();
            if(r.unitId()!=null){var conversion=access.one("SELECT name,factor FROM item_units WHERE tenant_id=? AND property_id=? AND item_id=? AND id=?",s.actor().tenantId(),propertyId,r.itemId(),r.unitId());factor=(BigDecimal)conversion.get("factor");unit=conversion.get("name").toString();}
            BigDecimal quantity;
            try{quantity=r.quantity().multiply(factor).setScale(3,java.math.RoundingMode.UNNECESSARY);if(quantity.precision()-quantity.scale()>15)throw new ArithmeticException();}catch(ArithmeticException e){throw ApiException.invalid("换算后基本单位数量须精确到0.001且不超出库存范围，不自动舍入");}
            Object price=item.get("reference_price");
            if("RETURN".equals(r.kind())){
                var original=access.one("SELECT * FROM stock_movements WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,r.sourceMovementId());
                if(!"TRANSFER".equals(original.get("kind"))||!r.itemId().equals(original.get("item_id"))||!r.fromLocationId().equals(original.get("to_location_id"))||!r.toLocationId().equals(original.get("from_location_id")))throw ApiException.invalid("退库须使用原调拨相同物料并沿原路径反向退回");
                BigDecimal returned=db.queryForObject("SELECT COALESCE(sum(quantity),0) FROM stock_movements WHERE source_movement_id=? AND kind='RETURN'",BigDecimal.class,r.sourceMovementId());
                if(returned.add(quantity).compareTo((BigDecimal)original.get("quantity"))>0)throw ApiException.conflict("累计退库超过原调拨数量，未产生变化");
                price=original.get("reference_unit_price");
            }
            for(UUID location:locations){var l=access.location(s,location);if(!"STORE".equals(l.get("kind")))throw ApiException.invalid("库存流转只允许使用库位");}
            // Fixed lock order applies to both existing balances and new rows.
            for(UUID location:locations){
                db.update("INSERT INTO stock_balances(tenant_id,property_id,item_id,location_id,quantity) VALUES(?,?,?,?,0) ON CONFLICT DO NOTHING",s.actor().tenantId(),propertyId,r.itemId(),location);
                db.queryForMap("SELECT quantity FROM stock_balances WHERE tenant_id=? AND property_id=? AND item_id=? AND location_id=? FOR UPDATE",s.actor().tenantId(),propertyId,r.itemId(),location);
            }
            if(r.fromLocationId()!=null){
                int n=db.update("UPDATE stock_balances SET quantity=quantity-?,version=version+1 WHERE tenant_id=? AND property_id=? AND item_id=? AND location_id=? AND quantity>=?",quantity,s.actor().tenantId(),propertyId,r.itemId(),r.fromLocationId(),quantity);
                if(n!=1)throw ApiException.conflict("可用库存不足，未产生库存变化");
            }
            if(r.toLocationId()!=null)db.update("UPDATE stock_balances SET quantity=quantity+?,version=version+1 WHERE tenant_id=? AND property_id=? AND item_id=? AND location_id=?",quantity,s.actor().tenantId(),propertyId,r.itemId(),r.toLocationId());
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,to_location_id,kind,quantity,reference_unit_price,note,actor_id,entered_quantity,entered_unit,conversion_factor,source_movement_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                id,s.actor().tenantId(),propertyId,r.itemId(),r.fromLocationId(),r.toLocationId(),r.kind(),quantity,price,r.note().trim(),s.actor().id(),r.quantity(),unit,factor,r.sourceMovementId());
            journal.record(s,id,"STOCK_"+r.kind(),Map.of("itemId",r.itemId(),"quantity",quantity,"enteredQuantity",r.quantity(),"enteredUnit",unit,"factor",factor,"sourceMovementId",Objects.toString(r.sourceMovementId(),"NONE"),"note",r.note().trim()));
            return Map.of("id",id,"kind",r.kind(),"quantity",quantity);
        });
    }
}
