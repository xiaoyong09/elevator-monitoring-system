package cn.hotel.ops;

import java.time.Instant;
import java.sql.Timestamp;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController @RequestMapping("/api/properties/{propertyId}/cleaning-reception")
class CleaningReceptionController {
    private final Access access;private final JdbcTemplate db;private final CleaningReceptionService receptions;private final Idempotency idem;private final Journal journal;
    CleaningReceptionController(Access access,JdbcTemplate db,CleaningReceptionService receptions,Idempotency idem,Journal journal){this.access=access;this.db=db;this.receptions=receptions;this.idem=idem;this.journal=journal;}
    record Permission(@Min(0) Integer version,@NotNull Boolean enabled,Instant validUntil,@NotBlank @Size(max=1000) String note){}
    record Decision(@NotBlank @Pattern(regexp="[a-f0-9]{64}")String sourceSha256,UUID previousId,@NotBlank String decision,@NotBlank @Size(max=300)String sourceReference,@NotBlank @Size(max=2000)String note,@NotNull Boolean confirmedCurrentSource){}
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> board(@PathVariable UUID propertyId,@RequestParam(defaultValue="")String search,@RequestParam(defaultValue="0")int page){
        var s=receptions.board(propertyId);if(page<0||page>10000||search.length()>100)throw ApiException.invalid("搜索最多100字，请使用有效页码");
        String from=" FROM cleaning_jobs j JOIN tasks t ON t.id=j.task_id JOIN locations l ON l.id=j.location_id WHERE j.tenant_id=? AND j.property_id=? AND l.kind='ROOM' AND t.status='CLOSED' AND j.acceptance_snapshot IS NOT NULL AND j.task_id=(SELECT n.task_id FROM cleaning_jobs n WHERE n.tenant_id=j.tenant_id AND n.property_id=j.property_id AND n.location_id=j.location_id ORDER BY n.reception_registration DESC NULLS LAST,n.configured_at DESC,n.task_id DESC LIMIT 1) AND (?='' OR position(lower(?) in lower(t.title||' '||l.name))>0)";
        var args=new ArrayList<Object>(List.of(s.actor().tenantId(),propertyId,search.trim(),search.trim()));
        long total=db.queryForObject("SELECT count(*)"+from,Long.class,args.toArray());args.add(page*20);
        var rows=db.queryForList("SELECT j.task_id"+from+" ORDER BY t.closed_at DESC,t.id DESC LIMIT 20 OFFSET ?",args.toArray());
        var records=new ArrayList<Map<String,Object>>();for(var row:rows){var detail=receptions.view(s,(UUID)row.get("task_id"),0);var result=new LinkedHashMap<String,Object>();for(String field:List.of("taskId","title","locationName","cleaningType","round","acceptance","state","canReceive","latest"))result.put(field,detail.get(field));result.put("blockers",((Map<?,?>)detail.get("source")).get("blockers"));records.add(result);}
        return Map.of("records",records,"total",total,"page",page,"pageSize",20,"canManage",s.catalogAdmin(),"isReceiver",receptions.receiver(s));
    }
    @GetMapping("/{taskId}") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID taskId,@RequestParam(defaultValue="0")int page){return receptions.view(receptions.board(propertyId),taskId,page);}
    @PostMapping("/{taskId}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID taskId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Decision input){
        var s=access.scope(propertyId);receptions.requireReceiver(s);receptions.task(s,taskId,false);
        if(!Set.of("RECEIVED","DIFFERENCE").contains(input.decision()))throw ApiException.invalid("请选择接收或记录差异");
        return idem.execute(s,"CLEANING_RECEPTION_"+taskId,key,input,()->{
            receptions.lockReceiver(s);var task=receptions.task(s,taskId,true);receptions.requireReceiver(s);
            if(s.actor().id().equals(task.get("assignee_id"))||s.actor().id().equals(task.get("submitted_by")))throw ApiException.conflict("接收人须独立于本次清洁处理人和实际提交人");
            var job=access.one("SELECT acceptance_snapshot FROM cleaning_jobs WHERE task_id=?",taskId);
            if(!"CLOSED".equals(task.get("status"))||job.get("acceptance_snapshot")==null)throw ApiException.conflict("请先完成本次清洁正式验收");
            var latest=receptions.latest(s,taskId);UUID previous=latest==null?null:(UUID)latest.get("id");
            if(!Objects.equals(previous,input.previousId()))throw ApiException.conflict("接收记录已变化，请刷新核对最新记录");
            var source=receptions.source(s,task);String hash=receptions.hash(source);
            if(!hash.equals(input.sourceSha256()))throw ApiException.conflict("当前依据已变化，请重新核对房间、来源和阻断");
            if("RECEIVED".equals(input.decision())){
                if(!input.confirmedCurrentSource())throw ApiException.invalid("接收前请确认已核对当前人工来源与现场状态");
                if(!((List<?>)source.get("blockers")).isEmpty())throw ApiException.conflict("当前存在阻断，只能记录差异并跟进");
                if(latest!=null&&"RECEIVED".equals(latest.get("decision"))&&hash.equals(latest.get("source_sha256")))throw ApiException.conflict("同一依据已接收，无需重复确认");
            }
            UUID id=UUID.randomUUID();db.update("INSERT INTO cleaning_receptions(id,tenant_id,property_id,task_id,round_number,previous_id,decision,source_sha256,source_snapshot,source_text,source_reference,note,received_by,receiver_name) VALUES(?,?,?,?,?,?,?,?,?::jsonb,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,taskId,source.get("round"),previous,input.decision(),hash,receptions.write(source),receptions.write(source),input.sourceReference().trim(),input.note().trim(),s.actor().id(),s.actor().displayName());
            journal.record(s,id,"CLEANING_RECEPTION_RECORDED",Map.of("taskId",taskId,"decision",input.decision(),"sourceSha256",hash,"sourceReference",input.sourceReference().trim(),"note",input.note().trim()));return Map.of("id",id,"decision",input.decision(),"sourceSha256",hash);
        });
    }
    @GetMapping("/{taskId}/commands/{key}") @Transactional(readOnly=true)
    Map<String,Object> receipt(@PathVariable UUID propertyId,@PathVariable UUID taskId,@PathVariable String key){
        var s=access.scope(propertyId);receptions.requireReceiver(s);receptions.task(s,taskId,false);
        return idem.operationReceipt(s,"CLEANING_RECEPTION_"+taskId,key);
    }
    @GetMapping("/permissions")
    Map<String,Object> permissions(@PathVariable UUID propertyId){var s=access.scope(propertyId);s.requireCatalogAdmin();return Map.of("records",db.queryForList("SELECT m.user_id,u.display_name,m.role_code,u.enabled AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AS membership_active,p.enabled,p.version,p.valid_until,p.note FROM memberships m JOIN app_users u ON u.id=m.user_id LEFT JOIN cleaning_reception_permissions p ON p.property_id=m.property_id AND p.user_id=m.user_id WHERE m.tenant_id=? AND m.property_id=? ORDER BY u.display_name,u.id",s.actor().tenantId(),propertyId));}
    @PostMapping("/permissions/{userId}") @Transactional
    Map<String,Object> permission(@PathVariable UUID propertyId,@PathVariable UUID userId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody Permission input){
        var s=access.scope(propertyId);s.requireCatalogAdmin();if(input.enabled()&&input.validUntil()!=null&&!input.validUntil().isAfter(Instant.now()))throw ApiException.invalid("授权期限须晚于当前时刻");
        return idem.execute(s,"CLEANING_RECEPTION_PERMISSION_"+userId,key,input,()->{
            access.one("SELECT id FROM properties WHERE tenant_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId);access.scope(propertyId).requireCatalogAdmin();
            var member=access.one("SELECT u.enabled AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AS active FROM memberships m JOIN app_users u ON u.id=m.user_id WHERE m.tenant_id=? AND m.property_id=? AND m.user_id=?",s.actor().tenantId(),propertyId,userId);
            if(input.enabled()&&!Boolean.TRUE.equals(member.get("active")))throw ApiException.conflict("仅能授权当前有效本店成员");
            var rows=db.queryForList("SELECT version FROM cleaning_reception_permissions WHERE property_id=? AND user_id=? FOR UPDATE",propertyId,userId);
            if(rows.isEmpty()?input.version()!=null:!Objects.equals(rows.getFirst().get("version"),input.version()))throw ApiException.conflict("接收授权已变化，请刷新");
            int next=rows.isEmpty()?0:input.version()+1;
            db.update("INSERT INTO cleaning_reception_permissions(tenant_id,property_id,user_id,enabled,valid_until,version,granted_by,note) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(property_id,user_id) DO UPDATE SET enabled=EXCLUDED.enabled,valid_until=EXCLUDED.valid_until,version=EXCLUDED.version,granted_by=EXCLUDED.granted_by,note=EXCLUDED.note,updated_at=now()",s.actor().tenantId(),propertyId,userId,input.enabled(),input.validUntil()==null?null:Timestamp.from(input.validUntil()),next,s.actor().id(),input.note().trim());
            journal.record(s,userId,"CLEANING_RECEPTION_PERMISSION_CHANGED",Map.of("enabled",input.enabled(),"validUntil",Objects.toString(input.validUntil(),"UNLIMITED"),"note",input.note().trim(),"version",next));return Map.of("userId",userId,"version",next,"enabled",input.enabled());
        });
    }
}
