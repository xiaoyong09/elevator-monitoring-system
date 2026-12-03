package cn.hotel.ops;

import java.text.Normalizer;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen/quality-reversals")
class LinenQualityReversalController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ConsumptionReviewService json;
    LinenQualityReversalController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ConsumptionReviewService json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Request(@NotNull UUID releaseId,@NotNull UUID identityReviewId,@NotBlank @Pattern(regexp="[a-f0-9]{64}") String sourceSha256,@NotBlank @Size(max=100) String reference,@NotBlank @Size(max=2000) String reason,@NotBlank @Size(max=2000) String documentEvidence,@NotBlank @Size(max=2000) String followUp){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotBlank @Size(max=2000) String note){}
    static final String ROWS="""
        SELECT c.id,c.batch_id,c.lot_id,c.release_id,c.identity_review_id,c.quantity,c.reference,c.reason,c.document_evidence,c.follow_up,c.source_sha256,
         c.requested_by,c.requested_at,c.status,c.version,c.decided_by,c.decided_at,c.decision_note,array_to_json(c.source_actor_ids)::text AS source_actors,
         u.display_name AS requester_name,d.display_name AS decider_name,b.batch_reference,r.status AS original_status,
         (c.source_content=linen_identity_source_snapshot(c.lot_id)::text) AS source_current,
         (i.status='APPROVED' AND i.outcome='SOURCE_CORRECTION_REQUIRED') AS review_approved
        FROM linen_quality_reversals c JOIN linen_batches b ON b.id=c.batch_id JOIN linen_quality_releases r ON r.id=c.release_id JOIN linen_identity_reviews i ON i.id=c.identity_review_id
         JOIN app_users u ON u.id=c.requested_by LEFT JOIN app_users d ON d.id=c.decided_by WHERE c.tenant_id=? AND c.property_id=?
        """;
    @GetMapping("/candidates") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> candidates(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){var s=scope(propertyId,false);page(offset,limit);var rows=db.queryForList("""
        SELECT r.id AS release_id,r.lot_id,r.quantity,r.note,r.requested_by,r.decided_by,i.id AS identity_review_id,i.reference AS identity_reference,i.source_sha256,
         b.batch_reference,linen_quality_quantity_available(r.lot_id) AS available_quantity
        FROM linen_quality_releases r JOIN linen_identity_reviews i ON i.lot_id=r.lot_id JOIN linen_batches b ON b.id=r.batch_id
        WHERE r.tenant_id=? AND r.property_id=? AND r.status='APPROVED' AND NOT EXISTS(SELECT 1 FROM linen_serial_quality_releases s WHERE s.release_id=r.id)
         AND i.status='APPROVED' AND i.outcome='SOURCE_CORRECTION_REQUIRED' AND i.source_content=linen_identity_source_snapshot(r.lot_id)::text
         AND linen_quality_quantity_available(r.lot_id)<0 AND NOT EXISTS(SELECT 1 FROM linen_quality_reversals c WHERE c.release_id=r.id AND c.status IN ('REVIEW','APPROVED'))
        ORDER BY r.requested_at DESC,r.id DESC LIMIT ? OFFSET ?
        """,s.actor().tenantId(),propertyId,limit+1,offset);return paged(rows,limit,s);}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){var s=scope(propertyId,false);page(offset,limit);return paged(db.queryForList(ROWS+" ORDER BY c.requested_at DESC,c.id DESC LIMIT ? OFFSET ?",s.actor().tenantId(),propertyId,limit+1,offset),limit,s);}
    @GetMapping("/{id}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){var s=scope(propertyId,false);var r=access.one(ROWS+" AND c.id=?",s.actor().tenantId(),propertyId,id);var saved=access.one("SELECT source_content,release_snapshot::text AS release_snapshot FROM linen_quality_reversals WHERE id=?",id);r.put("snapshot",json.decode(saved.get("source_content").toString()));r.put("original",json.decode(saved.get("release_snapshot").toString()));return r;}
    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){var s=scope(propertyId,true);return idem.execute(s,"LINEN_QUALITY_REVERSAL_REQUEST",key,input,()->{
        var original=lockOriginal(s,input.releaseId());var review=review(s,input.identityReviewId());current(original,review,input.sourceSha256());
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_quality_reversals WHERE release_id=? AND status IN ('REVIEW','APPROVED'))",Boolean.class,input.releaseId())))throw ApiException.conflict("该原数量记录已有待复核或已生效冲回，请查看原申请");
        UUID id=UUID.randomUUID();String reference=input.reference().trim(),refKey=Normalizer.normalize(reference,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);
        db.update("INSERT INTO linen_quality_reversals(id,tenant_id,property_id,batch_id,lot_id,release_id,identity_review_id,quantity,source_content,source_sha256,release_snapshot,source_actor_ids,reference,reference_key,reason,document_evidence,follow_up,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?::jsonb,linen_identity_source_actors(?),?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,original.get("batch_id"),original.get("lot_id"),input.releaseId(),input.identityReviewId(),original.get("quantity"),review.get("source_content"),input.sourceSha256(),original.get("snapshot"),original.get("lot_id"),reference,refKey,input.reason().trim(),input.documentEvidence().trim(),input.followUp().trim(),s.actor().id());
        journal.record(s,id,"LINEN_QUALITY_REVERSAL_REQUESTED",Map.of("releaseId",input.releaseId(),"identityReviewId",input.identityReviewId(),"lotId",original.get("lot_id"),"quantity",original.get("quantity"),"sourceSha256",input.sourceSha256(),"reference",reference));return result(id,"REVIEW");
    });}
    @PostMapping("/{id}/{action:approve|reject|cancel}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){var s=scope(propertyId,true);if(!action.equals("cancel"))s.requireCatalogAdmin();return idem.execute(s,"LINEN_QUALITY_REVERSAL_"+action+"_"+id,key,input,()->{
        var preview=access.one("SELECT release_id FROM linen_quality_reversals WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);var original=lockOriginal(s,(UUID)preview.get("release_id"));var c=access.one("SELECT * FROM linen_quality_reversals WHERE id=? FOR UPDATE",id);
        if(!"REVIEW".equals(c.get("status"))||((Number)c.get("version")).intValue()!=input.version())throw ApiException.conflict("冲回申请已处理或版本变化，请刷新");
        if(action.equals("cancel")){if(!s.actor().id().equals(c.get("requested_by")))throw ApiException.forbidden();}
        else if(s.actor().id().equals(c.get("requested_by"))||Boolean.TRUE.equals(db.queryForObject("SELECT ?=ANY(source_actor_ids) OR ?=ANY(linen_identity_source_actors(lot_id)) FROM linen_quality_reversals WHERE id=?",Boolean.class,s.actor().id(),s.actor().id(),id)))throw ApiException.conflict("申请人及原单据相关人员不能自行决定冲回，请独立店长/HQ核对");
        if(action.equals("approve"))current(original,review(s,(UUID)c.get("identity_review_id")),c.get("source_sha256").toString());
        String status=switch(action){case "approve"->"APPROVED";case "reject"->"REJECTED";default->"CANCELLED";};
        db.update("UPDATE linen_quality_reversals SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=? WHERE id=?",status,s.actor().id(),input.note().trim(),id);
        if(status.equals("APPROVED")){
            db.update("UPDATE linen_quality_releases SET status='REVERSED',version=version+1,reversed_by_correction_id=? WHERE id=?",id,c.get("release_id"));
            journal.record(s,(UUID)c.get("release_id"),"LINEN_QUALITY_RELEASE_REVERSED",Map.of("correctionId",id,"quantity",c.get("quantity"),"lotId",c.get("lot_id"),"note",input.note().trim(),"originalApprovalPreserved",true));
        }
        journal.record(s,id,"LINEN_QUALITY_REVERSAL_"+status,Map.of("releaseId",c.get("release_id"),"identityReviewId",c.get("identity_review_id"),"lotId",c.get("lot_id"),"quantity",c.get("quantity"),"sourceSha256",c.get("source_sha256"),"note",input.note().trim(),"doesNotRestoreAssets",true));return result(id,status);
    });}
    private Map<String,Object> lockOriginal(Access.Scope s,UUID id){var r=access.one("SELECT batch_id FROM linen_quality_releases WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);access.one("SELECT id FROM linen_batches WHERE id=? FOR UPDATE",r.get("batch_id"));return access.one("SELECT r.*,to_jsonb(r)::text AS snapshot,EXISTS(SELECT 1 FROM linen_serial_quality_releases WHERE release_id=r.id) AS serial FROM linen_quality_releases r WHERE r.id=? FOR UPDATE",id);}
    private Map<String,Object> review(Access.Scope s,UUID id){return access.one("SELECT * FROM linen_identity_reviews WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),s.propertyId(),id);}
    private void current(Map<String,Object> original,Map<String,Object> review,String hash){if(!"APPROVED".equals(original.get("status"))||Boolean.TRUE.equals(original.get("serial")))throw ApiException.conflict("仅可整笔冲回已批准的数量质量记录，单件或未批准记录不能使用此流程");if(!original.get("lot_id").equals(review.get("lot_id"))||!"APPROVED".equals(review.get("status"))||!"SOURCE_CORRECTION_REQUIRED".equals(review.get("outcome"))||!hash.equals(review.get("source_sha256"))||!Boolean.TRUE.equals(db.queryForObject("SELECT ?=linen_identity_source_snapshot(?)::text AND linen_quality_quantity_available(?)<0",Boolean.class,review.get("source_content"),original.get("lot_id"),original.get("lot_id"))))throw ApiException.conflict("须有相同当前来源的已独立确认纠错安排；原依据变化或冲突已消失，请重新核对");}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireStock();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();}return s;}
    private void page(int offset,int limit){if(offset<0||offset>10000||limit<1||limit>100)throw ApiException.invalid("每页1至100条，起点0至10000");}
    private Map<String,Object> paged(List<Map<String,Object>> rows,int limit,Access.Scope s){return Map.of("records",rows.size()>limit?rows.subList(0,limit):rows,"hasMore",rows.size()>limit,"actorId",s.actor().id(),"canApprove",s.catalogAdmin());}
    private Map<String,Object> result(UUID id,String status){return Map.of("id",id,"status",status,"version",status.equals("REVIEW")?0:1);}
}
