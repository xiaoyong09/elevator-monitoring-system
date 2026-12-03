package cn.hotel.ops;

import java.io.IOException;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen/review-evidence/{kind}/{ownerId}")
class LinenReviewEvidenceController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;private final PhotoEvidenceStorage storage;private final LinenEvidenceManifest manifests;
    LinenReviewEvidenceController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,PhotoEvidenceStorage storage,LinenEvidenceManifest manifests){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.storage=storage;this.manifests=manifests;}
    record Metadata(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotBlank @Size(max=2000) String note){}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@PathVariable String kind,@PathVariable UUID ownerId){
        var s=scope(propertyId,false);String field=field(kind);var owner=owner(s,kind,ownerId,false);
        var rows=db.queryForList("SELECT p.id,p.size_bytes,p.sha256,p.note,p.created_at,p.uploaded_by,u.display_name AS uploader_name FROM linen_review_photos p JOIN app_users u ON u.id=p.uploaded_by WHERE p.tenant_id=? AND p.property_id=? AND p."+field+"=? ORDER BY p.created_at,p.id",s.actor().tenantId(),propertyId,ownerId);
        var seals=db.queryForList("SELECT id,version,status,manifest_content,manifest_sha256,photo_count,actor_id,created_at FROM linen_review_photo_seals WHERE tenant_id=? AND property_id=? AND "+field+"=? ORDER BY version",s.actor().tenantId(),propertyId,ownerId);
        return Map.of("records",rows,"seals",seals,"canUpload","REVIEW".equals(owner.get("status"))&&s.actor().id().equals(owner.get("requested_by"))&&rows.size()<12,"ownerVersion",owner.get("version"),"ownerStatus",owner.get("status"),"manifestSha256",manifests.hash(manifests.content(kind,ownerId)));
    }
    @PostMapping(consumes=MediaType.MULTIPART_FORM_DATA_VALUE) @Transactional
    Map<String,Object> upload(@PathVariable UUID propertyId,@PathVariable String kind,@PathVariable UUID ownerId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestPart("metadata") Metadata metadata,@RequestPart("file") MultipartFile file)throws IOException{
        var s=scope(propertyId,true);String field=field(kind);owner(s,kind,ownerId,false);
        if(file.isEmpty()||file.getSize()>8*1024*1024)throw ApiException.invalid("照片应大于0且不超过8MB");byte[] raw=file.getBytes();
        return idem.execute(s,"LINEN_REVIEW_PHOTO_"+kind+"_"+ownerId,key,Map.of("version",metadata.version(),"note",metadata.note(),"fileHash",PhotoEvidenceStorage.hash(raw)),()->{
            var parent=owner(s,kind,ownerId,true);if(!s.actor().id().equals(parent.get("requested_by")))throw ApiException.forbidden();
            if(!"REVIEW".equals(parent.get("status"))||((Number)parent.get("version")).intValue()!=metadata.version())throw ApiException.conflict("原核对已决定或版本变化，不能追加照片，请刷新");
            if(db.queryForObject("SELECT count(*) FROM linen_review_photos WHERE "+field+"=?",Integer.class,ownerId)>=12)throw ApiException.invalid("每份申请最多保存12张凭证照片");
            var photo=storage.sanitize(raw);if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_review_photos WHERE "+field+"=? AND sha256=?)",Boolean.class,ownerId,photo.hash())))throw ApiException.conflict("该照片已保存在本申请中，请核对原凭证");
            UUID id=UUID.randomUUID();String storageKey=storage.save(s.actor().tenantId(),propertyId,id,photo);
            db.update("INSERT INTO linen_review_photos(id,tenant_id,property_id,"+field+",uploaded_by,note,storage_key,size_bytes,content_type,sha256) VALUES(?,?,?,?,?,?,?,?,'image/jpeg',?)",id,s.actor().tenantId(),propertyId,ownerId,s.actor().id(),metadata.note().trim(),storageKey,photo.bytes().length,photo.hash());
            journal.record(s,id,"LINEN_REVIEW_PHOTO_UPLOADED",Map.of("ownerKind",kind,"ownerId",ownerId,"sha256",photo.hash(),"bytes",photo.bytes().length,"note",metadata.note().trim()));return Map.of("id",id,"sha256",photo.hash(),"contentType","image/jpeg");
        });
    }
    @GetMapping("/{id}") ResponseEntity<byte[]> read(@PathVariable UUID propertyId,@PathVariable String kind,@PathVariable UUID ownerId,@PathVariable UUID id){
        var s=scope(propertyId,false);String field=field(kind);owner(s,kind,ownerId,false);var photo=access.one("SELECT storage_key,sha256,size_bytes FROM linen_review_photos WHERE tenant_id=? AND property_id=? AND "+field+"=? AND id=?",s.actor().tenantId(),propertyId,ownerId,id);
        byte[] bytes=storage.read(photo.get("storage_key").toString(),photo.get("sha256").toString(),((Number)photo.get("size_bytes")).longValue());
        return ResponseEntity.ok().contentType(MediaType.IMAGE_JPEG).cacheControl(CacheControl.noStore()).header("X-Content-Type-Options","nosniff").header("Content-Disposition","inline; filename=\"linen-evidence.jpg\"").body(bytes);
    }
    private String field(String kind){return switch(kind){case "found-acceptances"->"found_acceptance_id";case "identity-reviews"->"identity_review_id";default->throw ApiException.invalid("未知凭证来源");};}
    private Map<String,Object> owner(Access.Scope s,String kind,UUID id,boolean lock){String table=kind.equals("found-acceptances")?"linen_found_acceptances":"linen_identity_reviews";field(kind);var row=access.one("SELECT id,batch_id,requested_by,status,version FROM "+table+" WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);if(lock){access.one("SELECT id FROM linen_batches WHERE id=? FOR UPDATE",row.get("batch_id"));row=access.one("SELECT id,requested_by,status,version FROM "+table+" WHERE id=? FOR UPDATE",id);}return row;}
    private Access.Scope scope(UUID p,boolean lock){var s=access.scope(p);s.requireStock();if(lock){access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());s=access.scope(p);s.requireStock();}return s;}
}
