package cn.hotel.ops;

import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.web.bind.annotation.*;

@RestController
class CoreController {
    private final JdbcTemplate db;private final Access access;private final Environment env;private final ObjectMapper json;private final SummaryAiGateway summaryAi;
    CoreController(JdbcTemplate db,Access access,Environment env,ObjectMapper json,SummaryAiGateway summaryAi) {this.db=db;this.access=access;this.env=env;this.json=json;this.summaryAi=summaryAi;}
    @GetMapping("/api/health") Map<String,Object> health() {
        db.queryForObject("SELECT 1",Integer.class);return Map.of("status","UP","version","0.1.0");
    }
    @GetMapping("/api/auth/csrf") Map<String,String> csrf(CsrfToken token) {
        return Map.of("token",token.getToken(),"header",token.getHeaderName());
    }
    @GetMapping("/api/auth/me") Map<String,Object> me() {
        var a=access.actor();
        boolean admin=access.tenantAdmin(a);
        var properties=db.queryForList("SELECT p.id,p.name,p.code,p.room_count,m.role_code,EXISTS(SELECT 1 FROM cleaning_reception_permissions cr WHERE cr.tenant_id=m.tenant_id AND cr.property_id=m.property_id AND cr.user_id=m.user_id AND cr.enabled AND (cr.valid_until IS NULL OR cr.valid_until>now())) AS cleaning_reception FROM properties p JOIN memberships m ON m.property_id=p.id AND m.tenant_id=p.tenant_id WHERE m.user_id=? AND m.tenant_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) ORDER BY p.code",a.id(),a.tenantId());
        if(admin)properties.addAll(db.queryForList("SELECT p.id,p.name,p.code,p.room_count,'ADMINISTRATION' AS role_code FROM properties p WHERE p.tenant_id=? AND NOT EXISTS(SELECT 1 FROM memberships m WHERE m.tenant_id=p.tenant_id AND m.property_id=p.id AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now())) ORDER BY p.code",a.tenantId(),a.id()));
        return Map.of("id",a.id(),"tenantId",a.tenantId(),"name",a.displayName(),"username",a.username(),"development",env.matchesProfiles("dev"),"tenantAdmin",access.tenantAdmin(a),"passwordChangeRequired",db.queryForObject("SELECT password_change_required FROM app_users WHERE id=?",Boolean.class,a.id()),
            "properties",properties);
    }
    @GetMapping("/api/properties/{propertyId}/reference") Map<String,Object> reference(@PathVariable UUID propertyId) {
        var s=access.scope(propertyId);
        return Map.of("locations",db.queryForList("SELECT id,name,kind FROM locations WHERE tenant_id=? AND property_id=? AND enabled ORDER BY name",s.actor().tenantId(),propertyId),
            "people", s.manager()?db.queryForList("SELECT u.id,u.display_name,m.role_code FROM app_users u JOIN memberships m ON m.user_id=u.id AND m.tenant_id=u.tenant_id WHERE m.property_id=? AND m.tenant_id=? AND u.enabled AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) ORDER BY u.display_name",propertyId,s.actor().tenantId()):List.of());
    }
    @GetMapping("/api/capabilities") Map<String,Object> capabilities() {
        access.actor();
        return Map.of("ai",Map.of("configured",false,"reason","照片、语音和知识问答尚未交付；巡视摘要能力单列"),
            "patrolSummary",Map.of("configured",summaryAi.configured(),"ruleBasedAvailable",true,"reason","模型仅辅助选取原来源，规则草稿和人工核对始终可用；未通过现场效果验收"),
            "pms",Map.of("configured",false,"reason","等待酒店PMS正式授权与接口验证"),
            "notifications",Map.of("configured",false,"reason","站内通知已接入；企业微信、短信等外部消息尚未配置"),
            "localInbox",Map.of("configured",true,"reason","仅表示站内可查看；已读、知悉和接单分别记录"),
            "photoInspection",Map.of("configured",false,"reason","待完成供应商接入、照片采样和逐类评测；人工检查可用"));
    }
    @GetMapping("/api/properties/{propertyId}/audit") List<Map<String,Object>> audit(@PathVariable UUID propertyId) {
        var s=access.scope(propertyId);s.requireManager();
        var rows=db.queryForList("SELECT a.id,a.action,a.object_id,a.details::text AS details,(EXISTS(SELECT 1 FROM linen_serial_quality_releases sq WHERE sq.release_id=a.object_id) OR EXISTS(SELECT 1 FROM linen_rewashes rw WHERE rw.id=a.object_id AND rw.identification_mode='SERIALIZED') OR EXISTS(SELECT 1 FROM linen_serial_disposals sd WHERE sd.disposal_id=a.object_id) OR EXISTS(SELECT 1 FROM linen_serial_shortages sh WHERE sh.id=a.object_id) OR EXISTS(SELECT 1 FROM linen_found_acceptances fa WHERE fa.id=a.object_id) OR EXISTS(SELECT 1 FROM linen_found_rewashes fr WHERE fr.id=a.object_id) OR EXISTS(SELECT 1 FROM linen_found_disposals fd WHERE fd.id=a.object_id)) AS serial_quality,a.created_at,COALESCE(u.display_name,'系统') AS actor FROM audit_events a LEFT JOIN app_users u ON u.id=a.actor_id WHERE a.tenant_id=? AND a.property_id=? ORDER BY a.created_at DESC LIMIT 100",s.actor().tenantId(),propertyId);
        redact(s,rows);return rows;
    }
    void redact(Access.Scope s,List<Map<String,Object>> rows){
        for(var row:rows) {
            boolean serialQuality=Boolean.TRUE.equals(row.remove("serial_quality"));
            if(!s.catalogAdmin()&&(row.get("action").toString().startsWith("GROUP_REFERENCE_PRICE_")||row.get("action").toString().startsWith("COMPARISON_SCOPE_")||row.get("action").toString().startsWith("COMPARISON_ARCHIVE_")))row.put("details",Map.of("redacted",true,"message","集团价格依据仅店长/HQ可见"));
            else if(!s.stock()&&(serialQuality||row.get("action").toString().startsWith("LINEN_ASSET_")||row.get("action").toString().startsWith("LINEN_IDENTITY_REVIEW_")||row.get("action").toString().startsWith("LINEN_REVIEW_PHOTO_")||row.get("action").toString().startsWith("LINEN_QUALITY_REVERSAL_")||row.get("action").toString().equals("LINEN_QUALITY_RELEASE_REVERSED")||row.get("action").toString().startsWith("LINEN_RECOGNITION_")))row.put("details",Map.of("redacted",true,"message","单件资产与NFC绑定记录仅库存/店长/HQ可见"));
            else if(!s.stock()&&(row.get("action").toString().startsWith("CONSUMPTION_REVIEW_")||row.get("action").toString().startsWith("ITEM_")||row.get("action").toString().startsWith("PURCHASE_")||row.get("action").toString().startsWith("LINEN_BILL_")||row.get("action").toString().startsWith("LINEN_CHARGE_")))row.put("details",Map.of("redacted",true,"message","该记录含物料或账务受限信息，当前岗位不可见"));
            else try{row.put("details",json.readValue(row.get("details").toString(),Map.class));}catch(Exception e){throw new IllegalStateException(e);}
        }
    }
    @GetMapping("/api/properties/{propertyId}/audit-records")
    @org.springframework.transaction.annotation.Transactional(readOnly=true,isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    Map<String,Object> auditPage(@PathVariable UUID propertyId,@RequestParam(defaultValue="")String search,@RequestParam(defaultValue="0")int page,@RequestParam(required=false)java.time.LocalDate start,@RequestParam(required=false)java.time.LocalDate end){
        var s=access.scope(propertyId);s.requireManager();HistoryQueryController.validate(page,search);
        if(start!=null&&(start.getYear()<1970||start.getYear()>2200)||end!=null&&(end.getYear()<1970||end.getYear()>2200)||start!=null&&end!=null&&end.isBefore(start))throw ApiException.invalid("请核对日期范围");
        var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId));String where=" WHERE a.tenant_id=? AND a.property_id=?";
        if(!search.isBlank()){where+=" AND position(lower(?) in lower(a.action||' '||a.object_id::text||' '||COALESCE(u.display_name,'系统')))>0";args.add(search.trim());}
        var zone=java.time.ZoneId.of("Asia/Shanghai");
        if(start!=null){where+=" AND a.created_at>=?";args.add(java.sql.Timestamp.from(start.atStartOfDay(zone).toInstant()));}
        if(end!=null){where+=" AND a.created_at<?";args.add(java.sql.Timestamp.from(end.plusDays(1).atStartOfDay(zone).toInstant()));}
        long total=db.queryForObject("SELECT count(*) FROM audit_events a LEFT JOIN app_users u ON u.id=a.actor_id"+where,Long.class,args.toArray());args.add(page*20);
        var rows=db.queryForList("SELECT a.id,a.action,a.object_id,a.details::text AS details,(EXISTS(SELECT 1 FROM linen_serial_quality_releases sq WHERE sq.release_id=a.object_id) OR EXISTS(SELECT 1 FROM linen_rewashes rw WHERE rw.id=a.object_id AND rw.identification_mode='SERIALIZED') OR EXISTS(SELECT 1 FROM linen_serial_disposals sd WHERE sd.disposal_id=a.object_id) OR EXISTS(SELECT 1 FROM linen_serial_shortages sh WHERE sh.id=a.object_id) OR EXISTS(SELECT 1 FROM linen_found_acceptances fa WHERE fa.id=a.object_id) OR EXISTS(SELECT 1 FROM linen_found_rewashes fr WHERE fr.id=a.object_id) OR EXISTS(SELECT 1 FROM linen_found_disposals fd WHERE fd.id=a.object_id)) AS serial_quality,a.created_at,COALESCE(u.display_name,'系统') AS actor FROM audit_events a LEFT JOIN app_users u ON u.id=a.actor_id"+where+" ORDER BY a.created_at DESC,a.id DESC LIMIT 20 OFFSET ?",args.toArray());
        redact(s,rows);return HistoryQueryController.result(rows,total,page);
    }
}
