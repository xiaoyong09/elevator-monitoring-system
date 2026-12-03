package cn.hotel.ops;

import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
class LinenEvidenceManifest {
    private final JdbcTemplate db;
    LinenEvidenceManifest(JdbcTemplate db){this.db=db;}
    String content(String kind,UUID owner){return db.queryForObject("SELECT linen_review_photo_manifest(?,?)",String.class,kind.equals("found-acceptances")?owner:null,kind.equals("identity-reviews")?owner:null);}
    String hash(String content){return PhotoEvidenceStorage.hash(content.getBytes(java.nio.charset.StandardCharsets.UTF_8));}
    void verify(String kind,UUID owner,String supplied){String content=content(kind,owner);if((!"[]".equals(content)||supplied!=null)&&!hash(content).equals(supplied))throw ApiException.conflict("凭证照片清单已变化或尚未核对，请刷新照片后再决定");}
}
