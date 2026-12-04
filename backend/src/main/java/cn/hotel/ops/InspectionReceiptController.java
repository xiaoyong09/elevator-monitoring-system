package cn.hotel.ops;

import java.util.*;
import org.springframework.http.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

/** A past receipt is available only to its actor under current resource permissions. */
@RestController
@RequestMapping("/api/properties/{propertyId}")
class InspectionReceiptController {
    private final Access access;private final Idempotency idem;private final TaskService tasks;
    InspectionReceiptController(Access access,Idempotency idem,TaskService tasks){this.access=access;this.idem=idem;this.tasks=tasks;}
    private Access.Scope scope(UUID property,UUID actor){
        var s=access.scope(property);
        if(!s.actor().id().equals(actor))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");
        return s;
    }
    private void visible(Access.Scope s,UUID inspection){
        var row=access.one("SELECT inspector_id,cleaning_task_id,patrol_item_id FROM inspections WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),inspection);
        if(!s.manager()&&!s.actor().id().equals(row.get("inspector_id")))throw ApiException.missing();
        if(row.get("patrol_item_id")!=null)s.requireManager();
        if(row.get("cleaning_task_id")!=null)tasks.detail(s.propertyId(),(UUID)row.get("cleaning_task_id"));
    }
    @GetMapping("/inspection-commands/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> submitted(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=scope(propertyId,actor);var receipt=idem.operationReceipt(s,"INSPECTION_SUBMIT",key);
        if("COMMITTED".equals(receipt.get("state")))visible(s,UUID.fromString(((Map<?,?>)receipt.get("result")).get("id").toString()));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(receipt);
    }
    @GetMapping("/inspections/{id}/review-commands/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> reviewed(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=scope(propertyId,actor);s.requireManager();visible(s,id);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(s,"INSPECTION_REVIEW_"+id,key));
    }
    @PostMapping("/inspection-commands/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> cancelSubmit(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=scope(propertyId,actor);var receipt=idem.cancelOperation(s,"INSPECTION_SUBMIT",key);
        if("COMMITTED".equals(receipt.get("state")))visible(s,UUID.fromString(((Map<?,?>)receipt.get("result")).get("id").toString()));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(receipt);
    }
    @PostMapping("/inspections/{id}/review-commands/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> cancelReview(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=scope(propertyId,actor);s.requireManager();visible(s,id);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.cancelOperation(s,"INSPECTION_REVIEW_"+id,key));
    }
}
