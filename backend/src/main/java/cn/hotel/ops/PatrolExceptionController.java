package cn.hotel.ops;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/properties/{propertyId}/patrol-exceptions")
class PatrolExceptionController {
    private final PatrolWorkflow patrol;private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final PhotoEvidenceStorage storage;
    PatrolExceptionController(PatrolWorkflow patrol,Access access,JdbcTemplate db,Idempotency idem,Journal journal,PhotoEvidenceStorage storage){this.patrol=patrol;this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.storage=storage;}
    record Draft(@NotNull UUID itemId,@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer itemVersion,@NotBlank String kind,@NotBlank @Size(max=2000) String reason,@NotBlank @Size(max=200) String reference,@NotBlank @Size(max=2000) String evidence,@NotBlank @Size(max=2000) String followUp,@NotNull @Size(max=2000) String noPhotoReason){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotBlank @Size(max=2000) String note,@Size(max=64) String manifestSha256){}
    record PhotoNote(@NotBlank @Size(max=2000) String note){}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam UUID itemId,@RequestParam(defaultValue="0") int page){
        var s=patrol.scope(propertyId);patrol.item(s,itemId,false);if(page<0||page>10000)throw ApiException.invalid("请使用有效页码");
        var rows=db.queryForList("SELECT e.*,u.display_name AS reporter_name,a.display_name AS decider_name FROM patrol_exceptions e JOIN app_users u ON u.id=e.requested_by LEFT JOIN app_users a ON a.id=e.decided_by WHERE e.tenant_id=? AND e.property_id=? AND e.item_id=? ORDER BY e.created_at DESC,e.id DESC LIMIT 10 OFFSET ?",s.actor().tenantId(),propertyId,itemId,page*10);
        for(var e:rows){e.put("source_snapshot",patrol.read(e.get("source_snapshot").toString()));e.put("photos",photos((UUID)e.get("id")));e.put("manifestSha256",hash(manifest((UUID)e.get("id"))));e.put("sourceCurrent",current(s,e,false));e.put("inspected",patrol.hasInspection(itemId));}
        return Map.of("records",rows,"total",db.queryForObject("SELECT count(*) FROM patrol_exceptions WHERE item_id=?",Long.class,itemId),"pageSize",10,"page",page);
    }
    @PostMapping @Transactional Map<String,Object> create(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Draft r){
        var s=patrol.scope(propertyId);patrol.item(s,r.itemId(),false);if(!Set.of("BLOCKED","NOT_APPLICABLE").contains(r.kind()))throw ApiException.invalid("请选择暂时无法检查或认为标准不适用");
        return idem.execute(s,"PATROL_EXCEPTION_CREATE",key,r,()->{
            var x=patrol.item(s,r.itemId(),true);var p=patrol.plan(s,(UUID)x.get("plan_id"),false);
            if(!s.actor().id().equals(x.get("assignee_id")))throw ApiException.forbidden();
            if(((Number)x.get("version")).intValue()!=r.itemVersion()||!"APPROVED".equals(p.get("status"))||patrol.hasInspection(r.itemId())||((java.sql.Timestamp)p.get("starts_at")).toInstant().isAfter(Instant.now()))throw ApiException.conflict("仅当前已开始且未查的有效安排可报告异常");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM patrol_exceptions WHERE item_id=? AND item_version=? AND status IN ('DRAFT','REVIEW'))",Boolean.class,r.itemId(),r.itemVersion())))throw ApiException.conflict("当前点位已有待提交或待核实异常，请先处理原报告");
            UUID id=UUID.randomUUID();var snapshot=new LinkedHashMap<String,Object>();snapshot.put("planId",p.get("id"));snapshot.put("planTitle",p.get("title"));snapshot.put("dueAt",((java.sql.Timestamp)p.get("due_at")).toInstant().toString());snapshot.put("itemId",r.itemId());snapshot.put("itemVersion",r.itemVersion());snapshot.put("location",patrol.read(x.get("location_snapshot").toString()));snapshot.put("assigneeId",x.get("assignee_id"));snapshot.put("template",patrol.read(p.get("template_snapshot").toString()));
            db.update("INSERT INTO patrol_exceptions(id,tenant_id,property_id,item_id,item_version,requested_by,kind,reason,reference,evidence,follow_up,no_photo_reason,source_snapshot) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?::jsonb)",id,s.actor().tenantId(),propertyId,r.itemId(),r.itemVersion(),s.actor().id(),r.kind(),r.reason().trim(),r.reference().trim(),r.evidence().trim(),r.followUp().trim(),r.noPhotoReason().trim(),patrol.write(snapshot));
            journal.record(s,id,"PATROL_EXCEPTION_CREATED",Map.of("itemId",r.itemId(),"kind",r.kind(),"doesNotCompleteInspection",true));return Map.of("id",id,"version",0);
        });
    }
    @PostMapping("/{id}/submit") @Transactional Map<String,Object> submit(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Decision r){
        var s=patrol.scope(propertyId);var first=owner(s,id,false);if(!s.actor().id().equals(first.get("requested_by")))throw ApiException.forbidden();
        return idem.execute(s,"PATROL_EXCEPTION_SUBMIT_"+id,key,r,()->{
            var e=owner(s,id,true);version(e,r.version());if(!"DRAFT".equals(e.get("status"))||!current(s,e,false))throw ApiException.conflict("原报告已提交或安排变化，请核对当前巡视");
            String content=manifest(id);if(!hash(content).equals(r.manifestSha256()))throw ApiException.conflict("照片清单已变化，请刷新核对后提交");
            if("[]".equals(content)&&e.get("no_photo_reason").toString().isBlank())throw ApiException.conflict("请上传必要凭证照片；不能拍照时须另建报告说明原因和替代核实依据");verifyFiles(id);
            db.update("UPDATE patrol_exceptions SET status='REVIEW',version=version+1,submitted_at=now(),photo_manifest=?,evidence_sha256=? WHERE id=?",content,hash(content),id);
            journal.record(s,id,"PATROL_EXCEPTION_SUBMITTED",Map.of("itemId",e.get("item_id"),"manifestSha256",hash(content),"note",r.note().trim()));return Map.of("id",id,"version",r.version()+1,"status","REVIEW");
        });
    }
    @PostMapping("/{id}/{action}") @Transactional Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Decision r){
        var s=patrol.scope(propertyId);var first=owner(s,id,false);boolean withdraw="withdraw".equals(action);
        if(!Set.of("confirm","return","withdraw").contains(action))throw ApiException.invalid("未知异常处理动作");
        if(withdraw){if(!s.actor().id().equals(first.get("requested_by")))throw ApiException.forbidden();}else{s.requireCatalogAdmin();if(s.actor().id().equals(first.get("requested_by")))throw ApiException.conflict("须由另一店长或总部人员独立核实");}
        return idem.execute(s,"PATROL_EXCEPTION_"+action+"_"+id,key,r,()->{
            var e=owner(s,id,true);version(e,r.version());if(!(withdraw?Set.of("DRAFT","REVIEW"):Set.of("REVIEW")).contains(e.get("status")))throw ApiException.conflict("原异常已决定，请保留历史并另行报告");
            if(!withdraw){var x=patrol.item(s,(UUID)e.get("item_id"),false);if(s.actor().id().equals(x.get("assignee_id")))throw ApiException.conflict("当前巡视执行人不能独立核实原因");}
            if("confirm".equals(action)){
                if(!current(s,e,false))throw ApiException.conflict("已改派、取消或补查，不能确认旧安排的异常；请退回原报告");
                if(!Objects.equals(e.get("evidence_sha256"),r.manifestSha256()))throw ApiException.conflict("请核对原提交的完整证据清单后确认");verifyFiles(id);
            }
            String state=withdraw?"WITHDRAWN":"confirm".equals(action)?"CONFIRMED":"RETURNED";
            db.update("UPDATE patrol_exceptions SET status=?,version=version+1,decided_by=?,decided_at=now(),decision_note=? WHERE id=?",state,s.actor().id(),r.note().trim(),id);
            journal.record(s,id,"PATROL_EXCEPTION_"+state,Map.of("itemId",e.get("item_id"),"note",r.note().trim(),"doesNotCompleteInspection",true));return Map.of("id",id,"version",r.version()+1,"status",state,"completed",false);
        });
    }
    @PostMapping(value="/{id}/photos",consumes=MediaType.MULTIPART_FORM_DATA_VALUE) @Transactional Map<String,Object> upload(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestPart("metadata") PhotoNote note,@RequestPart("file") MultipartFile file)throws IOException{
        var s=patrol.scope(propertyId);var first=owner(s,id,false);if(!s.actor().id().equals(first.get("requested_by")))throw ApiException.forbidden();if(file.isEmpty()||file.getSize()>8*1024*1024)throw ApiException.invalid("照片应大于0且不超过8MB");byte[] raw=file.getBytes();
        return idem.execute(s,"PATROL_EXCEPTION_PHOTO_"+id,key,Map.of("note",note.note(),"fileHash",PhotoEvidenceStorage.hash(raw)),()->{
            var e=owner(s,id,true);if(!"DRAFT".equals(e.get("status"))||!current(s,e,false))throw ApiException.conflict("仅当前安排的异常草稿可补充照片");
            if(db.queryForObject("SELECT count(*) FROM patrol_exception_photos WHERE exception_id=?",Integer.class,id)>=6)throw ApiException.invalid("每份异常最多保存6张必要照片");
            var photo=storage.sanitize(raw);if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM patrol_exception_photos WHERE exception_id=? AND sha256=?)",Boolean.class,id,photo.hash())))throw ApiException.conflict("该照片已保存在本报告中");
            UUID photoId=UUID.randomUUID();String storageKey=storage.save(s.actor().tenantId(),propertyId,photoId,photo,"patrol");db.update("INSERT INTO patrol_exception_photos(id,tenant_id,property_id,exception_id,uploaded_by,note,storage_key,size_bytes,sha256) VALUES(?,?,?,?,?,?,?,?,?)",photoId,s.actor().tenantId(),propertyId,id,s.actor().id(),note.note().trim(),storageKey,photo.bytes().length,photo.hash());journal.record(s,id,"PATROL_EXCEPTION_PHOTO_UPLOADED",Map.of("photoId",photoId,"sha256",photo.hash(),"note",note.note().trim()));return Map.of("id",photoId,"sha256",photo.hash());
        });
    }
    @GetMapping("/{id}/photos/{photoId}") ResponseEntity<byte[]> photo(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable UUID photoId){
        var s=patrol.scope(propertyId);owner(s,id,false);var p=access.one("SELECT * FROM patrol_exception_photos WHERE tenant_id=? AND property_id=? AND exception_id=? AND id=?",s.actor().tenantId(),propertyId,id,photoId);
        return ResponseEntity.ok().contentType(MediaType.IMAGE_JPEG).cacheControl(CacheControl.noStore()).header("X-Content-Type-Options","nosniff").body(storage.read(p.get("storage_key").toString(),p.get("sha256").toString(),((Number)p.get("size_bytes")).longValue()));
    }
    private Map<String,Object> owner(Access.Scope s,UUID id,boolean lock){var e=access.one("SELECT * FROM patrol_exceptions WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);if(lock){patrol.item(s,(UUID)e.get("item_id"),true);e=access.one("SELECT * FROM patrol_exceptions WHERE id=? FOR UPDATE",id);}return e;}
    private boolean current(Access.Scope s,Map<String,Object> e,boolean lock){var x=patrol.item(s,(UUID)e.get("item_id"),lock);var p=patrol.plan(s,(UUID)x.get("plan_id"),false);return "APPROVED".equals(p.get("status"))&&Objects.equals(x.get("version"),e.get("item_version"))&&Objects.equals(x.get("assignee_id"),e.get("requested_by"))&&!patrol.hasInspection((UUID)e.get("item_id"));}
    private List<Map<String,Object>> photos(UUID id){return db.queryForList("SELECT id,uploaded_by,note,size_bytes,sha256,created_at FROM patrol_exception_photos WHERE exception_id=? ORDER BY id",id);}
    private String manifest(UUID id){return db.queryForObject("SELECT patrol_exception_photo_manifest(?)",String.class,id);}
    private String hash(String content){return PhotoEvidenceStorage.hash(content.getBytes(StandardCharsets.UTF_8));}
    private void verifyFiles(UUID id){for(var p:db.queryForList("SELECT storage_key,sha256,size_bytes FROM patrol_exception_photos WHERE exception_id=?",id))storage.read(p.get("storage_key").toString(),p.get("sha256").toString(),((Number)p.get("size_bytes")).longValue());}
    private void version(Map<String,Object> e,int version){if(((Number)e.get("version")).intValue()!=version)throw ApiException.conflict("原报告已变化，请刷新");}
}
