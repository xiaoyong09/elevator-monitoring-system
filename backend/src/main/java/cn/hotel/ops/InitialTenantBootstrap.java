package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
class InitialTenantBootstrap {
    private final JdbcTemplate db;private final PasswordEncoder passwords;
    InitialTenantBootstrap(JdbcTemplate db,PasswordEncoder passwords){this.db=db;this.passwords=passwords;}
    record Result(UUID tenantId,UUID propertyId,UUID adminId,boolean created){}
    @Transactional Result initialize(String tenantName,String storeName,String code,int rooms,String username,String displayName,String password){
        if(tenantName==null||tenantName.isBlank()||tenantName.length()>120||storeName==null||storeName.isBlank()||storeName.length()>120||
           code==null||!code.matches("[A-Za-z0-9][A-Za-z0-9_-]{0,39}")||rooms<1||rooms>10000||username==null||!username.matches("[A-Za-z0-9][A-Za-z0-9_.-]{2,79}")||
           displayName==null||displayName.isBlank()||displayName.length()>80||password==null||password.length()<16||password.getBytes(StandardCharsets.UTF_8).length>72)
            throw new IllegalArgumentException("Invalid initial tenant, store or administrator configuration; password must contain at least 16 characters and at most 72 UTF-8 bytes");
        String fingerprint=LoginRateLimiter.hash(String.join("\u0000",tenantName.trim(),storeName.trim(),code,Integer.toString(rooms),username,displayName.trim()));
        db.queryForObject("SELECT pg_advisory_xact_lock(74538651041)",(rs,i)->0);
        var existing=db.queryForList("SELECT * FROM installation_bootstrap WHERE singleton");
        if(!existing.isEmpty()){
            var row=existing.getFirst();
            if(!fingerprint.equals(row.get("configuration_sha256")))throw new IllegalStateException("Installation already initialized with a different configuration");
            return new Result((UUID)row.get("tenant_id"),(UUID)row.get("property_id"),(UUID)row.get("admin_id"),false);
        }
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM tenants) OR EXISTS(SELECT 1 FROM app_users)",Boolean.class)))
            throw new IllegalStateException("Initial bootstrap requires an empty installation; existing tenant and account data will not be changed");
        UUID tenant=UUID.randomUUID(),property=UUID.randomUUID(),admin=UUID.randomUUID();
        db.update("INSERT INTO tenants(id,name) VALUES(?,?)",tenant,tenantName.trim());
        db.update("INSERT INTO properties(id,tenant_id,name,code,room_count) VALUES(?,?,?,?,?)",property,tenant,storeName.trim(),code,rooms);
        db.update("INSERT INTO app_users(id,tenant_id,username,display_name,password_hash,password_change_required) VALUES(?,?,?,?,?,true)",admin,tenant,username,displayName.trim(),passwords.encode(password));
        db.update("INSERT INTO tenant_administrators(tenant_id,user_id) VALUES(?,?)",tenant,admin);
        db.update("INSERT INTO memberships(tenant_id,property_id,user_id,role_code) VALUES(?,?,?,'MANAGER')",tenant,property,admin);
        db.update("INSERT INTO installation_bootstrap(singleton,tenant_id,property_id,admin_id,configuration_sha256) VALUES(true,?,?,?,?)",tenant,property,admin,fingerprint);
        db.update("INSERT INTO identity_audit(id,tenant_id,actor_id,object_id,action,details) VALUES(?,?,?,?,'INSTALLATION_INITIALIZED',?::jsonb)",UUID.randomUUID(),tenant,admin,tenant,"{\"source\":\"offline-bootstrap\",\"passwordChangeRequired\":true}");
        return new Result(tenant,property,admin,true);
    }
}
