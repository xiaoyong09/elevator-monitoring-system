package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/catalog/templates")
class TemplateCatalogController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;
    private final Journal journal;private final ObjectMapper json;private final InspectionScope scopes;
    TemplateCatalogController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ObjectMapper json,InspectionScope scopes) {
        this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;this.scopes=scopes;
    }
    record Question(@NotBlank @Pattern(regexp="[A-Za-z][A-Za-z0-9_]{0,31}") String key,
        @NotBlank @Size(max=200) String label,@NotBlank @Size(max=1000) String standard,Boolean noteRequired,String failurePriority,@com.fasterxml.jackson.annotation.JsonInclude(com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL) Boolean photoRequired) {}
    record Draft(UUID sourceTemplateId,@NotBlank @Size(max=150) String title,@NotBlank String kind,
        @NotEmpty @Size(max=50) List<@NotNull @Valid Question> items,@Valid InspectionScope.Rules applicability) {}
    record Edit(@Min(0) int editVersion,@NotBlank @Size(max=150) String title,
        @NotEmpty @Size(max=50) List<@NotNull @Valid Question> items,@Valid InspectionScope.Rules applicability,@NotBlank @Size(max=1000) String note) {}
    record Approval(@Min(0) int editVersion,@NotBlank @Size(max=1000) String note) {}

    @GetMapping List<Map<String,Object>> list(@PathVariable UUID propertyId) {
        var scope=access.scope(propertyId);scope.requireManager();
        var rows=db.queryForList("SELECT t.id,t.series_id,t.title,t.kind,t.version,t.state,t.edit_version,t.items::text AS items,t.applicability::text AS applicability,t.published_at,t.approval_note,t.content_hash,u.display_name AS approver FROM inspection_templates t LEFT JOIN app_users u ON u.id=t.approved_by WHERE t.tenant_id=? AND t.property_id=? ORDER BY t.series_id,t.version DESC",scope.actor().tenantId(),propertyId);
        for(var row:rows){row.put("items",read(row.get("items").toString()));row.put("applicability",scopes.read(row.get("applicability")));}
        return rows;
    }

    @PostMapping @Transactional
    Map<String,Object> draft(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Draft input) {
        var scope=access.scope(propertyId);scope.requireManager();validateQuestions(input.items());
        if(!Set.of("SAFETY","QUALITY").contains(input.kind()))throw ApiException.invalid("模板类型必须为安全或品质");
        return idem.execute(scope,"TEMPLATE_DRAFT",key,input,()->{
            UUID series;int version;var rules=input.applicability();List<Map<String,Object>> previous=List.of();
            if(input.sourceTemplateId()==null) {
                series=UUID.randomUUID();version=1;
                db.update("INSERT INTO inspection_template_series(id,tenant_id,property_id,last_version) VALUES(?,?,?,1)",series,scope.actor().tenantId(),propertyId);
            } else {
                var source=lockSeries(scope,input.sourceTemplateId());series=(UUID)source.get("series_id");
                if(!Boolean.TRUE.equals(source.get("published")))throw ApiException.conflict("只能从当前生效版本修订，请刷新后操作");
                if(!input.kind().equals(source.get("kind")))throw ApiException.invalid("修订不能改变模板类型，请另建模板");
                if(rules==null)rules=scopes.read(source.get("applicability"));
                previous=read(source.get("items").toString());
                if(db.queryForObject("SELECT count(*) FROM inspection_templates WHERE series_id=? AND state='DRAFT'",Long.class,series)>0)throw ApiException.conflict("已有待发布草稿，请先编辑该草稿");
                version=db.queryForObject("UPDATE inspection_template_series SET last_version=last_version+1 WHERE id=? RETURNING last_version",Integer.class,series);
            }
            rules=scopes.validate(rules);var questions=mergeQuestions(input.items(),previous);validatePhotoPolicy(input.kind(),questions);UUID id=UUID.randomUUID();
            db.update("INSERT INTO inspection_templates(id,tenant_id,property_id,series_id,title,kind,version,items,applicability,state,created_by) VALUES(?,?,?,?,?,?,?,?::jsonb,?::jsonb,'DRAFT',?)",id,scope.actor().tenantId(),propertyId,series,input.title().trim(),input.kind(),version,write(questions),write(rules),scope.actor().id());
            journal.record(scope,id,"TEMPLATE_DRAFT_CREATED",Map.of("seriesId",series,"version",version,"title",input.title().trim(),"items",questions,"applicability",rules));
            return Map.of("id",id,"seriesId",series,"version",version,"editVersion",0,"state","DRAFT");
        });
    }

    @PostMapping("/{id}/edit") @Transactional
    Map<String,Object> edit(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Edit input) {
        var scope=access.scope(propertyId);scope.requireManager();validateQuestions(input.items());
        return idem.execute(scope,"TEMPLATE_EDIT_"+id,key,input,()->{
            var template=lockSeries(scope,id);requireDraft(template,input.editVersion());
            var rules=scopes.validate(input.applicability()==null?scopes.read(template.get("applicability")):input.applicability());
            var questions=mergeQuestions(input.items(),read(template.get("items").toString()));
            validatePhotoPolicy(template.get("kind").toString(),questions);
            db.update("UPDATE inspection_templates SET title=?,items=?::jsonb,applicability=?::jsonb,edit_version=edit_version+1 WHERE tenant_id=? AND property_id=? AND id=?",input.title().trim(),write(questions),write(rules),scope.actor().tenantId(),propertyId,id);
            journal.record(scope,id,"TEMPLATE_DRAFT_EDITED",Map.of("before",Map.of("title",template.get("title"),"items",read(template.get("items").toString()),"applicability",scopes.read(template.get("applicability"))),"after",Map.of("title",input.title().trim(),"items",questions,"applicability",rules),"note",input.note(),"editVersion",input.editVersion()+1));
            return Map.of("id",id,"editVersion",input.editVersion()+1,"state","DRAFT");
        });
    }

    @PostMapping("/{id}/publish") @Transactional
    Map<String,Object> publish(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Approval input) {
        var scope=access.scope(propertyId);scope.requireCatalogAdmin();
        return idem.execute(scope,"TEMPLATE_PUBLISH_"+id,key,input,()->{
            var template=lockSeries(scope,id);requireDraft(template,input.editVersion());
            String content=write(Map.of("title",template.get("title"),"kind",template.get("kind"),"version",template.get("version"),"items",read(template.get("items").toString()),"applicability",scopes.read(template.get("applicability"))));
            String hash;
            try {hash=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(content.getBytes(StandardCharsets.UTF_8)));}
            catch(java.security.NoSuchAlgorithmException e){throw new IllegalStateException(e);}
            db.update("UPDATE inspection_templates SET published=false,state='RETIRED' WHERE tenant_id=? AND property_id=? AND series_id=? AND published",scope.actor().tenantId(),propertyId,template.get("series_id"));
            db.update("UPDATE inspection_templates SET published=true,state='PUBLISHED',approved_by=?,published_at=now(),approval_note=?,content_hash=? WHERE tenant_id=? AND property_id=? AND id=?",scope.actor().id(),input.note().trim(),hash,scope.actor().tenantId(),propertyId,id);
            journal.record(scope,id,"TEMPLATE_PUBLISHED",Map.of("version",template.get("version"),"editVersion",input.editVersion(),"contentHash",hash,"note",input.note().trim(),"effective","IMMEDIATE"));
            return Map.of("id",id,"state","PUBLISHED","contentHash",hash,"version",template.get("version"));
        });
    }

    private Map<String,Object> lockSeries(Access.Scope scope,UUID id) {
        var first=access.one("SELECT series_id FROM inspection_templates WHERE tenant_id=? AND property_id=? AND id=?",scope.actor().tenantId(),scope.propertyId(),id);
        access.one("SELECT id FROM inspection_template_series WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",scope.actor().tenantId(),scope.propertyId(),first.get("series_id"));
        return access.one("SELECT * FROM inspection_templates WHERE tenant_id=? AND property_id=? AND id=?",scope.actor().tenantId(),scope.propertyId(),id);
    }
    private void requireDraft(Map<String,Object> template,int version) {
        if(!"DRAFT".equals(template.get("state")))throw ApiException.conflict("已发布或历史版本不能原地修改，请修订生成新版本");
        if(((Number)template.get("edit_version")).intValue()!=version)throw ApiException.conflict("草稿内容已变化，请刷新后重新审核");
    }
    private void validateQuestions(List<Question> items) {
        if(items.stream().filter(q->Boolean.TRUE.equals(q.photoRequired())).count()>12)throw ApiException.invalid("每次检查最多12张照片，必要照片检查项不能超过12项");
        if(items.stream().map(Question::key).distinct().count()!=items.size())throw ApiException.invalid("检查项编码不能重复");
        if(items.stream().anyMatch(q->q.failurePriority()!=null&&!Set.of("LOW","NORMAL","HIGH","CRITICAL").contains(q.failurePriority())))throw ApiException.invalid("不合格工单优先级无效");
    }
    private List<Question> mergeQuestions(List<Question> input,List<Map<String,Object>> previous){
        // An older editor may omit these fields. Only explicit values change existing rules.
        return input.stream().map(q->{var old=previous.stream().filter(p->q.key().equals(p.get("key"))).findFirst().orElse(Map.of());
            return new Question(q.key(),q.label(),q.standard(),q.noteRequired()==null?Boolean.TRUE.equals(old.get("noteRequired")):q.noteRequired(),q.failurePriority()==null?Objects.toString(old.get("failurePriority"),"HIGH"):q.failurePriority(),q.photoRequired()==null?Boolean.TRUE.equals(old.get("photoRequired")):q.photoRequired());
        }).toList();
    }
    private void validatePhotoPolicy(String kind,List<Question> items){
        validateQuestions(items);
        if(!"QUALITY".equals(kind)&&items.stream().anyMatch(q->Boolean.TRUE.equals(q.photoRequired())))throw ApiException.invalid("本轮必要照片仅支持从清洁作业执行的品质标准");
    }
    private List<Map<String,Object>> read(String value) {
        try{return json.readValue(value,new TypeReference<>(){});}catch(Exception e){throw new IllegalStateException(e);}
    }
    private String write(Object value) {
        try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}
    }
}
