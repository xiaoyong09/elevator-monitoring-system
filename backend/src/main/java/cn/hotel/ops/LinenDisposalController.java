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
@RequestMapping("/api/properties/{propertyId}/linen/disposals")
class LinenDisposalController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    LinenDisposalController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Request(@NotNull UUID lotId,@NotNull @Min(1) @Max(1000000000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=LinenController.PieceCount.class) Integer quantity,@NotBlank @Pattern(regexp="WORN|DAMAGED|PERSISTENT_DEFECT|OTHER") String reason,@NotBlank @Pattern(regexp="DESTROY|RECYCLE") String method,@NotBlank @Size(max=2000) String note){}
    record Decision(@Min(0) int version,@NotBlank @Size(max=2000) String note){}
    record Disposal(@Min(0) int version,@NotNull @Min(1) @Max(1000000000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=LinenController.PieceCount.class) Integer actualQuantity,@NotNull LocalDate disposalDate,@NotBlank @Size(max=100) String reference,@NotBlank @Size(max=200) String witness,@NotBlank @Size(max=1000) String evidence,@NotBlank @Size(max=2000) String note){}
    @GetMapping Map<String,Object> list(@PathVariable UUID propertyId){
        var s=scope(propertyId);var rows=db.queryForList("SELECT d.*,EXISTS(SELECT 1 FROM linen_serial_disposals sq WHERE sq.disposal_id=d.id) AS serialized,b.batch_reference,b.spec_snapshot::text AS specification,q.observation,q.receiver_id,u.display_name AS requester_name,a.display_name AS decider_name,x.display_name AS disposer_name,d.disposal_date::text AS disposal_day FROM linen_disposals d JOIN linen_batches b ON b.id=d.batch_id JOIN linen_quality_lots q ON q.id=d.lot_id JOIN app_users u ON u.id=d.requested_by LEFT JOIN app_users a ON a.id=d.decided_by LEFT JOIN app_users x ON x.id=d.disposed_by WHERE d.tenant_id=? AND d.property_id=? AND (? OR NOT EXISTS(SELECT 1 FROM linen_serial_disposals sq WHERE sq.disposal_id=d.id)) ORDER BY CASE d.status WHEN 'REVIEW' THEN 0 WHEN 'APPROVED' THEN 1 ELSE 2 END,d.requested_at DESC,d.id LIMIT 201",s.actor().tenantId(),propertyId,s.stock());
        return Map.of("records",rows.size()>200?rows.subList(0,200):rows,"truncated",rows.size()>200,"actorId",s.actor().id(),"canApprove",s.catalogAdmin());
    }
    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=live(propertyId);return idem.execute(s,"LINEN_DISPOSAL_REQUEST",key,input,()->{
            var first=access.one("SELECT batch_id FROM linen_quality_lots WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,input.lotId());lockBatch(s,(UUID)first.get("batch_id"));
            var lot=access.one("SELECT q.*,greatest(0,linen_quality_quantity_available(q.id)) AS available_quantity FROM linen_quality_lots q WHERE q.id=?",input.lotId());
            if(((Number)lot.get("available_quantity")).longValue()<input.quantity())throw ApiException.conflict("可分配待处理件数不足，返洗、质量复核及报损不能重复占用");UUID id=UUID.randomUUID();
            db.update("INSERT INTO linen_disposals(id,tenant_id,property_id,batch_id,lot_id,quantity,reason,method,note,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,lot.get("batch_id"),input.lotId(),input.quantity(),input.reason(),input.method(),input.note().trim(),s.actor().id());
            journal.record(s,id,"LINEN_DISPOSAL_REQUESTED",Map.of("batchId",lot.get("batch_id"),"lotId",input.lotId(),"quantity",input.quantity(),"reason",input.reason(),"method",input.method(),"note",input.note().trim()));return result(id,0,"REVIEW");
        });
    }
    @PostMapping("/{id}/{action:approve|reject|cancel}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);if(!action.equals("cancel"))s.requireCatalogAdmin();return idem.execute(s,"LINEN_DISPOSAL_"+action+"_"+id,key,input,()->{
            var r=locked(s,id);version(r,input.version());if(!"REVIEW".equals(r.get("status")))throw ApiException.conflict("只有待审批报损可以审批、驳回或撤回，已批数量须继续实际处置");
            if(action.equals("cancel")){if(!s.catalogAdmin()&&!s.actor().id().equals(r.get("requested_by")))throw ApiException.forbidden();}
            else if(s.actor().id().equals(r.get("requested_by"))||s.actor().id().equals(r.get("receiver_id")))throw ApiException.conflict("原收货人和申请人不能自行审核报损，请其他店长/HQ独立审核");
            String status=switch(action){case "approve"->"APPROVED";case "reject"->"REJECTED";default->"CANCELLED";};
            db.update("UPDATE linen_disposals SET status=?,decided_by=?,decided_at=now(),decision_note=?,version=version+1 WHERE id=?",status,s.actor().id(),input.note().trim(),id);
            journal.record(s,id,"LINEN_DISPOSAL_"+status,Map.of("batchId",r.get("batch_id"),"lotId",r.get("lot_id"),"quantity",r.get("quantity"),"note",input.note().trim(),"version",input.version()+1));return result(id,input.version()+1,status);
        });
    }
    @PostMapping("/{id}/dispose") @Transactional Map<String,Object> dispose(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Disposal input){
        var s=live(propertyId);return idem.execute(s,"LINEN_DISPOSAL_EXECUTE_"+id,key,input,()->{
            var r=locked(s,id);version(r,input.version());if(!"APPROVED".equals(r.get("status")))throw ApiException.conflict("必须先独立批准报损，才能登记实际处置；已处置不能重复登记");
            if(s.actor().id().equals(r.get("decided_by")))throw ApiException.conflict("报损审批人不能同时登记实际处置，请其他有权限人员核对登记");
            if(input.actualQuantity().intValue()!=((Number)r.get("quantity")).intValue())throw ApiException.invalid("本次须按整笔批准件数实际处置，未全部完成请保留待处置");
            LocalDate earliest=((java.sql.Timestamp)r.get("decided_at")).toInstant().atZone(ZoneId.of("Asia/Shanghai")).toLocalDate();
            if(input.disposalDate().isBefore(earliest)||input.disposalDate().isAfter(LocalDate.now(ZoneId.of("Asia/Shanghai"))))throw ApiException.invalid("实际处置日期须在批准日期至今天之间");
            String ref=Normalizer.normalize(input.reference(),Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_disposals WHERE property_id=? AND reference_key=?)",Boolean.class,propertyId,ref)))throw ApiException.conflict("该实际处置凭单编号已登记，不能重复记数");
            db.update("UPDATE linen_disposals SET status='DISPOSED',disposed_by=?,recorded_at=now(),disposal_date=?,reference=?,reference_key=?,witness=?,evidence=?,disposal_note=?,version=version+1 WHERE id=?",s.actor().id(),input.disposalDate(),input.reference().trim(),ref,input.witness().trim(),input.evidence().trim(),input.note().trim(),id);
            journal.record(s,id,"LINEN_DISPOSAL_DISPOSED",Map.of("batchId",r.get("batch_id"),"lotId",r.get("lot_id"),"quantity",r.get("quantity"),"method",r.get("method"),"reference",input.reference().trim(),"evidence",input.evidence().trim(),"witness",input.witness().trim(),"disposalDate",input.disposalDate().toString(),"note",input.note().trim(),"version",input.version()+1));return result(id,input.version()+1,"DISPOSED");
        });
    }
    private Map<String,Object> locked(Access.Scope s,UUID id){var first=access.one("SELECT batch_id FROM linen_disposals WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);lockBatch(s,(UUID)first.get("batch_id"));if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_serial_disposals WHERE disposal_id=?)",Boolean.class,id)))throw ApiException.conflict("单件报损须从原单件清单核对并处置，不能使用数量决定接口");return access.one("SELECT d.*,q.receiver_id FROM linen_disposals d JOIN linen_quality_lots q ON q.id=d.lot_id WHERE d.id=? FOR UPDATE OF d",id);}
    private void lockBatch(Access.Scope s,UUID id){access.one("SELECT id FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);}
    private void version(Map<String,Object> r,int v){if(((Number)r.get("version")).intValue()!=v)throw ApiException.conflict("报损状态已变化，请刷新后核对");}
    private Access.Scope scope(UUID p){var s=access.scope(p);if(!s.manager()&&!s.stock())throw ApiException.forbidden();return s;}
    private Access.Scope live(UUID p){var s=scope(p);access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());return scope(p);}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
}
