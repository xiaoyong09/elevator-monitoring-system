package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/reports/linen/snapshots")
class SnapshotReviewExportController {
    private final Access access;
    private final SnapshotAccess snapshots;
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final Journal journal;

    SnapshotReviewExportController(Access access, SnapshotAccess snapshots, JdbcTemplate db, ObjectMapper json, Journal journal) {
        this.access=access; this.snapshots=snapshots; this.db=db; this.json=json; this.journal=journal;
    }

    // One immutable certificate per terminal review. Retries return its exact saved bytes.
    // Authorization and download audit are repeated on every request, including retries.
    @PostMapping("/{id}/reviews/{reviewId}/export")
    @Transactional
    ResponseEntity<byte[]> export(@PathVariable UUID id, @PathVariable UUID reviewId,
                                  @RequestParam(defaultValue="json") String format) {
        if(!Set.of("json","html").contains(format)) throw ApiException.invalid("凭单仅支持JSON或可打印HTML");
        snapshots.serialized(id);
        var snapshot=snapshots.record(id,true,false);
        var review=access.one("SELECT v.*,u.display_name AS reviewer_name,a.display_name AS requester_name,d.display_name AS decider_name FROM linen_snapshot_reviews v JOIN app_users u ON u.id=v.reviewer_id JOIN app_users a ON a.id=v.requested_by LEFT JOIN app_users d ON d.id=v.decided_by WHERE v.snapshot_id=? AND v.id=? FOR SHARE OF v",id,reviewId);
        if("REVIEW".equals(review.get("status"))) throw ApiException.conflict("待处理复核没有最终结论，请处理后再导出凭单");
        var existing=db.queryForList("SELECT * FROM linen_snapshot_review_exports WHERE snapshot_id=? AND review_id=?",id,reviewId);
        Map<String,Object> certificate;
        if(existing.isEmpty()) {
            UUID certificateId=UUID.randomUUID();
            var content=content(certificateId,snapshot,review);
            String payload=encode(content),html=html(content,payload),payloadHash=hash(payload),htmlHash=hash(html);
            db.update("INSERT INTO linen_snapshot_review_exports(id,tenant_id,snapshot_id,review_id,generated_by,payload,payload_sha256,html_content,html_sha256) VALUES(?,?,?,?,?,?,?,?,?)",
                certificateId,access.actor().tenantId(),id,reviewId,access.actor().id(),payload,payloadHash,html,htmlHash);
            snapshots.audit(id,certificateId,"LINEN_REVIEW_CERTIFICATE_CREATED",Map.of("snapshotId",id,"reviewId",reviewId,"status",review.get("status"),"payloadSha256",payloadHash,"htmlSha256",htmlHash),journal);
            certificate=access.one("SELECT * FROM linen_snapshot_review_exports WHERE id=?",certificateId);
        } else certificate=existing.getFirst();
        String hash=certificate.get(format.equals("html")?"html_sha256":"payload_sha256").toString();
        snapshots.audit(id,(UUID)certificate.get("id"),"LINEN_REVIEW_CERTIFICATE_DOWNLOADED",
            Map.of("snapshotId",id,"reviewId",reviewId,"format",format,"contentSha256",hash),journal);
        return ResponseEntity.ok()
            .contentType(format.equals("html")?new MediaType("text","html",StandardCharsets.UTF_8):MediaType.APPLICATION_JSON)
            .cacheControl(CacheControl.noStore())
            .header("Content-Disposition","attachment; filename=\"linen-review-"+certificate.get("id")+"."+format+"\"")
            .header("X-Content-SHA256",hash)
            .header("X-Certificate-Id",certificate.get("id").toString())
            .header("X-Content-Type-Options","nosniff")
            .header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; sandbox")
            .body(certificate.get(format.equals("html")?"html_content":"payload").toString().getBytes(StandardCharsets.UTF_8));
    }

    private Map<String,Object> content(UUID certificateId,Map<String,Object> s,Map<String,Object> r) {
        var c=new LinkedHashMap<String,Object>();
        c.put("certificateVersion","linen-review-certificate-v1"); c.put("certificateId",certificateId);
        c.put("generatedAt",Instant.now().toString()); c.put("generatedBy",access.actor().id());
        c.put("nameBasis","DISPLAY_NAMES_AT_FIRST_EXPORT"); c.put("timezone","Asia/Shanghai");
        c.put("snapshotId",s.get("id")); c.put("reviewId",r.get("id"));
        c.put("status",r.get("status")); c.put("reviewVersion",r.get("version"));
        c.put("requestedBy",r.get("requested_by")); c.put("requesterName",r.get("requester_name"));
        c.put("reviewerId",r.get("reviewer_id")); c.put("reviewerName",r.get("reviewer_name"));
        c.put("requestedAt",((java.sql.Timestamp)r.get("requested_at")).toInstant().toString()); c.put("requestNote",r.get("request_note"));
        c.put("decidedBy",r.get("decided_by")); c.put("deciderName",r.get("decider_name"));
        c.put("decidedAt",((java.sql.Timestamp)r.get("decided_at")).toInstant().toString()); c.put("decisionNote",r.get("decision_note"));
        c.put("originalPayloadSha256",r.get("payload_sha256")); c.put("originalCsvSha256",r.get("csv_sha256"));
        try {
            var original=json.readTree(s.get("payload").toString());
            for(String key:List.of("snapshotVersion","metricVersion","classificationVersion","observedAt","start","end","note","properties","stateBasis","classificationBasis")) c.put(key,original.get(key));
        } catch(Exception e) { throw new IllegalStateException(e); }
        c.put("notes",List.of("凭单记录本次复核的最终状态；取消不表示已复核，未通过不表示通过。",
            "原快照文件保持不变。凭单姓名为首次导出时的显示名，身份以账号ID为准，后续下载使用相同字节。",
            "校验值用于核对内容，不是电子签名、第三方存证、实物质量认证、财务结账或付款。",
            "共享到期或撤销后不能继续下载，已下载文件无法远程收回。"));
        return c;
    }

    private String html(Map<String,Object> c,String payload) {
        String status=switch(c.get("status").toString()) { case "APPROVED"->"独立复核通过"; case "REJECTED"->"复核未通过"; default->"申请已取消（未形成复核通过结论）"; };
        var out=new StringBuilder("<!doctype html><html lang=\"zh-CN\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\"><title>布草快照复核结论凭单</title><style>body{font-family:system-ui,sans-serif;line-height:1.7;max-width:900px;margin:32px auto;padding:0 20px;color:#172b35}h1{font-size:26px}dt{font-weight:600;margin-top:14px}dd{margin-left:0;overflow-wrap:anywhere;white-space:pre-wrap}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}section{border-top:1px solid #ccd5d9;margin-top:24px}@media print{body{margin:0;max-width:none}pre{font-size:10px}}</style><h1>布草快照复核结论凭单</h1><h2>");
        out.append(escape(status)).append("</h2><p>本凭单独立于原快照。可使用浏览器打印菜单打印。</p><dl>");
        String[][] fields={{"certificateId","凭单ID"},{"generatedAt","首次导出时间（UTC）"},{"snapshotId","原快照ID"},{"reviewId","复核ID"},{"reviewVersion","结论版本"},{"reviewerName","指定复核人（首次导出显示名）"},{"reviewerId","指定复核账号ID"},{"requesterName","申请人"},{"requestedAt","申请时间"},{"requestNote","申请说明"},{"deciderName","实际处理人"},{"decidedBy","实际处理账号ID"},{"decidedAt","最终处理时间"},{"decisionNote","最终处理依据"},{"originalPayloadSha256","原JSON SHA256"},{"originalCsvSha256","原CSV SHA256"}};
        for(var f:fields) out.append("<dt>").append(f[1]).append("</dt><dd>").append(escape(Objects.toString(c.get(f[0]),""))).append("</dd>");
        out.append("</dl><section><h2>口径及完整凭单数据</h2><p>时间含时区偏移；原送洗日期采用上海日期。下列JSON含全部门店、快照版本及凭单边界说明。</p><pre>");
        try { out.append(escape(json.writerWithDefaultPrettyPrinter().writeValueAsString(json.readTree(payload)))); }
        catch(Exception e) { throw new IllegalStateException(e); }
        return out.append("</pre></section></html>").toString();
    }
    private String escape(String s) { return s.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace("\"","&quot;").replace("'","&#39;"); }
    private String encode(Object value) { try { return json.writeValueAsString(value); } catch(Exception e) { throw new IllegalStateException(e); } }
    private String hash(String value) { try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8))); } catch(Exception e) { throw new IllegalStateException(e); } }
}
