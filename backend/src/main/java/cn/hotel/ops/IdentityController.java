package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
class IdentityController {
    private final JdbcTemplate db;private final Access access;private final Idempotency idem;
    private final Journal journal;private final PasswordEncoder passwords;private final ObjectMapper json;private final TaskHandover handover;
    private static final Set<String> ROLES=Set.of("STAFF","ENGINEER","STOREKEEPER","SUPERVISOR","MANAGER","HQ");
    private static final Set<String> OWNERS=Set.of("MANAGER","HQ");
    IdentityController(JdbcTemplate db,Access access,Idempotency idem,Journal journal,PasswordEncoder passwords,ObjectMapper json,TaskHandover handover){this.db=db;this.access=access;this.idem=idem;this.journal=journal;this.passwords=passwords;this.json=json;this.handover=handover;}

    record Store(@NotBlank @Pattern(regexp="[A-Za-z0-9][A-Za-z0-9_-]{0,39}") String code,@NotBlank @Size(max=120) String name,@Min(1) @Max(10000) int roomCount,@NotBlank @Size(max=1000) String note){}
    record StoreEdit(@Min(0) int version,@NotBlank @Size(max=120) String name,@Min(1) @Max(10000) int roomCount,@NotBlank @Size(max=1000) String note){}
    record NewUser(@NotBlank @Pattern(regexp="[A-Za-z0-9][A-Za-z0-9_.-]{2,79}") String username,
        @NotBlank @Size(max=80) String displayName,@NotBlank @Size(min=16,max=72) String temporaryPassword,
        @NotBlank String role,Instant validUntil,@NotBlank @Size(max=1000) String note){}
    record Membership(@Min(0) Integer version,@NotBlank String role,@NotNull Boolean enabled,Instant validUntil,@NotBlank @Size(max=1000) String note){}
    record AccountState(@Min(0) int version,@NotNull Boolean enabled,@NotBlank @Size(max=1000) String note){}
    record PasswordReset(@Min(0) int version,@NotBlank @Size(min=16,max=72) String temporaryPassword,@NotBlank @Size(max=1000) String note){}
    record ChangePassword(@NotBlank @Size(max=72) String currentPassword,@NotBlank @Size(min=16,max=72) String newPassword){}

    @GetMapping("/api/properties/{propertyId}/administration")
    Map<String,Object> list(@PathVariable UUID propertyId){
        var s=administrationRead(propertyId);boolean admin=access.tenantAdmin(s.actor());
        var members=db.queryForList("SELECT u.id,u.username,u.display_name,u.enabled AS account_enabled,u.version AS account_version,u.password_change_required,m.role_code,m.enabled,m.valid_until,m.version,(m.enabled AND u.enabled AND (m.valid_until IS NULL OR m.valid_until>now())) AS active,EXISTS(SELECT 1 FROM tenant_administrators a WHERE a.tenant_id=u.tenant_id AND a.user_id=u.id) AS tenant_admin,(SELECT count(*) FROM tasks t WHERE t.tenant_id=m.tenant_id AND t.property_id=m.property_id AND t.assignee_id=m.user_id AND t.status NOT IN ('CLOSED','CANCELLED')) AS open_tasks FROM memberships m JOIN app_users u ON u.tenant_id=m.tenant_id AND u.id=m.user_id WHERE m.tenant_id=? AND m.property_id=? ORDER BY u.display_name,u.username",s.actor().tenantId(),propertyId);
        var store=access.one("SELECT id,code,name,room_count,version FROM properties WHERE tenant_id=? AND id=?",s.actor().tenantId(),propertyId);
        return Map.of("tenantAdmin",admin,"property",store,"members",members,
            "stores",admin?db.queryForList("SELECT id,name,code,room_count,version FROM properties WHERE tenant_id=? ORDER BY code",s.actor().tenantId()):List.of(),
            "users",admin?db.queryForList("SELECT id,username,display_name,enabled,version,password_change_required,EXISTS(SELECT 1 FROM tenant_administrators a WHERE a.tenant_id=u.tenant_id AND a.user_id=u.id) AS tenant_admin FROM app_users u WHERE tenant_id=? ORDER BY username",s.actor().tenantId()):List.of());
    }

    @PostMapping("/api/properties/{propertyId}/administration/stores") @Transactional
    Map<String,Object> createStore(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Store input){
        var s=administrativeScope(propertyId,true);
        return idem.execute(s,"STORE_CREATE",key,input,()->{
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO properties(id,tenant_id,name,code,room_count) VALUES(?,?,?,?,?)",id,s.actor().tenantId(),input.name().trim(),input.code(),input.roomCount());
            db.update("INSERT INTO memberships(tenant_id,property_id,user_id,role_code) VALUES(?,?,?,'MANAGER')",s.actor().tenantId(),id,s.actor().id());
            journal.record(new Access.Scope(s.actor(),id,"MANAGER"),id,"STORE_CREATED",Map.of("code",input.code(),"name",input.name().trim(),"roomCount",input.roomCount(),"note",input.note()));
            audit(s,id,"STORE_CREATED",Map.of("code",input.code(),"name",input.name().trim(),"roomCount",input.roomCount(),"note",input.note()));
            return Map.of("id",id,"version",0);
        });
    }
    @PostMapping("/api/properties/{propertyId}/administration/store") @Transactional
    Map<String,Object> editStore(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody StoreEdit input){
        var s=administrativeScope(propertyId,false);
        return idem.execute(s,"STORE_EDIT",key,input,()->{
            var before=access.one("SELECT name,room_count,version FROM properties WHERE tenant_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId);version(before,input.version());
            db.update("UPDATE properties SET name=?,room_count=?,version=version+1 WHERE tenant_id=? AND id=?",input.name().trim(),input.roomCount(),s.actor().tenantId(),propertyId);
            var details=Map.<String,Object>of("before",before,"name",input.name().trim(),"roomCount",input.roomCount(),"note",input.note());
            audit(s,propertyId,"STORE_UPDATED",details);journal.record(s,propertyId,"STORE_UPDATED",details);return Map.of("id",propertyId,"version",input.version()+1);
        });
    }

    @PostMapping("/api/properties/{propertyId}/administration/users") @Transactional
    Map<String,Object> createUser(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody NewUser input){
        var s=administrativeScope(propertyId,false);checkRole(s,input.role(),input.validUntil());strongPassword(input.temporaryPassword());
        return idem.execute(s,"USER_CREATE",key,input,()->{
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO app_users(id,tenant_id,username,display_name,password_hash,password_change_required) VALUES(?,?,?,?,?,true)",id,s.actor().tenantId(),input.username(),input.displayName().trim(),passwords.encode(input.temporaryPassword()));
            db.update("INSERT INTO memberships(tenant_id,property_id,user_id,role_code,valid_until) VALUES(?,?,?,?,?)",s.actor().tenantId(),propertyId,id,input.role(),timestamp(input.validUntil()));
            var details=Map.<String,Object>of("username",input.username(),"displayName",input.displayName().trim(),"role",input.role(),"validUntil",Objects.toString(input.validUntil(),"UNLIMITED"),"note",input.note());
            audit(s,id,"USER_CREATED",details);journal.record(s,id,"USER_CREATED",details);
            return Map.of("id",id,"accountVersion",0,"membershipVersion",0,"passwordChangeRequired",true);
        });
    }

    @PostMapping("/api/properties/{propertyId}/administration/members/{userId}") @Transactional
    Map<String,Object> membership(@PathVariable UUID propertyId,@PathVariable UUID userId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Membership input){
        var s=administrativeScope(propertyId,false);checkRole(s,input.role(),input.validUntil());
        if(userId.equals(s.actor().id()))throw ApiException.conflict("不能在此修改本人的门店权限，请由其他授权管理员操作");
        return idem.execute(s,"MEMBERSHIP_"+userId,key,input,()->{
            var user=access.one("SELECT id,enabled FROM app_users WHERE tenant_id=? AND id=? FOR UPDATE",s.actor().tenantId(),userId);
            var rows=db.queryForList("SELECT * FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR UPDATE",s.actor().tenantId(),propertyId,userId);
            var previous=rows.isEmpty()?null:rows.getFirst();boolean admin=access.tenantAdmin(s.actor());
            if(!admin&&(previous==null||OWNERS.contains(previous.get("role_code").toString())||isAdmin(s.actor().tenantId(),userId)))throw ApiException.forbidden();
            if(previous==null&&input.version()!=null||previous!=null&&(input.version()==null||((Number)previous.get("version")).intValue()!=input.version()))throw ApiException.conflict("门店授权已变化，请刷新后操作");
            if(input.enabled()&&!Boolean.TRUE.equals(user.get("enabled")))throw ApiException.conflict("账号已全局停用，需组织管理员先恢复账号");
            if(previous!=null&&OWNERS.contains(previous.get("role_code").toString())&&(!input.enabled()||!OWNERS.contains(input.role())))ensureOwnerRemains(s,userId);
            int next=previous==null?0:input.version()+1;
            if(previous==null)db.update("INSERT INTO memberships(tenant_id,property_id,user_id,role_code,enabled,valid_until) VALUES(?,?,?,?,?,?)",s.actor().tenantId(),propertyId,userId,input.role(),input.enabled(),timestamp(input.validUntil()));
            else db.update("UPDATE memberships SET role_code=?,enabled=?,valid_until=?,version=version+1 WHERE tenant_id=? AND property_id=? AND user_id=?",input.role(),input.enabled(),timestamp(input.validUntil()),s.actor().tenantId(),propertyId,userId);
            int handedOver=!input.enabled()?releaseTasks(s,userId,propertyId,input.note()):0;
            var details=Map.<String,Object>of("previousRole",previous==null?"NONE":previous.get("role_code"),"role",input.role(),"enabled",input.enabled(),"validUntil",Objects.toString(input.validUntil(),"UNLIMITED"),"returnedTasks",handedOver,"note",input.note());
            audit(s,userId,"MEMBERSHIP_CHANGED",details);journal.record(s,userId,"MEMBERSHIP_CHANGED",details);
            return Map.of("id",userId,"version",next,"returnedTasks",handedOver);
        });
    }

    @PostMapping("/api/properties/{propertyId}/administration/users/{userId}/state") @Transactional
    Map<String,Object> accountState(@PathVariable UUID propertyId,@PathVariable UUID userId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody AccountState input){
        var s=administrativeScope(propertyId,true);protectAdministrator(s,userId);
        return idem.execute(s,"ACCOUNT_STATE_"+userId,key,input,()->{
            var user=access.one("SELECT enabled,version FROM app_users WHERE tenant_id=? AND id=? FOR UPDATE",s.actor().tenantId(),userId);version(user,input.version());
            if(!input.enabled())for(var member:db.queryForList("SELECT property_id FROM memberships WHERE tenant_id=? AND user_id=? AND enabled AND role_code IN ('MANAGER','HQ')",s.actor().tenantId(),userId))ensureOwnerRemains(new Access.Scope(s.actor(),(UUID)member.get("property_id"),s.role()),userId);
            db.update("UPDATE app_users SET enabled=?,auth_version=auth_version+1,version=version+1 WHERE tenant_id=? AND id=?",input.enabled(),s.actor().tenantId(),userId);
            int returned=!input.enabled()?releaseTasks(s,userId,null,input.note()):0;
            audit(s,userId,"ACCOUNT_STATE_CHANGED",Map.of("enabled",input.enabled(),"before",user.get("enabled"),"returnedTasks",returned,"note",input.note()));
            return Map.of("id",userId,"version",input.version()+1,"returnedTasks",returned);
        });
    }
    @PostMapping("/api/properties/{propertyId}/administration/users/{userId}/password") @Transactional
    Map<String,Object> resetPassword(@PathVariable UUID propertyId,@PathVariable UUID userId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody PasswordReset input){
        var s=administrativeScope(propertyId,true);protectAdministrator(s,userId);strongPassword(input.temporaryPassword());
        return idem.execute(s,"PASSWORD_RESET_"+userId,key,input,()->{
            var user=access.one("SELECT version FROM app_users WHERE tenant_id=? AND id=? FOR UPDATE",s.actor().tenantId(),userId);version(user,input.version());
            db.update("UPDATE app_users SET password_hash=?,password_change_required=true,auth_version=auth_version+1,version=version+1 WHERE tenant_id=? AND id=?",passwords.encode(input.temporaryPassword()),s.actor().tenantId(),userId);
            audit(s,userId,"PASSWORD_RESET",Map.of("note",input.note(),"passwordChangeRequired",true));return Map.of("id",userId,"version",input.version()+1,"passwordChangeRequired",true);
        });
    }

    @PostMapping("/api/auth/password") @Transactional
    Map<String,Object> changePassword(@Valid @RequestBody ChangePassword input,HttpServletRequest request){
        var actor=access.actor();strongPassword(input.newPassword());
        var user=access.one("SELECT password_hash FROM app_users WHERE tenant_id=? AND id=? FOR UPDATE",actor.tenantId(),actor.id());
        if(!passwords.matches(input.currentPassword(),user.get("password_hash").toString()))throw ApiException.invalid("当前密码不正确");
        if(passwords.matches(input.newPassword(),user.get("password_hash").toString()))throw ApiException.invalid("新密码不能与原密码相同");
        db.update("UPDATE app_users SET password_hash=?,password_change_required=false,auth_version=auth_version+1,version=version+1 WHERE tenant_id=? AND id=?",passwords.encode(input.newPassword()),actor.tenantId(),actor.id());
        identityAudit(actor,actor.id(),"PASSWORD_CHANGED",Map.of("allSessionsRevoked",true));
        SecurityContextHolder.clearContext();var session=request.getSession(false);if(session!=null)session.invalidate();
        return Map.of("reloginRequired",true);
    }
    @GetMapping("/api/properties/{propertyId}/administration/audit")
    List<Map<String,Object>> auditList(@PathVariable UUID propertyId){
        var s=administrationRead(propertyId);if(!access.tenantAdmin(s.actor()))throw ApiException.forbidden();
        var rows=db.queryForList("SELECT a.id,a.action,a.object_id,a.details::text AS details,a.created_at,COALESCE(u.display_name,'系统') AS actor,a.executor FROM identity_audit a LEFT JOIN app_users u ON u.id=a.actor_id WHERE a.tenant_id=? ORDER BY a.created_at DESC LIMIT 100",s.actor().tenantId());
        for(var row:rows)try{row.put("details",json.readValue(row.get("details").toString(),Map.class));}catch(Exception e){throw new IllegalStateException(e);}return rows;
    }

    private Access.Scope administrativeScope(UUID propertyId,boolean tenantOnly){
        var s=administrationRead(propertyId);
        // Serialize role/owner changes, then re-check scope after obtaining the lock.
        access.one("SELECT id FROM tenants WHERE id=? FOR UPDATE",s.actor().tenantId());s=administrationRead(propertyId);
        if(tenantOnly&&!access.tenantAdmin(s.actor()))throw ApiException.forbidden();return s;
    }
    private Access.Scope administrationRead(UUID propertyId){
        var actor=access.actor();
        if(access.tenantAdmin(actor)){
            access.one("SELECT id FROM properties WHERE tenant_id=? AND id=?",actor.tenantId(),propertyId);
            return new Access.Scope(actor,propertyId,"MANAGER");
        }
        var scope=access.scope(propertyId);scope.requireCatalogAdmin();return scope;
    }
    private void checkRole(Access.Scope s,String role,Instant until){
        if(!ROLES.contains(role))throw ApiException.invalid("未知岗位");
        if(OWNERS.contains(role)&&!access.tenantAdmin(s.actor()))throw ApiException.forbidden();
        if(until!=null&&(OWNERS.contains(role)||!until.isAfter(Instant.now())||until.isAfter(Instant.now().plusSeconds(366L*86400))))throw ApiException.invalid("临时授权期限应为未来366天以内；管理负责人不能设置自动到期");
    }
    private boolean isAdmin(UUID tenant,UUID user){return Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM tenant_administrators WHERE tenant_id=? AND user_id=?)",Boolean.class,tenant,user));}
    private void protectAdministrator(Access.Scope s,UUID user){if(user.equals(s.actor().id())||isAdmin(s.actor().tenantId(),user))throw ApiException.conflict("组织管理员账号不能在此停用或重置；本人请使用修改密码入口");}
    private void ensureOwnerRemains(Access.Scope s,UUID excluded){
        if(db.queryForObject("SELECT count(*) FROM memberships m JOIN app_users u ON u.id=m.user_id AND u.tenant_id=m.tenant_id WHERE m.tenant_id=? AND m.property_id=? AND m.user_id<>? AND m.enabled AND u.enabled AND m.valid_until IS NULL AND m.role_code IN ('MANAGER','HQ')",Long.class,s.actor().tenantId(),s.propertyId(),excluded)==0)throw ApiException.conflict("门店至少保留一位启用且长期有效的管理负责人，请先完成交接授权");
    }
    private int releaseTasks(Access.Scope s,UUID user,UUID property,String note){
        return handover.release(s.actor().tenantId(),s.actor().id(),user,property,note);
    }

    private void version(Map<String,Object> row,int expected){if(((Number)row.get("version")).intValue()!=expected)throw ApiException.conflict("资料已变化，请刷新后操作");}
    private void strongPassword(String password){if(password.getBytes(StandardCharsets.UTF_8).length>72||password.length()<16)throw ApiException.invalid("密码至少16个字符且UTF-8编码不超过72字节");}
    private java.sql.Timestamp timestamp(Instant value){return value==null?null:java.sql.Timestamp.from(value);}
    private void audit(Access.Scope s,UUID object,String action,Map<String,Object> details){identityAudit(s.actor(),object,action,details);}
    private void identityAudit(Access.Actor actor,UUID object,String action,Map<String,Object> details){try{db.update("INSERT INTO identity_audit(id,tenant_id,actor_id,object_id,action,details) VALUES(?,?,?,?,?,?::jsonb)",UUID.randomUUID(),actor.tenantId(),actor.id(),object,action,json.writeValueAsString(details));}catch(com.fasterxml.jackson.core.JsonProcessingException e){throw new IllegalStateException(e);}}
}
