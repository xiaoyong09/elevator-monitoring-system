package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.*;
import java.util.*;
import java.util.function.Supplier;
import com.fasterxml.jackson.databind.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class ComparisonScopeService {
    static final String VERSION="comparison-scope-evidence-v1";
    private final Access access;private final JdbcTemplate db;private final ObjectMapper json;private final OperatingDenominatorService denominators;
    private final GroupReferenceValuation prices;private final ConsumptionReviewService consumption;private final TransactionTemplate tx;
    ComparisonScopeService(Access access,JdbcTemplate db,ObjectMapper json,OperatingDenominatorService denominators,GroupReferenceValuation prices,ConsumptionReviewService consumption,PlatformTransactionManager manager){
        this.access=access;this.db=db;this.json=json;this.denominators=denominators;this.prices=prices;this.consumption=consumption;
        tx=new TransactionTemplate(manager);tx.setIsolationLevel(org.springframework.transaction.TransactionDefinition.ISOLATION_REPEATABLE_READ);
    }
    record Capture(String payload,String hash){}
    <T>T write(Supplier<T> action){for(int attempt=0;;attempt++){try{return tx.execute(status->action.get());}catch(org.springframework.dao.DataAccessException e){Throwable cause=e;while(cause.getCause()!=null)cause=cause.getCause();if(attempt>=2||!(cause instanceof java.sql.SQLException sql)||!Set.of("40001","40P01").contains(sql.getSQLState()))throw e;}}}
    Access.Scope scope(UUID property,boolean lock){var s=access.scope(property);s.requireCatalogAdmin();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),property,s.actor().id());s=access.scope(property);s.requireCatalogAdmin();}return s;}
    void check(List<UUID> properties,boolean lock){for(UUID p:properties.stream().sorted().toList())scope(p,lock);}
    List<UUID> properties(UUID id){return db.query("SELECT property_id FROM comparison_scope_members WHERE scope_id=? ORDER BY property_id",(r,n)->r.getObject(1,UUID.class),id);}
    boolean canRequest(Access.Scope s){return "HQ".equals(s.role())||access.tenantAdmin(s.actor());}
    Capture capture(List<UUID> properties,LocalDate start,LocalDate end){
        consumption.range(start,end);UUID tenant=access.actor().tenantId();var members=new ArrayList<Map<String,Object>>();
        for(UUID property:properties.stream().sorted().toList()){
            var p=access.one("SELECT id,code,name,room_count FROM properties WHERE tenant_id=? AND id=?",tenant,property);
            var denominator=denominators.summary(tenant,property,start,end);
            if(!"COMPLETE".equals(denominator.get("coverage"))||((Number)denominator.get("occupiedRoomNights")).longValue()==0)throw ApiException.conflict(p.get("name")+"：请先补齐同期间逐日独立核对分母，且入住间夜须大于零");
            var source=consumption.summary(tenant,property,start,end);
            if(!Boolean.TRUE.equals(source.get("current")))throw ApiException.conflict(p.get("name")+"：请先完成同期间耗用独立核对并确认当前源一致");
            var valuation=prices.summary(tenant,property,start,end,true);
            if(!Boolean.TRUE.equals(valuation.get("complete")))throw ApiException.conflict(p.get("name")+"：本期间已登记耗用尚未全部被当前已批集团价格覆盖");
            var member=new LinkedHashMap<String,Object>();member.put("propertyId",property);member.put("propertyCode",p.get("code"));member.put("propertyName",p.get("name"));member.put("roomCapacity",p.get("room_count"));
            member.put("denominatorVersion",OperatingDenominatorService.VERSION);member.put("denominatorRecords",denominator.get("approvedRecords"));member.put("occupiedRoomNights",denominator.get("occupiedRoomNights"));
            member.put("consumptionVersion",ConsumptionReviewService.VERSION);member.put("consumptionReviewId",source.get("reviewId"));member.put("consumptionSourceSha256",source.get("sourceSha256"));
            member.put("valuationVersion",GroupReferenceValuation.VERSION);member.put("revaluedAmount",valuation.get("amount"));
            // Full applicable item/price evidence, not the UI's first 200 valuation rows.
            member.put("groupPriceItems",db.queryForList("SELECT DISTINCT i.id AS item_id,i.unit,p.id AS price_id,p.code,p.name,p.unit_price::text AS unit_price,p.version,p.definition,p.source_reference FROM effective_consumption_movements m JOIN items i ON i.id=m.item_id JOIN group_reference_price_items a ON a.tenant_id=m.tenant_id AND a.property_id=m.property_id AND a.item_id=m.item_id AND a.status='APPROVED' JOIN group_reference_prices p ON p.id=a.price_id AND p.status='APPROVED' AND p.unit=i.unit WHERE m.tenant_id=? AND m.property_id=? AND m.effective_quantity>0 AND m.created_at>=? AND m.created_at<? ORDER BY i.id,p.id",tenant,property,java.sql.Timestamp.from(start.atStartOfDay(ConsumptionReviewService.ZONE).toInstant()),java.sql.Timestamp.from(end.plusDays(1).atStartOfDay(ConsumptionReviewService.ZONE).toInstant())));
            members.add(member);
        }
        var payload=new LinkedHashMap<String,Object>();payload.put("evidenceVersion",VERSION);payload.put("start",start);payload.put("end",end);payload.put("timezone","Asia/Shanghai");payload.put("properties",members);
        String content=encode(payload);if(content.getBytes(StandardCharsets.UTF_8).length>10000000)throw ApiException.conflict("范围依据超过10MB，请缩小期间或门店范围；不保存截断依据");return new Capture(content,hash(content));
    }
    Map<String,Object> status(Map<String,Object> record){
        String state;try{var current=capture(properties((UUID)record.get("id")),((java.sql.Date)record.get("start_date")).toLocalDate(),((java.sql.Date)record.get("end_date")).toLocalDate());state=current.hash().equals(record.get("evidence_sha256"))?("APPROVED".equals(record.get("status"))?"APPROVED_CURRENT":"PENDING"):"STALE";}catch(ApiException e){if(e.status!=409&&e.status!=400)throw e;state="STALE";}
        var result=empty(state);result.put("scopeId",record.get("id"));result.put("scopeCode",record.get("code"));result.put("scopeName",record.get("name"));result.put("criteria",record.get("criteria"));result.put("propertyCount",record.get("property_count"));result.put("evidenceSha256",record.get("evidence_sha256"));return result;
    }
    Map<String,Object> summary(UUID property,LocalDate start,LocalDate end,Map<UUID,Map<String,Object>> cache){
        if(java.time.temporal.ChronoUnit.DAYS.between(start,end)>30||!end.isBefore(LocalDate.now(ConsumptionReviewService.ZONE)))return empty("OUT_OF_SCOPE");
        var actor=access.actor();var rows=db.queryForList("SELECT s.* FROM comparison_scopes s JOIN comparison_scope_members m ON m.scope_id=s.id WHERE s.tenant_id=? AND m.property_id=? AND s.start_date=? AND s.end_date=? AND s.status IN ('REVIEW','APPROVED')",actor.tenantId(),property,start,end);
        if(rows.isEmpty())return empty("UNREVIEWED");var row=rows.getFirst();UUID id=(UUID)row.get("id");
        return cache.computeIfAbsent(id,key->{try{check(properties(id),false);}catch(ApiException e){if(e.status!=403)throw e;return empty("RESTRICTED");}return status(row);});
    }
    private Map<String,Object> empty(String state){var m=new LinkedHashMap<String,Object>();m.put("state",state);m.put("current",state.equals("APPROVED_CURRENT"));m.put("scopeId",null);m.put("scopeCode",null);m.put("scopeName",null);m.put("criteria",null);m.put("propertyCount",null);m.put("evidenceSha256",null);m.put("notes",List.of("仅适用同起止日期和明确成员；人工条件说明不自动证明不同门店总成本可直接排名。","分母、源核对、当前集团价格或门店目录变化会重新判断输入一致性；线下条件变化须主动独立撤销。"));return m;}
    String encode(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
    JsonNode decode(String value){try{return json.readTree(value);}catch(Exception e){throw new IllegalStateException(e);}}
    private String hash(String value){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));}catch(Exception e){throw new IllegalStateException(e);}}
}
