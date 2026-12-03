package cn.hotel.ops;

import java.math.BigDecimal;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/group-reference-prices")
class GroupReferencePriceController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ObjectMapper json;
    GroupReferencePriceController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ObjectMapper json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Member(@NotNull UUID propertyId,@NotNull UUID itemId){}
    record Request(@NotBlank @Pattern(regexp="[A-Z0-9][A-Z0-9_-]{0,59}") String code,@NotBlank @Size(max=150) String name,
        @NotBlank @Size(max=2000) String definition,@NotBlank @Size(max=20) String unit,
        @NotNull @DecimalMin("0") @Digits(integer=12,fraction=4) BigDecimal unitPrice,
        @NotBlank @Size(max=1000) String sourceReference,@NotBlank @Size(max=2000) String note,
        @NotNull @Size(min=1,max=50) List<@NotNull @Valid Member> members){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotBlank @Size(max=2000) String note){}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=scope(propertyId,false);if(offset<0||offset>10000||limit<1||limit>100)throw ApiException.invalid("每页1至100条，起点0至10000");
        var rows=db.queryForList("SELECT p.*,p.unit_price::text AS price_text,u.display_name AS requester_name,a.display_name AS decider_name,r.display_name AS retiree_name FROM group_reference_prices p JOIN app_users u ON u.id=p.requested_by LEFT JOIN app_users a ON a.id=p.decided_by LEFT JOIN app_users r ON r.id=p.retired_by WHERE p.tenant_id=? AND EXISTS(SELECT 1 FROM group_reference_price_items i WHERE i.price_id=p.id AND i.property_id=?) AND NOT EXISTS(SELECT 1 FROM group_reference_price_items i WHERE i.price_id=p.id AND NOT EXISTS(SELECT 1 FROM memberships m WHERE m.tenant_id=i.tenant_id AND m.property_id=i.property_id AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))) ORDER BY p.requested_at DESC,p.id LIMIT ? OFFSET ?",s.actor().tenantId(),propertyId,s.actor().id(),limit+1,offset);
        boolean more=rows.size()>limit;if(more)rows=rows.subList(0,limit);
        for(var row:rows){row.remove("unit_price");row.put("members",db.queryForList("SELECT property_id,item_id,item_snapshot::text AS item_snapshot FROM group_reference_price_items WHERE price_id=? ORDER BY property_id,item_id",row.get("id")));}
        return Map.of("records",rows,"hasMore",more,"canRequest",canRequest(s),"actorId",s.actor().id());
    }
    @GetMapping("/items") Map<String,Object> items(@PathVariable UUID propertyId){
        var s=scope(propertyId,false);
        var rows=db.queryForList("SELECT i.id,i.property_id,i.code,i.name,i.unit,p.name AS property_name,p.code AS property_code FROM items i JOIN properties p ON p.id=i.property_id JOIN memberships m ON m.property_id=i.property_id AND m.tenant_id=i.tenant_id WHERE i.tenant_id=? AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ') AND i.enabled ORDER BY p.code,i.code,i.id LIMIT 501",s.actor().tenantId(),s.actor().id());
        return Map.of("records",rows.size()>500?rows.subList(0,500):rows,"truncated",rows.size()>500);
    }
    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=scope(propertyId,true);if(!canRequest(s))throw ApiException.forbidden();
        var properties=input.members().stream().map(Member::propertyId).distinct().sorted().toList();
        if(!properties.contains(propertyId))throw ApiException.invalid("所选物料须包含当前归属门店");
        if(input.members().stream().map(Member::itemId).distinct().count()!=input.members().size())throw ApiException.invalid("物料不可重复选择");
        checkProperties(properties,true);
        return idem.execute(s,"GROUP_REFERENCE_PRICE_REQUEST",key,input,()->{
            UUID id=UUID.randomUUID();var members=new ArrayList<Map<String,Object>>();
            for(var member:input.members().stream().sorted(Comparator.comparing(Member::itemId)).toList()){
                var item=access.one("SELECT i.id,i.code,i.name,i.unit,i.enabled,p.name AS property_name,p.code AS property_code FROM items i JOIN properties p ON p.id=i.property_id WHERE i.tenant_id=? AND i.property_id=? AND i.id=? FOR SHARE OF i",s.actor().tenantId(),member.propertyId(),member.itemId());
                if(!Boolean.TRUE.equals(item.get("enabled"))||!input.unit().trim().equals(item.get("unit")))throw ApiException.conflict("所选物料须启用且基本单位完全一致；不自动换算或按同名归类");
                members.add(Map.of("id",member.itemId(),"propertyId",member.propertyId(),"code",item.get("code"),"name",item.get("name"),"unit",item.get("unit"),"propertyName",item.get("property_name"),"propertyCode",item.get("property_code")));
            }
            db.update("INSERT INTO group_reference_prices(id,tenant_id,anchor_property_id,code,name,definition,unit,unit_price,source_reference,request_note,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.code(),input.name().trim(),input.definition().trim(),input.unit().trim(),input.unitPrice(),input.sourceReference().trim(),input.note().trim(),s.actor().id());
            for(var m:members)db.update("INSERT INTO group_reference_price_items(tenant_id,price_id,property_id,item_id,item_snapshot) VALUES(?,?,?,?,?::jsonb)",s.actor().tenantId(),id,m.get("propertyId"),m.get("id"),encode(m));
            audit(id,"REQUESTED",input.note().trim());return result(id,0,"REVIEW");
        });
    }
    @PostMapping("/{id}/{action:approve|reject|cancel|retire}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=scope(propertyId,true);
        access.one("SELECT * FROM group_reference_prices WHERE tenant_id=? AND id=? AND EXISTS(SELECT 1 FROM group_reference_price_items WHERE price_id=? AND property_id=?)",s.actor().tenantId(),id,id,propertyId);
        var properties=properties(id);checkProperties(properties,true);
        return idem.execute(s,"GROUP_REFERENCE_PRICE_"+action+"_"+id,key,input,()->{
            var p=access.one("SELECT * FROM group_reference_prices WHERE tenant_id=? AND id=? FOR UPDATE",s.actor().tenantId(),id);
            if(((Number)p.get("version")).intValue()!=input.version())throw ApiException.conflict("价格状态已变化，请刷新核对");
            String status;
            if(action.equals("retire")){
                if(!"APPROVED".equals(p.get("status")))throw ApiException.conflict("仅已批准价格可独立撤销");independent(s,p);status="RETIRED";
                db.update("UPDATE group_reference_prices SET status='RETIRED',version=2,retired_by=?,retired_at=now(),retirement_note=? WHERE id=?",s.actor().id(),input.note().trim(),id);
            }else{
                if(!"REVIEW".equals(p.get("status")))throw ApiException.conflict("价格已处理，不可覆盖原依据或结论");
                if(action.equals("cancel")){if(!s.actor().id().equals(p.get("requested_by")))throw ApiException.forbidden();status="CANCELLED";}
                else{independent(s,p);status=action.equals("approve")?"APPROVED":"REJECTED";}
                if(action.equals("approve")){
                    var items=db.queryForList("SELECT i.enabled,i.unit,m.item_snapshot->>'unit' AS saved_unit FROM group_reference_price_items m JOIN items i ON i.id=m.item_id WHERE m.price_id=? ORDER BY i.id FOR SHARE OF i",id);
                    if(items.isEmpty()||items.stream().anyMatch(i->!Boolean.TRUE.equals(i.get("enabled"))||!p.get("unit").equals(i.get("unit"))||!p.get("unit").equals(i.get("saved_unit"))))throw ApiException.conflict("物料已停用或单位变化，请取消后重新核对");
                }
                db.update("UPDATE group_reference_prices SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=? WHERE id=?",status,s.actor().id(),input.note().trim(),id);
            }
            audit(id,status,input.note().trim());return result(id,input.version()+1,status);
        });
    }
    private void independent(Access.Scope s,Map<String,Object> p){if(s.actor().id().equals(p.get("requested_by")))throw ApiException.conflict("申请人不能自审或自行撤销，请其他有全部门店权限的店长/HQ核对");}
    private List<UUID> properties(UUID id){return db.query("SELECT DISTINCT property_id FROM group_reference_price_items WHERE price_id=? ORDER BY property_id",(r,n)->r.getObject(1,UUID.class),id);}
    private void checkProperties(List<UUID> properties,boolean lock){for(UUID p:properties)scope(p,lock);}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireCatalogAdmin();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireCatalogAdmin();}return s;}
    private boolean canRequest(Access.Scope s){return "HQ".equals(s.role())||access.tenantAdmin(s.actor());}
    private void audit(UUID id,String state,String note){
        var p=access.one("SELECT * FROM group_reference_prices WHERE id=?",id);
        for(UUID property:properties(id)){
            var details=new LinkedHashMap<String,Object>();details.put("code",p.get("code"));details.put("unit",p.get("unit"));details.put("unitPrice",p.get("unit_price").toString());details.put("basis",p.get("basis"));details.put("sourceReference",p.get("source_reference"));details.put("definition",p.get("definition"));details.put("note",note);details.put("version",p.get("version"));
            details.put("localItems",db.queryForList("SELECT item_id,item_snapshot::text AS item_snapshot FROM group_reference_price_items WHERE price_id=? AND property_id=? ORDER BY item_id",id,property));
            // Each store audit contains only its own members, not the other stores' catalogue.
            journal.record(access.scope(property),id,"GROUP_REFERENCE_PRICE_"+state,details);
        }
    }
    private String encode(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
}
