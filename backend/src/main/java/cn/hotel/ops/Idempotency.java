package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.function.Supplier;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
class Idempotency {
    private final JdbcTemplate db;private final ObjectMapper json;
    Idempotency(JdbcTemplate db,ObjectMapper json) { this.db=db;this.json=json; }
    Map<String,Object> execute(Access.Scope s,String operation,String key,Object request,Supplier<Map<String,Object>> action) {
        validateKey(key);
        try {
            String hash=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(json.writeValueAsBytes(request)));
            db.update("INSERT INTO idempotency_records(tenant_id,property_id,actor_id,operation,request_key,request_hash) VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                s.actor().tenantId(),s.propertyId(),s.actor().id(),operation,key,hash);
            var row=db.queryForMap("SELECT state,request_hash,response::text AS response FROM idempotency_records WHERE property_id=? AND actor_id=? AND operation=? AND request_key=? FOR UPDATE",
                s.propertyId(),s.actor().id(),operation,key);
            if("CANCELLED".equals(row.get("state")))throw new ApiException(409,"COMMAND_CANCELLED","这个请求已停止提交，请重新编辑后使用新请求");
            if(!hash.equals(row.get("request_hash"))) throw ApiException.conflict("同一幂等键不能用于不同请求");
            if(row.get("response")!=null) return json.readValue(row.get("response").toString(),new TypeReference<>(){});
            Map<String,Object> result=action.get();
            db.update("UPDATE idempotency_records SET response=?::jsonb WHERE property_id=? AND actor_id=? AND operation=? AND request_key=?",
                json.writeValueAsString(result),s.propertyId(),s.actor().id(),operation,key);
            return result;
        } catch(ApiException e) { throw e; }
        catch(com.fasterxml.jackson.core.JsonProcessingException|java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
    void validateKey(String key){if(key==null||!key.matches("[A-Za-z0-9_-]{8,100}"))throw ApiException.invalid("需要8—100位的有效 Idempotency-Key");}
    Map<String,Object> taskReceipt(Access.Scope scope,String key){
        validateKey(key);
        var rows=db.queryForList("SELECT state,response::text AS response FROM idempotency_records WHERE tenant_id=? AND property_id=? AND actor_id=? AND operation='TASK_CREATE' AND request_key=?",scope.actor().tenantId(),scope.propertyId(),scope.actor().id(),key);
        if(rows.isEmpty())return Map.of("state","NOT_FOUND");
        return receipt(rows.getFirst());
    }
    Map<String,Object> operationReceipt(Access.Scope scope,String operation,String key){
        validateKey(key);
        var rows=db.queryForList("SELECT state,response::text AS response FROM idempotency_records WHERE tenant_id=? AND property_id=? AND actor_id=? AND operation=? AND request_key=?",scope.actor().tenantId(),scope.propertyId(),scope.actor().id(),operation,key);
        return rows.isEmpty()?Map.of("state","NOT_FOUND"):receipt(rows.getFirst());
    }
    Map<String,Object> cancelTaskCommand(Access.Scope scope,String key){
        validateKey(key);
        // A cancellation inserts the same unique key as a create. An in-flight create must commit or
        // roll back before this can proceed; a late create can never bypass the cancellation marker.
        int inserted=db.update("INSERT INTO idempotency_records(tenant_id,property_id,actor_id,operation,request_key,request_hash,state,cancelled_at) VALUES(?,?,?,'TASK_CREATE',?,'CANCELLED_BEFORE_EXECUTION','CANCELLED',now()) ON CONFLICT DO NOTHING",scope.actor().tenantId(),scope.propertyId(),scope.actor().id(),key);
        var row=db.queryForMap("SELECT state,response::text AS response FROM idempotency_records WHERE tenant_id=? AND property_id=? AND actor_id=? AND operation='TASK_CREATE' AND request_key=? FOR UPDATE",scope.actor().tenantId(),scope.propertyId(),scope.actor().id(),key);
        if(row.get("response")!=null)return receipt(row);
        boolean changed=inserted==1||!"CANCELLED".equals(row.get("state"));
        if(changed&&inserted==0)db.update("UPDATE idempotency_records SET state='CANCELLED',cancelled_at=now() WHERE tenant_id=? AND property_id=? AND actor_id=? AND operation='TASK_CREATE' AND request_key=?",scope.actor().tenantId(),scope.propertyId(),scope.actor().id(),key);
        return Map.of("state","CANCELLED","changed",changed);
    }
    private Map<String,Object> receipt(Map<String,Object> row){
        if("CANCELLED".equals(row.get("state")))return Map.of("state","CANCELLED");
        if(row.get("response")==null)return Map.of("state","NOT_FOUND");
        try{return Map.of("state","COMMITTED","result",json.readValue(row.get("response").toString(),new TypeReference<Map<String,Object>>(){}));}catch(com.fasterxml.jackson.core.JsonProcessingException e){throw new IllegalStateException(e);}
    }
}
