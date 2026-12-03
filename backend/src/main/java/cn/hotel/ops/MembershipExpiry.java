package cn.hotel.ops;

import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class MembershipExpiry {
    private final JdbcTemplate db;private final TaskHandover handover;private final ObjectMapper json;private final TransactionTemplate tx;
    MembershipExpiry(JdbcTemplate db,TaskHandover handover,ObjectMapper json,PlatformTransactionManager manager){this.db=db;this.handover=handover;this.json=json;this.tx=new TransactionTemplate(manager);}
    int expire(){
        var candidates=db.queryForList("SELECT tenant_id,property_id,user_id FROM memberships WHERE enabled AND valid_until<=now() ORDER BY valid_until,property_id,user_id LIMIT 200");
        int count=0;
        for(var row:candidates)try{
            Boolean applied=tx.execute(status->{
                UUID tenant=(UUID)row.get("tenant_id"),property=(UUID)row.get("property_id"),user=(UUID)row.get("user_id");
                db.queryForMap("SELECT id FROM tenants WHERE id=? FOR UPDATE",tenant);
                db.queryForMap("SELECT id FROM app_users WHERE tenant_id=? AND id=? FOR UPDATE",tenant,user);
                int changed=db.update("UPDATE memberships SET enabled=false,version=version+1 WHERE tenant_id=? AND property_id=? AND user_id=? AND enabled AND valid_until<=now()",tenant,property,user);
                if(changed==0)return false;
                int tasks=handover.release(tenant,null,user,property,"临时门店授权已到期");
                String payload;try{payload=json.writeValueAsString(Map.of("propertyId",property,"returnedTasks",tasks,"reason","MEMBERSHIP_EXPIRED"));}catch(Exception e){throw new IllegalStateException(e);}
                db.update("INSERT INTO identity_audit(id,tenant_id,actor_id,executor,object_id,action,details) VALUES(?,?,NULL,'SYSTEM',?,'MEMBERSHIP_EXPIRED',?::jsonb)",UUID.randomUUID(),tenant,user,payload);
                return true;
            });
            if(Boolean.TRUE.equals(applied))count++;
        }catch(Exception e){LoggerFactory.getLogger(getClass()).error("Membership expiry failed tenant={} property={} user={}",row.get("tenant_id"),row.get("property_id"),row.get("user_id"),e);}
        return count;
    }
}
