package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/comparison-scopes/{scopeId}/archives")
class ComparisonArchiveController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    private final ComparisonScopeService service;private final ConsumptionReviewService consumption;
    ComparisonArchiveController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ComparisonScopeService service,ConsumptionReviewService consumption){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.service=service;this.consumption=consumption;}
    record Request(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotBlank @Size(max=2000) String note){}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@PathVariable UUID scopeId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        record(propertyId,scopeId,false);if(offset<0||offset>10000||limit<1||limit>100)throw ApiException.invalid("每页1至100条，起点0至10000");
        var rows=db.queryForList("SELECT a.id,a.created_at,a.created_by,a.note,a.scope_version,a.evidence_sha256,a.payload_sha256,a.html_sha256,u.display_name AS creator_name FROM comparison_archives a JOIN app_users u ON u.id=a.created_by WHERE a.tenant_id=? AND a.scope_id=? ORDER BY a.created_at DESC,a.id LIMIT ? OFFSET ?",access.actor().tenantId(),scopeId,limit+1,offset);
        return Map.of("records",rows.size()>limit?rows.subList(0,limit):rows,"hasMore",rows.size()>limit);
    }
    @PostMapping Map<String,Object> create(@PathVariable UUID propertyId,@PathVariable UUID scopeId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){return service.write(()->{
        var scope=record(propertyId,scopeId,true);var actorScope=access.scope(propertyId);
        return idem.execute(actorScope,"COMPARISON_ARCHIVE_CREATE_"+scopeId,key,input,()->{
            if(((Number)scope.get("version")).intValue()!=input.version()||!"APPROVED".equals(scope.get("status")))throw ApiException.conflict("仅当前已批准的范围版本可保存比较记录，请刷新核对");
            if(!"APPROVED_CURRENT".equals(service.status(scope).get("state")))throw ApiException.conflict("范围绑定依据已变化，不能将旧范围保存为当前比较记录；请重新核对范围");
            UUID id=UUID.randomUUID();var payload=content(id,scope,input.note().trim());String content=service.encode(payload);
            if(content.getBytes(StandardCharsets.UTF_8).length>20000000)throw ApiException.conflict("留档证据超过20MB，请缩小范围后重新审核，不保存截断证据");
            String html=html(payload,content);if(html.getBytes(StandardCharsets.UTF_8).length>40000000)throw ApiException.conflict("可打印留档超过40MB，请缩小审核范围，不保存部分内容");
            String payloadHash=hash(content),htmlHash=hash(html);
            db.update("INSERT INTO comparison_archives(id,tenant_id,scope_id,created_by,note,scope_version,evidence_sha256,payload,payload_sha256,html_content,html_sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?)",id,actorScope.actor().tenantId(),scopeId,actorScope.actor().id(),input.note().trim(),input.version(),scope.get("evidence_sha256"),content,payloadHash,html,htmlHash);
            audit(scopeId,id,"COMPARISON_ARCHIVE_CREATED",Map.of("scopeId",scopeId,"scopeVersion",input.version(),"evidenceSha256",scope.get("evidence_sha256"),"payloadSha256",payloadHash,"htmlSha256",htmlHash));
            return Map.of("id",id,"payloadSha256",payloadHash,"htmlSha256",htmlHash,"archiveVersion","comparison-archive-v1");
        });
    });}
    @PostMapping("/{archiveId}/download") ResponseEntity<byte[]> download(@PathVariable UUID propertyId,@PathVariable UUID scopeId,@PathVariable UUID archiveId,@RequestParam(defaultValue="json") String format){return service.write(()->{
        if(!Set.of("json","html").contains(format))throw ApiException.invalid("留档仅支持JSON或可打印HTML");
        record(propertyId,scopeId,true);
        var archive=access.one("SELECT * FROM comparison_archives WHERE tenant_id=? AND scope_id=? AND id=?",access.actor().tenantId(),scopeId,archiveId);
        String hash=archive.get(format.equals("html")?"html_sha256":"payload_sha256").toString();
        audit(scopeId,archiveId,"COMPARISON_ARCHIVE_DOWNLOADED",Map.of("scopeId",scopeId,"format",format,"contentSha256",hash));
        return ResponseEntity.ok().contentType(format.equals("html")?new MediaType("text","html",StandardCharsets.UTF_8):MediaType.APPLICATION_JSON)
            .cacheControl(CacheControl.noStore()).header("Content-Disposition","attachment; filename=\"comparison-archive-"+archiveId+"."+format+"\"")
            .header("X-Content-SHA256",hash).header("X-Archive-Id",archiveId.toString()).header("X-Content-Type-Options","nosniff")
            .header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; sandbox")
            .body(archive.get(format.equals("html")?"html_content":"payload").toString().getBytes(StandardCharsets.UTF_8));
    });}
    private Map<String,Object> record(UUID property,UUID scopeId,boolean lock){
        service.scope(property,lock);
        var row=access.one("SELECT s.* FROM comparison_scopes s WHERE s.tenant_id=? AND s.id=? AND EXISTS(SELECT 1 FROM comparison_scope_members m WHERE m.scope_id=s.id AND m.property_id=?)"+(lock?" FOR UPDATE":""),access.actor().tenantId(),scopeId,property);
        service.check(service.properties(scopeId),lock);return row;
    }
    private Map<String,Object> content(UUID id,Map<String,Object> scope,String note){
        UUID tenant=access.actor().tenantId();var payload=new LinkedHashMap<String,Object>();
        payload.put("archiveVersion","comparison-archive-v1");payload.put("archiveId",id);payload.put("scopeId",scope.get("id"));payload.put("createdAt",Instant.now().toString());payload.put("createdBy",access.actor().id());payload.put("creatorName",access.actor().displayName());payload.put("nameBasis","DISPLAY_NAMES_AT_ARCHIVE_CREATION");payload.put("note",note);payload.put("timezone","Asia/Shanghai");payload.put("savedScopeStatus","APPROVED");payload.put("savedInputState","APPROVED_CURRENT");
        var s=new LinkedHashMap<String,Object>();for(String key:List.of("code","name","criteria","source_reference","request_note","version"))s.put(switch(key){case "source_reference"->"sourceReference";case "request_note"->"requestNote";default->key;},scope.get(key));
        s.put("start",scope.get("start_date").toString());s.put("end",scope.get("end_date").toString());s.put("requestedBy",scope.get("requested_by"));s.put("requesterName",name((UUID)scope.get("requested_by")));s.put("requestedAt",instant(scope.get("requested_at")));s.put("decidedBy",scope.get("decided_by"));s.put("deciderName",name((UUID)scope.get("decided_by")));s.put("decidedAt",instant(scope.get("decided_at")));s.put("decisionNote",scope.get("decision_note"));payload.put("scope",s);
        payload.put("profiles",db.queryForList("SELECT property_id,room_type_mix,service_standard,operating_conditions,exclusions,evidence_reference FROM comparison_scope_members WHERE scope_id=? ORDER BY property_id",scope.get("id")));
        String original=scope.get("evidence_payload").toString();payload.put("originalScopeEvidence",original);payload.put("scopeEvidenceSha256",scope.get("evidence_sha256"));
        var rows=new ArrayList<Map<String,Object>>();
        for(var member:service.decode(original).get("properties")){
            UUID property=UUID.fromString(member.get("propertyId").asText()),reviewId=UUID.fromString(member.get("consumptionReviewId").asText());
            var source=access.one("SELECT * FROM consumption_period_reviews WHERE tenant_id=? AND property_id=? AND id=?",tenant,property,reviewId);
            String sourceContent=source.get("source_content").toString();
            if(!source.get("source_sha256").equals(member.get("consumptionSourceSha256").asText())||!consumption.hash(sourceContent).equals(source.get("source_sha256")))throw ApiException.conflict("原耗用保存清单校验不一致，未生成留档");
            var row=new LinkedHashMap<String,Object>();row.put("propertyId",property);row.put("propertyName",member.get("propertyName").asText());row.put("occupiedRoomNights",member.get("occupiedRoomNights"));row.put("currentGroupReferenceAmount",member.get("revaluedAmount").asText());row.put("unitCost",null);row.put("ranking",null);
            row.put("denominatorEvidence",db.queryForList("SELECT id,business_date::text AS business_date,room_capacity,available_rooms,occupied_room_nights,cleaned_rooms,source_reference,request_note,requested_by,decided_by,to_char(decided_at AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"') AS decided_at,decision_note FROM operating_denominators WHERE tenant_id=? AND property_id=? AND business_date BETWEEN ? AND ? AND status='APPROVED' ORDER BY business_date,id",tenant,property,scope.get("start_date"),scope.get("end_date")));
            var priceEvidence=new ArrayList<Map<String,Object>>();var usedPrices=new TreeSet<UUID>();for(var price:member.get("groupPriceItems"))usedPrices.add(UUID.fromString(price.get("price_id").asText()));
            for(UUID price:usedPrices)priceEvidence.add(access.one("SELECT id,code,name,definition,unit,unit_price::text AS unit_price,basis,source_reference,request_note,requested_by,decided_by,to_char(decided_at AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"') AS decided_at,decision_note FROM group_reference_prices WHERE tenant_id=? AND id=? AND status='APPROVED'",tenant,price));row.put("groupPriceEvidence",priceEvidence);
            var review=new LinkedHashMap<String,Object>();review.put("id",reviewId);review.put("scopeDescription",source.get("scope_description"));review.put("sourceReference",source.get("source_reference"));review.put("requestNote",source.get("request_note"));review.put("confirmedZero",source.get("confirmed_zero"));review.put("sourceCount",source.get("source_count"));review.put("sourceSha256",source.get("source_sha256"));review.put("originalSourceContent",sourceContent);review.put("decidedBy",source.get("decided_by"));review.put("decidedAt",instant(source.get("decided_at")));review.put("decisionNote",source.get("decision_note"));row.put("consumptionReview",review);rows.add(row);
        }
        payload.put("comparisonRows",rows);payload.put("notes",List.of("保存的是留档生成时已批准且输入一致的范围比较记录，后续状态变化不会改写本文件。",
            "文件中的通过和依据一致仅表示留档时状态；请在应用中查看当前范围。已撤销或失效后仍可按当前完整门店权限下载旧档。",
            "显示名按留档生成时保存，身份以账号ID为准；原范围依据与原耗用清单为原text，分别提供SHA256可离线核对。",
            "金额为已登记耗用按当时当前已批集团管理价重估，不是采购实际成本或已付款；没有单位间夜成本或排名。",
            "人工声明的范围、房型、服务和经营条件不自动证明真实酒店经营全量一致。校验值不是电子签名、第三方存证或财务结账。",
            "当前成员店岗位失效将阻断后续访问，已下载文件不能远程收回。"));return payload;
    }
    private String html(Map<String,Object> p,String content){
        var out=new StringBuilder("<!doctype html><html lang=\"zh-CN\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\"><title>门店范围比较留档</title><style>body{font-family:system-ui,sans-serif;line-height:1.7;max-width:960px;margin:32px auto;padding:0 20px;color:#172b35}h1{font-size:26px}dt{font-weight:600;margin-top:12px}dd{margin-left:0;white-space:pre-wrap;overflow-wrap:anywhere}section{border-top:1px solid #ccd5d9;margin-top:24px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}@media print{body{max-width:none;margin:0}pre{font-size:10px}}</style><h1>门店范围比较留档</h1><p>留档时：范围已批准，绑定输入依据一致。此为保存记录，当前状态请回应用核对。可使用浏览器打印菜单打印。</p><dl>");
        fields(out,p,new String[][]{{"archiveId","留档ID"},{"scopeId","原范围ID"},{"createdAt","留档生成时刻（UTC）"},{"creatorName","留档人（生成时显示名）"},{"createdBy","留档账号ID"},{"note","留档说明"},{"scopeEvidenceSha256","原范围依据SHA256"}});
        @SuppressWarnings("unchecked") var scope=(Map<String,Object>)p.get("scope");fields(out,scope,new String[][]{{"code","范围编码"},{"name","范围名称"},{"start","开始日期"},{"end","结束日期"},{"criteria","共同适用边界"},{"sourceReference","共同原凭证"},{"requesterName","申请人"},{"requestedBy","申请账号ID"},{"deciderName","独立审核人"},{"decidedBy","审核账号ID"},{"decidedAt","审核时刻（UTC）"},{"decisionNote","审核依据"}});out.append("</dl>");
        @SuppressWarnings("unchecked") var rows=(List<Map<String,Object>>)p.get("comparisonRows");for(var row:rows){out.append("<section><h2>").append(escape(row.get("propertyName").toString())).append("</h2><dl>");fields(out,row,new String[][]{{"propertyId","门店ID"},{"occupiedRoomNights","已核对入住间夜"},{"currentGroupReferenceAmount","集团参考重估金额（元）"}});out.append("</dl><p>单位间夜成本及排名未开放。逐店条件、分母及价格原件依据见下方完整数据。</p></section>");}
        out.append("<section><h2>记录边界</h2>");for(Object note:(List<?>)p.get("notes"))out.append("<p>").append(escape(note.toString())).append("</p>");
        out.append("</section><section><h2>完整留档数据</h2><pre>").append(escape(service.decode(content).toPrettyString())).append("</pre></section></html>");return out.toString();
    }
    private void fields(StringBuilder out,Map<String,Object> values,String[][] fields){for(var f:fields)out.append("<dt>").append(f[1]).append("</dt><dd>").append(escape(Objects.toString(values.get(f[0]),""))).append("</dd>");}
    private String escape(String s){return s.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace("\"","&quot;").replace("'","&#39;");}
    private String name(UUID id){return db.queryForObject("SELECT display_name FROM app_users WHERE tenant_id=? AND id=?",String.class,access.actor().tenantId(),id);}
    private String instant(Object value){return value==null?null:((java.sql.Timestamp)value).toInstant().toString();}
    private String hash(String content){return consumption.hash(content);}
    private void audit(UUID scope,UUID archive,String action,Map<String,Object> details){for(UUID p:service.properties(scope))journal.record(access.scope(p),archive,action,details);}
}
