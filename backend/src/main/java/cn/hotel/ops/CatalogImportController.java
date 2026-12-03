package cn.hotel.ops;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.Validator;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/catalog/import")
class CatalogImportController {
    private final Access access;private final JdbcTemplate db;private final ObjectMapper json;
    private final Validator validator;private final CatalogController catalog;private final Idempotency idem;private final Journal journal;
    CatalogImportController(Access access,JdbcTemplate db,ObjectMapper json,Validator validator,CatalogController catalog,Idempotency idem,Journal journal) {
        this.access=access;this.db=db;this.json=json;this.validator=validator;this.catalog=catalog;this.idem=idem;this.journal=journal;
    }
    record Preview(@NotBlank String kind,@NotEmpty @Size(max=200) List<@NotNull Map<String,String>> rows) {}
    record Commit(@NotNull UUID batchId,@NotBlank @Size(max=1000) String note) {}

    @PostMapping("/preview") @Transactional
    Map<String,Object> preview(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Preview input) {
        var scope=access.scope(propertyId);scope.requireCatalogAdmin();
        if(!Set.of("LOCATIONS","ITEMS").contains(input.kind()))throw ApiException.invalid("不支持的导入类型");
        return idem.execute(scope,"CATALOG_IMPORT_PREVIEW",key,input,()->{
            var checks=validateRows(scope,input.kind(),input.rows());
            UUID id=UUID.randomUUID();Instant expires=Instant.now().plusSeconds(1800);
            db.update("INSERT INTO catalog_imports(id,tenant_id,property_id,actor_id,kind,payload,validation,expires_at) VALUES(?,?,?,?,?,?::jsonb,?::jsonb,?)",id,scope.actor().tenantId(),propertyId,scope.actor().id(),input.kind(),write(input.rows()),write(checks),java.sql.Timestamp.from(expires));
            boolean valid=checks.stream().allMatch(c->((List<?>)c.get("errors")).isEmpty());
            journal.record(scope,id,"CATALOG_IMPORT_PREVIEWED",Map.of("kind",input.kind(),"rows",input.rows().size(),"valid",valid));
            return Map.of("batchId",id,"valid",valid,"rows",checks,"expiresAt",expires.toString());
        });
    }

    @PostMapping("/commit") @Transactional
    Map<String,Object> commit(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Commit input) {
        var scope=access.scope(propertyId);scope.requireCatalogAdmin();
        return idem.execute(scope,"CATALOG_IMPORT_COMMIT",key,input,()->{
            var batch=access.one("SELECT * FROM catalog_imports WHERE tenant_id=? AND property_id=? AND actor_id=? AND id=? FOR UPDATE",scope.actor().tenantId(),propertyId,scope.actor().id(),input.batchId());
            if("APPLIED".equals(batch.get("status")))return readMap(batch.get("result").toString());
            if(db.queryForObject("SELECT expires_at<=now() FROM catalog_imports WHERE id=?",Boolean.class,input.batchId()))throw ApiException.conflict("预检已过期，请重新预检");
            String kind=batch.get("kind").toString();List<Map<String,String>> rows=readRows(batch.get("payload").toString());
            var checks=validateRows(scope,kind,rows);
            if(checks.stream().anyMatch(c->!((List<?>)c.get("errors")).isEmpty()))throw ApiException.conflict("导入内容有错误或资料已变化，请重新预检；本次未写入任何资料");
            List<Object> ids=new ArrayList<>();
            for(var row:rows)ids.add(("LOCATIONS".equals(kind)?catalog.insertLocation(scope,location(row)):catalog.insertItem(scope,item(row))).get("id"));
            Map<String,Object> result=Map.of("batchId",input.batchId(),"status","APPLIED","count",ids.size(),"ids",ids);
            db.update("UPDATE catalog_imports SET status='APPLIED',result=?::jsonb,applied_at=now() WHERE id=?",write(result),input.batchId());
            journal.record(scope,input.batchId(),"CATALOG_IMPORT_APPLIED",Map.of("kind",kind,"count",ids.size(),"note",input.note()));
            return result;
        });
    }

    private List<Map<String,Object>> validateRows(Access.Scope scope,String kind,List<Map<String,String>> rows) {
        List<Map<String,Object>> checks=new ArrayList<>();Set<String> unique=new HashSet<>();int line=1;
        Set<String> allowed="LOCATIONS".equals(kind)?Set.of("name","kind"):Set.of("code","name","unit","referencePrice","minimumQuantity");
        for(var row:rows) {
            List<String> errors=new ArrayList<>();Object input=null;
            if(!allowed.containsAll(row.keySet()))errors.add("包含未知字段，请使用当前导入模板");
            if(row.values().stream().anyMatch(v->v!=null&&v.length()>2000))errors.add("字段内容过长");
            try {
                input="LOCATIONS".equals(kind)?location(row):item(row);
                for(var violation:validator.validate(input))errors.add(violation.getPropertyPath()+" 字段缺失或格式不正确");
                if(input instanceof CatalogController.LocationInput location)catalog.validateLocation(location);
            } catch(ApiException|NumberFormatException e) {errors.add("类型、数值或必填字段不正确");}
            String identity="LOCATIONS".equals(kind)?value(row,"name"):value(row,"code");
            if(!unique.add(identity))errors.add("本批次名称或编码重复");
            String sql="LOCATIONS".equals(kind)?"SELECT count(*) FROM locations WHERE tenant_id=? AND property_id=? AND name=?":"SELECT count(*) FROM items WHERE tenant_id=? AND property_id=? AND code=?";
            if(db.queryForObject(sql,Long.class,scope.actor().tenantId(),scope.propertyId(),identity)>0)errors.add("已存在同名位置或同编码物料，停用资料也不能重复创建");
            checks.add(Map.of("row",line++,"values",row,"errors",errors));
        }
        return checks;
    }
    private String value(Map<String,String> row,String key){return Objects.toString(row.get(key),"").trim();}
    private CatalogController.LocationInput location(Map<String,String> row){return new CatalogController.LocationInput(value(row,"name"),value(row,"kind"));}
    private CatalogController.ItemInput item(Map<String,String> row){return new CatalogController.ItemInput(value(row,"code"),value(row,"name"),value(row,"unit"),new BigDecimal(value(row,"referencePrice")),new BigDecimal(value(row,"minimumQuantity")));}
    private String write(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
    private List<Map<String,String>> readRows(String value){try{return json.readValue(value,new TypeReference<>(){});}catch(Exception e){throw new IllegalStateException(e);}}
    private Map<String,Object> readMap(String value){try{return json.readValue(value,new TypeReference<>(){});}catch(Exception e){throw new IllegalStateException(e);}}
}
