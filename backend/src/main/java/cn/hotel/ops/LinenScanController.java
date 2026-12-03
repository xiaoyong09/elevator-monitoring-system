package cn.hotel.ops;

import java.time.Instant;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/linen-assets")
class LinenScanController {
    private final Access access;
    private final JdbcTemplate db;

    LinenScanController(Access access, JdbcTemplate db) { this.access=access; this.db=db; }

    record Request(@NotNull @Size(min=1,max=100) List<@NotNull @Size(max=256) String> uids) {}

    @PostMapping("/scan-preview")
    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> preview(@PathVariable UUID propertyId,@Valid @RequestBody Request input) {
        var scope=access.scope(propertyId); scope.requireStock();
        var normalized=new ArrayList<String>();
        var unique=new LinkedHashSet<String>();
        for(String raw:input.uids()) {
            String uid=null;
            try { uid=LinenAssetController.uid(raw); } catch(ApiException e) { if(e.status!=400)throw e; }
            normalized.add(uid);
            if(uid!=null)unique.add(uid);
        }
        Map<String,Map<String,Object>> known=new HashMap<>();
        if(!unique.isEmpty()) {
            String marks=String.join(",",Collections.nCopies(unique.size(),"?"));
            var args=new ArrayList<Object>(List.of(scope.actor().tenantId(),propertyId)); args.addAll(unique);
            for(var row:db.queryForList("SELECT t.uid,t.version AS tag_version,t.tag_status,a.id AS asset_id,a.asset_code,a.asset_status,a.version AS asset_version,a.spec_id,(SELECT c.receipt_status FROM linen_batch_assets c WHERE c.tenant_id=t.tenant_id AND c.property_id=t.property_id AND c.asset_id=a.id AND c.shortage_release_id IS NULL AND (c.receipt_status='OUT' OR (c.receipt_status='HELD' AND c.quality_release_id IS NULL AND c.rewash_release_return_id IS NULL AND c.disposal_release_id IS NULL))) AS custody_status,s.code AS spec_code,s.name AS spec_name FROM linen_nfc_tags t LEFT JOIN linen_assets a ON a.tenant_id=t.tenant_id AND a.property_id=t.property_id AND a.id=t.asset_id LEFT JOIN linen_specs s ON s.tenant_id=a.tenant_id AND s.property_id=a.property_id AND s.id=a.spec_id WHERE t.tenant_id=? AND t.property_id=? AND t.uid IN ("+marks+")",args.toArray()))known.put(row.get("uid").toString(),row);
        }
        var seen=new HashMap<String,Integer>();
        var rows=new ArrayList<Map<String,Object>>();
        var counts=new LinkedHashMap<String,Integer>();
        for(String state:List.of("MATCHED","DUPLICATE","UNKNOWN","UNBOUND","RETIRED","IN_CUSTODY","INVALID"))counts.put(state,0);
        for(int index=0;index<input.uids().size();index++) {
            String uid=normalized.get(index);
            var row=new LinkedHashMap<String,Object>();
            row.put("line",index+1); row.put("input",input.uids().get(index)); row.put("uid",uid);
            String state;
            if(uid==null)state="INVALID";
            else if(seen.containsKey(uid)) { state="DUPLICATE";row.put("duplicateOf",seen.get(uid)); }
            else {
                seen.put(uid,index+1);
                var match=known.get(uid);
                if(match==null)state="UNKNOWN";
                else if(!"BOUND".equals(match.get("tag_status"))||match.get("asset_id")==null)state="UNBOUND";
                else { row.putAll(match);state=!"ACTIVE".equals(match.get("asset_status"))?"RETIRED":match.get("custody_status")!=null?"IN_CUSTODY":"MATCHED"; }
            }
            row.put("state",state);counts.put(state,counts.get(state)+1);rows.add(row);
        }
        return Map.of("propertyId",propertyId,"checkedAt",Instant.now().toString(),"purpose","IDENTIFICATION_REVIEW_ONLY",
            "records",rows,"counts",counts,"notes",List.of("仅按本店当前绑定关系核对UID文本，可识别数量已经去重，不代表实物已交接或完成盘点。",
            "解绑、换卡、停用或权限变化后需重新核对；此结果不会锁定资产，也不能用于直接过账。未知UID不披露其他门店信息。"));
    }
}
