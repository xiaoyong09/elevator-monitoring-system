package cn.hotel.ops;

import java.util.*;
import org.springframework.http.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

/** A past receipt is available only to its actor under current resource permissions. */
@RestController
@RequestMapping("/api/properties/{propertyId}")
class InspectionReceiptController {
    private final Access access;private final Idempotency idem;private final InspectionCommandAccess commands;
    InspectionReceiptController(Access access,Idempotency idem,InspectionCommandAccess commands){this.access=access;this.idem=idem;this.commands=commands;}
    private Access.Scope scope(UUID property,UUID actor){
        var s=access.scope(property);
        if(!s.actor().id().equals(actor))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");
        return s;
    }
    @GetMapping("/inspection-commands/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> submitted(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=scope(propertyId,actor);var receipt=idem.operationReceipt(s,"INSPECTION_SUBMIT",key);
        commands.receiptVisible(s,receipt);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(receipt);
    }
    @GetMapping("/inspections/{id}/review-commands/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> reviewed(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=scope(propertyId,actor);s.requireManager();commands.visible(s,id);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(s,"INSPECTION_REVIEW_"+id,key));
    }
    @PostMapping("/inspection-commands/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> cancelSubmit(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=scope(propertyId,actor);var receipt=idem.cancelOperation(s,"INSPECTION_SUBMIT",key);
        commands.receiptVisible(s,receipt);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(receipt);
    }
    @PostMapping("/inspections/{id}/review-commands/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> cancelReview(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String key,@RequestHeader("X-Expected-Actor")UUID actor){
        var s=scope(propertyId,actor);s.requireManager();commands.visible(s,id);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.cancelOperation(s,"INSPECTION_REVIEW_"+id,key));
    }
}
