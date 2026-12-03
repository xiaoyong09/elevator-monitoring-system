package cn.hotel.ops;

import java.text.Normalizer;
import java.time.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen/serial-batches")
class LinenSerialController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ObjectMapper json;
    LinenSerialController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ObjectMapper json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Piece(@NotNull UUID assetId,@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
                 @NotBlank @Size(max=256) String uid,@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer tagVersion){}
    record Dispatch(@NotNull UUID specId,@NotBlank @Size(max=100) String batchReference,@NotBlank @Size(max=200) String laundryName,
                    @NotBlank @Size(max=300) String laundryContact,@NotBlank @Size(max=200) String counterparty,
                    @NotNull @Min(0) @Max(999999999) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=LinenController.PieceCount.class) Integer untaggedQuantity,
                    @NotNull Boolean untaggedConfirmed,@NotNull @Size(min=1,max=100) List<@NotNull @Valid Piece> assets,
                    @NotNull LocalDate expectedDate,@NotBlank @Size(max=2000) String note){}
    record ReceiptPiece(@NotNull UUID assetId,@NotBlank @Pattern(regexp="ACCEPTED|HELD") String status){}
    record Receipt(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
                   @NotBlank @Size(max=100) String returnReference,@NotNull @Size(max=100) List<@NotNull @Valid ReceiptPiece> assets,
                   @NotNull @Min(0) @Max(1000000000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=LinenController.PieceCount.class) Integer untaggedAccepted,
                   @NotNull @Min(0) @Max(1000000000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=LinenController.PieceCount.class) Integer untaggedHeld,
                   @NotNull Boolean untaggedConfirmed,@NotBlank @Size(max=200) String counterparty,@NotBlank @Size(max=2000) String qualityNote){}

    @GetMapping("/{id}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=scope(propertyId,false);var b=batch(s,id,false);
        if("QUANTITY".equals(b.get("identification_mode")))throw ApiException.conflict("本批次为数量模式，请读取原数量交接记录");
        b.put("assets",db.queryForList("SELECT c.asset_id,c.asset_code,c.uid,c.receipt_status,c.return_id,c.quality_release_id,c.rewash_release_return_id,c.disposal_release_id,c.shortage_release_id,EXISTS(SELECT 1 FROM linen_serial_shortages sh WHERE sh.batch_id=c.batch_id AND sh.asset_id=c.asset_id AND sh.status IN ('REVIEW','APPROVED','FOUND')) AS shortage_reserved,c.current_quality_lot_id,c.active_rewash_id,a.version AS current_asset_version FROM linen_batch_assets c JOIN linen_assets a ON a.id=c.asset_id WHERE c.tenant_id=? AND c.property_id=? AND c.batch_id=? ORDER BY c.asset_code,c.asset_id",s.actor().tenantId(),propertyId,id));
        b.put("qualityReleases",db.queryForList("SELECT r.*,sq.asset_id,q.receiver_id,(SELECT received_by FROM linen_returns WHERE id=(SELECT return_id FROM linen_batch_assets WHERE batch_id=sq.batch_id AND asset_id=sq.asset_id)) AS original_receiver_id,u.display_name AS requester_name,d.display_name AS decider_name FROM linen_serial_quality_releases sq JOIN linen_quality_releases r ON r.id=sq.release_id JOIN linen_quality_lots q ON q.id=sq.lot_id JOIN app_users u ON u.id=r.requested_by LEFT JOIN app_users d ON d.id=r.decided_by WHERE sq.tenant_id=? AND sq.property_id=? AND sq.batch_id=? ORDER BY r.requested_at,r.id",s.actor().tenantId(),propertyId,id));
        var rewashes=db.queryForList("SELECT r.*,r.expected_date::text AS expected_day,u.display_name AS sender_name FROM linen_rewashes r JOIN app_users u ON u.id=r.sent_by WHERE r.tenant_id=? AND r.property_id=? AND r.batch_id=? AND r.identification_mode='SERIALIZED' ORDER BY r.sent_at,r.id",s.actor().tenantId(),propertyId,id);
        for(var r:rewashes)r.put("assets",db.queryForList(LinenSerialRewashController.ASSETS,r.get("id")));
        b.put("rewashes",rewashes);
        b.put("disposals",db.queryForList(LinenSerialDisposalController.DETAILS+" AND s.batch_id=? ORDER BY d.requested_at,d.id",s.actor().tenantId(),propertyId,id));
        b.put("shortages",db.queryForList(LinenSerialShortageController.DETAILS+" AND s.batch_id=? ORDER BY s.requested_at,s.id",s.actor().tenantId(),propertyId,id));
        b.put("foundAcceptances",db.queryForList(LinenFoundAcceptanceController.DETAILS+" AND f.batch_id=? ORDER BY f.requested_at,f.id",s.actor().tenantId(),propertyId,id));
        b.put("foundRewashes",db.queryForList(LinenFoundTreatmentController.REWASHES+" AND r.batch_id=? ORDER BY r.sent_at,r.id",s.actor().tenantId(),propertyId,id));
        b.put("foundDisposals",db.queryForList(LinenFoundTreatmentController.DISPOSALS+" AND d.batch_id=? ORDER BY d.requested_at,d.id",s.actor().tenantId(),propertyId,id));
        b.put("actorId",s.actor().id());b.put("canApprove",s.catalogAdmin());
        b.put("untagged_remaining",remaining(id,((Number)b.get("untagged_quantity")).longValue()));return b;
    }

    @PostMapping @Transactional
    Map<String,Object> dispatch(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Dispatch input){
        var s=scope(propertyId,true);
        return idem.execute(s,"LINEN_SERIAL_DISPATCH",key,input,()->{
            if(input.untaggedQuantity()>0&&!input.untaggedConfirmed())throw ApiException.invalid("请确认未标识件数不包含清单中的已识别单件");
            if(input.assets().stream().map(Piece::assetId).distinct().count()!=input.assets().size())throw ApiException.invalid("单件清单不能重复包含同一资产");
            if((long)input.assets().size()+input.untaggedQuantity()>1000000000)throw ApiException.invalid("合计件数不能超过10亿");
            LocalDate today=LocalDate.now(ZoneId.of("Asia/Shanghai"));if(input.expectedDate().isBefore(today)||input.expectedDate().isAfter(today.plusDays(366)))throw ApiException.invalid("预计收回日期须在今天至未来366天以内");
            var spec=access.one("SELECT id,code,name,description,unit,enabled FROM linen_specs WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),propertyId,input.specId());
            if(!Boolean.TRUE.equals(spec.get("enabled")))throw ApiException.conflict("规格已停用，不能新增送洗");
            var pieces=new ArrayList<Map<String,Object>>();
            for(Piece piece:input.assets().stream().sorted(Comparator.comparing(Piece::assetId)).toList()){
                var a=access.one("SELECT * FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,piece.assetId());
                if(!"ACTIVE".equals(a.get("asset_status"))||!input.specId().equals(a.get("spec_id"))||((Number)a.get("version")).intValue()!=piece.version())throw ApiException.conflict("资产停用、规格不符或核对后版本已变化，请重新读取清单");
                if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_batch_assets WHERE tenant_id=? AND property_id=? AND asset_id=? AND shortage_release_id IS NULL AND (receipt_status='OUT' OR (receipt_status='HELD' AND quality_release_id IS NULL AND rewash_release_return_id IS NULL AND disposal_release_id IS NULL)))",Boolean.class,s.actor().tenantId(),propertyId,piece.assetId())))throw ApiException.conflict("资产已在洗或质量待处理，不能重复送洗："+a.get("asset_code"));
                var tag=access.one("SELECT uid,version FROM linen_nfc_tags WHERE tenant_id=? AND property_id=? AND asset_id=? AND tag_status='BOUND' FOR SHARE",s.actor().tenantId(),propertyId,piece.assetId());
                if(!LinenAssetController.uid(piece.uid()).equals(tag.get("uid"))||((Number)tag.get("version")).intValue()!=piece.tagVersion())throw ApiException.conflict("卡片绑定已变化，请重新核对UID清单");
                pieces.add(a);
            }
            UUID id=UUID.randomUUID();String mode=input.untaggedQuantity()==0?"SERIALIZED":"MIXED";int total=input.assets().size()+input.untaggedQuantity();
            var snapshot=Map.of("id",spec.get("id"),"code",spec.get("code"),"name",spec.get("name"),"description",spec.get("description"),"unit","件");
            db.update("INSERT INTO linen_batches(id,tenant_id,property_id,spec_id,batch_reference,batch_key,spec_snapshot,laundry_name,laundry_contact,dispatch_counterparty,sent_quantity,sent_by,expected_date,dispatch_note,identification_mode,tracked_quantity,untagged_quantity) VALUES(?,?,?,?,?,?,?::jsonb,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.specId(),input.batchReference().trim(),canonical(input.batchReference()),encode(snapshot),input.laundryName().trim(),input.laundryContact().trim(),input.counterparty().trim(),total,s.actor().id(),input.expectedDate(),input.note().trim(),mode,input.assets().size(),input.untaggedQuantity());
            for(var a:pieces){Piece piece=input.assets().stream().filter(p->p.assetId().equals(a.get("id"))).findFirst().orElseThrow();
                db.update("INSERT INTO linen_batch_assets(tenant_id,property_id,batch_id,asset_id,asset_code,uid,tag_version,asset_version) VALUES(?,?,?,?,?,?,?,?)",s.actor().tenantId(),propertyId,id,piece.assetId(),a.get("asset_code"),LinenAssetController.uid(piece.uid()),piece.tagVersion(),piece.version());
                db.update("UPDATE linen_assets SET version=version+1 WHERE id=?",piece.assetId());
            }
            journal.record(s,id,"LINEN_DISPATCHED",Map.of("identificationMode",mode,"trackedQuantity",input.assets().size(),"untaggedQuantity",input.untaggedQuantity(),"quantity",total,"note",input.note().trim()));
            return Map.of("id",id,"version",0,"status","IN_LAUNDRY","identificationMode",mode,"quantity",total);
        });
    }

    @PostMapping("/{id}/return") @Transactional
    Map<String,Object> receive(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Receipt input){
        var s=scope(propertyId,true);
        return idem.execute(s,"LINEN_SERIAL_RETURN_"+id,key,input,()->{
            var b=batch(s,id,true);
            if("QUANTITY".equals(b.get("identification_mode")))throw ApiException.conflict("数量模式批次请使用原收回流程");
            if(((Number)b.get("version")).intValue()!=input.version()||!Set.of("IN_LAUNDRY","PART_RETURNED").contains(b.get("status")))throw ApiException.conflict("批次版本或状态已变化，请刷新后核对");
            if(input.assets().stream().map(ReceiptPiece::assetId).distinct().count()!=input.assets().size())throw ApiException.invalid("收回清单不能重复包含同一资产");
            long untagged=(long)input.untaggedAccepted()+input.untaggedHeld();
            if(untagged>0&&!input.untaggedConfirmed())throw ApiException.invalid("请确认未标识实收不包含已识别单件");
            if(untagged>remaining(id,((Number)b.get("untagged_quantity")).longValue()))throw ApiException.conflict("未标识实收超过原未标识送洗余量，不能占用单件份额");
            long incoming=input.assets().size()+untagged;if(incoming<1||incoming>1000000000)throw ApiException.invalid("本次实收须为1至10亿件");
            for(ReceiptPiece piece:input.assets().stream().sorted(Comparator.comparing(ReceiptPiece::assetId)).toList()){
                access.one("SELECT id FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,piece.assetId());
                var original=access.one("SELECT receipt_status,shortage_release_id FROM linen_batch_assets WHERE tenant_id=? AND property_id=? AND batch_id=? AND asset_id=? FOR UPDATE",s.actor().tenantId(),propertyId,id,piece.assetId());
                if(LinenSerialShortageController.reserved(db,id,piece.assetId()))throw ApiException.conflict("该件缺失申请待复核或已结案，请先处理原申请；已找回另行登记，不直接覆盖原验收");
                if(!"OUT".equals(original.get("receipt_status")))throw ApiException.conflict("该单件已实收，不能再次登记");
            }
            int accepted=(int)input.assets().stream().filter(p->p.status().equals("ACCEPTED")).count(),held=input.assets().size()-accepted;
            UUID returnId=UUID.randomUUID();
            db.update("INSERT INTO linen_returns(id,tenant_id,property_id,batch_id,return_reference,return_key,accepted_quantity,held_quantity,counterparty,quality_note,received_by,tracked_accepted,tracked_held,untagged_accepted,untagged_held) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",returnId,s.actor().tenantId(),propertyId,id,input.returnReference().trim(),canonical(input.returnReference()),accepted+input.untaggedAccepted(),held+input.untaggedHeld(),input.counterparty().trim(),input.qualityNote().trim(),s.actor().id(),accepted,held,input.untaggedAccepted(),input.untaggedHeld());
            if(held+input.untaggedHeld()>0)db.update("INSERT INTO linen_quality_lots(id,tenant_id,property_id,batch_id,source_return_id,quantity,receiver_id,observation) VALUES(?,?,?,?,?,?,?,?)",returnId,s.actor().tenantId(),propertyId,id,returnId,held+input.untaggedHeld(),s.actor().id(),input.qualityNote().trim());
            for(ReceiptPiece piece:input.assets()){
                db.update("UPDATE linen_batch_assets SET receipt_status=?,return_id=? WHERE batch_id=? AND asset_id=?",piece.status(),returnId,id,piece.assetId());
                db.update("UPDATE linen_assets SET version=version+1 WHERE id=?",piece.assetId());
            }
            long total=((Number)b.get("accepted_quantity")).longValue()+((Number)b.get("held_quantity")).longValue()+incoming;
            if(total>((Number)b.get("sent_quantity")).longValue())throw ApiException.conflict("累计实收超过原送洗数量");
            String status=total==((Number)b.get("sent_quantity")).longValue()?"RETURNED":"PART_RETURNED";
            db.update("UPDATE linen_batches SET accepted_quantity=accepted_quantity+?,held_quantity=held_quantity+?,status=?,version=version+1 WHERE id=?",accepted+input.untaggedAccepted(),held+input.untaggedHeld(),status,id);
            journal.record(s,id,"LINEN_RETURNED",Map.of("returnId",returnId,"trackedAccepted",accepted,"trackedHeld",held,"untaggedAccepted",input.untaggedAccepted(),"untaggedHeld",input.untaggedHeld(),"acceptedQuantity",accepted+input.untaggedAccepted(),"heldQuantity",held+input.untaggedHeld(),"note",input.qualityNote().trim(),"version",input.version()+1));
            return Map.of("id",id,"returnId",returnId,"version",input.version()+1,"status",status);
        });
    }
    private long remaining(UUID batch,long original){return original-db.queryForObject("SELECT coalesce(sum(untagged_accepted::bigint+untagged_held),0) FROM linen_returns WHERE batch_id=?",Long.class,batch);}
    private Map<String,Object> batch(Access.Scope s,UUID id,boolean lock){return access.one("SELECT * FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=?"+(lock?" FOR UPDATE":""),s.actor().tenantId(),s.propertyId(),id);}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireStock();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();}return s;}
    private String canonical(String text){return Normalizer.normalize(text,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);}
    private String encode(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
}
