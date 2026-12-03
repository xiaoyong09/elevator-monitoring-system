package cn.hotel.ops;

import java.time.*;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/duty-shifts")
class DutyController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;private final Journal journal;
    DutyController(Access access,JdbcTemplate db,Idempotency idem,Journal journal){this.access=access;this.db=db;this.idem=idem;this.journal=journal;}
    record Shift(@NotBlank @Size(max=120) String title,@NotNull Instant startsAt,@NotNull Instant endsAt,
        @NotEmpty @Size(max=100) List<@NotNull UUID> memberIds,@NotNull UUID primaryContact,@NotNull UUID secondaryContact,
        @NotBlank @Size(max=1000) String note){}
    record Cancel(@Min(0) int version,@NotBlank @Size(max=1000) String note){}

    @GetMapping Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam LocalDate start,@RequestParam LocalDate end){
        var s=access.scope(propertyId);
        if(end.isBefore(start)||java.time.temporal.ChronoUnit.DAYS.between(start,end)>92)throw ApiException.invalid("班次查询需为不超过93天的有效日期范围");
        Instant from=start.atStartOfDay(ZoneId.of("Asia/Shanghai")).toInstant(),to=end.plusDays(1).atStartOfDay(ZoneId.of("Asia/Shanghai")).toInstant();
        String visible=s.manager()?"":" AND EXISTS(SELECT 1 FROM duty_shift_members own WHERE own.shift_id=d.id AND own.user_id=?)";
        List<Object> args=new ArrayList<>(List.of(s.actor().tenantId(),propertyId,java.sql.Timestamp.from(from),java.sql.Timestamp.from(to)));if(!s.manager())args.add(s.actor().id());
        var rows=db.queryForList("SELECT d.id,d.title,d.starts_at,d.ends_at,d.status,d.version,d.approved_at,d.approval_note,d.cancelled_at,d.cancellation_note,p.display_name AS primary_name,q.display_name AS secondary_name,a.display_name AS approved_by_name,(d.status='APPROVED' AND d.starts_at<=now() AND d.ends_at>now()) AS current FROM duty_shifts d JOIN app_users p ON p.id=d.primary_contact JOIN app_users q ON q.id=d.secondary_contact JOIN app_users a ON a.id=d.approved_by WHERE d.tenant_id=? AND d.property_id=? AND d.ends_at>? AND d.starts_at<?"+visible+" ORDER BY d.starts_at,d.id LIMIT 201",args.toArray());
        boolean truncated=rows.size()>200;if(truncated)rows=new ArrayList<>(rows.subList(0,200));
        for(var row:rows){
            String memberVisible=s.manager()?"":" AND u.id=?";
            List<Object> members=new ArrayList<>(List.of(s.actor().tenantId(),propertyId,row.get("id")));if(!s.manager())members.add(s.actor().id());
            row.put("members",db.queryForList("SELECT u.id,u.display_name,m.role_code,(u.enabled AND COALESCE(m.enabled,false) AND (m.valid_until IS NULL OR m.valid_until>now())) AS eligible FROM duty_shift_members sm JOIN app_users u ON u.id=sm.user_id AND u.tenant_id=sm.tenant_id LEFT JOIN memberships m ON m.tenant_id=sm.tenant_id AND m.property_id=sm.property_id AND m.user_id=sm.user_id WHERE sm.tenant_id=? AND sm.property_id=? AND sm.shift_id=?"+memberVisible+" ORDER BY u.display_name,u.id",members.toArray()));
        }
        return Map.of("records",rows,"canConfigure",s.catalogAdmin(),"manager",s.manager(),"truncated",truncated,"timezone","Asia/Shanghai");
    }
    @GetMapping("/candidates") List<Map<String,Object>> candidates(@PathVariable UUID propertyId){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        return db.queryForList("SELECT u.id,u.display_name,m.role_code,m.valid_until FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=? AND m.property_id=? AND m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) ORDER BY u.display_name,u.id",s.actor().tenantId(),propertyId);
    }
    @PostMapping @Transactional Map<String,Object> approve(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Shift input){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"DUTY_SHIFT_APPROVE",key,input,()->{
            Instant now=Instant.now();
            if(!input.endsAt().isAfter(input.startsAt())||Duration.between(input.startsAt(),input.endsAt()).compareTo(Duration.ofHours(24))>0||!input.endsAt().isAfter(now)||input.startsAt().isBefore(now.minus(Duration.ofDays(1)))||input.startsAt().isAfter(now.plus(Duration.ofDays(366))))throw ApiException.invalid("班次需为仍有效的1天以内时段，开始时间在过去24小时至未来366天之间");
            Set<UUID> members=new TreeSet<>(input.memberIds());
            if(members.size()!=input.memberIds().size()||input.primaryContact().equals(input.secondaryContact())||!members.contains(input.primaryContact())||!members.contains(input.secondaryContact()))throw ApiException.invalid("成员不能重复，两级责任人必须不同且均包含在班次成员中");
            // One approved duty group per property/time. Serialize create/cancel on the property row.
            access.one("SELECT id FROM properties WHERE tenant_id=? AND id=? FOR NO KEY UPDATE",s.actor().tenantId(),propertyId);
            if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM duty_shifts WHERE tenant_id=? AND property_id=? AND status='APPROVED' AND starts_at<? AND ends_at>?)",Boolean.class,s.actor().tenantId(),propertyId,java.sql.Timestamp.from(input.endsAt()),java.sql.Timestamp.from(input.startsAt())))throw ApiException.conflict("该时段已有批准班次，请先撤销原班次或调整时间");
            for(UUID user:members){
                // Match identity changes' user-before-membership lock order.
                access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),user);
                var member=access.one("SELECT role_code,valid_until FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND (valid_until IS NULL OR valid_until>=?) FOR SHARE",s.actor().tenantId(),propertyId,user,java.sql.Timestamp.from(input.endsAt()));
                if((user.equals(input.primaryContact())||user.equals(input.secondaryContact()))&&!Set.of("MANAGER","SUPERVISOR","HQ").contains(member.get("role_code").toString()))throw ApiException.invalid("两级责任人必须具有本店管理岗位");
            }
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO duty_shifts(id,tenant_id,property_id,title,starts_at,ends_at,primary_contact,secondary_contact,approved_by,approval_note) VALUES(?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.title().trim(),java.sql.Timestamp.from(input.startsAt()),java.sql.Timestamp.from(input.endsAt()),input.primaryContact(),input.secondaryContact(),s.actor().id(),input.note());
            for(UUID user:members)db.update("INSERT INTO duty_shift_members(tenant_id,property_id,shift_id,user_id) VALUES(?,?,?,?)",s.actor().tenantId(),propertyId,id,user);
            journal.record(s,id,"DUTY_SHIFT_APPROVED",Map.of("title",input.title().trim(),"startsAt",input.startsAt(),"endsAt",input.endsAt(),"memberIds",members,"primaryContact",input.primaryContact(),"secondaryContact",input.secondaryContact(),"note",input.note()));
            return Map.of("id",id,"version",0,"status","APPROVED");
        });
    }
    @PostMapping("/{id}/cancel") @Transactional Map<String,Object> cancel(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Cancel input){
        var s=access.scope(propertyId);s.requireCatalogAdmin();
        return idem.execute(s,"DUTY_SHIFT_CANCEL_"+id,key,input,()->{
            access.one("SELECT id FROM properties WHERE tenant_id=? AND id=? FOR NO KEY UPDATE",s.actor().tenantId(),propertyId);
            var shift=access.one("SELECT status,version FROM duty_shifts WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
            if(!"APPROVED".equals(shift.get("status"))||((Number)shift.get("version")).intValue()!=input.version())throw ApiException.conflict("班次已被撤销或更新，请刷新后操作");
            db.update("UPDATE duty_shifts SET status='CANCELLED',version=version+1,cancelled_by=?,cancelled_at=now(),cancellation_note=? WHERE id=?",s.actor().id(),input.note(),id);
            journal.record(s,id,"DUTY_SHIFT_CANCELLED",Map.of("version",input.version()+1,"note",input.note(),"doesNotReassignTasks",true));
            return Map.of("id",id,"version",input.version()+1,"status","CANCELLED");
        });
    }
}
