package cn.hotel.ops;

import java.text.Normalizer;
import java.time.*;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen/serial-rewashes")
class LinenSerialRewashController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    LinenSerialRewashController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    static final String ASSETS="SELECT s.*,EXISTS(SELECT 1 FROM linen_serial_shortages sh WHERE sh.batch_id=s.batch_id AND sh.asset_id=s.asset_id AND sh.status IN ('REVIEW','APPROVED','FOUND')) AS shortage_reserved,a.version AS current_asset_version FROM linen_serial_rewash_assets s JOIN linen_assets a ON a.id=s.asset_id WHERE s.rewash_id=? ORDER BY s.asset_code,s.asset_id";
    record Piece(@NotNull UUID assetId,@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion){}
    record Dispatch(@NotNull UUID lotId,@NotNull @Size(min=1,max=100) List<@NotNull @Valid Piece> assets,
        @NotBlank @Size(max=100) String reference,@NotBlank @Size(max=200) String laundryName,@NotBlank @Size(max=300) String contact,
        @NotBlank @Size(max=200) String counterparty,@NotBlank @Size(max=1000) String feeArrangement,
        @NotNull LocalDate expectedDate,@NotBlank @Size(max=2000) String note){}
    record ReceiptPiece(@NotNull UUID assetId,@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
        @NotBlank @Pattern(regexp="ACCEPTED|HELD") String status){}
    record Receipt(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,
        @NotBlank @Size(max=100) String reference,@NotNull @Size(min=1,max=100) List<@NotNull @Valid ReceiptPiece> assets,
        @NotBlank @Size(max=200) String counterparty,@NotBlank @Size(max=2000) String note){}

    @GetMapping("/{id}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=scope(propertyId,false);var r=rewash(s,id,false);serial(r);
        r.put("assets",db.queryForList(ASSETS,id));r.put("returns",db.queryForList("SELECT t.*,u.display_name AS receiver_name FROM linen_rewash_returns t JOIN app_users u ON u.id=t.received_by WHERE t.rewash_id=? ORDER BY t.received_at,t.id",id));return r;
    }
    @PostMapping @Transactional Map<String,Object> dispatch(@PathVariable UUID propertyId,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Dispatch input){
        var s=scope(propertyId,true);
        return idem.execute(s,"LINEN_SERIAL_REWASH_SEND",key,input,()->{
            distinct(input.assets().stream().map(Piece::assetId).toList());
            var lot=access.one("SELECT * FROM linen_quality_lots WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,input.lotId());
            UUID batch=(UUID)lot.get("batch_id");lockBatch(s,batch);
            if(db.queryForObject("SELECT linen_quality_quantity_available(?)",Long.class,input.lotId())<0)throw ApiException.conflict("历史数量处置与单件份额冲突，须先核对原实物处置");
            LocalDate today=LocalDate.now(ZoneId.of("Asia/Shanghai"));if(input.expectedDate().isBefore(today)||input.expectedDate().isAfter(today.plusDays(366)))throw ApiException.invalid("预计返洗收回日期须在今天至未来366天以内");
            var pieces=new ArrayList<Map<String,Object>>();
            for(var piece:input.assets().stream().sorted(Comparator.comparing(Piece::assetId)).toList()){
                var c=piece(s,batch,piece.assetId());version(c,"current_asset_version",piece.assetVersion());
                if(!"HELD".equals(c.get("receipt_status"))||c.get("quality_release_id")!=null||c.get("rewash_release_return_id")!=null||c.get("disposal_release_id")!=null||c.get("active_rewash_id")!=null||!input.lotId().equals(c.get("current_quality_lot_id")))throw ApiException.conflict("单件已在返洗、已恢复或来源已变化，请刷新原单件清单");
                if(LinenSerialDisposalController.reserved(db,batch,piece.assetId()))throw ApiException.conflict("单件已申请或批准报损，不能同时实际返洗");
                if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_serial_quality_releases sq JOIN linen_quality_releases r ON r.id=sq.release_id WHERE sq.batch_id=? AND sq.asset_id=? AND r.status IN ('REVIEW','APPROVED'))",Boolean.class,batch,piece.assetId())))throw ApiException.conflict("该单件已有质量复核申请，请先完成或取消原申请");
                pieces.add(c);
            }
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO linen_rewashes(id,tenant_id,property_id,batch_id,lot_id,reference,reference_key,quantity,laundry_name,contact,counterparty,fee_arrangement,note,expected_date,sent_by,identification_mode) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'SERIALIZED')",id,s.actor().tenantId(),propertyId,batch,input.lotId(),input.reference().trim(),canonical(input.reference()),pieces.size(),input.laundryName().trim(),input.contact().trim(),input.counterparty().trim(),input.feeArrangement().trim(),input.note().trim(),input.expectedDate(),s.actor().id());
            for(var c:pieces){
                db.update("INSERT INTO linen_serial_rewash_assets(tenant_id,property_id,batch_id,rewash_id,asset_id,lot_id,asset_code,uid,asset_version) VALUES(?,?,?,?,?,?,?,?,?)",s.actor().tenantId(),propertyId,batch,id,c.get("asset_id"),input.lotId(),c.get("asset_code"),c.get("uid"),c.get("current_asset_version"));
                db.update("UPDATE linen_batch_assets SET active_rewash_id=? WHERE batch_id=? AND asset_id=?",id,batch,c.get("asset_id"));
                db.update("UPDATE linen_assets SET version=version+1 WHERE id=?",c.get("asset_id"));
            }
            journal.record(s,id,"LINEN_REWASH_SENT",Map.of("batchId",batch,"lotId",input.lotId(),"quantity",pieces.size(),"identificationMode","SERIALIZED","assetIds",input.assets().stream().map(Piece::assetId).toList(),"reference",input.reference().trim(),"counterparty",input.counterparty().trim(),"feeArrangement",input.feeArrangement().trim(),"note",input.note().trim()));
            return Map.of("id",id,"version",0,"status","IN_REWASH");
        });
    }
    @PostMapping("/{id}/return") @Transactional Map<String,Object> receive(@PathVariable UUID propertyId,@PathVariable UUID id,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Receipt input){
        var s=scope(propertyId,true);
        return idem.execute(s,"LINEN_SERIAL_REWASH_RETURN_"+id,key,input,()->{
            distinct(input.assets().stream().map(ReceiptPiece::assetId).toList());var preview=rewash(s,id,false);UUID batch=(UUID)preview.get("batch_id");lockBatch(s,batch);var r=rewash(s,id,true);serial(r);version(r,"version",input.version());
            if("RETURNED".equals(r.get("status")))throw ApiException.conflict("返洗原单件已收齐，不能重复验收");
            for(var piece:input.assets().stream().sorted(Comparator.comparing(ReceiptPiece::assetId)).toList()){
                var c=piece(s,batch,piece.assetId());version(c,"current_asset_version",piece.assetVersion());
                if(LinenSerialShortageController.reserved(db,batch,piece.assetId()))throw ApiException.conflict("该返洗单件缺失申请待复核或已结案，不能直接登记实收");
                var original=access.one("SELECT * FROM linen_serial_rewash_assets WHERE rewash_id=? AND asset_id=? FOR UPDATE",id,piece.assetId());
                if(!"OUT".equals(original.get("receipt_status"))||!id.equals(c.get("active_rewash_id"))||!r.get("lot_id").equals(c.get("current_quality_lot_id")))throw ApiException.conflict("该件已实收或不在本次返洗，请按原清单核对");
            }
            int accepted=(int)input.assets().stream().filter(p->"ACCEPTED".equals(p.status())).count(),held=input.assets().size()-accepted;
            long total=((Number)r.get("accepted_quantity")).longValue()+((Number)r.get("held_quantity")).longValue()+input.assets().size();
            if(total>((Number)r.get("quantity")).longValue())throw ApiException.conflict("累计逐件实收超过本次返洗量");
            UUID rid=UUID.randomUUID();
            db.update("INSERT INTO linen_rewash_returns(id,tenant_id,property_id,batch_id,rewash_id,reference,reference_key,accepted_quantity,held_quantity,counterparty,note,received_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",rid,s.actor().tenantId(),propertyId,batch,id,input.reference().trim(),canonical(input.reference()),accepted,held,input.counterparty().trim(),input.note().trim(),s.actor().id());
            if(held>0)db.update("INSERT INTO linen_quality_lots(id,tenant_id,property_id,batch_id,source_rewash_return_id,quantity,receiver_id,observation) VALUES(?,?,?,?,?,?,?,?)",rid,s.actor().tenantId(),propertyId,batch,rid,held,s.actor().id(),input.note().trim());
            for(var piece:input.assets()){
                db.update("UPDATE linen_serial_rewash_assets SET receipt_status=?,return_id=? WHERE rewash_id=? AND asset_id=?",piece.status(),rid,id,piece.assetId());
                db.update("UPDATE linen_batch_assets SET active_rewash_id=NULL,current_quality_lot_id=?,rewash_release_return_id=? WHERE batch_id=? AND asset_id=?","HELD".equals(piece.status())?rid:null,"ACCEPTED".equals(piece.status())?rid:null,batch,piece.assetId());
                db.update("UPDATE linen_assets SET version=version+1 WHERE id=?",piece.assetId());
            }
            String status=total==((Number)r.get("quantity")).longValue()?"RETURNED":"PART_RETURNED";
            db.update("UPDATE linen_rewashes SET accepted_quantity=accepted_quantity+?,held_quantity=held_quantity+?,status=?,version=version+1 WHERE id=?",accepted,held,status,id);
            journal.record(s,id,"LINEN_REWASH_RETURNED",Map.of("batchId",batch,"returnId",rid,"identificationMode","SERIALIZED","acceptedQuantity",accepted,"heldQuantity",held,"assetIds",input.assets().stream().map(ReceiptPiece::assetId).toList(),"counterparty",input.counterparty().trim(),"note",input.note().trim(),"version",input.version()+1));
            return Map.of("id",id,"returnId",rid,"version",input.version()+1,"status",status);
        });
    }
    private Map<String,Object> piece(Access.Scope s,UUID batch,UUID asset){access.one("SELECT id FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),asset);return access.one("SELECT c.*,a.version AS current_asset_version FROM linen_batch_assets c JOIN linen_assets a ON a.id=c.asset_id WHERE c.tenant_id=? AND c.property_id=? AND c.batch_id=? AND c.asset_id=? FOR UPDATE OF c",s.actor().tenantId(),s.propertyId(),batch,asset);}
    private Map<String,Object> rewash(Access.Scope s,UUID id,boolean lock){return access.one("SELECT r.*,r.expected_date::text AS expected_day FROM linen_rewashes r WHERE r.tenant_id=? AND r.property_id=? AND r.id=?"+(lock?" FOR UPDATE":""),s.actor().tenantId(),s.propertyId(),id);}
    private void serial(Map<String,Object> r){if(!"SERIALIZED".equals(r.get("identification_mode")))throw ApiException.conflict("数量返洗请使用原数量交接流程");}
    private void lockBatch(Access.Scope s,UUID id){access.one("SELECT id FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);}
    private void distinct(List<UUID> ids){if(ids.stream().distinct().count()!=ids.size())throw ApiException.invalid("单件返洗清单不能重复包含同一资产");}
    private void version(Map<String,Object> r,String column,int value){if(((Number)r.get(column)).intValue()!=value)throw ApiException.conflict("返洗或单件版本已变化，请刷新后重新核对");}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireStock();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();}return s;}
    private String canonical(String text){return Normalizer.normalize(text,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);}
}
