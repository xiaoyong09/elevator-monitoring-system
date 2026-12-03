package cn.hotel.ops;

import java.util.*;
import java.util.regex.Pattern;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen-assets")
class LinenAssetController {
    private static final Pattern UID = Pattern.compile("[A-Z0-9]{4,128}");
    private final Access access; private final JdbcTemplate db; private final Idempotency idem; private final Journal journal; private final ObjectMapper json;
    LinenAssetController(Access access, JdbcTemplate db, Idempotency idem, Journal journal, ObjectMapper json){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.json=json;}
    record Create(@NotNull UUID specId,@NotBlank @Size(max=100) String assetCode,@NotBlank @Size(max=2000) String note){}
    record Binding(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotBlank @Size(max=128) String uid,@NotBlank @Size(max=2000) String note){}
    record State(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=OperatingDenominatorController.WholeNumber.class) Integer version,@NotNull Boolean active,@NotBlank @Size(max=2000) String note){}

    @GetMapping @Transactional(readOnly=true)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(defaultValue="") String q,
                            @RequestParam(defaultValue="ALL") String status,@RequestParam(defaultValue="ALL") String binding,
                            @RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=scope(propertyId);page(offset,limit);String query=q.trim();
        if(query.length()>100||!Set.of("ALL","ACTIVE","RETIRED").contains(status)||!Set.of("ALL","BOUND","UNBOUND").contains(binding))throw ApiException.invalid("检索文字最多100字符，状态或绑定筛选无效");
        var sql=new StringBuilder("SELECT a.id,a.asset_code,a.asset_status,a.disposed_by_disposal_id,a.missing_by_shortage_id,a.restored_by_acceptance_id,a.disposed_by_found_disposal_id,a.spec_id,a.spec_snapshot::text AS spec_snapshot,a.version,a.created_at,a.note,(SELECT c.receipt_status FROM linen_batch_assets c WHERE c.tenant_id=a.tenant_id AND c.property_id=a.property_id AND c.asset_id=a.id AND c.shortage_release_id IS NULL AND (c.receipt_status='OUT' OR (c.receipt_status='HELD' AND c.quality_release_id IS NULL AND c.rewash_release_return_id IS NULL AND c.disposal_release_id IS NULL))) AS custody_status,s.code AS spec_code,s.name AS spec_name,t.id AS tag_id,t.uid,t.tag_status,t.bound_at,t.unbound_at FROM linen_assets a JOIN linen_specs s ON s.tenant_id=a.tenant_id AND s.property_id=a.property_id AND s.id=a.spec_id LEFT JOIN linen_nfc_tags t ON t.tenant_id=a.tenant_id AND t.property_id=a.property_id AND t.asset_id=a.id AND t.tag_status='BOUND' WHERE a.tenant_id=? AND a.property_id=?");
        List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),propertyId));
        if(!query.isEmpty()){
            sql.append(" AND (strpos(lower(a.asset_code),lower(?))>0 OR strpos(lower(s.code),lower(?))>0 OR strpos(lower(s.name),lower(?))>0 OR strpos(t.uid,?)>0)");
            args.add(query);args.add(query);args.add(query);String uidQuery=query.replaceAll("[\\s:-]+","").toUpperCase(Locale.ROOT);args.add(uidQuery.isEmpty()?query:uidQuery);
        }
        if(!status.equals("ALL")){sql.append(" AND a.asset_status=?");args.add(status);}
        if(binding.equals("BOUND"))sql.append(" AND t.id IS NOT NULL");
        if(binding.equals("UNBOUND"))sql.append(" AND t.id IS NULL");
        sql.append(" ORDER BY a.created_at DESC,a.id DESC LIMIT ? OFFSET ?");args.add(limit+1);args.add(offset);
        var rows=db.queryForList(sql.toString(),args.toArray());boolean more=rows.size()>limit;
        return Map.of("records",more?rows.subList(0,limit):rows,"hasMore",more,"truncated",more,"canManage",s.catalogAdmin(),"actorId",s.actor().id());
    }

    @GetMapping("/lookup") @Transactional(readOnly=true)
    Map<String,Object> lookup(@PathVariable UUID propertyId,@RequestParam String uid){
        var s=scope(propertyId);String normalized=uid(uid);var rows=db.queryForList("SELECT t.uid,t.tag_status,t.bound_at,a.id AS asset_id,a.asset_code,a.asset_status,a.disposed_by_disposal_id,a.missing_by_shortage_id,a.restored_by_acceptance_id,a.disposed_by_found_disposal_id,s.id AS spec_id,s.code AS spec_code,s.name AS spec_name,s.description FROM linen_nfc_tags t LEFT JOIN linen_assets a ON a.tenant_id=t.tenant_id AND a.property_id=t.property_id AND a.id=t.asset_id LEFT JOIN linen_specs s ON s.tenant_id=a.tenant_id AND s.property_id=a.property_id AND s.id=a.spec_id WHERE t.tenant_id=? AND t.property_id=? AND t.uid=?",s.actor().tenantId(),propertyId,normalized);if(rows.isEmpty())throw ApiException.missing();var result=new LinkedHashMap<String,Object>(rows.getFirst());result.put("uid",normalized);return result;
    }

    @PostMapping @Transactional Map<String,Object> create(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Create input){
        var s=live(propertyId);return idem.execute(s,"LINEN_ASSET_CREATE",key,input,()->{var spec=access.one("SELECT id,code,name,description,unit,enabled FROM linen_specs WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),propertyId,input.specId());if(!Boolean.TRUE.equals(spec.get("enabled")))throw ApiException.conflict("规格已停用，不能新增单件资产");String code=input.assetCode().trim();UUID id=UUID.randomUUID();var snapshot=Map.of("id",spec.get("id"),"code",spec.get("code"),"name",spec.get("name"),"description",spec.get("description"),"unit","件");db.update("INSERT INTO linen_assets(id,tenant_id,property_id,spec_id,asset_code,spec_snapshot,created_by,note) VALUES(?,?,?,?,?,?::jsonb,?,?)",id,s.actor().tenantId(),propertyId,input.specId(),code,json.valueToTree(snapshot).toString(),s.actor().id(),input.note().trim());journal.record(s,id,"LINEN_ASSET_CREATED",Map.of("assetCode",code,"specId",input.specId(),"note",input.note().trim()));return Map.of("id",id,"version",0,"status","ACTIVE");});
    }

    @PostMapping("/{assetId}/bind") @Transactional Map<String,Object> bind(@PathVariable UUID propertyId,@PathVariable UUID assetId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Binding input){
        var s=live(propertyId);return idem.execute(s,"LINEN_ASSET_BIND_"+assetId,key,input,()->{var asset=asset(s,assetId,input.version());if(!"ACTIVE".equals(asset.get("asset_status")))throw ApiException.conflict("已报废单件资产不能绑定新卡");String normalized=uid(input.uid());var existing=db.queryForList("SELECT * FROM linen_nfc_tags WHERE tenant_id=? AND property_id=? AND uid=? FOR UPDATE",s.actor().tenantId(),propertyId,normalized).stream().findFirst().orElse(null);if(existing!=null&&"BOUND".equals(existing.get("tag_status"))){if(assetId.equals(existing.get("asset_id")))return Map.of("id",assetId,"version",asset.get("version"),"status","BOUND","uid",normalized);throw ApiException.conflict("该NFC UID已绑定其他单件资产");}if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_nfc_tags WHERE tenant_id=? AND property_id=? AND asset_id=? AND tag_status='BOUND')",Boolean.class,s.actor().tenantId(),propertyId,assetId)))throw ApiException.conflict("该单件资产已有NFC卡，请先解绑旧卡，再绑定新卡；旧卡历史会保留");var tagId=existing==null?UUID.randomUUID():(UUID)existing.get("id");if(existing==null)db.update("INSERT INTO linen_nfc_tags(id,tenant_id,property_id,uid,asset_id,tag_status,bound_at,bound_by,note) VALUES(?,?,?,?,?,'BOUND',now(),?,?)",tagId,s.actor().tenantId(),propertyId,normalized,assetId,s.actor().id(),input.note().trim());else db.update("UPDATE linen_nfc_tags SET asset_id=?,tag_status='BOUND',bound_at=now(),bound_by=?,unbound_at=NULL,unbound_by=NULL,note=?,version=version+1 WHERE id=?",assetId,s.actor().id(),input.note().trim(),tagId);db.update("INSERT INTO linen_nfc_tag_history(id,tenant_id,property_id,tag_id,asset_id,uid,action,actor_id,note) VALUES(?,?,?,?,? ,?,'BOUND',?,?)",UUID.randomUUID(),s.actor().tenantId(),propertyId,tagId,assetId,normalized,s.actor().id(),input.note().trim());db.update("UPDATE linen_assets SET version=version+1 WHERE id=?",assetId);journal.record(s,assetId,"LINEN_ASSET_TAG_BOUND",Map.of("tagId",tagId,"uid",normalized,"note",input.note().trim()));return Map.of("id",assetId,"version",((Number)asset.get("version")).intValue()+1,"status","BOUND","uid",normalized);});
    }

    @PostMapping("/{assetId}/unbind") @Transactional Map<String,Object> unbind(@PathVariable UUID propertyId,@PathVariable UUID assetId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody State input){
        var s=live(propertyId);return idem.execute(s,"LINEN_ASSET_UNBIND_"+assetId,key,input,()->{var asset=asset(s,assetId,input.version());var tag=db.queryForList("SELECT * FROM linen_nfc_tags WHERE tenant_id=? AND property_id=? AND asset_id=? AND tag_status='BOUND' FOR UPDATE",s.actor().tenantId(),propertyId,assetId).stream().findFirst().orElseThrow(()->ApiException.conflict("该单件资产当前没有已绑定NFC卡"));UUID tagId=(UUID)tag.get("id");db.update("UPDATE linen_nfc_tags SET asset_id=NULL,tag_status='UNBOUND',unbound_at=now(),unbound_by=?,note=?,version=version+1 WHERE id=?",s.actor().id(),input.note().trim(),tagId);db.update("INSERT INTO linen_nfc_tag_history(id,tenant_id,property_id,tag_id,asset_id,uid,action,actor_id,note) VALUES(?,?,?,?,? ,?,'UNBOUND',?,?)",UUID.randomUUID(),s.actor().tenantId(),propertyId,tagId,assetId,tag.get("uid"),s.actor().id(),input.note().trim());db.update("UPDATE linen_assets SET version=version+1 WHERE id=?",assetId);journal.record(s,assetId,"LINEN_ASSET_TAG_UNBOUND",Map.of("tagId",tagId,"uid",tag.get("uid"),"note",input.note().trim()));return Map.of("id",assetId,"version",((Number)asset.get("version")).intValue()+1,"status","UNBOUND");});
    }

    @PostMapping("/{assetId}/state") @Transactional Map<String,Object> state(@PathVariable UUID propertyId,@PathVariable UUID assetId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody State input){var s=live(propertyId);return idem.execute(s,"LINEN_ASSET_STATE_"+assetId,key,input,()->{var asset=asset(s,assetId,input.version());String next=input.active()?"ACTIVE":"RETIRED";db.update("UPDATE linen_assets SET asset_status=?,version=version+1,note=? WHERE id=?",next,input.note().trim(),assetId);journal.record(s,assetId,"LINEN_ASSET_STATE",Map.of("status",next,"note",input.note().trim()));return Map.of("id",assetId,"version",((Number)asset.get("version")).intValue()+1,"status",next);});}

    @GetMapping("/{assetId}/history")
    @Transactional(readOnly=true,isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    Map<String,Object> assetHistory(@PathVariable UUID propertyId,@PathVariable UUID assetId,
                                    @RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=scope(propertyId);page(offset,limit);
        var a=access.one("SELECT id,asset_code,asset_status,spec_snapshot::text AS spec_snapshot FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,assetId);
        return history(s,"h.asset_id",assetId,offset,limit,Map.of("kind","ASSET","asset",a));
    }

    @GetMapping("/tag-history")
    @Transactional(readOnly=true,isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    Map<String,Object> tagHistory(@PathVariable UUID propertyId,@RequestParam String uid,
                                  @RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=scope(propertyId);page(offset,limit);String normalized=uid(uid);
        var tag=access.one("SELECT id,uid,tag_status FROM linen_nfc_tags WHERE tenant_id=? AND property_id=? AND uid=?",s.actor().tenantId(),propertyId,normalized);
        return history(s,"h.tag_id",tag.get("id"),offset,limit,Map.of("kind","TAG","tag",tag));
    }

    private Map<String,Object> history(Access.Scope s,String field,Object id,int offset,int limit,Map<String,Object> subject){
        // field comes only from the two fixed controller paths, never from request text.
        var rows=db.queryForList("SELECT h.id,h.asset_id,a.asset_code,a.spec_snapshot::text AS spec_snapshot,h.uid,h.action,h.actor_id,u.display_name AS actor_name,h.created_at,h.note FROM linen_nfc_tag_history h JOIN linen_assets a ON a.tenant_id=h.tenant_id AND a.property_id=h.property_id AND a.id=h.asset_id JOIN app_users u ON u.tenant_id=h.tenant_id AND u.id=h.actor_id WHERE h.tenant_id=? AND h.property_id=? AND "+field+"=? ORDER BY h.created_at DESC,h.id DESC LIMIT ? OFFSET ?",s.actor().tenantId(),s.propertyId(),id,limit+1,offset);
        boolean more=rows.size()>limit;var result=new LinkedHashMap<String,Object>(subject);
        result.put("records",more?rows.subList(0,limit):rows);result.put("hasMore",more);result.put("nameBasis","CURRENT_DISPLAY_NAME_ACCOUNT_ID_AUTHORITATIVE");return result;
    }
    private void page(int offset,int limit){if(offset<0||offset>10000||limit<1||limit>100)throw ApiException.invalid("每页1至100条，起点0至10000");}
    private Access.Scope live(UUID property){
        var s=access.scope(property);s.requireCatalogAdmin();
        access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());
        access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),property,s.actor().id());
        s=access.scope(property);s.requireCatalogAdmin();return s;
    }

    private Access.Scope scope(UUID property){var s=access.scope(property);s.requireStock();return s;}
    private Map<String,Object> asset(Access.Scope s,UUID id,int version){var row=access.one("SELECT * FROM linen_assets WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);if(row.get("missing_by_shortage_id")!=null)throw ApiException.conflict("该单件已缺失结案并隔离，找回后仍须独立验收，不能直接恢复或改绑");if(row.get("disposed_by_disposal_id")!=null)throw ApiException.conflict("该单件已实际处置，不能恢复使用、改绑或变更状态");if(((Number)row.get("version")).intValue()!=version)throw ApiException.conflict("单件资产版本已变化，请刷新后核对");if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM linen_batch_assets WHERE tenant_id=? AND property_id=? AND asset_id=? AND shortage_release_id IS NULL AND (receipt_status='OUT' OR (receipt_status='HELD' AND quality_release_id IS NULL AND rewash_release_return_id IS NULL AND disposal_release_id IS NULL)))",Boolean.class,s.actor().tenantId(),s.propertyId(),id)))throw ApiException.conflict("该资产在洗或质量待处理，请先完成单件收回/质量跟进，不能改绑或调整状态");return row;}
    static String uid(String raw){String v=raw==null?"":raw.trim().replaceAll("[\\s:-]+","").toUpperCase(Locale.ROOT);if(!UID.matcher(v).matches())throw ApiException.invalid("NFC UID须为4至128位字母或数字");return v;}
}
