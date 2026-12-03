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
@RequestMapping("/api/properties/{propertyId}/linen/found-treatments")
class LinenFoundTreatmentController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    LinenFoundTreatmentController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    static final String REWASHES="SELECT r.*,r.expected_date::text AS expected_day,a.version AS current_asset_version,u.display_name AS sender_name,v.display_name AS receiver_name FROM linen_found_rewashes r JOIN linen_assets a ON a.id=r.asset_id JOIN app_users u ON u.id=r.sent_by LEFT JOIN app_users v ON v.id=r.received_by WHERE r.tenant_id=? AND r.property_id=?";
    static final String DISPOSALS="SELECT d.id,d.batch_id,d.asset_id,d.shortage_id,d.isolation_acceptance_id,d.asset_code,d.uid,d.asset_version,d.reason,d.method,d.note,d.requested_by,d.requested_at,d.status,d.version,d.decided_by,d.decided_at,d.decision_note,d.disposed_by,d.recorded_at,d.disposal_date::text AS disposal_day,d.reference,d.witness,d.evidence,d.disposal_note,a.version AS current_asset_version,array_to_json(linen_found_treatment_actors(d.shortage_id))::text AS involved_actors,u.display_name AS requester_name,v.display_name AS decider_name,x.display_name AS disposer_name FROM linen_found_disposals d JOIN linen_assets a ON a.id=d.asset_id JOIN app_users u ON u.id=d.requested_by LEFT JOIN app_users v ON v.id=d.decided_by LEFT JOIN app_users x ON x.id=d.disposed_by WHERE d.tenant_id=? AND d.property_id=?";
    record Rewash(@NotNull UUID shortageId,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotBlank @Size(max=100) String reference,@NotBlank @Size(max=200) String laundryName,@NotBlank @Size(max=300) String contact,
        @NotBlank @Size(max=200) String counterparty,@NotBlank @Size(max=1000) String feeArrangement,@NotNull LocalDate expectedDate,@NotBlank @Size(max=2000) String note){}
    record Receipt(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotBlank @Pattern(regexp="ACCEPTED|HELD") String status,@NotBlank @Size(max=100) String reference,@NotBlank @Size(max=200) String counterparty,@NotBlank @Size(max=2000) String note){}
    record Request(@NotNull UUID shortageId,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotBlank @Pattern(regexp="WORN|DAMAGED|PERSISTENT_DEFECT|OTHER") String reason,@NotBlank @Pattern(regexp="DESTROY|RECYCLE") String method,@NotBlank @Size(max=2000) String note){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,@NotBlank @Size(max=2000) String note){}
    record Disposal(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotNull LocalDate disposalDate,@NotBlank @Size(max=100) String reference,@NotBlank @Size(max=200) String witness,@NotBlank @Size(max=2000) String evidence,@NotBlank @Size(max=2000) String note){}
    @GetMapping("/rewashes/{id}") Map<String,Object> rewash(@PathVariable UUID propertyId,@PathVariable UUID id){var s=scope(propertyId,false);return access.one(REWASHES+" AND r.id=?",s.actor().tenantId(),propertyId,id);}
    @GetMapping("/disposals/{id}") Map<String,Object> disposal(@PathVariable UUID propertyId,@PathVariable UUID id){var s=scope(propertyId,false);return access.one(DISPOSALS+" AND d.id=?",s.actor().tenantId(),propertyId,id);}

    @PostMapping("/rewashes") @Transactional Map<String,Object> send(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Rewash input){
        var s=scope(propertyId,true);return idem.execute(s,"LINEN_FOUND_REWASH_SEND",key,input,()->{
            var found=lockFound(s,input.shortageId());version(found,"current_asset_version",input.assetVersion());available(found);UUID isolation=isolation(found);
            LocalDate today=LocalDate.now(ZoneId.of("Asia/Shanghai"));if(input.expectedDate().isBefore(today)||input.expectedDate().isAfter(today.plusDays(366)))throw ApiException.invalid("预计找回返洗收回日期须在今天至未来366天以内");
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO linen_found_rewashes(id,tenant_id,property_id,batch_id,asset_id,shortage_id,isolation_acceptance_id,asset_code,uid,asset_version,reference,reference_key,laundry_name,contact,counterparty,fee_arrangement,expected_date,note,sent_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,found.get("batch_id"),found.get("asset_id"),input.shortageId(),isolation,found.get("asset_code"),found.get("uid"),input.assetVersion(),input.reference().trim(),canonical(input.reference()),input.laundryName().trim(),input.contact().trim(),input.counterparty().trim(),input.feeArrangement().trim(),input.expectedDate(),input.note().trim(),s.actor().id());
            step(s,found,"REWASH_SENT",id,null);
            journal.record(s,id,"LINEN_FOUND_REWASH_SENT",Map.of("batchId",found.get("batch_id"),"assetId",found.get("asset_id"),"shortageId",input.shortageId(),"quantity",1,"reference",input.reference().trim(),"note",input.note().trim()));
            return Map.of("id",id,"version",0,"status","OUT");
        });
    }
    @PostMapping("/rewashes/{id}/return") @Transactional Map<String,Object> receive(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Receipt input){
        var s=scope(propertyId,true);return idem.execute(s,"LINEN_FOUND_REWASH_RETURN_"+id,key,input,()->{
            var preview=access.one("SELECT shortage_id FROM linen_found_rewashes WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);var found=lockFound(s,(UUID)preview.get("shortage_id"));version(found,"current_asset_version",input.assetVersion());
            var r=access.one("SELECT * FROM linen_found_rewashes WHERE id=? FOR UPDATE",id);version(r,"version",input.version());if(!"OUT".equals(r.get("status")))throw ApiException.conflict("该找回单件本轮返洗已实收，不能重复登记");
            db.update("UPDATE linen_found_rewashes SET status='RETURNED',receipt_status=?,received_by=?,received_at=now(),return_reference=?,return_reference_key=?,return_counterparty=?,return_note=?,version=version+1 WHERE id=?",input.status(),s.actor().id(),input.reference().trim(),canonical(input.reference()),input.counterparty().trim(),input.note().trim(),id);
            step(s,found,"REWASH_RETURNED",id,null);
            journal.record(s,id,"LINEN_FOUND_REWASH_RETURNED",Map.of("batchId",found.get("batch_id"),"assetId",found.get("asset_id"),"shortageId",found.get("id"),"quantity",1,"receiptStatus",input.status(),"reference",input.reference().trim(),"note",input.note().trim(),"version",input.version()+1,"remainsIsolated",true));
            return Map.of("id",id,"version",input.version()+1,"status","RETURNED","receiptStatus",input.status());
        });
    }
    @PostMapping("/disposals") @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=scope(propertyId,true);return idem.execute(s,"LINEN_FOUND_DISPOSAL_REQUEST",key,input,()->{
            var found=lockFound(s,input.shortageId());version(found,"current_asset_version",input.assetVersion());available(found);UUID isolation=isolation(found),id=UUID.randomUUID();
            db.update("INSERT INTO linen_found_disposals(id,tenant_id,property_id,batch_id,asset_id,shortage_id,isolation_acceptance_id,asset_code,uid,asset_version,reason,method,note,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,found.get("batch_id"),found.get("asset_id"),input.shortageId(),isolation,found.get("asset_code"),found.get("uid"),input.assetVersion(),input.reason(),input.method(),input.note().trim(),s.actor().id());
            journal.record(s,id,"LINEN_FOUND_DISPOSAL_REQUESTED",Map.of("batchId",found.get("batch_id"),"assetId",found.get("asset_id"),"shortageId",input.shortageId(),"quantity",1,"reason",input.reason(),"method",input.method(),"note",input.note().trim()));return Map.of("id",id,"version",0,"status","REVIEW");
        });
    }
    @PostMapping("/disposals/{id}/{action:approve|reject|cancel}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=scope(propertyId,true);if(!"cancel".equals(action))s.requireCatalogAdmin();return idem.execute(s,"LINEN_FOUND_DISPOSAL_"+action+"_"+id,key,input,()->{
            var found=lockDisposalFound(s,id);version(found,"current_asset_version",input.assetVersion());var d=access.one("SELECT * FROM linen_found_disposals WHERE id=? FOR UPDATE",id);version(d,"version",input.version());
            if(!"REVIEW".equals(d.get("status")))throw ApiException.conflict("只有待审批的找回报损可以决定或撤回");
            if("cancel".equals(action)){if(!s.catalogAdmin()&&!s.actor().id().equals(d.get("requested_by")))throw ApiException.forbidden();}
            else if(s.actor().id().equals(d.get("requested_by"))||Boolean.TRUE.equals(db.queryForObject("SELECT ?=ANY(linen_found_treatment_actors(?))",Boolean.class,s.actor().id(),found.get("id"))))throw ApiException.conflict("申请人、找回人及相关交接人员不能自行审核找回报损");
            version(d,"asset_version",input.assetVersion());String status=switch(action){case "approve"->"APPROVED";case "reject"->"REJECTED";default->"CANCELLED";};
            db.update("UPDATE linen_found_disposals SET status=?,decided_by=?,decided_at=now(),decision_note=?,excluded_actor_ids=CASE WHEN ?='CANCELLED' THEN NULL ELSE linen_found_treatment_actors(shortage_id)||ARRAY[requested_by] END,version=version+1 WHERE id=?",status,s.actor().id(),input.note().trim(),status,id);
            journal.record(s,id,"LINEN_FOUND_DISPOSAL_"+status,Map.of("batchId",found.get("batch_id"),"assetId",found.get("asset_id"),"shortageId",found.get("id"),"quantity",1,"note",input.note().trim(),"version",input.version()+1));return Map.of("id",id,"version",input.version()+1,"status",status);
        });
    }
    @PostMapping("/disposals/{id}/dispose") @Transactional Map<String,Object> dispose(@PathVariable UUID propertyId,@PathVariable UUID id,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Disposal input){
        var s=scope(propertyId,true);return idem.execute(s,"LINEN_FOUND_DISPOSAL_EXECUTE_"+id,key,input,()->{
            var found=lockDisposalFound(s,id);version(found,"current_asset_version",input.assetVersion());var d=access.one("SELECT * FROM linen_found_disposals WHERE id=? FOR UPDATE",id);version(d,"version",input.version());
            if(!"APPROVED".equals(d.get("status")))throw ApiException.conflict("找回报损须先独立批准，已实际处置不能重复");if(s.actor().id().equals(d.get("decided_by")))throw ApiException.conflict("审批人不能同时登记该件实际处置");
            LocalDate first=((java.sql.Timestamp)d.get("decided_at")).toInstant().atZone(ZoneId.of("Asia/Shanghai")).toLocalDate();if(input.disposalDate().isBefore(first)||input.disposalDate().isAfter(LocalDate.now(ZoneId.of("Asia/Shanghai"))))throw ApiException.invalid("实际处置日期须在批准日至今天之间");
            db.update("UPDATE linen_found_disposals SET status='DISPOSED',disposed_by=?,recorded_at=now(),disposal_date=?,reference=?,reference_key=?,witness=?,evidence=?,disposal_note=?,version=version+1 WHERE id=?",s.actor().id(),input.disposalDate(),input.reference().trim(),canonical(input.reference()),input.witness().trim(),input.evidence().trim(),input.note().trim(),id);
            step(s,found,"DISPOSED",null,id);
            journal.record(s,id,"LINEN_FOUND_DISPOSAL_DISPOSED",Map.of("batchId",found.get("batch_id"),"assetId",found.get("asset_id"),"shortageId",found.get("id"),"quantity",1,"reference",input.reference().trim(),"evidence",input.evidence().trim(),"witness",input.witness().trim(),"note",input.note().trim(),"version",input.version()+1));return Map.of("id",id,"version",input.version()+1,"status","DISPOSED");
        });
    }
    private Map<String,Object> lockDisposalFound(Access.Scope s,UUID id){var p=access.one("SELECT shortage_id FROM linen_found_disposals WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);return lockFound(s,(UUID)p.get("shortage_id"));}
    private Map<String,Object> lockFound(Access.Scope s,UUID id){
        var p=access.one("SELECT batch_id,asset_id FROM linen_serial_shortages WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);access.one("SELECT id FROM linen_batches WHERE id=? FOR UPDATE",p.get("batch_id"));var a=access.one("SELECT * FROM linen_assets WHERE id=? FOR UPDATE",p.get("asset_id"));var f=access.one("SELECT * FROM linen_serial_shortages WHERE id=? FOR UPDATE",id);
        if(!"FOUND".equals(f.get("status"))||!id.equals(a.get("missing_by_shortage_id"))||!"RETIRED".equals(a.get("asset_status"))||a.get("disposed_by_disposal_id")!=null||a.get("disposed_by_found_disposal_id")!=null)throw ApiException.conflict("仅可处理已找回且仍隔离的原实物，已恢复或已处置不能再次分配");f.put("current_asset_version",a.get("version"));return f;
    }
    private UUID isolation(Map<String,Object> found){return db.queryForList("SELECT id FROM linen_found_acceptances WHERE shortage_id=? AND status='APPROVED' AND outcome='ISOLATE' ORDER BY decided_at DESC,id LIMIT 1",found.get("id")).stream().map(r->(UUID)r.get("id")).findFirst().orElseThrow(()->ApiException.conflict("须先独立验收确认继续隔离，再登记该找回实物的返洗或报损"));}
    private void available(Map<String,Object> found){if(Boolean.TRUE.equals(db.queryForObject("SELECT linen_found_treatment_blocked(?) OR EXISTS(SELECT 1 FROM linen_found_acceptances WHERE shortage_id=? AND status='REVIEW')",Boolean.class,found.get("id"),found.get("id"))))throw ApiException.conflict("该件已在返洗、报损或待独立验收，不能同时分配");}
    private void step(Access.Scope s,Map<String,Object> found,String kind,UUID rewash,UUID disposal){UUID id=UUID.randomUUID();db.update("INSERT INTO linen_found_treatment_steps(id,tenant_id,property_id,batch_id,asset_id,shortage_id,kind,rewash_id,disposal_id,previous_asset_version,actor_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),s.propertyId(),found.get("batch_id"),found.get("asset_id"),found.get("id"),kind,rewash,disposal,found.get("current_asset_version"),s.actor().id());db.update("UPDATE linen_assets SET found_treatment_step_id=?,disposed_by_found_disposal_id=coalesce(?,disposed_by_found_disposal_id),version=version+1 WHERE id=?",id,disposal,found.get("asset_id"));}
    private void version(Map<String,Object> r,String key,int value){if(((Number)r.get(key)).intValue()!=value)throw ApiException.conflict("找回单件或处置版本已变化，请刷新后核对");}
    private String canonical(String raw){String v=Normalizer.normalize(raw,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);if(v.isBlank())throw ApiException.invalid("交接或凭单编号不能为空");return v;}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireStock();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();}return s;}
}
