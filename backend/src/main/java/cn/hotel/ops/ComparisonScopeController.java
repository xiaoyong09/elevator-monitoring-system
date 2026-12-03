package cn.hotel.ops;

import java.time.LocalDate;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/comparison-scopes")
class ComparisonScopeController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ComparisonScopeService service;
    ComparisonScopeController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ComparisonScopeService service){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.service=service;}
    record Preview(@NotNull LocalDate start,@NotNull LocalDate end,@NotNull @Size(min=2,max=10) List<@NotNull UUID> propertyIds){}
    record Member(@NotNull UUID propertyId,@NotBlank @Size(max=1000) String roomTypeMix,@NotBlank @Size(max=1000) String serviceStandard,
        @NotBlank @Size(max=1000) String operatingConditions,@NotBlank @Size(max=1000) String exclusions,@NotBlank @Size(max=1000) String evidenceReference){}
    record Request(@NotBlank @Pattern(regexp="[A-Z0-9][A-Z0-9_-]{0,59}") String code,@NotBlank @Size(max=150) String name,
        @NotNull LocalDate start,@NotNull LocalDate end,@NotBlank @Size(max=2000) String criteria,@NotBlank @Size(max=1000) String sourceReference,
        @NotBlank @Size(max=2000) String note,@NotBlank @Pattern(regexp="[a-f0-9]{64}") String expectedEvidenceSha256,
        @NotNull @Size(min=2,max=10) List<@NotNull @Valid Member> members){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotBlank @Size(max=2000) String note){}
    @GetMapping("/candidates") Map<String,Object> candidates(@PathVariable UUID propertyId){var s=service.scope(propertyId,false);var rows=db.queryForList("SELECT p.id,p.code,p.name,p.room_count FROM properties p JOIN memberships m ON m.tenant_id=p.tenant_id AND m.property_id=p.id WHERE p.tenant_id=? AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ') ORDER BY p.code,p.id LIMIT 101",s.actor().tenantId(),s.actor().id());return Map.of("records",rows.size()>100?rows.subList(0,100):rows,"truncated",rows.size()>100);}
    @PostMapping("/preview") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> preview(@PathVariable UUID propertyId,@Valid @RequestBody Preview input){service.scope(propertyId,false);members(propertyId,input.propertyIds());service.check(input.propertyIds(),false);var capture=service.capture(input.propertyIds(),input.start(),input.end());return Map.of("evidenceSha256",capture.hash(),"evidence",service.decode(capture.payload()));}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=service.scope(propertyId,false);if(offset<0||offset>10000||limit<1||limit>100)throw ApiException.invalid("每页1至100条，起点0至10000");
        var rows=db.queryForList("SELECT s.*,u.display_name AS requester_name,a.display_name AS decider_name,r.display_name AS retiree_name FROM comparison_scopes s JOIN app_users u ON u.id=s.requested_by LEFT JOIN app_users a ON a.id=s.decided_by LEFT JOIN app_users r ON r.id=s.retired_by WHERE s.tenant_id=? AND EXISTS(SELECT 1 FROM comparison_scope_members p WHERE p.scope_id=s.id AND p.property_id=?) AND NOT EXISTS(SELECT 1 FROM comparison_scope_members p WHERE p.scope_id=s.id AND NOT EXISTS(SELECT 1 FROM memberships m WHERE m.tenant_id=p.tenant_id AND m.property_id=p.property_id AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ'))) ORDER BY s.requested_at DESC,s.id LIMIT ? OFFSET ?",s.actor().tenantId(),propertyId,s.actor().id(),limit+1,offset);
        boolean more=rows.size()>limit;if(more)rows=rows.subList(0,limit);
        for(var row:rows){row.remove("evidence_payload");row.put("members",profiles((UUID)row.get("id")));row.put("inputState",Set.of("REVIEW","APPROVED").contains(row.get("status"))?service.status(row).get("state"):"CLOSED");}
        return Map.of("records",rows,"hasMore",more,"actorId",s.actor().id(),"canRequest",service.canRequest(s));
    }
    @GetMapping("/{id}/evidence") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> evidence(@PathVariable UUID propertyId,@PathVariable UUID id){service.scope(propertyId,false);var row=record(propertyId,id);service.check(service.properties(id),false);return Map.of("evidenceSha256",row.get("evidence_sha256"),"evidence",service.decode(row.get("evidence_payload").toString()));}
    @PostMapping Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){return service.write(()->{
        var s=service.scope(propertyId,true);if(!service.canRequest(s))throw ApiException.forbidden();var ids=input.members().stream().map(Member::propertyId).toList();members(propertyId,ids);service.check(ids,true);
        return idem.execute(s,"COMPARISON_SCOPE_REQUEST",key,input,()->{
            var capture=service.capture(ids,input.start(),input.end());if(!capture.hash().equals(input.expectedEvidenceSha256()))throw ApiException.conflict("预览后核对依据已变化，请重新读取预览及核对");
            UUID id=UUID.randomUUID();db.update("INSERT INTO comparison_scopes(id,tenant_id,anchor_property_id,code,name,start_date,end_date,criteria,source_reference,request_note,evidence_payload,evidence_sha256,property_count,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.code(),input.name().trim(),input.start(),input.end(),input.criteria().trim(),input.sourceReference().trim(),input.note().trim(),capture.payload(),capture.hash(),ids.size(),s.actor().id());
            for(var m:input.members().stream().sorted(Comparator.comparing(Member::propertyId)).toList())db.update("INSERT INTO comparison_scope_members(tenant_id,scope_id,property_id,start_date,end_date,room_type_mix,service_standard,operating_conditions,exclusions,evidence_reference) VALUES(?,?,?,?,?,?,?,?,?,?)",s.actor().tenantId(),id,m.propertyId(),input.start(),input.end(),m.roomTypeMix().trim(),m.serviceStandard().trim(),m.operatingConditions().trim(),m.exclusions().trim(),m.evidenceReference().trim());
            audit(id,"REQUESTED",input.note().trim());return result(id,0,"REVIEW");
        });
    });}
    @PostMapping("/{id}/{action:approve|reject|cancel|retire}") Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){return service.write(()->{
        var s=service.scope(propertyId,true);record(propertyId,id);service.check(service.properties(id),true);
        return idem.execute(s,"COMPARISON_SCOPE_"+action+"_"+id,key,input,()->{
            var row=access.one("SELECT * FROM comparison_scopes WHERE tenant_id=? AND id=? FOR UPDATE",s.actor().tenantId(),id);
            if(((Number)row.get("version")).intValue()!=input.version())throw ApiException.conflict("范围状态已变化，请刷新核对");String status;
            if(action.equals("retire")){independent(s,row);if(!"APPROVED".equals(row.get("status")))throw ApiException.conflict("仅已批准范围可独立撤销");status="RETIRED";db.update("UPDATE comparison_scopes SET status='RETIRED',version=2,retired_by=?,retired_at=now(),retirement_note=? WHERE id=?",s.actor().id(),input.note().trim(),id);}
            else{if(!"REVIEW".equals(row.get("status")))throw ApiException.conflict("原范围已处理，条件及结论不可覆盖");if(action.equals("cancel")){if(!s.actor().id().equals(row.get("requested_by")))throw ApiException.forbidden();status="CANCELLED";}else{independent(s,row);status=action.equals("approve")?"APPROVED":"REJECTED";}
                if(action.equals("approve")){var capture=service.capture(service.properties(id),((java.sql.Date)row.get("start_date")).toLocalDate(),((java.sql.Date)row.get("end_date")).toLocalDate());if(!capture.hash().equals(row.get("evidence_sha256")))throw ApiException.conflict("保存后的分母、耗用、集团价或门店目录已变化，请结束旧申请后重新核对");}
                db.update("UPDATE comparison_scopes SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=? WHERE id=?",status,s.actor().id(),input.note().trim(),id);
            }
            audit(id,status,input.note().trim());return result(id,input.version()+1,status);
        });
    });}
    private Map<String,Object> record(UUID property,UUID id){return access.one("SELECT s.* FROM comparison_scopes s WHERE s.tenant_id=? AND s.id=? AND EXISTS(SELECT 1 FROM comparison_scope_members m WHERE m.scope_id=s.id AND m.property_id=?)",access.actor().tenantId(),id,property);}
    private List<Map<String,Object>> profiles(UUID id){return db.queryForList("SELECT property_id,room_type_mix,service_standard,operating_conditions,exclusions,evidence_reference FROM comparison_scope_members WHERE scope_id=? ORDER BY property_id",id);}
    private void members(UUID anchor,List<UUID> properties){if(properties.size()<2||properties.size()>10||properties.stream().distinct().count()!=properties.size()||!properties.contains(anchor))throw ApiException.invalid("请选择2至10家不重复的门店，并包含当前归属门店");}
    private void independent(Access.Scope s,Map<String,Object> row){if(s.actor().id().equals(row.get("requested_by")))throw ApiException.conflict("申请人不能自审或自行撤销，请另一名有全部成员门店权限的店长/HQ核对");}
    private void audit(UUID id,String state,String note){var row=access.one("SELECT * FROM comparison_scopes WHERE id=?",id);for(var p:profiles(id))journal.record(access.scope((UUID)p.get("property_id")),id,"COMPARISON_SCOPE_"+state,Map.of("code",row.get("code"),"start",row.get("start_date").toString(),"end",row.get("end_date").toString(),"criteria",row.get("criteria"),"evidenceSha256",row.get("evidence_sha256"),"propertyCount",row.get("property_count"),"localProfile",p,"note",note,"version",row.get("version")));}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
}
