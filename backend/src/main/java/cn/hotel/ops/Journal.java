package cn.hotel.ops;

import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
class Journal {
    private final JdbcTemplate db;private final ObjectMapper json;
    Journal(JdbcTemplate db,ObjectMapper json) {this.db=db;this.json=json;}
    void record(Access.Scope s,UUID object,String action,Map<String,Object> details) {
        try {
            String payload=json.writeValueAsString(details);
            db.update("INSERT INTO audit_events(id,tenant_id,property_id,actor_id,object_id,action,details) VALUES(?,?,?,?,?,?,?::jsonb)",
                UUID.randomUUID(),s.actor().tenantId(),s.propertyId(),s.actor().id(),object,action,payload);
            db.update("INSERT INTO outbox(id,tenant_id,property_id,object_id,event_type,payload) VALUES(?,?,?,?,?,?::jsonb)",
                UUID.randomUUID(),s.actor().tenantId(),s.propertyId(),object,action,payload);
        } catch(com.fasterxml.jackson.core.JsonProcessingException e) {throw new IllegalStateException(e);}
    }
}
