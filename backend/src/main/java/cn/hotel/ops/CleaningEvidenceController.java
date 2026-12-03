package cn.hotel.ops;

import java.io.IOException;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/properties/{propertyId}/tasks/{taskId}/cleaning/photos")
class CleaningEvidenceController {
    private final Access access;private final CleaningWorkflow workflow;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final PhotoEvidenceStorage storage;private final CleaningEvidence evidence;
    CleaningEvidenceController(Access access,CleaningWorkflow workflow,JdbcTemplate db,Idempotency idem,Journal journal,PhotoEvidenceStorage storage,CleaningEvidence evidence){this.access=access;this.workflow=workflow;this.db=db;this.idem=idem;this.journal=journal;this.storage=storage;this.evidence=evidence;}
    record Metadata(@NotNull @Min(0) Integer version,@NotNull @Min(1) Integer round,@NotBlank String mode,@NotBlank @Size(max=32) String itemKey){}
    @GetMapping List<Map<String,Object>> list(@PathVariable UUID propertyId,@PathVariable UUID taskId,@RequestParam int round,@RequestParam String mode){
        var s=access.scope(propertyId);workflow.task(s,taskId,false);
        if(round<1||!Set.of("SELF","SPOT").contains(mode))throw ApiException.invalid("请提供有效轮次及检查方式");
        return db.queryForList("SELECT p.id,p.round_number,p.mode,p.item_key,p.uploaded_by,p.created_at,p.size_bytes,p.sha256,u.display_name AS uploader_name,l.inspection_id FROM cleaning_check_photos p JOIN app_users u ON u.id=p.uploaded_by LEFT JOIN cleaning_check_photo_links l ON l.photo_id=p.id WHERE p.tenant_id=? AND p.property_id=? AND p.task_id=? AND p.round_number=? AND p.mode=? AND p.uploaded_by=? ORDER BY p.created_at,p.id",s.actor().tenantId(),propertyId,taskId,round,mode,s.actor().id());
    }
    @PostMapping(consumes=MediaType.MULTIPART_FORM_DATA_VALUE) @Transactional
    Map<String,Object> upload(@PathVariable UUID propertyId,@PathVariable UUID taskId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestPart("metadata") Metadata metadata,@RequestPart("file") MultipartFile file)throws IOException{
        var s=access.scope(propertyId);workflow.task(s,taskId,false);
        if(file.isEmpty()||file.getSize()>8*1024*1024)throw ApiException.invalid("照片应大于0且不超过8MB");byte[] raw=file.getBytes();
        return idem.execute(s,"CLEANING_PHOTO_"+taskId,key,Map.of("metadata",metadata,"fileHash",PhotoEvidenceStorage.hash(raw)),()->{
            var task=workflow.task(s,taskId,true);var job=workflow.required(s,task);String field="SELF".equals(metadata.mode())?"self":"spot";
            var template=workflow.read(job.get(field+"_template_snapshot").toString());
            workflow.validateInspection(s,task,(UUID)job.get(field+"_template_id"),((Number)template.get("version")).intValue(),(UUID)task.get("location_id"),metadata.mode(),metadata.round(),metadata.version());
            var items=(List<Map<String,Object>>)template.get("items");
            if(items.stream().noneMatch(q->metadata.itemKey().equals(q.get("key"))))throw ApiException.invalid("本轮标准中不存在此检查项");
            int count=db.queryForObject("SELECT count(*) FROM cleaning_check_photos WHERE task_id=? AND round_number=? AND mode=? AND uploaded_by=?",Integer.class,taskId,metadata.round(),metadata.mode(),s.actor().id());
            int itemCount=db.queryForObject("SELECT count(*) FROM cleaning_check_photos WHERE task_id=? AND round_number=? AND mode=? AND uploaded_by=? AND item_key=?",Integer.class,taskId,metadata.round(),metadata.mode(),s.actor().id(),metadata.itemKey());
            if(count>=12||itemCount>=3)throw ApiException.invalid("每次检查最多12张照片，每项最多3张；请只采集必要证据");
            var photo=storage.sanitize(raw);
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_check_photos WHERE task_id=? AND sha256=?)",Boolean.class,taskId,photo.hash())))throw ApiException.conflict("本作业已保存相同照片，请重新拍摄本轮现场证据");
            UUID id=UUID.randomUUID();String storageKey=storage.save(s.actor().tenantId(),propertyId,id,photo,"cleaning");
            db.update("INSERT INTO cleaning_check_photos(id,tenant_id,property_id,task_id,round_number,mode,item_key,uploaded_by,storage_key,size_bytes,sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,taskId,metadata.round(),metadata.mode(),metadata.itemKey(),s.actor().id(),storageKey,photo.bytes().length,photo.hash());
            journal.record(s,taskId,"CLEANING_ITEM_PHOTO_UPLOADED",Map.of("photoId",id,"round",metadata.round(),"mode",metadata.mode(),"itemKey",metadata.itemKey(),"sha256",photo.hash()));return Map.of("id",id,"sha256",photo.hash(),"sizeBytes",photo.bytes().length);
        });
    }
    @GetMapping("/{id}") ResponseEntity<byte[]> read(@PathVariable UUID propertyId,@PathVariable UUID taskId,@PathVariable UUID id){
        var s=access.scope(propertyId);workflow.task(s,taskId,false);
        var p=access.one("SELECT * FROM cleaning_check_photos WHERE tenant_id=? AND property_id=? AND task_id=? AND id=?",s.actor().tenantId(),propertyId,taskId,id);
        return ResponseEntity.ok().contentType(MediaType.IMAGE_JPEG).cacheControl(CacheControl.noStore()).header("X-Content-Type-Options","nosniff").header("Content-Disposition","inline; filename=\"cleaning-evidence.jpg\"").body(evidence.verifyFile(p));
    }
}
