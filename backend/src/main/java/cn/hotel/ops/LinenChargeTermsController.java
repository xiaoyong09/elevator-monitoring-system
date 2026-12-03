package cn.hotel.ops;

import java.math.BigDecimal;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen/charge-terms")
class LinenChargeTermsController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    LinenChargeTermsController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Request(@NotNull UUID batchId,@NotNull @DecimalMin("0") @Digits(integer=14,fraction=4) BigDecimal unitPrice,@NotBlank @Size(max=1000) String evidenceReference,@NotBlank @Size(max=2000) String note){}
    record Decision(@Min(0) int version,@NotBlank @Size(max=2000) String note){}
    @GetMapping Map<String,Object> list(@PathVariable UUID propertyId){var s=access.scope(propertyId);s.requireStock();var rows=db.queryForList("SELECT t.id,t.batch_id,t.unit_price::text AS unit_price,t.basis,t.evidence_reference,t.note,t.status,t.version,t.created_by,t.created_at,t.decided_by,t.decided_at,t.decision_note,b.sent_by,b.batch_reference,b.laundry_name,b.accepted_quantity,b.spec_snapshot::text AS specification,u.display_name AS creator_name,a.display_name AS decider_name FROM linen_charge_terms t JOIN linen_batches b ON b.id=t.batch_id JOIN app_users u ON u.id=t.created_by LEFT JOIN app_users a ON a.id=t.decided_by WHERE t.tenant_id=? AND t.property_id=? ORDER BY (t.status='REVIEW') DESC,t.created_at DESC,t.id LIMIT 201",s.actor().tenantId(),propertyId);return Map.of("records",rows.size()>200?rows.subList(0,200):rows,"truncated",rows.size()>200,"actorId",s.actor().id(),"canApprove",s.catalogAdmin());}
    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){var s=live(propertyId);return idem.execute(s,"LINEN_CHARGE_REQUEST",key,input,()->{
        var b=batch(s,input.batchId());if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_charge_terms WHERE batch_id=? AND status IN ('REVIEW','APPROVED'))",Boolean.class,input.batchId())))throw ApiException.conflict("本批次已有待批或已批准计费依据；已批条款保留，不可覆盖");UUID id=UUID.randomUUID();
        db.update("INSERT INTO linen_charge_terms(id,tenant_id,property_id,batch_id,unit_price,evidence_reference,note,created_by) VALUES(?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.batchId(),input.unitPrice(),input.evidenceReference().trim(),input.note().trim(),s.actor().id());journal.record(s,id,"LINEN_CHARGE_REQUESTED",Map.of("batchId",input.batchId(),"laundryName",b.get("laundry_name"),"basis","ORIGINAL_ACCEPTED","unitPrice",input.unitPrice().toPlainString(),"evidenceReference",input.evidenceReference().trim(),"note",input.note().trim()));return result(id,0,"REVIEW");});}
    @PostMapping("/{id}/{action:approve|cancel}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){var s=live(propertyId);if(action.equals("approve"))s.requireCatalogAdmin();return idem.execute(s,"LINEN_CHARGE_"+action+"_"+id,key,input,()->{
        var first=access.one("SELECT batch_id FROM linen_charge_terms WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);var b=batch(s,(UUID)first.get("batch_id"));var r=access.one("SELECT * FROM linen_charge_terms WHERE id=? FOR UPDATE",id);
        if(((Number)r.get("version")).intValue()!=input.version()||!"REVIEW".equals(r.get("status")))throw ApiException.conflict("计费依据已变化或已处理，请刷新核对；批准后不可改写");
        if(action.equals("approve")){if(s.actor().id().equals(r.get("created_by"))||s.actor().id().equals(b.get("sent_by")))throw ApiException.conflict("计费依据登记人及原送洗人不能自行批准，请其他店长/HQ独立核对");}
        else if(!s.catalogAdmin()&&!s.actor().id().equals(r.get("created_by")))throw ApiException.forbidden();
        String state=action.equals("approve")?"APPROVED":"CANCELLED";db.update("UPDATE linen_charge_terms SET status=?,decided_by=?,decided_at=now(),decision_note=?,version=version+1 WHERE id=?",state,s.actor().id(),input.note().trim(),id);journal.record(s,id,"LINEN_CHARGE_"+state,Map.of("batchId",r.get("batch_id"),"unitPrice",r.get("unit_price").toString(),"note",input.note().trim(),"version",input.version()+1));return result(id,input.version()+1,state);});}
    private Map<String,Object> batch(Access.Scope s,UUID id){return access.one("SELECT * FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);}
    private Access.Scope live(UUID p){var s=access.scope(p);s.requireStock();access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();return s;}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
}
