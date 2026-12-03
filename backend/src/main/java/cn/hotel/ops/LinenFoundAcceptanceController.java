package cn.hotel.ops;

import java.text.Normalizer;
import java.time.*;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen/found-acceptances")
class LinenFoundAcceptanceController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final LinenEvidenceManifest evidence;
    LinenFoundAcceptanceController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,LinenEvidenceManifest evidence){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.evidence=evidence;}
    static final String DETAILS="SELECT f.id,f.tenant_id,f.property_id,f.batch_id,f.asset_id,f.shortage_id,f.asset_code,f.uid,f.asset_version,f.shortage_version,f.outcome,f.inspection_date,f.reference,f.reference_key,f.identity_evidence,f.quality_evidence,f.note,f.requested_by,f.requested_at,f.status,f.version,f.decided_by,f.decided_at,f.decision_note,array_to_json(f.excluded_actor_ids)::text AS excluded_actors,f.inspection_date::text AS inspection_day,a.version AS current_asset_version,u.display_name AS requester_name,d.display_name AS decider_name,s.found_by,array_to_json(linen_found_treatment_actors(s.id))::text AS shortage_excluded_actors FROM linen_found_acceptances f JOIN linen_assets a ON a.id=f.asset_id JOIN linen_serial_shortages s ON s.id=f.shortage_id JOIN app_users u ON u.id=f.requested_by LEFT JOIN app_users d ON d.id=f.decided_by WHERE f.tenant_id=? AND f.property_id=?";
    record Request(@NotNull UUID shortageId,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer shortageVersion,
        @NotBlank @Pattern(regexp="RESTORE|ISOLATE") String outcome,@NotNull LocalDate inspectionDate,@NotBlank @Size(max=100) String reference,
        @NotBlank @Size(max=2000) String identityEvidence,@NotBlank @Size(max=2000) String qualityEvidence,@NotBlank @Size(max=2000) String note){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer shortageVersion,
        @NotBlank @Size(max=2000) String note,@Pattern(regexp="[a-f0-9]{64}") String evidenceSha256){}
    @GetMapping("/{id}") Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){var s=scope(propertyId,false);return access.one(DETAILS+" AND f.id=?",s.actor().tenantId(),propertyId,id);}
    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=scope(propertyId,true);
        return idem.execute(s,"LINEN_FOUND_ACCEPTANCE_REQUEST",key,input,()->{
            var found=lockFound(s,input.shortageId());versions(found,input.assetVersion(),input.shortageVersion());isolated(found);
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_found_acceptances WHERE shortage_id=? AND status='REVIEW')",Boolean.class,input.shortageId())))throw ApiException.conflict("该找回单件已有待独立验收申请，请先处理原申请");
            LocalDate earliest=db.queryForObject("SELECT linen_found_latest_inspection_date(?)",java.sql.Date.class,found.get("id")).toLocalDate();
            if(input.inspectionDate().isBefore(earliest)||input.inspectionDate().isAfter(LocalDate.now(ZoneId.of("Asia/Shanghai"))))throw ApiException.invalid("实物验收日期须在找回日期至今天之间");
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO linen_found_acceptances(id,tenant_id,property_id,batch_id,asset_id,shortage_id,asset_code,uid,asset_version,shortage_version,outcome,inspection_date,reference,reference_key,identity_evidence,quality_evidence,note,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,found.get("batch_id"),found.get("asset_id"),input.shortageId(),found.get("asset_code"),found.get("uid"),input.assetVersion(),input.shortageVersion(),input.outcome(),input.inspectionDate(),input.reference().trim(),canonical(input.reference()),input.identityEvidence().trim(),input.qualityEvidence().trim(),input.note().trim(),s.actor().id());
            journal.record(s,id,"LINEN_FOUND_ACCEPTANCE_REQUESTED",Map.of("batchId",found.get("batch_id"),"assetId",found.get("asset_id"),"shortageId",input.shortageId(),"outcome",input.outcome(),"reference",input.reference().trim(),"note",input.note().trim()));
            return Map.of("id",id,"version",0,"status","REVIEW");
        });
    }
    @PostMapping("/{id}/{action:approve|reject|cancel}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=scope(propertyId,true);if(!"cancel".equals(action))s.requireCatalogAdmin();
        return idem.execute(s,"LINEN_FOUND_ACCEPTANCE_"+action+"_"+id,key,input,()->{
            var preview=access.one("SELECT shortage_id FROM linen_found_acceptances WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);
            var found=lockFound(s,(UUID)preview.get("shortage_id"));versions(found,input.assetVersion(),input.shortageVersion());isolated(found);
            var f=access.one("SELECT * FROM linen_found_acceptances WHERE id=? FOR UPDATE",id);version(f,"version",input.version());
            if(!"REVIEW".equals(f.get("status")))throw ApiException.conflict("找回实物验收已处理，不能重复决定");
            if("cancel".equals(action)){if(!s.catalogAdmin()&&!s.actor().id().equals(f.get("requested_by")))throw ApiException.forbidden();}
            else if(s.actor().id().equals(f.get("requested_by"))||s.actor().id().equals(found.get("found_by"))||Boolean.TRUE.equals(db.queryForObject("SELECT ?=ANY(linen_found_treatment_actors(?))",Boolean.class,s.actor().id(),found.get("id"))))throw ApiException.conflict("验收申请人、找回人及原交接相关人员不能自行批准或驳回，请独立店长/HQ核对实物");
            version(f,"asset_version",input.assetVersion());version(f,"shortage_version",input.shortageVersion());
            evidence.verify("found-acceptances",id,input.evidenceSha256());
            String status=switch(action){case "approve"->"APPROVED";case "reject"->"REJECTED";default->"CANCELLED";};
            db.update("UPDATE linen_found_acceptances SET status=?,decided_by=?,decided_at=now(),decision_note=?,excluded_actor_ids=CASE WHEN ?='CANCELLED' THEN NULL ELSE (SELECT linen_found_treatment_actors(id)||ARRAY[?::uuid] FROM linen_serial_shortages WHERE id=?) END,version=version+1 WHERE id=?",status,s.actor().id(),input.note().trim(),status,f.get("requested_by"),found.get("id"),id);
            if("APPROVED".equals(status)){
                if("RESTORE".equals(f.get("outcome")))db.update("UPDATE linen_assets SET asset_status='ACTIVE',missing_by_shortage_id=NULL,restored_by_acceptance_id=?,version=version+1 WHERE id=?",id,found.get("asset_id"));
                else db.update("UPDATE linen_assets SET version=version+1 WHERE id=?",found.get("asset_id"));
            }
            journal.record(s,id,"LINEN_FOUND_ACCEPTANCE_"+status,Map.of("batchId",found.get("batch_id"),"assetId",found.get("asset_id"),"shortageId",found.get("id"),"outcome",f.get("outcome"),"note",input.note().trim(),"version",input.version()+1,"doesNotRewriteOriginalReceipt",true));
            return Map.of("id",id,"version",input.version()+1,"status",status,"outcome",f.get("outcome"));
        });
    }
    private Map<String,Object> lockFound(Access.Scope s,UUID id){
        var first=access.one("SELECT batch_id,asset_id FROM linen_serial_shortages WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        access.one("SELECT id FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),first.get("batch_id"));
        var asset=access.one("SELECT * FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),first.get("asset_id"));
        var found=access.one("SELECT *,found_date AS found_day FROM linen_serial_shortages WHERE id=? FOR UPDATE",id);
        if(found.get("found_day")!=null)found.put("found_day",((java.sql.Date)found.get("found_day")).toLocalDate());found.put("current_asset_version",asset.get("version"));found.put("asset_status",asset.get("asset_status"));found.put("missing_by_shortage_id",asset.get("missing_by_shortage_id"));found.put("disposed_by_disposal_id",asset.get("disposed_by_disposal_id"));return found;
    }
    private void isolated(Map<String,Object> f){if(Boolean.TRUE.equals(db.queryForObject("SELECT linen_found_treatment_blocked(?)",Boolean.class,f.get("id"))))throw ApiException.conflict("该件仍在返洗或报损中，请先完成对应实物处理");if(!"FOUND".equals(f.get("status"))||!"RETIRED".equals(f.get("asset_status"))||!f.get("id").equals(f.get("missing_by_shortage_id"))||f.get("disposed_by_disposal_id")!=null)throw ApiException.conflict("仅可验收已登记找回且仍隔离的原单件；已恢复或已实际处置不能重复验收");}
    private void versions(Map<String,Object> f,int asset,int shortage){version(f,"current_asset_version",asset);version(f,"version",shortage);}
    private void version(Map<String,Object> r,String key,int value){if(((Number)r.get(key)).intValue()!=value)throw ApiException.conflict("找回、实物或验收版本已变化，请刷新后核对");}
    private String canonical(String raw){String value=Normalizer.normalize(raw,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);if(value.isBlank())throw ApiException.invalid("实物验收凭单编号不能为空");return value;}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireStock();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();}return s;}
}
