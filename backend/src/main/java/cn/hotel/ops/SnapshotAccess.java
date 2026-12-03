package cn.hotel.ops;

import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class SnapshotAccess {
    private final Access access;private final JdbcTemplate db;
    SnapshotAccess(Access access,JdbcTemplate db){this.access=access;this.db=db;}
    List<UUID> properties(UUID id){return db.query("SELECT property_id FROM linen_group_snapshot_properties WHERE snapshot_id=? ORDER BY property_id",(r,n)->r.getObject(1,UUID.class),id);}
    Map<String,Object> record(UUID id,boolean lock,boolean ownerOnly){var a=access.actor();var r=access.one("SELECT * FROM linen_group_snapshots WHERE tenant_id=? AND id=?",a.tenantId(),id);String basis="OWNER";
        if(!a.id().equals(r.get("created_by"))){if(ownerOnly)throw ApiException.missing();var reviews=db.queryForList("SELECT id FROM linen_snapshot_reviews WHERE snapshot_id=? AND reviewer_id=? AND status IN ('REVIEW','APPROVED')"+(lock?" FOR SHARE":""),id,a.id());
            if(!reviews.isEmpty())basis="DESIGNATED_REVIEWER";else{var shares=db.queryForList("SELECT g.id FROM linen_snapshot_shares g JOIN linen_snapshot_reviews v ON v.id=g.review_id WHERE g.snapshot_id=? AND g.recipient_id=? AND g.status='ACTIVE' AND g.expires_at>now() AND v.status='APPROVED'"+(lock?" FOR SHARE OF g,v":""),id,a.id());if(shares.isEmpty())throw ApiException.missing();basis="NAMED_SHARE";}}
        checkUser(a.id(),properties(id),basis.equals("DESIGNATED_REVIEWER"),lock);r.put("access_basis",basis);return r;}
    void checkUser(UUID user,List<UUID> properties,boolean reviewer,boolean lock){var a=access.actor();var users=db.queryForList("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled"+(lock?" FOR SHARE":""),a.tenantId(),user);if(users.isEmpty())throw ApiException.forbidden();for(UUID property:properties){var rows=db.queryForList("SELECT role_code FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND (valid_until IS NULL OR valid_until>now())"+(lock?" FOR SHARE":""),a.tenantId(),property,user);if(rows.isEmpty()||!(reviewer?Set.of("MANAGER","HQ"):Set.of("MANAGER","SUPERVISOR","HQ")).contains(rows.getFirst().get("role_code")))throw ApiException.forbidden();}}
    Map<String,Object> serialized(UUID id){return access.one("SELECT id FROM linen_group_snapshots WHERE tenant_id=? AND id=? FOR UPDATE",access.actor().tenantId(),id);}
    void audit(UUID snapshot,UUID object,String action,Map<String,Object> details,Journal journal){for(UUID p:properties(snapshot))journal.record(access.scope(p),object,action,details);}
}
