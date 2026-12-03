package cn.hotel.ops;

import java.text.Normalizer;
import java.util.*;
import com.fasterxml.jackson.databind.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen/identity-reviews")
class LinenIdentityReviewController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ConsumptionReviewService hashes;private final LinenEvidenceManifest evidence;
    LinenIdentityReviewController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ConsumptionReviewService hashes,LinenEvidenceManifest evidence){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.hashes=hashes;this.evidence=evidence;}
    record Request(@NotNull UUID lotId,@NotBlank @Pattern(regexp="[a-f0-9]{64}") String sourceSha256,
        @NotBlank @Pattern(regexp="KEEP_ISOLATED|SOURCE_CORRECTION_REQUIRED") String outcome,@NotBlank @Size(max=100) String reference,
        @NotBlank @Size(max=2000) String physicalEvidence,@NotBlank @Size(max=2000) String documentEvidence,@NotBlank @Size(max=2000) String followUp,@NotBlank @Size(max=2000) String note){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotBlank @Size(max=2000) String note,@Pattern(regexp="[a-f0-9]{64}") String evidenceSha256){}
    record Capture(String content,String hash,JsonNode snapshot,boolean tooLarge){}
    static final String RECORDS="""
        SELECT r.id,r.batch_id,r.lot_id,r.outcome,r.reference,r.physical_evidence,r.document_evidence,r.follow_up,r.note,r.source_sha256,
        r.requested_by,r.requested_at,r.status,r.version,r.decided_by,r.decided_at,r.decision_note,r.voided_by,r.voided_at,r.void_note,
        array_to_json(r.source_actor_ids)::text AS source_actors,u.display_name AS requester_name,d.display_name AS decider_name,v.display_name AS voider_name,
        b.batch_reference,(r.source_content=linen_identity_source_snapshot(r.lot_id)::text) AS source_current,
        linen_quality_quantity_available(r.lot_id)<0 AS conflict_current
        FROM linen_identity_reviews r JOIN linen_batches b ON b.id=r.batch_id JOIN app_users u ON u.id=r.requested_by
        LEFT JOIN app_users d ON d.id=r.decided_by LEFT JOIN app_users v ON v.id=r.voided_by WHERE r.tenant_id=? AND r.property_id=?
        """;
    @GetMapping("/sources") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> sources(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=scope(propertyId);page(offset,limit);var rows=db.queryForList("""
            SELECT q.id,q.batch_id,b.batch_reference,q.quantity,linen_quality_serial_quantity(q.id) AS serial_quantity,
             linen_quality_quantity_available(q.id) AS available_quantity,q.observation,q.created_at,
             EXISTS(SELECT 1 FROM linen_identity_reviews r WHERE r.lot_id=q.id AND r.status='REVIEW') AS pending_review
            FROM linen_quality_lots q JOIN linen_batches b ON b.id=q.batch_id WHERE q.tenant_id=? AND q.property_id=?
             AND linen_quality_quantity_available(q.id)<0 ORDER BY q.created_at DESC,q.id DESC LIMIT ? OFFSET ?
            """,s.actor().tenantId(),propertyId,limit+1,offset);return paged(rows,limit,s);
    }
    @GetMapping("/sources/{id}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> source(@PathVariable UUID propertyId,@PathVariable UUID id){var s=scope(propertyId);lot(s,id,false);var c=capture(id);return Map.of("snapshot",c.snapshot(),"sourceSha256",c.hash(),"tooLarge",c.tooLarge(),"conflict",c.snapshot().get("availableQuantity").asLong()<0);}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){var s=scope(propertyId);page(offset,limit);return paged(db.queryForList(RECORDS+" ORDER BY r.requested_at DESC,r.id DESC LIMIT ? OFFSET ?",s.actor().tenantId(),propertyId,limit+1,offset),limit,s);}
    @GetMapping("/{id}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){var s=scope(propertyId);var r=access.one(RECORDS+" AND r.id=?",s.actor().tenantId(),propertyId,id);r.put("snapshot",hashes.decode(access.one("SELECT source_content FROM linen_identity_reviews WHERE id=?",id).get("source_content").toString()));return r;}

    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=live(propertyId);return idem.execute(s,"LINEN_IDENTITY_REVIEW_REQUEST",key,input,()->{
            var lot=lot(s,input.lotId(),true);var c=capture(input.lotId());if(c.tooLarge())throw ApiException.conflict("来源记录过多，须先分段核对原单据，不能批准截断清单");
            if(c.snapshot().get("availableQuantity").asLong()>=0)throw ApiException.conflict("当前来源已无数量与单件份额冲突，不能发起旧冲突核对");
            if(!c.hash().equals(input.sourceSha256()))throw ApiException.conflict("查看后源单据已变化，请刷新原来源再核对");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_identity_reviews WHERE lot_id=? AND (status='REVIEW' OR (status='APPROVED' AND source_sha256=?)))",Boolean.class,input.lotId(),c.hash())))throw ApiException.conflict("已有待核对或同依据已通过记录，请先查看原核对");
            UUID id=UUID.randomUUID();String reference=input.reference().trim(),refKey=Normalizer.normalize(reference,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);
            db.update("INSERT INTO linen_identity_reviews(id,tenant_id,property_id,batch_id,lot_id,source_content,source_sha256,source_actor_ids,outcome,reference,reference_key,physical_evidence,document_evidence,follow_up,note,requested_by) VALUES(?,?,?,?,?,?,?,linen_identity_source_actors(?),?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,lot.get("batch_id"),input.lotId(),c.content(),c.hash(),input.lotId(),input.outcome(),reference,refKey,input.physicalEvidence().trim(),input.documentEvidence().trim(),input.followUp().trim(),input.note().trim(),s.actor().id());
            journal.record(s,id,"LINEN_IDENTITY_REVIEW_REQUESTED",Map.of("batchId",lot.get("batch_id"),"lotId",input.lotId(),"sourceSha256",c.hash(),"outcome",input.outcome(),"reference",reference,"originalFactsUnchanged",true));return result(id,0,"REVIEW");
        });
    }
    @PostMapping("/{id}/{action:approve|reject|cancel|void}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);if(!action.equals("cancel"))s.requireCatalogAdmin();return idem.execute(s,"LINEN_IDENTITY_REVIEW_"+action+"_"+id,key,input,()->{
            var first=access.one("SELECT lot_id FROM linen_identity_reviews WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);lot(s,(UUID)first.get("lot_id"),true);var r=access.one("SELECT * FROM linen_identity_reviews WHERE id=? FOR UPDATE",id);
            if(((Number)r.get("version")).intValue()!=input.version())throw ApiException.conflict("核对版本已变化，请刷新");
            evidence.verify("identity-reviews",id,input.evidenceSha256());
            String status;
            if(action.equals("cancel")){if(!s.actor().id().equals(r.get("requested_by")))throw ApiException.forbidden();status="CANCELLED";}
            else{if(s.actor().id().equals(r.get("requested_by"))||Boolean.TRUE.equals(db.queryForObject("SELECT ?=ANY(source_actor_ids) OR ?=ANY(linen_identity_source_actors(lot_id)) FROM linen_identity_reviews WHERE id=?",Boolean.class,s.actor().id(),s.actor().id(),id)))throw ApiException.conflict("申请人及原单据相关人员不能自行核对，请独立店长/HQ处理");status=action.equals("approve")?"APPROVED":action.equals("reject")?"REJECTED":"VOID";}
            if(status.equals("VOID")){
                if(!"APPROVED".equals(r.get("status")))throw ApiException.conflict("只有已通过核对可以独立作废");
                db.update("UPDATE linen_identity_reviews SET status='VOID',version=2,voided_by=?,voided_at=now(),void_note=? WHERE id=?",s.actor().id(),input.note().trim(),id);
            }else{
                if(!"REVIEW".equals(r.get("status")))throw ApiException.conflict("核对已处理，原结论不能覆盖");
                if(status.equals("APPROVED")){var c=capture((UUID)r.get("lot_id"));if(c.tooLarge()||!c.hash().equals(r.get("source_sha256"))||c.snapshot().get("availableQuantity").asLong()>=0)throw ApiException.conflict("原来源已变化或冲突已消失，请撤回或退回旧核对后重新查看");}
                db.update("UPDATE linen_identity_reviews SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=? WHERE id=?",status,s.actor().id(),input.note().trim(),id);
            }
            journal.record(s,id,"LINEN_IDENTITY_REVIEW_"+status,Map.of("batchId",r.get("batch_id"),"lotId",r.get("lot_id"),"sourceSha256",r.get("source_sha256"),"outcome",r.get("outcome"),"version",input.version()+1,"note",input.note().trim(),"originalFactsUnchanged",true));return result(id,input.version()+1,status);
        });
    }
    private Capture capture(UUID id){String content=db.queryForObject("SELECT linen_identity_source_snapshot(?)::text",String.class,id);var node=hashes.decode(content);int count=node.get("releases").size()+node.get("rewashes").size()+node.get("disposals").size()+node.get("rewashReturns").size();return new Capture(content,hashes.hash(content),node,count>2000||content.length()>2000000);}
    private Map<String,Object> lot(Access.Scope s,UUID id,boolean lock){var q=access.one("SELECT * FROM linen_quality_lots WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);if(lock)access.one("SELECT id FROM linen_batches WHERE id=? FOR UPDATE",q.get("batch_id"));return q;}
    private Access.Scope scope(UUID p){var s=access.scope(p);s.requireStock();return s;}
    private Access.Scope live(UUID p){var s=scope(p);access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());return scope(p);}
    private void page(int offset,int limit){if(offset<0||offset>10000||limit<1||limit>100)throw ApiException.invalid("每页1至100条，起点0至10000");}
    private Map<String,Object> paged(List<Map<String,Object>> rows,int limit,Access.Scope s){boolean more=rows.size()>limit;return Map.of("records",more?rows.subList(0,limit):rows,"hasMore",more,"actorId",s.actor().id(),"canApprove",s.catalogAdmin());}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
}
