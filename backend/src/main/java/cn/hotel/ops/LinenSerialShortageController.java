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
@RequestMapping("/api/properties/{propertyId}/linen/serial-shortages")
class LinenSerialShortageController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    LinenSerialShortageController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    static final String DETAILS="SELECT s.id,s.batch_id,s.asset_id,s.rewash_id,s.source_kind,s.asset_code,s.uid,s.asset_version,s.source_version,s.quantity,s.reference,s.counterparty_evidence,s.search_evidence,s.note,s.requested_by,s.requested_at,s.status,s.version,s.decided_by,s.decided_at,s.decision_note,s.found_by,s.found_at,s.found_date::text AS found_day,s.found_reference,s.found_counterparty,s.found_evidence,s.found_note,EXISTS(SELECT 1 FROM linen_found_acceptances fa WHERE fa.shortage_id=s.id AND fa.status='APPROVED' AND fa.outcome='RESTORE') AS found_restored,linen_found_treatment_blocked(s.id) AS treatment_blocked,a.disposed_by_found_disposal_id,linen_found_latest_inspection_date(s.id)::text AS latest_inspection_day,a.missing_by_shortage_id,a.version AS current_asset_version,CASE WHEN s.rewash_id IS NULL THEN b.version ELSE r.version END AS current_source_version,b.batch_reference,r.reference AS rewash_reference,array_to_json(linen_serial_shortage_actors(s.batch_id,s.rewash_id))::text AS involved_actors,array_to_json(s.excluded_actor_ids)::text AS excluded_actors,u.display_name AS requester_name,d.display_name AS decider_name,f.display_name AS finder_name FROM linen_serial_shortages s JOIN linen_assets a ON a.id=s.asset_id JOIN linen_batches b ON b.id=s.batch_id LEFT JOIN linen_rewashes r ON r.id=s.rewash_id JOIN app_users u ON u.id=s.requested_by LEFT JOIN app_users d ON d.id=s.decided_by LEFT JOIN app_users f ON f.id=s.found_by WHERE s.tenant_id=? AND s.property_id=?";
    record Request(@NotNull UUID batchId,@NotNull UUID assetId,UUID rewashId,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer sourceVersion,
        @NotBlank @Size(max=100) String reference,@NotBlank @Size(max=2000) String counterpartyEvidence,
        @NotBlank @Size(max=2000) String searchEvidence,@NotBlank @Size(max=2000) String note){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer sourceVersion,
        @NotBlank @Size(max=2000) String note){}
    record Found(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer sourceVersion,
        @NotNull LocalDate foundDate,@NotBlank @Size(max=100) String reference,@NotBlank @Size(max=200) String counterparty,
        @NotBlank @Size(max=2000) String evidence,@NotBlank @Size(max=2000) String note){}

    @GetMapping("/{id}") Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){var s=scope(propertyId,false);return access.one(DETAILS+" AND s.id=?",s.actor().tenantId(),propertyId,id);}

    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=scope(propertyId,true);
        return idem.execute(s,"LINEN_SERIAL_SHORTAGE_REQUEST",key,input,()->{
            var source=lockSource(s,input.batchId(),input.rewashId());version(source,"version",input.sourceVersion());var c=piece(s,input.batchId(),input.assetId());version(c,"current_asset_version",input.assetVersion());unreceived(c,input.rewashId());
            if(input.rewashId()!=null)rewashPiece(input.rewashId(),input.assetId());
            if(reserved(db,input.batchId(),input.assetId()))throw ApiException.conflict("该单件已有缺失复核或已结案记录");
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO linen_serial_shortages(id,tenant_id,property_id,batch_id,asset_id,rewash_id,source_kind,asset_code,uid,asset_version,source_version,reference,reference_key,counterparty_evidence,search_evidence,note,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.batchId(),input.assetId(),input.rewashId(),input.rewashId()==null?"DISPATCH":"REWASH",c.get("asset_code"),c.get("uid"),input.assetVersion(),input.sourceVersion(),input.reference().trim(),canonical(input.reference()),input.counterpartyEvidence().trim(),input.searchEvidence().trim(),input.note().trim(),s.actor().id());
            journal.record(s,id,"LINEN_SERIAL_SHORTAGE_REQUESTED",Map.of("batchId",input.batchId(),"assetId",input.assetId(),"sourceKind",input.rewashId()==null?"DISPATCH":"REWASH","quantity",1,"reference",input.reference().trim(),"originalUid",c.get("uid"),"note",input.note().trim()));
            return Map.of("id",id,"version",0,"status","REVIEW");
        });
    }
    @PostMapping("/{id}/{action:approve|reject|cancel}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=scope(propertyId,true);if(!"cancel".equals(action))s.requireCatalogAdmin();
        return idem.execute(s,"LINEN_SERIAL_SHORTAGE_"+action+"_"+id,key,input,()->{
            var r=locked(s,id);version(r,"version",input.version());version(r,"current_asset_version",input.assetVersion());version(r,"current_source_version",input.sourceVersion());
            if(!"REVIEW".equals(r.get("status")))throw ApiException.conflict("只有待复核的逐件缺失申请可以批准、驳回或撤回");unreceived(r,(UUID)r.get("rewash_id"));
            if("cancel".equals(action)){if(!s.catalogAdmin()&&!s.actor().id().equals(r.get("requested_by")))throw ApiException.forbidden();}
            else if(s.actor().id().equals(r.get("requested_by"))||Boolean.TRUE.equals(db.queryForObject("SELECT ?=ANY(linen_serial_shortage_actors(?,?))",Boolean.class,s.actor().id(),r.get("batch_id"),r.get("rewash_id"))))throw ApiException.conflict("申请人、原送洗/收货人及本轮返洗交接人员不能自行核对缺失结案，请独立店长/HQ处理");
            if("approve".equals(action)&&((Number)r.get("asset_version")).intValue()!=input.assetVersion())throw ApiException.conflict("申请后资产版本已变化，请撤回后重新核对");
            String status=switch(action){case "approve"->"APPROVED";case "reject"->"REJECTED";default->"CANCELLED";};
            db.update("UPDATE linen_serial_shortages SET status=?,decided_by=?,decided_at=now(),decision_note=?,excluded_actor_ids=CASE WHEN ?='CANCELLED' THEN NULL ELSE linen_serial_shortage_actors(batch_id,rewash_id)||ARRAY[requested_by] END,version=version+1 WHERE id=?",status,s.actor().id(),input.note().trim(),status,id);
            if("APPROVED".equals(status)){
                db.update("UPDATE linen_batch_assets SET shortage_release_id=? WHERE batch_id=? AND asset_id=?",id,r.get("batch_id"),r.get("asset_id"));
                if(r.get("rewash_id")!=null)db.update("UPDATE linen_serial_rewash_assets SET shortage_release_id=? WHERE rewash_id=? AND asset_id=?",id,r.get("rewash_id"),r.get("asset_id"));
                db.update("UPDATE linen_assets SET asset_status='RETIRED',missing_by_shortage_id=?,version=version+1 WHERE id=?",id,r.get("asset_id"));
            }
            journal.record(s,id,"LINEN_SERIAL_SHORTAGE_"+status,Map.of("batchId",r.get("batch_id"),"assetId",r.get("asset_id"),"sourceKind",r.get("source_kind"),"quantity",1,"note",input.note().trim(),"version",input.version()+1,"doesNotRecordPhysicalReceipt",true));
            return Map.of("id",id,"version",input.version()+1,"status",status);
        });
    }
    @PostMapping("/{id}/found") @Transactional Map<String,Object> found(@PathVariable UUID propertyId,@PathVariable UUID id,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Found input){
        var s=scope(propertyId,true);
        return idem.execute(s,"LINEN_SERIAL_SHORTAGE_FOUND_"+id,key,input,()->{
            var r=locked(s,id);version(r,"version",input.version());version(r,"current_asset_version",input.assetVersion());version(r,"current_source_version",input.sourceVersion());
            if(!"APPROVED".equals(r.get("status")))throw ApiException.conflict("只有已独立批准的缺失结案可以登记一次找回，已登记不能重复");
            LocalDate earliest=((java.sql.Timestamp)r.get("decided_at")).toInstant().atZone(ZoneId.of("Asia/Shanghai")).toLocalDate();
            if(input.foundDate().isBefore(earliest)||input.foundDate().isAfter(LocalDate.now(ZoneId.of("Asia/Shanghai"))))throw ApiException.invalid("找回日期须在缺失结案批准日至今天之间");
            db.update("UPDATE linen_serial_shortages SET status='FOUND',found_by=?,found_at=now(),found_date=?,found_reference=?,found_reference_key=?,found_counterparty=?,found_evidence=?,found_note=?,version=version+1 WHERE id=?",s.actor().id(),input.foundDate(),input.reference().trim(),canonical(input.reference()),input.counterparty().trim(),input.evidence().trim(),input.note().trim(),id);
            journal.record(s,id,"LINEN_SERIAL_SHORTAGE_FOUND",Map.of("batchId",r.get("batch_id"),"assetId",r.get("asset_id"),"reference",input.reference().trim(),"foundDate",input.foundDate().toString(),"note",input.note().trim(),"version",input.version()+1,"remainsIsolated",true));
            return Map.of("id",id,"version",input.version()+1,"status","FOUND");
        });
    }
    static boolean reserved(JdbcTemplate db,UUID batch,UUID asset){return Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_serial_shortages WHERE batch_id=? AND asset_id=? AND status IN ('REVIEW','APPROVED','FOUND'))",Boolean.class,batch,asset));}
    private Map<String,Object> locked(Access.Scope s,UUID id){
        var first=access.one("SELECT batch_id,asset_id,rewash_id FROM linen_serial_shortages WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        var source=lockSource(s,(UUID)first.get("batch_id"),(UUID)first.get("rewash_id"));var c=piece(s,(UUID)first.get("batch_id"),(UUID)first.get("asset_id"));
        if(first.get("rewash_id")!=null)rewashPiece((UUID)first.get("rewash_id"),(UUID)first.get("asset_id"));
        var r=access.one("SELECT * FROM linen_serial_shortages WHERE id=? FOR UPDATE",id);r.put("current_source_version",source.get("version"));r.put("current_asset_version",c.get("current_asset_version"));
        for(String field:List.of("receipt_status","active_rewash_id","quality_release_id","rewash_release_return_id","disposal_release_id","shortage_release_id","asset_status"))r.put(field,c.get(field));return r;
    }
    private Map<String,Object> lockSource(Access.Scope s,UUID batch,UUID rewash){var b=access.one("SELECT * FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),batch);if("QUANTITY".equals(b.get("identification_mode")))throw ApiException.conflict("数量批次不能补认单件身份");if(rewash==null)return b;var r=access.one("SELECT * FROM linen_rewashes WHERE tenant_id=? AND property_id=? AND batch_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),batch,rewash);if(!"SERIALIZED".equals(r.get("identification_mode")))throw ApiException.conflict("数量返洗不能补认单件身份");return r;}
    private Map<String,Object> piece(Access.Scope s,UUID batch,UUID asset){access.one("SELECT id FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),asset);return access.one("SELECT c.*,a.version AS current_asset_version,a.asset_status FROM linen_batch_assets c JOIN linen_assets a ON a.id=c.asset_id WHERE c.tenant_id=? AND c.property_id=? AND c.batch_id=? AND c.asset_id=? FOR UPDATE OF c",s.actor().tenantId(),s.propertyId(),batch,asset);}
    private void rewashPiece(UUID rewash,UUID asset){var rw=access.one("SELECT receipt_status,shortage_release_id FROM linen_serial_rewash_assets WHERE rewash_id=? AND asset_id=? FOR UPDATE",rewash,asset);if(!"OUT".equals(rw.get("receipt_status")))throw ApiException.conflict("本轮返洗单件已经实收，不能按未收缺失结案");}
    private void unreceived(Map<String,Object> c,UUID rewash){if(!"ACTIVE".equals(c.get("asset_status"))||c.get("shortage_release_id")!=null||c.get("quality_release_id")!=null||c.get("rewash_release_return_id")!=null||c.get("disposal_release_id")!=null||(rewash==null?!"OUT".equals(c.get("receipt_status")):!"HELD".equals(c.get("receipt_status"))||!rewash.equals(c.get("active_rewash_id"))))throw ApiException.conflict("仅可申请原送洗未收或该轮返洗未收的单件，已收或已结案项目不能重复申请");}
    private void version(Map<String,Object> r,String key,int value){if(((Number)r.get(key)).intValue()!=value)throw ApiException.conflict("单件、来源或结案版本已变化，请刷新后核对");}
    private String canonical(String raw){String value=Normalizer.normalize(raw,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);if(value.isBlank())throw ApiException.invalid("凭单或核对编号不能为空");return value;}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireStock();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();}return s;}
}
