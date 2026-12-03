package cn.hotel.ops;

import java.text.Normalizer;
import java.time.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen")
class LinenController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final ObjectMapper json;
    LinenController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,ObjectMapper json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Spec(@NotBlank @Pattern(regexp="[A-Z0-9][A-Z0-9_-]{0,59}") String code,@NotBlank @Size(max=150) String name,@NotBlank @Size(max=1000) String description,@NotBlank @Size(max=1000) String note){}
    record SpecState(@Min(0) int version,@NotNull Boolean enabled,@NotBlank @Size(max=1000) String note){}
    record Dispatch(@NotNull UUID specId,@NotBlank @Size(max=100) String batchReference,@NotBlank @Size(max=200) String laundryName,@NotBlank @Size(max=300) String laundryContact,@NotBlank @Size(max=200) String counterparty,@NotNull @Min(1) @Max(1000000000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=PieceCount.class) Integer quantity,@NotNull LocalDate expectedDate,@NotBlank @Size(max=2000) String note){}
    record Return(@Min(0) int version,@NotBlank @Size(max=100) String returnReference,@NotNull @Min(0) @Max(1000000000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=PieceCount.class) Integer acceptedQuantity,@NotNull @Min(0) @Max(1000000000) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=PieceCount.class) Integer heldQuantity,@NotBlank @Size(max=200) String counterparty,@NotBlank @Size(max=2000) String qualityNote){}
    public static class PieceCount extends com.fasterxml.jackson.databind.deser.std.StdDeserializer<Integer> {
        public PieceCount(){super(Integer.class);}
        @Override public Integer deserialize(com.fasterxml.jackson.core.JsonParser parser,com.fasterxml.jackson.databind.DeserializationContext context)throws java.io.IOException{
            if(parser.currentToken()!=com.fasterxml.jackson.core.JsonToken.VALUE_NUMBER_INT)throw com.fasterxml.jackson.databind.JsonMappingException.from(parser,"布草件数必须为整数，不截断小数");
            return parser.getIntValue();
        }
    }
    record Decision(@Min(0) int version,@NotBlank @Size(max=2000) String note){}
    @GetMapping("/specs") Map<String,Object> specs(@PathVariable UUID propertyId){
        var s=scope(propertyId);var rows=db.queryForList("SELECT * FROM linen_specs WHERE tenant_id=? AND property_id=? ORDER BY code LIMIT 501",s.actor().tenantId(),propertyId);boolean truncated=rows.size()>500;return Map.of("records",truncated?rows.subList(0,500):rows,"truncated",truncated,"canConfigure",s.catalogAdmin());
    }
    @PostMapping("/specs") @Transactional Map<String,Object> createSpec(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Spec input){
        var s=live(propertyId);s.requireCatalogAdmin();return idem.execute(s,"LINEN_SPEC_CREATE",key,input,()->{
            UUID id=UUID.randomUUID();db.update("INSERT INTO linen_specs(id,tenant_id,property_id,code,name,description,approved_by,approval_note) VALUES(?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.code(),input.name().trim(),input.description().trim(),s.actor().id(),input.note().trim());journal.record(s,id,"LINEN_SPEC_CREATED",Map.of("code",input.code(),"name",input.name().trim(),"description",input.description().trim(),"note",input.note().trim()));return result(id,0,"ENABLED");
        });
    }
    @PostMapping("/specs/{id}/state") @Transactional Map<String,Object> specState(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody SpecState input){
        var s=live(propertyId);s.requireCatalogAdmin();return idem.execute(s,"LINEN_SPEC_STATE_"+id,key,input,()->{
            var spec=access.one("SELECT version FROM linen_specs WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);version(spec,input.version());db.update("UPDATE linen_specs SET enabled=?,version=version+1 WHERE id=?",input.enabled(),id);journal.record(s,id,"LINEN_SPEC_STATE",Map.of("enabled",input.enabled(),"note",input.note().trim(),"version",input.version()+1));return result(id,input.version()+1,input.enabled()?"ENABLED":"DISABLED");
        });
    }
    @GetMapping("/batches") Map<String,Object> batches(@PathVariable UUID propertyId){
        var s=scope(propertyId);var rows=db.queryForList(select()+" WHERE b.tenant_id=? AND b.property_id=? ORDER BY (b.held_quantity>0) DESC,(b.status='CLOSE_REVIEW') DESC,b.sent_at DESC,b.id LIMIT 201",s.actor().tenantId(),propertyId);boolean truncated=rows.size()>200;return Map.of("records",truncated?rows.subList(0,200):rows,"truncated",truncated,"canApprove",s.catalogAdmin(),"actorId",s.actor().id());
    }
    @GetMapping("/batches/{id}") Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=scope(propertyId);var b=access.one(select()+" WHERE b.tenant_id=? AND b.property_id=? AND b.id=?",s.actor().tenantId(),propertyId,id);
        b.put("returns",db.queryForList("SELECT r.*,u.display_name AS receiver_name FROM linen_returns r JOIN app_users u ON u.id=r.received_by WHERE r.tenant_id=? AND r.property_id=? AND r.batch_id=? ORDER BY r.received_at,r.id",s.actor().tenantId(),propertyId,id));return b;
    }
    @PostMapping("/batches") @Transactional Map<String,Object> dispatch(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Dispatch input){
        var s=live(propertyId);return idem.execute(s,"LINEN_DISPATCH",key,input,()->{
            LocalDate today=LocalDate.now(ZoneId.of("Asia/Shanghai"));if(input.expectedDate().isBefore(today)||input.expectedDate().isAfter(today.plusDays(366)))throw ApiException.invalid("预计收回日期须在今天至未来366天以内");
            var spec=access.one("SELECT id,code,name,description,unit,enabled FROM linen_specs WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),propertyId,input.specId());if(!Boolean.TRUE.equals(spec.get("enabled")))throw ApiException.conflict("规格已停用，不能登记新送洗");
            UUID id=UUID.randomUUID();Map<String,Object> snapshot=Map.of("id",spec.get("id"),"code",spec.get("code"),"name",spec.get("name"),"description",spec.get("description"),"unit","件");
            db.update("INSERT INTO linen_batches(id,tenant_id,property_id,spec_id,batch_reference,batch_key,spec_snapshot,laundry_name,laundry_contact,dispatch_counterparty,sent_quantity,sent_by,expected_date,dispatch_note) VALUES(?,?,?,?,?,?,?::jsonb,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.specId(),input.batchReference().trim(),canonical(input.batchReference()),encode(snapshot),input.laundryName().trim(),input.laundryContact().trim(),input.counterparty().trim(),input.quantity(),s.actor().id(),input.expectedDate(),input.note().trim());
            journal.record(s,id,"LINEN_DISPATCHED",Map.of("specSnapshot",snapshot,"quantity",input.quantity(),"batchReference",input.batchReference().trim(),"laundry",input.laundryName().trim(),"counterparty",input.counterparty().trim(),"expectedDate",input.expectedDate(),"note",input.note().trim(),"doesNotDeductConsumableStock",true));return result(id,0,"IN_LAUNDRY");
        });
    }
    @PostMapping("/batches/{id}/return") @Transactional Map<String,Object> receive(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Return input){
        var s=live(propertyId);return idem.execute(s,"LINEN_RETURN_"+id,key,input,()->{
            var b=locked(s,id,input.version());if(!"QUANTITY".equals(b.get("identification_mode")))throw ApiException.conflict("单件或混合批次必须使用逐件收回清单，不能用数量接口代替");state(b,Set.of("IN_LAUNDRY","PART_RETURNED"));long incoming=(long)input.acceptedQuantity()+input.heldQuantity();if(incoming<1||incoming>1000000000)throw ApiException.invalid("本批合格加质量待处理数量须为1至10亿件");
            long total=((Number)b.get("accepted_quantity")).longValue()+((Number)b.get("held_quantity")).longValue()+incoming;if(total>((Number)b.get("sent_quantity")).longValue())throw ApiException.conflict("累计实收超过原送洗数量，请核对批次或错配，未登记变化");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_returns WHERE batch_id=? AND return_key=?)",Boolean.class,id,canonical(input.returnReference()))))throw ApiException.conflict("该收回交接编号已登记，请读取原记录，不能重复收回");
            UUID returnId=UUID.randomUUID();String status=total==((Number)b.get("sent_quantity")).longValue()?"RETURNED":"PART_RETURNED";
            db.update("INSERT INTO linen_returns(id,tenant_id,property_id,batch_id,return_reference,return_key,accepted_quantity,held_quantity,counterparty,quality_note,received_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",returnId,s.actor().tenantId(),propertyId,id,input.returnReference().trim(),canonical(input.returnReference()),input.acceptedQuantity(),input.heldQuantity(),input.counterparty().trim(),input.qualityNote().trim(),s.actor().id());
            if(input.heldQuantity()>0)db.update("INSERT INTO linen_quality_lots(id,tenant_id,property_id,batch_id,source_return_id,quantity,receiver_id,observation) VALUES(?,?,?,?,?,?,?,?)",returnId,s.actor().tenantId(),propertyId,id,returnId,input.heldQuantity(),s.actor().id(),input.qualityNote().trim());
            db.update("UPDATE linen_batches SET accepted_quantity=accepted_quantity+?,held_quantity=held_quantity+?,status=?,version=version+1 WHERE id=?",input.acceptedQuantity(),input.heldQuantity(),status,id);
            journal.record(s,id,"LINEN_RETURNED",Map.of("returnId",returnId,"returnReference",input.returnReference().trim(),"acceptedQuantity",input.acceptedQuantity(),"heldQuantity",input.heldQuantity(),"counterparty",input.counterparty().trim(),"qualityNote",input.qualityNote().trim(),"version",input.version()+1));return result(id,input.version()+1,status);
        });
    }
    @PostMapping("/batches/{id}/request-close") @Transactional Map<String,Object> requestClose(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);return idem.execute(s,"LINEN_CLOSE_REQUEST_"+id,key,input,()->{
            var b=locked(s,id,input.version());state(b,Set.of("IN_LAUNDRY","PART_RETURNED"));int shortage=((Number)b.get("sent_quantity")).intValue()-((Number)b.get("accepted_quantity")).intValue()-((Number)b.get("held_quantity")).intValue();
            db.update("UPDATE linen_batches SET status='CLOSE_REVIEW',closure_requested_by=?,closure_requested_at=now(),closure_note=?,closure_quantity=?,version=version+1 WHERE id=?",s.actor().id(),input.note().trim(),shortage,id);
            journal.record(s,id,"LINEN_SHORTAGE_REVIEW_REQUESTED",Map.of("shortage",shortage,"note",input.note().trim(),"version",input.version()+1));return result(id,input.version()+1,"CLOSE_REVIEW");
        });
    }
    @PostMapping("/batches/{id}/resume") @Transactional Map<String,Object> resume(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);return idem.execute(s,"LINEN_CLOSE_RESUME_"+id,key,input,()->{
            var b=locked(s,id,input.version());state(b,Set.of("CLOSE_REVIEW"));if(!s.catalogAdmin()&&!s.actor().id().equals(b.get("closure_requested_by")))throw ApiException.forbidden();
            String next=((Number)b.get("accepted_quantity")).intValue()+((Number)b.get("held_quantity")).intValue()==0?"IN_LAUNDRY":"PART_RETURNED";
            journal.record(s,id,"LINEN_SHORTAGE_REVIEW_RETURNED",Map.of("shortage",b.get("closure_quantity"),"previousRequestNote",b.get("closure_note"),"note",input.note().trim(),"version",input.version()+1));
            db.update("UPDATE linen_batches SET status=?,closure_requested_by=NULL,closure_requested_at=NULL,closure_note=NULL,closure_quantity=NULL,version=version+1 WHERE id=?",next,id);return result(id,input.version()+1,next);
        });
    }
    @PostMapping("/batches/{id}/approve-close") @Transactional Map<String,Object> approveClose(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);s.requireCatalogAdmin();return idem.execute(s,"LINEN_CLOSE_APPROVE_"+id,key,input,()->{
            var b=locked(s,id,input.version());state(b,Set.of("CLOSE_REVIEW"));if(s.actor().id().equals(b.get("sent_by"))||s.actor().id().equals(b.get("closure_requested_by"))||Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_returns WHERE batch_id=? AND received_by=?)",Boolean.class,id,s.actor().id())))throw ApiException.conflict("送洗人、收货人及结案申请人不能自行批准短缺结案，请其他店长/HQ独立复核");
            db.update("UPDATE linen_batches SET status='SHORTAGE_CLOSED',closed_by=?,closed_at=now(),closure_approval_note=?,version=version+1 WHERE id=?",s.actor().id(),input.note().trim(),id);
            journal.record(s,id,"LINEN_SHORTAGE_CLOSED",Map.of("shortage",b.get("closure_quantity"),"acceptedQuantity",b.get("accepted_quantity"),"heldQuantity",b.get("held_quantity"),"note",input.note().trim(),"version",input.version()+1,"doesNotWriteOffAssetsOrSettleClaim",true));return result(id,input.version()+1,"SHORTAGE_CLOSED");
        });
    }
    private Access.Scope scope(UUID p){var s=access.scope(p);if(!s.manager()&&!s.stock())throw ApiException.forbidden();return s;}
    private Access.Scope live(UUID p){var s=scope(p);access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());return scope(p);}
    private Map<String,Object> locked(Access.Scope s,UUID id,int version){var b=access.one("SELECT * FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);version(b,version);return b;}
    private void version(Map<String,Object> b,int v){if(((Number)b.get("version")).intValue()!=v)throw ApiException.conflict("布草批次或规格已变化，请刷新后核对");}
    private void state(Map<String,Object> b,Set<String> allowed){if(!allowed.contains(b.get("status")))throw ApiException.conflict("当前批次不允许此操作；短缺复核期间请先退回继续跟进，已结案不可重写");}
    private String canonical(String text){return Normalizer.normalize(text,Normalizer.Form.NFKC).strip().replaceAll("\\s+"," ").toUpperCase(Locale.ROOT);}
    private String encode(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
    private String select(){return "SELECT b.*,(SELECT count(*) FROM linen_serial_shortages sh WHERE sh.batch_id=b.id AND sh.source_kind='DISPATCH' AND sh.status IN ('APPROVED','FOUND')) AS shortage_closed_serial_quantity,(SELECT count(*) FROM linen_serial_shortages sh WHERE sh.batch_id=b.id AND sh.source_kind='REWASH' AND sh.status IN ('APPROVED','FOUND')) AS rewash_shortage_closed_serial_quantity,(SELECT count(*) FROM linen_serial_shortages sh WHERE sh.batch_id=b.id AND sh.status='FOUND') AS shortage_found_serial_quantity,(SELECT count(*) FROM linen_found_acceptances fa WHERE fa.batch_id=b.id AND fa.status='APPROVED' AND fa.outcome='RESTORE') AS found_restored_serial_quantity,(SELECT count(*) FROM linen_found_rewashes fr WHERE fr.batch_id=b.id AND fr.status='OUT') AS found_rewash_outstanding_quantity,(SELECT count(*) FROM linen_found_disposals fd WHERE fd.batch_id=b.id AND fd.status='DISPOSED') AS found_disposed_quantity,b.spec_snapshot::text AS specification,b.expected_date::text AS expected_day,(b.sent_quantity-b.accepted_quantity-b.held_quantity) AS outstanding_quantity,COALESCE((SELECT sum(q.quantity) FROM linen_quality_releases q WHERE q.batch_id=b.id AND q.status='APPROVED'),0)+COALESCE((SELECT sum(r.accepted_quantity) FROM linen_rewashes r WHERE r.batch_id=b.id),0) AS quality_recovered_quantity,COALESCE((SELECT sum(r.quantity-r.accepted_quantity-r.held_quantity) FROM linen_rewashes r WHERE r.batch_id=b.id),0) AS in_rewash_quantity,COALESCE((SELECT sum(d.quantity) FROM linen_disposals d WHERE d.batch_id=b.id AND d.status='DISPOSED'),0) AS disposed_quantity,COALESCE((SELECT sum(d.quantity) FROM linen_disposals d WHERE d.batch_id=b.id AND d.status='APPROVED'),0) AS pending_disposal_quantity,u.display_name AS sender_name,c.display_name AS closer_name,q.display_name AS closure_requester_name FROM linen_batches b JOIN app_users u ON u.id=b.sent_by LEFT JOIN app_users c ON c.id=b.closed_by LEFT JOIN app_users q ON q.id=b.closure_requested_by";}
}
