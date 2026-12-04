package cn.hotel.ops;

import java.util.*;
import org.springframework.http.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/tasks/{taskId}/cleaning/supplies/commands/{action}/{key}")
class SupplyCommandController {
    private final Access access;private final MaterialResponsibility responsibility;private final CleaningWorkflow cleaning;private final Idempotency idem;
    SupplyCommandController(Access access,MaterialResponsibility responsibility,CleaningWorkflow cleaning,Idempotency idem){this.access=access;this.responsibility=responsibility;this.cleaning=cleaning;this.idem=idem;}
    private Access.Scope authorize(UUID property,UUID task,UUID actor,String action){
        var s=access.scope(property);if(!s.actor().id().equals(actor))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");
        if(!Set.of("initial","supplement").contains(action))throw ApiException.invalid("未知补物动作");
        var t=responsibility.supplyTask(s,task,false);if(!s.actor().id().equals(responsibility.responsible(t)))throw ApiException.forbidden();cleaning.requireSupplyScope(s,t);return s;
    }
    @GetMapping @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> receipt(@PathVariable UUID propertyId,@PathVariable UUID taskId,@PathVariable String action,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=authorize(propertyId,taskId,actor,action);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(s,"CLEANING_SUPPLY_"+action+"_"+taskId,key));
    }
    @PostMapping("/cancel") @Transactional
    ResponseEntity<Map<String,Object>> cancel(@PathVariable UUID propertyId,@PathVariable UUID taskId,@PathVariable String action,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=authorize(propertyId,taskId,actor,action);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.cancelOperation(s,"CLEANING_SUPPLY_"+action+"_"+taskId,key));
    }
}
