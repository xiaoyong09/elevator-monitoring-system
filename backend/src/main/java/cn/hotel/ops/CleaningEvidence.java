package cn.hotel.ops;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class CleaningEvidence {
    private final JdbcTemplate db;private final Access access;private final PhotoEvidenceStorage storage;
    CleaningEvidence(JdbcTemplate db,Access access,PhotoEvidenceStorage storage){this.db=db;this.access=access;this.storage=storage;}
    void validate(Access.Scope s,UUID task,Integer round,String mode,List<Map<String,Object>> questions,List<InspectionController.Result> results){
        for(var result:results){
            var question=questions.stream().filter(q->q.get("key").equals(result.key())).findFirst().orElseThrow();
            var ids=result.photoIds()==null?List.<UUID>of():result.photoIds();
            boolean exception=Set.of("NOT_CHECKABLE","NOT_APPLICABLE").contains(Objects.toString(result.outcome(),""));
            if(!exception&&Boolean.TRUE.equals(question.get("photoRequired"))&&ids.isEmpty())throw ApiException.invalid("检查项“"+question.get("label")+"”需要本轮照片，请从清洁任务进入检查并上传");
            if(ids.isEmpty())continue;
            if(task==null)throw ApiException.invalid("逐项照片须关联本次清洁作业");
            if(new HashSet<>(ids).size()!=ids.size())throw ApiException.invalid("同一检查项的照片不能重复选择");
            for(UUID id:ids){
                var p=access.one("SELECT * FROM cleaning_check_photos WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
                if(!task.equals(p.get("task_id"))||!Objects.equals(round,p.get("round_number"))||!mode.equals(p.get("mode"))||!result.key().equals(p.get("item_key"))||!s.actor().id().equals(p.get("uploaded_by")))throw ApiException.conflict("照片必须由本次检查人上传并属于当前作业、轮次、方式和检查项");
                if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_check_photo_links WHERE photo_id=?)",Boolean.class,id)))throw ApiException.conflict("照片已关联原检查，不能再次使用");
                verifyFile(p);
            }
        }
    }
    void link(Access.Scope s,UUID inspection,List<InspectionController.Result> results){
        for(var result:results)if(result.photoIds()!=null)for(UUID photo:result.photoIds())db.update("INSERT INTO cleaning_check_photo_links(inspection_id,photo_id,tenant_id,property_id,item_key) VALUES(?,?,?,?,?)",inspection,photo,s.actor().tenantId(),s.propertyId(),result.key());
    }
    List<Map<String,Object>> photos(Access.Scope s,UUID inspection){
        return db.queryForList("SELECT p.id,p.task_id,p.round_number,p.mode,p.item_key,p.uploaded_by,p.created_at,p.size_bytes,p.sha256,u.display_name AS uploader_name FROM cleaning_check_photos p JOIN cleaning_check_photo_links l ON l.photo_id=p.id JOIN app_users u ON u.id=p.uploaded_by WHERE l.tenant_id=? AND l.property_id=? AND l.inspection_id=? ORDER BY p.created_at,p.id",s.actor().tenantId(),s.propertyId(),inspection);
    }
    void requireIntact(Access.Scope s,UUID inspection){
        for(var p:db.queryForList("SELECT p.* FROM cleaning_check_photos p JOIN cleaning_check_photo_links l ON l.photo_id=p.id WHERE l.tenant_id=? AND l.property_id=? AND l.inspection_id=?",s.actor().tenantId(),s.propertyId(),inspection))verifyFile(p);
    }
    void requireJobIntact(Access.Scope s,UUID task,int round){
        for(var i:db.queryForList("SELECT id FROM inspections WHERE tenant_id=? AND property_id=? AND cleaning_task_id=? AND cleaning_round=?",s.actor().tenantId(),s.propertyId(),task,round))requireIntact(s,(UUID)i.get("id"));
    }
    byte[] verifyFile(Map<String,Object> p){return storage.read(p.get("storage_key").toString(),p.get("sha256").toString(),((Number)p.get("size_bytes")).longValue());}
}
