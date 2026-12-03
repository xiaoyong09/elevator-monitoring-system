package cn.hotel.ops;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;

@Component
class Access {
    private final JdbcTemplate db;
    Access(JdbcTemplate db) { this.db=db; }
    record Actor(UUID id,UUID tenantId,String username,String displayName) {}
    record Scope(Actor actor,UUID propertyId,String role) {
        boolean manager() { return Set.of("MANAGER","SUPERVISOR","HQ").contains(role); }
        boolean stock() { return Set.of("MANAGER","STOREKEEPER","HQ").contains(role); }
        boolean catalogAdmin() { return Set.of("MANAGER","HQ").contains(role); }
        void requireCatalogAdmin() { if(!catalogAdmin()) throw ApiException.forbidden(); }
        void requireManager() { if(!manager()) throw ApiException.forbidden(); }
        void requireStock() { if(!stock()) throw ApiException.forbidden(); }
    }
    Actor actor() {
        String username=SecurityContextHolder.getContext().getAuthentication().getName();
        return db.query("SELECT id,tenant_id,username,display_name FROM app_users WHERE username=? AND enabled=true",
            (rs,i)->new Actor(rs.getObject(1,UUID.class),rs.getObject(2,UUID.class),rs.getString(3),rs.getString(4)),username)
            .stream().findFirst().orElseThrow(()->new ApiException(401,"UNAUTHENTICATED","账号已停用，请重新登录"));
    }
    Scope scope(UUID propertyId) {
        Actor a=actor();
        String role=db.query("SELECT role_code FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND (valid_until IS NULL OR valid_until>now())",
            (rs,i)->rs.getString(1),a.tenantId(),propertyId,a.id()).stream().findFirst().orElseThrow(ApiException::forbidden);
        return new Scope(a,propertyId,role);
    }
    boolean tenantAdmin(Actor actor){return Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM tenant_administrators WHERE tenant_id=? AND user_id=?)",Boolean.class,actor.tenantId(),actor.id()));}
    Map<String,Object> location(Scope s,UUID id) {
        var location=one("SELECT id,name,kind,enabled FROM locations WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),s.propertyId(),id);
        if(!Boolean.TRUE.equals(location.get("enabled")))throw ApiException.conflict("该位置已停用，请选择可用位置");
        return location;
    }
    Map<String,Object> one(String sql,Object... args) {
        return db.queryForList(sql,args).stream().findFirst().orElseThrow(ApiException::missing);
    }
}
