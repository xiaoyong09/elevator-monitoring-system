package cn.hotel.ops;

import java.text.Normalizer;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen/identity-recognitions")
class LinenIdentityRecognitionController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ConsumptionReviewService json;
    LinenIdentityRecognitionController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ConsumptionReviewService json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Preview(@NotNull UUID receiptId,@NotNull UUID assetId,@NotBlank @Size(max=128) String uid){}
    record Request(@NotNull UUID receiptId,@NotNull UUID assetId,@NotBlank @Size(max=128) String uid,
      @NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer assetVersion,
      @NotBlank @Pattern(regexp="[a-f0-9]{64}") String sourceSha256,@NotBlank @Size(max=100) String reference,@NotBlank @Size(max=2000) String documentEvidence,@NotBlank @Size(max=2000) String identityEvidence,@NotBlank @Size(max=2000) String note){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotBlank @Size(max=2000) String note){}
    static final String ROWS="""
      SELECT c.id,c.receipt_id,c.batch_id,c.asset_id,c.asset_version,c.uid,c.binding_history_id,c.source_sha256,c.reference,c.document_evidence,c.identity_evidence,c.note,
       c.requested_by,c.requested_at,c.status,c.version,c.decided_by,c.decided_at,c.decision_note,c.voided_by,c.voided_at,c.void_note,
       c.source_content::jsonb->>'assetCode' AS asset_code,c.source_content::jsonb->>'batchReference' AS batch_reference,
       c.source_content::jsonb->>'reference' AS receipt_reference,array_to_json(c.source_actor_ids)::text AS source_actors,
       u.display_name AS requester_name,d.display_name AS decider_name,v.display_name AS voider_name,
       c.source_content=linen_recognition_source(c.receipt_id,c.asset_id,c.uid)::text AS source_current,
       a.version=c.asset_version AS asset_version_current
      FROM linen_identity_recognitions c JOIN linen_assets a ON a.id=c.asset_id JOIN app_users u ON u.id=c.requested_by
       LEFT JOIN app_users d ON d.id=c.decided_by LEFT JOIN app_users v ON v.id=c.voided_by WHERE c.tenant_id=? AND c.property_id=?
      """;
    @GetMapping("/receipts") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> receipts(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){var s=scope(propertyId,false);page(offset,limit);return paged(db.queryForList("""
      SELECT r.id,r.batch_id,r.return_reference,b.batch_reference,r.received_at,r.untagged_accepted,
       r.untagged_accepted-(SELECT count(*) FROM linen_identity_recognitions c WHERE c.receipt_id=r.id AND c.status IN ('REVIEW','APPROVED')) AS available_quantity
      FROM linen_returns r JOIN linen_batches b ON b.id=r.batch_id WHERE r.tenant_id=? AND r.property_id=? AND r.untagged_accepted>0
      ORDER BY r.received_at DESC,r.id DESC LIMIT ? OFFSET ?
      """,s.actor().tenantId(),propertyId,limit+1,offset),limit,s);}
    @PostMapping("/preview") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> preview(@PathVariable UUID propertyId,@Valid @RequestBody Preview input){var s=scope(propertyId,false);var receipt=receipt(s,input.receiptId(),false);var asset=asset(s,input.assetId(),false);String uid=LinenAssetController.uid(input.uid());String content=capture(input.receiptId(),input.assetId(),uid);eligible(receipt,asset,input.assetId(),null);return Map.of("snapshot",json.decode(content),"sourceSha256",json.hash(content),"assetVersion",asset.get("version"));}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){var s=scope(propertyId,false);page(offset,limit);return paged(db.queryForList(ROWS+" ORDER BY c.requested_at DESC,c.id DESC LIMIT ? OFFSET ?",s.actor().tenantId(),propertyId,limit+1,offset),limit,s);}
    @GetMapping("/{id}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){var s=scope(propertyId,false);var row=access.one(ROWS+" AND c.id=?",s.actor().tenantId(),propertyId,id);row.put("snapshot",json.decode(access.one("SELECT source_content FROM linen_identity_recognitions WHERE id=?",id).get("source_content").toString()));return row;}
    @PostMapping @Transactional Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){var s=scope(propertyId,true);return idem.execute(s,"LINEN_RECOGNITION_REQUEST",key,input,()->{
      var receipt=receipt(s,input.receiptId(),true);var asset=asset(s,input.assetId(),true);String uid=LinenAssetController.uid(input.uid());String content=capture(input.receiptId(),input.assetId(),uid);eligible(receipt,asset,input.assetId(),null);
      if(((Number)asset.get("version")).intValue()!=input.assetVersion()||!json.hash(content).equals(input.sourceSha256()))throw ApiException.conflict("核对后原凭单、历史绑定或资产版本已变化，请重新核对");
      UUID id=UUID.randomUUID();String reference=input.reference().trim(),referenceKey=Normalizer.normalize(reference,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);
      db.update("INSERT INTO linen_identity_recognitions(id,tenant_id,property_id,batch_id,receipt_id,asset_id,asset_version,uid,binding_history_id,source_content,source_sha256,source_actor_ids,reference,reference_key,document_evidence,identity_evidence,note,requested_by) VALUES(?,?,?,?,?,?,?,?,?,? ,?,ARRAY(SELECT jsonb_array_elements_text(?::jsonb->'actors')::uuid),?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,receipt.get("batch_id"),input.receiptId(),input.assetId(),input.assetVersion(),uid,UUID.fromString(json.decode(content).get("bindingHistoryId").asText()),content,json.hash(content),content,reference,referenceKey,input.documentEvidence().trim(),input.identityEvidence().trim(),input.note().trim(),s.actor().id());
      journal.record(s,id,"LINEN_RECOGNITION_REQUESTED",Map.of("receiptId",input.receiptId(),"batchId",receipt.get("batch_id"),"assetId",input.assetId(),"uid",uid,"sourceSha256",json.hash(content),"quantity",1,"reference",reference,"originalReceiptUnchanged",true));return result(id,0,"REVIEW");
    });}
    @PostMapping("/{id}/{action:approve|reject|cancel|void}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){var s=scope(propertyId,true);if(!action.equals("cancel"))s.requireCatalogAdmin();return idem.execute(s,"LINEN_RECOGNITION_"+action+"_"+id,key,input,()->{
      var preview=access.one("SELECT receipt_id,asset_id FROM linen_identity_recognitions WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);var receipt=receipt(s,(UUID)preview.get("receipt_id"),true);var asset=asset(s,(UUID)preview.get("asset_id"),true);var c=access.one("SELECT * FROM linen_identity_recognitions WHERE id=? FOR UPDATE",id);
      if(((Number)c.get("version")).intValue()!=input.version())throw ApiException.conflict("补认版本已变化，请刷新");String status;
      if(action.equals("cancel")){if(!s.actor().id().equals(c.get("requested_by")))throw ApiException.forbidden();status="CANCELLED";}
      else{if(s.actor().id().equals(c.get("requested_by"))||Boolean.TRUE.equals(db.queryForObject("SELECT ?=ANY(source_actor_ids) FROM linen_identity_recognitions WHERE id=?",Boolean.class,s.actor().id(),id)))throw ApiException.conflict("申请人及原送洗、收货、建档和绑定人员不能自行补认，请独立店长/HQ核对");status=action.equals("approve")?"APPROVED":action.equals("reject")?"REJECTED":"VOID";}
      if(status.equals("VOID")){if(!"APPROVED".equals(c.get("status")))throw ApiException.conflict("只有已批准补认可以独立作废");db.update("UPDATE linen_identity_recognitions SET status='VOID',version=2,voided_by=?,voided_at=now(),void_note=? WHERE id=?",s.actor().id(),input.note().trim(),id);}
      else{if(!"REVIEW".equals(c.get("status")))throw ApiException.conflict("补认已决定，不可覆盖原结论");
        if(status.equals("APPROVED")){eligible(receipt,asset,(UUID)c.get("asset_id"),id);String current=capture((UUID)c.get("receipt_id"),(UUID)c.get("asset_id"),c.get("uid").toString());if(!current.equals(c.get("source_content"))||!asset.get("version").equals(c.get("asset_version")))throw ApiException.conflict("申请后原依据或资产版本已变化，请退回或撤回后重新核对");}
        db.update("UPDATE linen_identity_recognitions SET status=?,version=1,decided_by=?,decided_at=now(),decision_note=? WHERE id=?",status,s.actor().id(),input.note().trim(),id);}
      journal.record(s,id,"LINEN_RECOGNITION_"+status,Map.of("receiptId",c.get("receipt_id"),"batchId",c.get("batch_id"),"assetId",c.get("asset_id"),"uid",c.get("uid"),"sourceSha256",c.get("source_sha256"),"quantity",1,"version",input.version()+1,"note",input.note().trim(),"doesNotChangeCurrentAssetState",true));return result(id,input.version()+1,status);
    });}
    private String capture(UUID receipt,UUID asset,String uid){String content=db.queryForObject("SELECT linen_recognition_source(?,?,?)::text",String.class,receipt,asset,uid);if(content==null)throw ApiException.conflict("原收货时没有明确且无歧义的UID绑定历史、资产未建档或规格不符，不能从数量推定身份");return content;}
    private void eligible(Map<String,Object> receipt,Map<String,Object> asset,UUID assetId,UUID own){if(((Number)receipt.get("untagged_accepted")).intValue()<=0)throw ApiException.conflict("只可补认原实收中的合格未标识份额");if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_batch_assets WHERE batch_id=? AND asset_id=?) OR EXISTS(SELECT 1 FROM linen_identity_recognitions WHERE batch_id=? AND asset_id=? AND status IN ('REVIEW','APPROVED') AND (?::uuid IS NULL OR id<>?))",Boolean.class,receipt.get("batch_id"),assetId,receipt.get("batch_id"),assetId,own,own)))throw ApiException.conflict("本件已在原单件清单或待批/已批准补认中，不能重复计算");long reserved=db.queryForObject("SELECT count(*) FROM linen_identity_recognitions WHERE receipt_id=? AND status IN ('REVIEW','APPROVED') AND (?::uuid IS NULL OR id<>?)",Long.class,receipt.get("id"),own,own);if(reserved>=((Number)receipt.get("untagged_accepted")).longValue())throw ApiException.conflict("该原未标识合格份额已被补认申请占用，不能超量");}
    private Map<String,Object> receipt(Access.Scope s,UUID id,boolean lock){var r=access.one("SELECT * FROM linen_returns WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);if(lock)access.one("SELECT id FROM linen_batches WHERE id=? FOR UPDATE",r.get("batch_id"));return access.one("SELECT * FROM linen_returns WHERE id=?",id);}
    private Map<String,Object> asset(Access.Scope s,UUID id,boolean lock){return access.one("SELECT * FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=?"+(lock?" FOR UPDATE":""),s.actor().tenantId(),s.propertyId(),id);}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireStock();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();}return s;}
    private void page(int offset,int limit){if(offset<0||offset>10000||limit<1||limit>100)throw ApiException.invalid("每页1至100条，起点0至10000");}
    private Map<String,Object> paged(List<Map<String,Object>> rows,int limit,Access.Scope s){return Map.of("records",rows.size()>limit?rows.subList(0,limit):rows,"hasMore",rows.size()>limit,"actorId",s.actor().id(),"canApprove",s.catalogAdmin());}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
}
