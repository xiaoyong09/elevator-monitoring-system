package cn.hotel.ops;

import java.util.*;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController @RequestMapping("/api/properties/{propertyId}/correction-reviewers")
class CorrectionReviewerController {
    private final Access access;private final JdbcTemplate db;private final CleaningWorkflow json;
    CorrectionReviewerController(Access a,JdbcTemplate d,CleaningWorkflow j){access=a;db=d;json=j;}
    private static final Map<String,String> TABLES=Map.of("placement","cleaning_supply_placement_reversals","return","material_return_postings","omitted","material_omitted_reversals","reinstatement","material_omitted_reinstatements","placement-restoration","cleaning_supply_reinstatements","return-restoration","material_return_reinstatements");
    private static final Set<String> PARTICIPANTS=Set.of("originalActorId","originalRequesterId","originalApproverId","caseRequesterId","caseVerifierId","reversalRequesterId","reversalApproverId","postingRequesterId","postingApproverId","counterId","approvedBy","requestedBy","decidedBy");
    @GetMapping("/{kind}/{id}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    ResponseEntity<Map<String,Object>> available(@PathVariable UUID propertyId,@PathVariable String kind,@PathVariable UUID id){
        var s=access.scope(propertyId);s.requireCatalogAdmin();String table=TABLES.get(kind);if(table==null)throw ApiException.invalid("未知纠错类型");
        var row=access.one("SELECT requested_by,decided_by,source_content FROM "+table+" WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);
        var excluded=new HashSet<String>();excluded.add(s.actor().id().toString());for(String key:List.of("requested_by","decided_by"))if(row.get(key)!=null)excluded.add(row.get(key).toString());
        collect(json.read(row.get("source_content").toString()),excluded);
        var candidates=db.queryForList("SELECT m.user_id AS id,u.display_name AS name,m.role_code AS role FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=? AND m.property_id=? AND m.enabled AND u.enabled AND NOT u.password_change_required AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','HQ') ORDER BY u.display_name,u.id",s.actor().tenantId(),propertyId);
        candidates.removeIf(c->excluded.contains(c.get("id").toString()));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Map.of("records",candidates,"available",!candidates.isEmpty(),"checkedAt",java.time.Instant.now(),"advisoryOnly",true,"message",candidates.isEmpty()?"当前没有可推荐的独立复核人，请转次班或总部；不要共用账号或绕过审批":"仅为当前岗位与已知参与人预检，决定时仍重新校验权限和来源"));
    }
    private void collect(Object value,Set<String> ids){if(value instanceof Map<?,?> m){for(var e:m.entrySet()){if(PARTICIPANTS.contains(e.getKey().toString())&&e.getValue()!=null)ids.add(e.getValue().toString());else collect(e.getValue(),ids);}}else if(value instanceof List<?> list)for(Object o:list)collect(o,ids);}
}
