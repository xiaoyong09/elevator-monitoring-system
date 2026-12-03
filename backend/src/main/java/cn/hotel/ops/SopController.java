package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/sops")
class SopController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ObjectMapper json;
    private static final Set<String> ROLES=Set.of("MANAGER","SUPERVISOR","HQ","STAFF","ENGINEER","STOREKEEPER");
    SopController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ObjectMapper json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Section(@NotBlank @Pattern(regexp="[A-Za-z][A-Za-z0-9_]{0,31}") String key,@NotBlank @Size(max=150) String title,@NotBlank @Size(max=5000) String text){}
    record Content(@NotBlank @Size(max=150) String title,@NotEmpty @Size(max=50) List<@NotNull @Valid Section> sections,@NotEmpty @Size(max=6) List<@NotBlank String> roles,@NotBlank @Size(max=1000) String sourceReference,@NotBlank @Size(max=300) String contact){}
    record Draft(UUID sourceId,@Pattern(regexp="[A-Z0-9][A-Z0-9_-]{0,59}") String code,@NotNull @Valid Content content){}
    record Edit(@Min(0) int editVersion,@NotNull @Valid Content content,@NotBlank @Size(max=1000) String note){}
    record Publish(@Min(0) int editVersion,@NotBlank String reviewHash,Instant effectiveFrom,Instant effectiveUntil,@NotBlank @Size(max=1000) String note){}
    record End(@Min(0) int editVersion,@NotBlank @Size(max=1000) String note){}
    record Acknowledge(@NotBlank String contentHash){}

    @GetMapping Map<String,Object> current(@PathVariable UUID propertyId,@RequestParam(defaultValue="") String q){
        var s=access.scope(propertyId);if(q.length()>100)throw ApiException.invalid("检索词不能超过100字");
        String term="%"+q.trim().replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%";
        var rows=db.queryForList("WITH latest AS (SELECT DISTINCT ON (series_id) * FROM sop_versions WHERE tenant_id=? AND property_id=? AND state IN ('PUBLISHED','WITHDRAWN') AND effective_from<=statement_timestamp() ORDER BY series_id,effective_from DESC,version DESC) SELECT v.id,v.series_id,v.version,v.title,s.code,v.effective_from,v.effective_until,v.contact,v.source_reference,v.content_hash,a.acknowledged_at FROM latest v JOIN sop_series s ON s.id=v.series_id LEFT JOIN sop_acknowledgements a ON a.sop_id=v.id AND a.user_id=? WHERE v.state='PUBLISHED' AND (v.effective_until IS NULL OR v.effective_until>statement_timestamp()) AND v.roles ?? ? AND (v.title ILIKE ? OR s.code ILIKE ? OR v.sections::text ILIKE ? OR v.source_reference ILIKE ?) ORDER BY v.title,v.id LIMIT 201",s.actor().tenantId(),propertyId,s.actor().id(),s.role(),term,term,term,term);
        boolean truncated=rows.size()>200;if(truncated)rows=new ArrayList<>(rows.subList(0,200));
        return Map.of("records",rows,"canManage",s.manager(),"truncated",truncated);
    }
    @GetMapping("/manage") Map<String,Object> manage(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireManager();
        var rows=db.queryForList(select()+" WHERE v.tenant_id=? AND v.property_id=? ORDER BY v.created_at DESC,v.id LIMIT 201",s.actor().tenantId(),propertyId);
        boolean truncated=rows.size()>200;if(truncated)rows=new ArrayList<>(rows.subList(0,200));
        for(var row:rows)row.put("effective_state",effectiveState(row));
        return Map.of("records",rows,"actorId",s.actor().id(),"canApprove",s.catalogAdmin(),"truncated",truncated);
    }
    @GetMapping("/acknowledgements") List<Map<String,Object>> acknowledgements(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);return db.queryForList("SELECT a.sop_id,a.content_hash,a.role_code,a.acknowledged_at,v.title,v.version,s.code FROM sop_acknowledgements a JOIN sop_versions v ON v.id=a.sop_id JOIN sop_series s ON s.id=v.series_id WHERE a.tenant_id=? AND a.property_id=? AND a.user_id=? ORDER BY a.acknowledged_at DESC LIMIT 200",s.actor().tenantId(),propertyId,s.actor().id());
    }
    @GetMapping("/{id}/readers") List<Map<String,Object>> readers(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=access.scope(propertyId);s.requireManager();access.one("SELECT id FROM sop_versions WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);
        return db.queryForList("SELECT a.content_hash,a.role_code,a.acknowledged_at,u.display_name FROM sop_acknowledgements a JOIN app_users u ON u.id=a.user_id WHERE a.tenant_id=? AND a.property_id=? AND a.sop_id=? ORDER BY a.acknowledged_at DESC LIMIT 200",s.actor().tenantId(),propertyId,id);
    }
    @GetMapping("/{id}") Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=access.scope(propertyId);var v=access.one(select()+" WHERE v.tenant_id=? AND v.property_id=? AND v.id=?",s.actor().tenantId(),propertyId,id);requireCurrent(s,v);
        v.put("acknowledgements",db.queryForList("SELECT content_hash,acknowledged_at FROM sop_acknowledgements WHERE sop_id=? AND user_id=?",id,s.actor().id()));return v;
    }
    @PostMapping @Transactional Map<String,Object> draft(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Draft input){
        var s=live(propertyId);s.requireManager();Content c=validate(input.content());
        return idem.execute(s,"SOP_DRAFT",key,input,()->{
            UUID series;String code;int version;
            if(input.sourceId()==null){
                if(input.code()==null)throw ApiException.invalid("新SOP需填写唯一编码");code=input.code();
                // Serialize new codes; report a business conflict instead of a database unique error.
                access.one("SELECT id FROM properties WHERE tenant_id=? AND id=? FOR NO KEY UPDATE",s.actor().tenantId(),propertyId);
                if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM sop_series WHERE property_id=? AND code=?)",Boolean.class,propertyId,code)))throw ApiException.conflict("SOP编码已存在，请修订原系列");
                series=UUID.randomUUID();version=1;db.update("INSERT INTO sop_series(id,tenant_id,property_id,code,last_version) VALUES(?,?,?,?,1)",series,s.actor().tenantId(),propertyId,code);
            }else{
                var source=lock(s,input.sourceId(),false);series=(UUID)source.get("series_id");code=source.get("code").toString();
                if("DRAFT".equals(source.get("state")))throw ApiException.conflict("已有草稿，请先编辑或取消");
                UUID latest=db.queryForObject("SELECT id FROM sop_versions WHERE series_id=? ORDER BY version DESC LIMIT 1",UUID.class,series);
                if(!input.sourceId().equals(latest))throw ApiException.conflict("已有更新版本，请从系列最新版本修订");
                if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM sop_versions WHERE series_id=? AND state='DRAFT')",Boolean.class,series)))throw ApiException.conflict("已有草稿，请先编辑或取消");
                version=db.queryForObject("UPDATE sop_series SET last_version=last_version+1 WHERE id=? RETURNING last_version",Integer.class,series);
            }
            UUID id=UUID.randomUUID();String hash=hash(code,version,c);
            db.update("INSERT INTO sop_versions(id,tenant_id,property_id,series_id,version,title,sections,roles,source_reference,contact,content_hash,created_by,updated_by) VALUES(?,?,?,?,?,?,?::jsonb,?::jsonb,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,series,version,c.title(),encode(c.sections()),encode(c.roles()),c.sourceReference(),c.contact(),hash,s.actor().id(),s.actor().id());
            journal.record(s,id,"SOP_DRAFT_CREATED",Map.of("seriesId",series,"version",version,"contentHash",hash));return Map.of("id",id,"version",version,"editVersion",0,"state","DRAFT","contentHash",hash);
        });
    }
    @PostMapping("/{id}/edit") @Transactional Map<String,Object> edit(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Edit input){
        var s=live(propertyId);s.requireManager();Content c=validate(input.content());
        return idem.execute(s,"SOP_EDIT_"+id,key,input,()->{
            var v=lock(s,id,false);draftVersion(v,input.editVersion());String hash=hash(v.get("code").toString(),((Number)v.get("version")).intValue(),c);
            db.update("UPDATE sop_versions SET title=?,sections=?::jsonb,roles=?::jsonb,source_reference=?,contact=?,content_hash=?,updated_by=?,updated_at=now(),edit_version=edit_version+1 WHERE id=?",c.title(),encode(c.sections()),encode(c.roles()),c.sourceReference(),c.contact(),hash,s.actor().id(),id);
            journal.record(s,id,"SOP_DRAFT_EDITED",Map.of("beforeHash",v.get("content_hash"),"contentHash",hash,"editVersion",input.editVersion()+1,"note",input.note().trim()));return result(id,input.editVersion()+1,"DRAFT",hash);
        });
    }
    @PostMapping("/{id}/publish") @Transactional Map<String,Object> publish(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Publish input){
        var s=live(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"SOP_PUBLISH_"+id,key,input,()->{
            var v=lock(s,id,false);draftVersion(v,input.editVersion());
            if(s.actor().id().equals(v.get("updated_by")))throw ApiException.conflict("请由不同于最后编辑人的店长或总部人员核对批准");
            if(!input.reviewHash().equals(v.get("content_hash")))throw ApiException.conflict("审核内容摘要已变化，请重新打开完整原文");
            Instant now=Instant.now(),from=input.effectiveFrom()==null?now:input.effectiveFrom();
            if(input.effectiveFrom()!=null&&(from.isBefore(now)||from.isAfter(now.plus(Duration.ofDays(366)))))throw ApiException.invalid("预约生效须在当前时刻之后366天以内；立即生效请留空");
            if(input.effectiveUntil()!=null&&!input.effectiveUntil().isAfter(from))throw ApiException.invalid("失效时间必须晚于生效时间");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM sop_versions WHERE series_id=? AND state='PUBLISHED' AND effective_from>statement_timestamp())",Boolean.class,v.get("series_id"))))throw ApiException.conflict("已有预约生效版本，请先取消该预约或等其生效");
            db.update("UPDATE sop_versions SET state='PUBLISHED',approved_by=?,approved_at=now(),approval_note=?,effective_from=?,effective_until=?,edit_version=edit_version+1 WHERE id=?",s.actor().id(),input.note().trim(),java.sql.Timestamp.from(from),input.effectiveUntil()==null?null:java.sql.Timestamp.from(input.effectiveUntil()),id);
            journal.record(s,id,"SOP_PUBLISHED",Map.of("contentHash",v.get("content_hash"),"effectiveFrom",from.toString(),"effectiveUntil",input.effectiveUntil()==null?"OPEN":input.effectiveUntil().toString(),"editVersion",input.editVersion()+1,"note",input.note().trim()));return result(id,input.editVersion()+1,"PUBLISHED",v.get("content_hash").toString());
        });
    }
    @PostMapping("/{id}/end") @Transactional Map<String,Object> end(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody End input){
        var s=live(propertyId);s.requireManager();
        return idem.execute(s,"SOP_END_"+id,key,input,()->{
            var v=lock(s,id,false);if(((Number)v.get("edit_version")).intValue()!=input.editVersion())throw ApiException.conflict("版本已变化，请刷新");
            String state=v.get("state").toString(),next;
            if("DRAFT".equals(state))next="CANCELLED";
            else if("PUBLISHED".equals(state)){s.requireCatalogAdmin();next=((java.sql.Timestamp)v.get("effective_from")).toInstant().isAfter(Instant.now())?"CANCELLED":"WITHDRAWN";}
            else throw ApiException.conflict("该版本已结束，历史不可改写");
            db.update("UPDATE sop_versions SET state=?,ended_by=?,ended_at=now(),end_note=?,edit_version=edit_version+1 WHERE id=?",next,s.actor().id(),input.note().trim(),id);
            journal.record(s,id,"SOP_"+next,Map.of("contentHash",v.get("content_hash"),"note",input.note().trim(),"editVersion",input.editVersion()+1));return result(id,input.editVersion()+1,next,v.get("content_hash").toString());
        });
    }
    @PostMapping("/{id}/acknowledge") @Transactional Map<String,Object> acknowledge(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Acknowledge input){
        var s=live(propertyId);
        return idem.execute(s,"SOP_ACK_"+id,key,input,()->{
            var v=lock(s,id,true);requireCurrent(s,v);if(!input.contentHash().equals(v.get("content_hash")))throw ApiException.conflict("阅读内容摘要不匹配，请重新打开原文");
            int n=db.update("INSERT INTO sop_acknowledgements(id,tenant_id,property_id,sop_id,user_id,content_hash,role_code,acknowledged_at) SELECT ?,tenant_id,property_id,id,?,content_hash,?,statement_timestamp() FROM sop_versions v WHERE v.id=? AND v.state='PUBLISHED' AND v.effective_from<=statement_timestamp() AND (v.effective_until IS NULL OR v.effective_until>statement_timestamp()) AND v.roles ?? ? AND v.id=(SELECT id FROM sop_versions WHERE series_id=v.series_id AND state IN ('PUBLISHED','WITHDRAWN') AND effective_from<=statement_timestamp() ORDER BY effective_from DESC,version DESC LIMIT 1) ON CONFLICT(sop_id,user_id) DO NOTHING",UUID.randomUUID(),s.actor().id(),s.role(),id,s.role());
            if(n==0&&!Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM sop_acknowledgements WHERE sop_id=? AND user_id=?)",Boolean.class,id,s.actor().id())))throw ApiException.conflict("SOP有效期已变化，请重新检索原文后确认");
            if(n>0)journal.record(s,id,"SOP_ACKNOWLEDGED",Map.of("userId",s.actor().id(),"role",s.role(),"contentHash",input.contentHash(),"doesNotCertifyTraining",true));
            return Map.of("id",id,"acknowledged",true,"contentHash",input.contentHash());
        });
    }
    private Access.Scope live(UUID p){
        var s=access.scope(p);access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());return access.scope(p);
    }
    private Map<String,Object> lock(Access.Scope s,UUID id,boolean share){
        var v=access.one("SELECT series_id FROM sop_versions WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        access.one("SELECT id FROM sop_series WHERE id=? AND tenant_id=? AND property_id=? FOR "+(share?"SHARE":"UPDATE"),v.get("series_id"),s.actor().tenantId(),s.propertyId());
        return access.one(select()+" WHERE v.id=?",id);
    }
    private void requireCurrent(Access.Scope s,Map<String,Object> v){
        boolean valid=Boolean.TRUE.equals(db.queryForObject("SELECT v.state='PUBLISHED' AND v.effective_from<=statement_timestamp() AND (v.effective_until IS NULL OR v.effective_until>statement_timestamp()) AND v.roles ?? ? AND v.id=(SELECT id FROM sop_versions WHERE series_id=v.series_id AND state IN ('PUBLISHED','WITHDRAWN') AND effective_from<=statement_timestamp() ORDER BY effective_from DESC,version DESC LIMIT 1) FROM sop_versions v WHERE v.id=?",Boolean.class,s.role(),v.get("id")));if(!valid)throw ApiException.missing();
    }
    private String effectiveState(Map<String,Object> v){
        if(!"PUBLISHED".equals(v.get("state")))return v.get("state").toString();Instant now=Instant.now(),from=((java.sql.Timestamp)v.get("effective_from")).toInstant();
        if(from.isAfter(now))return "SCHEDULED";
        UUID latest=db.queryForObject("SELECT id FROM sop_versions WHERE series_id=? AND state IN ('PUBLISHED','WITHDRAWN') AND effective_from<=statement_timestamp() ORDER BY effective_from DESC,version DESC LIMIT 1",UUID.class,v.get("series_id"));
        if(!latest.equals(v.get("id")))return "REPLACED";if(v.get("effective_until")!=null&&!((java.sql.Timestamp)v.get("effective_until")).toInstant().isAfter(now))return "EXPIRED";return "EFFECTIVE";
    }
    private Content validate(Content c){
        if(c.roles().stream().anyMatch(r->!ROLES.contains(r))||new HashSet<>(c.roles()).size()!=c.roles().size())throw ApiException.invalid("适用岗位必须为非重复的有效岗位");
        if(c.sections().stream().map(Section::key).distinct().count()!=c.sections().size())throw ApiException.invalid("章节编码不能重复");if(c.sections().stream().mapToInt(x->x.text().length()).sum()>40000)throw ApiException.invalid("SOP正文合计不能超过40000字");
        return new Content(c.title().trim(),c.sections().stream().map(x->new Section(x.key(),x.title().trim(),x.text().trim())).toList(),c.roles().stream().sorted().toList(),c.sourceReference().trim(),c.contact().trim());
    }
    private void draftVersion(Map<String,Object> v,int version){if(!"DRAFT".equals(v.get("state")))throw ApiException.conflict("已批准与历史版本不能原地修改，请修订新版本");if(((Number)v.get("edit_version")).intValue()!=version)throw ApiException.conflict("草稿已变化，请刷新后重新核对");}
    private String hash(String code,int version,Content c){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(encode(List.of(code,version,c)).getBytes(StandardCharsets.UTF_8)));}catch(Exception e){throw new IllegalStateException(e);}}
    private String encode(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
    private Map<String,Object> result(UUID id,int version,String state,String hash){return Map.of("id",id,"editVersion",version,"state",state,"contentHash",hash);}
    private String select(){return "SELECT v.*,v.sections::text AS section_content,v.roles::text AS applicable_roles,s.code,s.last_version,u.display_name AS editor_name,a.display_name AS approver_name FROM sop_versions v JOIN sop_series s ON s.id=v.series_id JOIN app_users u ON u.id=v.updated_by LEFT JOIN app_users a ON a.id=v.approved_by";}
}
