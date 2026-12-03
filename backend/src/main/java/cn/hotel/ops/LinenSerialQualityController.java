package cn.hotel.ops;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen/serial-quality")
class LinenSerialQualityController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    LinenSerialQualityController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Request(@NotNull UUID batchId,@NotNull UUID assetId,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotBlank @Size(max=2000) String note){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotBlank @Size(max=2000) String note){}

    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=live(propertyId);
        return idem.execute(s,"LINEN_SERIAL_QUALITY_REQUEST",key,input,()->{
            lockBatch(s,input.batchId());var piece=piece(s,input.batchId(),input.assetId());version(piece,"current_asset_version",input.assetVersion());held(piece);
            if(LinenSerialDisposalController.reserved(db,input.batchId(),input.assetId()))throw ApiException.conflict("单件已申请或批准报损，请先处理原报损申请");
            var lot=access.one("SELECT id FROM linen_quality_lots WHERE tenant_id=? AND property_id=? AND batch_id=? AND id=?",s.actor().tenantId(),propertyId,input.batchId(),piece.get("current_quality_lot_id"));
            if(db.queryForObject("SELECT linen_quality_quantity_available(?)",Long.class,lot.get("id"))<0)throw ApiException.conflict("该历史来源的数量处置已占用单件份额，请先核对原实物处置，不能直接恢复单件");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_serial_quality_releases s JOIN linen_quality_releases r ON r.id=s.release_id WHERE s.batch_id=? AND s.asset_id=? AND r.status IN ('REVIEW','APPROVED'))",Boolean.class,input.batchId(),input.assetId())))throw ApiException.conflict("该单件已有质量复核申请，请核对原申请");
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO linen_quality_releases(id,tenant_id,property_id,batch_id,lot_id,quantity,note,requested_by) VALUES(?,?,?,?,?,1,?,?)",id,s.actor().tenantId(),propertyId,input.batchId(),lot.get("id"),input.note().trim(),s.actor().id());
            db.update("INSERT INTO linen_serial_quality_releases(release_id,tenant_id,property_id,batch_id,asset_id,lot_id,asset_version) VALUES(?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.batchId(),input.assetId(),lot.get("id"),input.assetVersion());
            journal.record(s,id,"LINEN_QUALITY_RELEASE_REQUESTED",Map.of("batchId",input.batchId(),"lotId",lot.get("id"),"assetId",input.assetId(),"originalReturnId",piece.get("return_id"),"originalUid",piece.get("uid"),"quantity",1,"assetVersion",input.assetVersion(),"note",input.note().trim()));
            return Map.of("id",id,"version",0,"status","REVIEW","assetVersion",input.assetVersion());
        });
    }

    @PostMapping("/{id}/{action}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);if(!Set.of("approve","cancel").contains(action))throw ApiException.invalid("未知单件质量复核动作");if("approve".equals(action))s.requireCatalogAdmin();
        return idem.execute(s,"LINEN_SERIAL_QUALITY_"+action+"_"+id,key,input,()->{
            var original=access.one("SELECT * FROM linen_serial_quality_releases WHERE tenant_id=? AND property_id=? AND release_id=?",s.actor().tenantId(),propertyId,id);
            UUID batch=(UUID)original.get("batch_id"),asset=(UUID)original.get("asset_id");lockBatch(s,batch);var piece=piece(s,batch,asset);
            var r=access.one("SELECT r.*,q.receiver_id,q.source_return_id,(SELECT received_by FROM linen_returns WHERE id=?) AS original_receiver_id FROM linen_quality_releases r JOIN linen_quality_lots q ON q.id=r.lot_id WHERE r.id=? FOR UPDATE OF r",piece.get("return_id"),id);
            version(r,"version",input.version());version(piece,"current_asset_version",input.assetVersion());held(piece);
            if(!"REVIEW".equals(r.get("status")))throw ApiException.conflict("单件质量复核已处理，请刷新");
            if(!piece.get("current_quality_lot_id").equals(r.get("lot_id")))throw ApiException.conflict("原待处理来源不匹配");
            if("approve".equals(action)){
                if(s.actor().id().equals(r.get("requested_by"))||s.actor().id().equals(r.get("receiver_id"))||s.actor().id().equals(r.get("original_receiver_id")))throw ApiException.conflict("申请人和原收货人不能自行解除占用，请其他店长/HQ独立核对实物");
                if(((Number)original.get("asset_version")).intValue()!=input.assetVersion())throw ApiException.conflict("申请后资产版本已变化，请取消后重新核对");
                if(db.queryForObject("SELECT linen_quality_quantity_available(?)",Long.class,r.get("lot_id"))<0)throw ApiException.conflict("历史数量处置与单件份额冲突，不能直接恢复");
            }else if(!s.catalogAdmin()&&!s.actor().id().equals(r.get("requested_by")))throw ApiException.forbidden();
            String status="approve".equals(action)?"APPROVED":"CANCELLED";
            db.update("UPDATE linen_quality_releases SET status=?,decided_by=?,decided_at=now(),decision_note=?,version=version+1 WHERE id=?",status,s.actor().id(),input.note().trim(),id);
            if("APPROVED".equals(status)){
                db.update("UPDATE linen_batch_assets SET quality_release_id=?,current_quality_lot_id=NULL WHERE batch_id=? AND asset_id=?",id,batch,asset);
                db.update("UPDATE linen_assets SET version=version+1 WHERE id=?",asset);
            }
            journal.record(s,id,"LINEN_QUALITY_RELEASE_"+status,Map.of("batchId",batch,"lotId",r.get("lot_id"),"assetId",asset,"originalReturnId",piece.get("return_id"),"quantity",1,"note",input.note().trim(),"version",input.version()+1,"custodyReleased","APPROVED".equals(status),"doesNotCertifyDisinfection",true));
            return Map.of("id",id,"version",input.version()+1,"status",status,"assetVersion",input.assetVersion()+("APPROVED".equals(status)?1:0));
        });
    }
    private void lockBatch(Access.Scope s,UUID batch){access.one("SELECT id FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),batch);}
    private Map<String,Object> piece(Access.Scope s,UUID batch,UUID asset){
        access.one("SELECT id FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),asset);
        return access.one("SELECT c.*,a.version AS current_asset_version FROM linen_batch_assets c JOIN linen_assets a ON a.id=c.asset_id WHERE c.tenant_id=? AND c.property_id=? AND c.batch_id=? AND c.asset_id=? FOR UPDATE OF c",s.actor().tenantId(),s.propertyId(),batch,asset);
    }
    private void held(Map<String,Object> piece){if(!"HELD".equals(piece.get("receipt_status"))||piece.get("quality_release_id")!=null||piece.get("rewash_release_return_id")!=null||piece.get("disposal_release_id")!=null||piece.get("active_rewash_id")!=null||piece.get("current_quality_lot_id")==null)throw ApiException.conflict("只可申请尚未解除占用的原待处理单件");}
    private void version(Map<String,Object> row,String key,int value){if(((Number)row.get(key)).intValue()!=value)throw ApiException.conflict("单件或复核版本已变化，请刷新后重新核对");}
    private Access.Scope live(UUID p){var s=access.scope(p);s.requireStock();access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();return s;}
}
