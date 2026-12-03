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
@RequestMapping("/api/properties/{propertyId}/linen/serial-disposals")
class LinenSerialDisposalController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    LinenSerialDisposalController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    static final String DETAILS="SELECT d.*,s.asset_id,s.asset_code,s.uid,s.asset_version AS requested_asset_version,a.version AS current_asset_version,q.receiver_id,o.received_by AS original_receiver_id,b.batch_reference,u.display_name AS requester_name,v.display_name AS decider_name,x.display_name AS disposer_name,d.disposal_date::text AS disposal_day FROM linen_serial_disposals s JOIN linen_disposals d ON d.id=s.disposal_id JOIN linen_batch_assets c ON c.batch_id=s.batch_id AND c.asset_id=s.asset_id JOIN linen_assets a ON a.id=s.asset_id JOIN linen_quality_lots q ON q.id=s.lot_id JOIN linen_returns o ON o.id=c.return_id JOIN linen_batches b ON b.id=s.batch_id JOIN app_users u ON u.id=d.requested_by LEFT JOIN app_users v ON v.id=d.decided_by LEFT JOIN app_users x ON x.id=d.disposed_by WHERE s.tenant_id=? AND s.property_id=?";
    record Request(@NotNull UUID batchId,@NotNull UUID assetId,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotBlank @Pattern(regexp="WORN|DAMAGED|PERSISTENT_DEFECT|OTHER") String reason,
        @NotBlank @Pattern(regexp="DESTROY|RECYCLE") String method,@NotBlank @Size(max=2000) String note){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotBlank @Size(max=2000) String note){}
    record Disposal(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotNull LocalDate disposalDate,@NotBlank @Size(max=100) String reference,@NotBlank @Size(max=200) String witness,
        @NotBlank @Size(max=1000) String evidence,@NotBlank @Size(max=2000) String note){}

    @GetMapping("/{id}") Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){var s=scope(propertyId,false);return access.one(DETAILS+" AND d.id=?",s.actor().tenantId(),propertyId,id);}

    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=scope(propertyId,true);
        return idem.execute(s,"LINEN_SERIAL_DISPOSAL_REQUEST",key,input,()->{
            lockBatch(s,input.batchId());var c=piece(s,input.batchId(),input.assetId());version(c,"current_asset_version",input.assetVersion());held(c);
            if(reserved(db,input.batchId(),input.assetId()))throw ApiException.conflict("该单件已有待审批、待处置或已处置报损记录");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_serial_quality_releases sq JOIN linen_quality_releases r ON r.id=sq.release_id WHERE sq.batch_id=? AND sq.asset_id=? AND r.status IN ('REVIEW','APPROVED'))",Boolean.class,input.batchId(),input.assetId())))throw ApiException.conflict("该单件已有质量复核申请，请先完成或取消原申请");
            var lot=access.one("SELECT * FROM linen_quality_lots WHERE tenant_id=? AND property_id=? AND batch_id=? AND id=?",s.actor().tenantId(),propertyId,input.batchId(),c.get("current_quality_lot_id"));
            if(db.queryForObject("SELECT linen_quality_quantity_available(?)",Long.class,lot.get("id"))<0)throw ApiException.conflict("历史数量处置与单件份额冲突，须先核对原实物处置");
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO linen_disposals(id,tenant_id,property_id,batch_id,lot_id,quantity,reason,method,note,requested_by) VALUES(?,?,?,?,?,1,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.batchId(),lot.get("id"),input.reason(),input.method(),input.note().trim(),s.actor().id());
            db.update("INSERT INTO linen_serial_disposals(disposal_id,tenant_id,property_id,batch_id,asset_id,lot_id,asset_code,uid,asset_version) VALUES(?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.batchId(),input.assetId(),lot.get("id"),c.get("asset_code"),c.get("uid"),input.assetVersion());
            journal.record(s,id,"LINEN_DISPOSAL_REQUESTED",Map.of("batchId",input.batchId(),"lotId",lot.get("id"),"assetId",input.assetId(),"quantity",1,"originalUid",c.get("uid"),"reason",input.reason(),"method",input.method(),"note",input.note().trim()));
            return Map.of("id",id,"version",0,"status","REVIEW","assetVersion",input.assetVersion());
        });
    }
    @PostMapping("/{id}/{action:approve|reject|cancel}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=scope(propertyId,true);if(!"cancel".equals(action))s.requireCatalogAdmin();
        return idem.execute(s,"LINEN_SERIAL_DISPOSAL_"+action+"_"+id,key,input,()->{
            var r=locked(s,id);version(r,"version",input.version());version(r,"current_asset_version",input.assetVersion());held(r);
            if(!"REVIEW".equals(r.get("status")))throw ApiException.conflict("只有待审批单件报损可以批准、驳回或撤回");source(r);
            if("cancel".equals(action)){if(!s.catalogAdmin()&&!s.actor().id().equals(r.get("requested_by")))throw ApiException.forbidden();}
            else if(s.actor().id().equals(r.get("requested_by"))||s.actor().id().equals(r.get("receiver_id"))||s.actor().id().equals(r.get("original_receiver_id")))throw ApiException.conflict("申请人、当前来源收货人和最初收货人不能自行审核单件报损");
            if("approve".equals(action)&&((Number)r.get("requested_asset_version")).intValue()!=input.assetVersion())throw ApiException.conflict("申请后单件版本已变化，请撤回并重新核对");
            String status=switch(action){case "approve"->"APPROVED";case "reject"->"REJECTED";default->"CANCELLED";};
            db.update("UPDATE linen_disposals SET status=?,decided_by=?,decided_at=now(),decision_note=?,version=version+1 WHERE id=?",status,s.actor().id(),input.note().trim(),id);
            journal.record(s,id,"LINEN_DISPOSAL_"+status,Map.of("batchId",r.get("batch_id"),"lotId",r.get("lot_id"),"assetId",r.get("asset_id"),"quantity",1,"note",input.note().trim(),"version",input.version()+1));
            return Map.of("id",id,"version",input.version()+1,"status",status,"assetVersion",input.assetVersion());
        });
    }
    @PostMapping("/{id}/dispose") @Transactional Map<String,Object> dispose(@PathVariable UUID propertyId,@PathVariable UUID id,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Disposal input){
        var s=scope(propertyId,true);
        return idem.execute(s,"LINEN_SERIAL_DISPOSAL_EXECUTE_"+id,key,input,()->{
            var r=locked(s,id);version(r,"version",input.version());version(r,"current_asset_version",input.assetVersion());held(r);source(r);
            if(!"APPROVED".equals(r.get("status")))throw ApiException.conflict("须先独立批准单件报损，再登记该件实际处置");
            if(s.actor().id().equals(r.get("decided_by")))throw ApiException.conflict("审批人不能同时登记实际处置，请其他有权限人员登记");
            LocalDate first=((java.sql.Timestamp)r.get("decided_at")).toInstant().atZone(ZoneId.of("Asia/Shanghai")).toLocalDate();
            if(input.disposalDate().isBefore(first)||input.disposalDate().isAfter(LocalDate.now(ZoneId.of("Asia/Shanghai"))))throw ApiException.invalid("实际处置日期须在批准日期至今天之间");
            String ref=Normalizer.normalize(input.reference(),Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_disposals WHERE property_id=? AND reference_key=?)",Boolean.class,propertyId,ref)))throw ApiException.conflict("实际处置凭单编号已登记，不能重复记数");
            db.update("UPDATE linen_disposals SET status='DISPOSED',disposed_by=?,recorded_at=now(),disposal_date=?,reference=?,reference_key=?,witness=?,evidence=?,disposal_note=?,version=version+1 WHERE id=?",s.actor().id(),input.disposalDate(),input.reference().trim(),ref,input.witness().trim(),input.evidence().trim(),input.note().trim(),id);
            db.update("UPDATE linen_batch_assets SET disposal_release_id=?,current_quality_lot_id=NULL WHERE batch_id=? AND asset_id=?",id,r.get("batch_id"),r.get("asset_id"));
            db.update("UPDATE linen_assets SET asset_status='RETIRED',disposed_by_disposal_id=?,version=version+1 WHERE id=?",id,r.get("asset_id"));
            var payload=new LinkedHashMap<String,Object>(Map.of("batchId",r.get("batch_id"),"lotId",r.get("lot_id"),"assetId",r.get("asset_id"),"quantity",1));
            payload.putAll(Map.of("method",r.get("method"),"reference",input.reference().trim(),"witness",input.witness().trim(),"evidence",input.evidence().trim(),"disposalDate",input.disposalDate().toString(),"note",input.note().trim(),"version",input.version()+1));
            journal.record(s,id,"LINEN_DISPOSAL_DISPOSED",payload);
            return Map.of("id",id,"version",input.version()+1,"status","DISPOSED","assetVersion",input.assetVersion()+1);
        });
    }
    static boolean reserved(JdbcTemplate db,UUID batch,UUID asset){return Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_serial_disposals s JOIN linen_disposals d ON d.id=s.disposal_id WHERE s.batch_id=? AND s.asset_id=? AND d.status IN ('REVIEW','APPROVED','DISPOSED'))",Boolean.class,batch,asset));}
    private Map<String,Object> locked(Access.Scope s,UUID id){
        var first=access.one("SELECT batch_id,asset_id FROM linen_serial_disposals WHERE tenant_id=? AND property_id=? AND disposal_id=?",s.actor().tenantId(),s.propertyId(),id);
        lockBatch(s,(UUID)first.get("batch_id"));piece(s,(UUID)first.get("batch_id"),(UUID)first.get("asset_id"));
        return access.one("SELECT d.*,sq.asset_id,sq.asset_version AS requested_asset_version,a.version AS current_asset_version,a.asset_status,c.receipt_status,c.current_quality_lot_id,c.active_rewash_id,c.quality_release_id,c.rewash_release_return_id,c.disposal_release_id,q.receiver_id,o.received_by AS original_receiver_id FROM linen_disposals d JOIN linen_serial_disposals sq ON sq.disposal_id=d.id JOIN linen_batch_assets c ON c.batch_id=sq.batch_id AND c.asset_id=sq.asset_id JOIN linen_assets a ON a.id=sq.asset_id JOIN linen_quality_lots q ON q.id=sq.lot_id JOIN linen_returns o ON o.id=c.return_id WHERE d.id=? FOR UPDATE OF d",id);
    }
    private Map<String,Object> piece(Access.Scope s,UUID batch,UUID asset){access.one("SELECT id FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),asset);return access.one("SELECT c.*,a.version AS current_asset_version,a.asset_status FROM linen_batch_assets c JOIN linen_assets a ON a.id=c.asset_id WHERE c.tenant_id=? AND c.property_id=? AND c.batch_id=? AND c.asset_id=? FOR UPDATE OF c",s.actor().tenantId(),s.propertyId(),batch,asset);}
    private void source(Map<String,Object> r){if(!r.get("lot_id").equals(r.get("current_quality_lot_id")))throw ApiException.conflict("当前单件质量来源已变化，请刷新核对");}
    private void held(Map<String,Object> c){if(!"HELD".equals(c.get("receipt_status"))||!"ACTIVE".equals(c.get("asset_status"))||c.get("quality_release_id")!=null||c.get("rewash_release_return_id")!=null||c.get("disposal_release_id")!=null||c.get("active_rewash_id")!=null||c.get("current_quality_lot_id")==null)throw ApiException.conflict("只可处置现场待处理、未恢复且不在返洗中的原单件");}
    private void lockBatch(Access.Scope s,UUID batch){access.one("SELECT id FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),batch);}
    private void version(Map<String,Object> r,String key,int value){if(((Number)r.get(key)).intValue()!=value)throw ApiException.conflict("报损或单件版本已变化，请刷新后核对");}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireStock();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();}return s;}
}
