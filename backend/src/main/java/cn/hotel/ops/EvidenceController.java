package cn.hotel.ops;

import java.awt.Color;
import java.awt.image.BufferedImage;
import java.io.*;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import javax.imageio.ImageIO;
import javax.imageio.ImageReader;
import javax.imageio.stream.ImageInputStream;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

@RestController
class EvidenceController {
    private final JdbcTemplate db;private final Access access;private final TaskService tasks;private final Journal journal;private final Path root;
    EvidenceController(JdbcTemplate db,Access access,TaskService tasks,Journal journal,@Value("${ops.storage}")String storage){this.db=db;this.access=access;this.tasks=tasks;this.journal=journal;this.root=Path.of(storage).toAbsolutePath().normalize();}
    @GetMapping("/api/properties/{propertyId}/tasks/{id}/evidence") List<Map<String,Object>> list(@PathVariable UUID propertyId,@PathVariable UUID id){
        var s=access.scope(propertyId);tasks.detail(propertyId,id);
        return db.queryForList("SELECT id,size_bytes,created_at FROM media_assets WHERE tenant_id=? AND property_id=? AND task_id=? ORDER BY created_at",s.actor().tenantId(),propertyId,id);
    }
    @PostMapping(value="/api/properties/{propertyId}/tasks/{id}/evidence",consumes=MediaType.MULTIPART_FORM_DATA_VALUE)
    @Transactional Map<String,Object> upload(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestPart("file")MultipartFile file) throws Exception {
        var s=access.scope(propertyId);
        access.one("SELECT id FROM tasks WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
        var task=tasks.detail(propertyId,id);
        if(Set.of("CLOSED","CANCELLED").contains(task.get("status")))throw ApiException.conflict("已结束任务不能追加现场证据");
        if(file.isEmpty()||file.getSize()>8*1024*1024)throw ApiException.invalid("照片应大于0且不超过8MB");
        if(db.queryForObject("SELECT count(*) FROM media_assets WHERE tenant_id=? AND property_id=? AND task_id=?",Long.class,s.actor().tenantId(),propertyId,id)>=12)throw ApiException.invalid("每个任务最多保存12张证据照片");
        BufferedImage decoded;
        try(InputStream input=file.getInputStream();ImageInputStream stream=ImageIO.createImageInputStream(input)){
            var readers=ImageIO.getImageReaders(stream);if(!readers.hasNext())throw ApiException.invalid("仅接受真实JPEG或PNG照片");
            ImageReader reader=readers.next();
            try{
                String format=reader.getFormatName();if(!Set.of("JPEG","PNG").contains(format.toUpperCase(Locale.ROOT)))throw ApiException.invalid("仅接受JPEG或PNG照片");
                reader.setInput(stream,true,true);
                long pixels=(long)reader.getWidth(0)*reader.getHeight(0);if(pixels>24_000_000||pixels<100)throw ApiException.invalid("照片像素范围不支持");
                decoded=reader.read(0);
            }finally{reader.dispose();}
        } catch(ApiException e){throw e;}catch(IOException|IllegalArgumentException e){throw ApiException.invalid("照片损坏或无法解码");}
        BufferedImage sanitized=new BufferedImage(decoded.getWidth(),decoded.getHeight(),BufferedImage.TYPE_INT_RGB);
        var graphics=sanitized.createGraphics();graphics.setColor(Color.WHITE);graphics.fillRect(0,0,sanitized.getWidth(),sanitized.getHeight());graphics.drawImage(decoded,0,0,null);graphics.dispose();
        // Only a re-encoded derivative is stored; client filenames, metadata and EXIF are discarded.
        ByteArrayOutputStream buffer=new ByteArrayOutputStream();ImageIO.write(sanitized,"jpg",buffer);byte[] bytes=buffer.toByteArray();
        UUID mediaId=UUID.randomUUID();String key=s.actor().tenantId()+"/"+propertyId+"/"+mediaId+".jpg";
        Path path=root.resolve(key).normalize();if(!path.startsWith(root))throw new IllegalStateException("Invalid storage path");
        Files.createDirectories(path.getParent());Files.write(path,bytes,StandardOpenOption.CREATE_NEW);
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization(){@Override public void afterCompletion(int status){if(status!=STATUS_COMMITTED)try{Files.deleteIfExists(path);}catch(IOException ignored){}}});
        String hash=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        db.update("INSERT INTO media_assets(id,tenant_id,property_id,task_id,uploaded_by,storage_key,size_bytes,content_type,sha256) VALUES(?,?,?,?,?,?,?,'image/jpeg',?)",mediaId,s.actor().tenantId(),propertyId,id,s.actor().id(),key,bytes.length,hash);
        journal.record(s,id,"EVIDENCE_UPLOADED",Map.of("mediaId",mediaId,"bytes",bytes.length));
        return Map.of("id",mediaId,"aiStatus","NOT_CONFIGURED","message","照片已作为人工复核证据保存，尚未调用AI识别");
    }
    @GetMapping("/api/properties/{propertyId}/media/{id}") ResponseEntity<byte[]> read(@PathVariable UUID propertyId,@PathVariable UUID id) throws IOException {
        var s=access.scope(propertyId);var media=access.one("SELECT storage_key,task_id FROM media_assets WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);
        tasks.detail(propertyId,(UUID)media.get("task_id"));Path path=root.resolve(media.get("storage_key").toString()).normalize();
        if(!path.startsWith(root)||!Files.isRegularFile(path))throw ApiException.missing();
        return ResponseEntity.ok().contentType(MediaType.IMAGE_JPEG).cacheControl(CacheControl.noStore()).header("Content-Disposition","inline; filename=\"evidence.jpg\"").body(Files.readAllBytes(path));
    }
}
