package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.sql.Timestamp;
import java.time.*;
import java.time.temporal.ChronoUnit;
import java.util.*;
import com.fasterxml.jackson.databind.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class ConsumptionReviewService {
    static final String VERSION="consumption-completeness-v1";
    static final ZoneId ZONE=ZoneId.of("Asia/Shanghai");
    private final JdbcTemplate db;private final ObjectMapper json;
    ConsumptionReviewService(JdbcTemplate db,ObjectMapper json){this.db=db;this.json=json;}
    record Range(LocalDate start,LocalDate end){}
    record Capture(String content,String hash,int count,boolean tooLarge){}
    Range range(LocalDate start,LocalDate end){
        if(end==null)end=LocalDate.now(ZONE).minusDays(1);if(start==null)start=end.minusDays(29);
        if(start.isAfter(end)||ChronoUnit.DAYS.between(start,end)>30||!end.isBefore(LocalDate.now(ZONE)))throw ApiException.invalid("耗用核对只接受上海已结束的1至31个自然日");
        return new Range(start,end);
    }
    Capture capture(UUID tenant,UUID property,LocalDate start,LocalDate end){
        // Canonical PostgreSQL JSON, ordered by immutable movement ID. No prices or live item names.
        String content=db.queryForObject("SELECT COALESCE(jsonb_agg(jsonb_build_object('id',m.id,'itemId',m.item_id,'fromLocationId',m.from_location_id,'quantity',m.effective_quantity::text,'actorId',m.actor_id,'recordedAt',to_char(m.created_at AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"'),'note',m.note,'enteredQuantity',m.entered_quantity::text,'enteredUnit',m.entered_unit,'conversionFactor',m.conversion_factor::text)||CASE WHEN m.correction_count>0 THEN jsonb_build_object('originalQuantity',m.quantity::text,'corrections',m.corrections) ELSE '{}'::jsonb END||CASE WHEN m.kind='COUNTED_CONSUME' THEN jsonb_build_object('sourceKind',m.kind,'stockDeducted',false,'absorbedCountId',(SELECT p.absorbed_count_id FROM material_omitted_postings p WHERE p.movement_id=m.id)) ELSE '{}'::jsonb END ORDER BY m.id),'[]'::jsonb)::text FROM (SELECT * FROM effective_consumption_movements WHERE tenant_id=? AND property_id=? AND kind IN ('CONSUME','COUNTED_CONSUME') AND created_at>=? AND created_at<? ORDER BY id LIMIT 2001) m",String.class,tenant,property,Timestamp.from(start.atStartOfDay(ZONE).toInstant()),Timestamp.from(end.plusDays(1).atStartOfDay(ZONE).toInstant()));
        int count=decode(content).size();return new Capture(content,hash(content),count,count>2000);
    }
    JsonNode decode(String content){try{return json.readTree(content);}catch(Exception e){throw new IllegalStateException(e);}}
    String hash(String content){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(content.getBytes(StandardCharsets.UTF_8)));}catch(Exception e){throw new IllegalStateException(e);}}
    boolean sourceActor(Map<String,Object> record,UUID actor){for(var row:decode(record.get("source_content").toString())){if(actor.toString().equals(row.path("actorId").asText()))return true;for(var c:row.path("corrections")){if(actor.toString().equals(c.path("requestedBy").asText())||actor.toString().equals(c.path("decidedBy").asText()))return true;for(var x:c.path("placementReinstatements"))if(actor.toString().equals(x.path("requestedBy").asText())||actor.toString().equals(x.path("decidedBy").asText()))return true;}}return false;}
    Map<String,Object> summary(UUID tenant,UUID property,LocalDate start,LocalDate end){
        if(ChronoUnit.DAYS.between(start,end)>30||!end.isBefore(LocalDate.now(ZONE)))return summary("OUT_OF_SCOPE",null,null);
        var rows=db.queryForList("SELECT * FROM consumption_period_reviews WHERE tenant_id=? AND property_id=? AND start_date=? AND end_date=? AND status IN ('REVIEW','APPROVED')",tenant,property,start,end);
        if(rows.isEmpty())return summary("UNREVIEWED",null,null);
        var record=rows.getFirst();var current=capture(tenant,property,start,end);
        String state=current.tooLarge()||!current.hash().equals(record.get("source_sha256"))?"STALE":"APPROVED".equals(record.get("status"))?"APPROVED_CURRENT":"PENDING";
        return summary(state,record,current);
    }
    private Map<String,Object> summary(String state,Map<String,Object> record,Capture current){
        var result=new LinkedHashMap<String,Object>();result.put("metricVersion",VERSION);result.put("state",state);result.put("current",state.equals("APPROVED_CURRENT"));
        result.put("reviewId",record==null?null:record.get("id"));result.put("sourceSha256",record==null?null:record.get("source_sha256"));
        result.put("savedSourceCount",record==null?null:record.get("source_count"));result.put("currentSourceCount",current==null?null:current.count());
        result.put("notes",List.of("只采用相同起止日期的独立核对，不拼接或推断其他区间。支持已结束的1至31日，超出需另选范围。",
            "核对绑定登记耗用清单和记录依据，源新增/改动/删除或原期间发生已核实补物冲正会使旧结论失效；不自动证明线下原件完整、期初库存或实际成本。"));return result;
    }
}
