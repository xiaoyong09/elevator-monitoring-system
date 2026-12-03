package cn.hotel.ops;

import java.math.BigDecimal;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/catalog")
class CatalogController {
    private final Access access;
    private final JdbcTemplate db;
    private final Idempotency idem;
    private final Journal journal;

    CatalogController(Access access,JdbcTemplate db,Idempotency idem,Journal journal) {
        this.access=access;this.db=db;this.idem=idem;this.journal=journal;
    }

    record LocationInput(@NotBlank @Size(max=100) String name,@NotBlank String kind) {}
    record Availability(@Min(0) int version,@NotNull Boolean enabled,@NotBlank @Size(max=1000) String note) {}
    record ItemInput(@NotBlank @Pattern(regexp="[A-Za-z0-9][A-Za-z0-9_-]{0,39}") String code,
        @NotBlank @Size(max=100) String name,@NotBlank @Size(max=20) String unit,
        @NotNull @DecimalMin("0") @Digits(integer=12,fraction=4) BigDecimal referencePrice,
        @NotNull @DecimalMin("0") @Digits(integer=12,fraction=3) BigDecimal minimumQuantity) {}
    record ItemSettings(@Min(0) int version,@NotNull Boolean enabled,
        @NotNull @DecimalMin("0") @Digits(integer=12,fraction=4) BigDecimal referencePrice,
        @NotNull @DecimalMin("0") @Digits(integer=12,fraction=3) BigDecimal minimumQuantity,
        @NotBlank @Size(max=1000) String note) {}

    @GetMapping Map<String,Object> list(@PathVariable UUID propertyId) {
        var scope=access.scope(propertyId);scope.requireManager();
        String prices=scope.catalogAdmin()?",reference_price":"";
        return Map.of("canConfigure",scope.catalogAdmin(),
            "locations",db.queryForList("SELECT id,name,kind,enabled,version FROM locations WHERE tenant_id=? AND property_id=? ORDER BY name",scope.actor().tenantId(),propertyId),
            "items",db.queryForList("SELECT id,code,name,unit,enabled,version,minimum_quantity"+prices+" FROM items WHERE tenant_id=? AND property_id=? ORDER BY code",scope.actor().tenantId(),propertyId));
    }

    @PostMapping("/locations") @Transactional
    Map<String,Object> createLocation(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody LocationInput input) {
        var scope=access.scope(propertyId);scope.requireCatalogAdmin();validateLocation(input);
        return idem.execute(scope,"CATALOG_LOCATION_CREATE",key,input,()->insertLocation(scope,input));
    }

    void validateLocation(LocationInput input) {
        if(!Set.of("ROOM","PUBLIC","STORE","PLANT").contains(input.kind()))throw ApiException.invalid("未知位置类型");
    }

    Map<String,Object> insertLocation(Access.Scope scope,LocationInput input) {
        UUID id=UUID.randomUUID();
        db.update("INSERT INTO locations(id,tenant_id,property_id,name,kind) VALUES(?,?,?,?,?)",id,scope.actor().tenantId(),scope.propertyId(),input.name().trim(),input.kind());
        journal.record(scope,id,"LOCATION_CREATED",Map.of("name",input.name().trim(),"kind",input.kind()));
        return Map.of("id",id,"version",0);
    }

    @PostMapping("/locations/{id}/availability") @Transactional
    Map<String,Object> locationAvailability(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Availability input) {
        var scope=access.scope(propertyId);scope.requireCatalogAdmin();
        return idem.execute(scope,"LOCATION_AVAILABILITY_"+id,key,input,()->{
            var location=access.one("SELECT * FROM locations WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",scope.actor().tenantId(),propertyId,id);
            requireVersion(location,input.version());
            if(!input.enabled()) {
                long occupied=db.queryForObject("SELECT count(*) FROM stock_balances WHERE tenant_id=? AND property_id=? AND location_id=? AND quantity>0",Long.class,scope.actor().tenantId(),propertyId,id);
                long tasks=db.queryForObject("SELECT count(*) FROM tasks WHERE tenant_id=? AND property_id=? AND location_id=? AND status NOT IN ('CLOSED','CANCELLED')",Long.class,scope.actor().tenantId(),propertyId,id);
                long assets=db.queryForObject("SELECT count(*) FROM assets WHERE tenant_id=? AND property_id=? AND location_id=? AND status<>'RETIRED'",Long.class,scope.actor().tenantId(),propertyId,id);
                long inspections=db.queryForObject("SELECT count(*) FROM inspections WHERE tenant_id=? AND property_id=? AND location_id=? AND status='REVIEW'",Long.class,scope.actor().tenantId(),propertyId,id);
                if(occupied+tasks+assets+inspections>0)throw ApiException.conflict("该位置仍有库存、未完任务、在用设备或待复核检查，请先处理后再停用");
            }
            db.update("UPDATE locations SET enabled=?,version=version+1 WHERE tenant_id=? AND property_id=? AND id=?",input.enabled(),scope.actor().tenantId(),propertyId,id);
            journal.record(scope,id,"LOCATION_AVAILABILITY_CHANGED",Map.of("before",location.get("enabled"),"enabled",input.enabled(),"note",input.note(),"version",input.version()+1));
            return Map.of("id",id,"enabled",input.enabled(),"version",input.version()+1);
        });
    }

    @PostMapping("/items") @Transactional
    Map<String,Object> createItem(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody ItemInput input) {
        var scope=access.scope(propertyId);scope.requireCatalogAdmin();
        return idem.execute(scope,"CATALOG_ITEM_CREATE",key,input,()->insertItem(scope,input));
    }

    Map<String,Object> insertItem(Access.Scope scope,ItemInput input) {
        UUID id=UUID.randomUUID();
        db.update("INSERT INTO items(id,tenant_id,property_id,code,name,unit,reference_price,minimum_quantity) VALUES(?,?,?,?,?,?,?,?)",id,scope.actor().tenantId(),scope.propertyId(),input.code(),input.name().trim(),input.unit().trim(),input.referencePrice(),input.minimumQuantity());
        journal.record(scope,id,"ITEM_CREATED",Map.of("code",input.code(),"name",input.name().trim(),"unit",input.unit().trim(),"referencePrice",input.referencePrice(),"minimumQuantity",input.minimumQuantity()));
        return Map.of("id",id,"version",0);
    }

    @PostMapping("/items/{id}/settings") @Transactional
    Map<String,Object> itemSettings(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody ItemSettings input) {
        var scope=access.scope(propertyId);scope.requireCatalogAdmin();
        return idem.execute(scope,"ITEM_SETTINGS_"+id,key,input,()->{
            var item=access.one("SELECT * FROM items WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",scope.actor().tenantId(),propertyId,id);
            requireVersion(item,input.version());
            if(!input.enabled()&&db.queryForObject("SELECT count(*) FROM stock_balances WHERE tenant_id=? AND property_id=? AND item_id=? AND quantity>0",Long.class,scope.actor().tenantId(),propertyId,id)>0)throw ApiException.conflict("该物料仍有库存，请先处理存量后再停用");
            db.update("UPDATE items SET enabled=?,reference_price=?,minimum_quantity=?,version=version+1 WHERE tenant_id=? AND property_id=? AND id=?",input.enabled(),input.referencePrice(),input.minimumQuantity(),scope.actor().tenantId(),propertyId,id);
            journal.record(scope,id,"ITEM_SETTINGS_CHANGED",Map.of("before",Map.of("enabled",item.get("enabled"),"referencePrice",item.get("reference_price"),"minimumQuantity",item.get("minimum_quantity")),"after",Map.of("enabled",input.enabled(),"referencePrice",input.referencePrice(),"minimumQuantity",input.minimumQuantity()),"note",input.note(),"version",input.version()+1));
            return Map.of("id",id,"enabled",input.enabled(),"version",input.version()+1);
        });
    }

    private void requireVersion(Map<String,Object> row,int expected) {
        if(((Number)row.get("version")).intValue()!=expected)throw ApiException.conflict("资料已被修改，请刷新后操作");
    }
}
