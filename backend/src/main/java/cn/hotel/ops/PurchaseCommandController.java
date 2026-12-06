package cn.hotel.ops;

import java.util.*;
import org.springframework.http.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

/** Receipts/cancellation have the same current scope and functional access as original writes. */
@RestController @RequestMapping("/api/properties/{propertyId}/purchases/commands")
class PurchaseCommandController {
    private final Access access;private final PurchaseController purchases;private final Idempotency idem;
    PurchaseCommandController(Access a,PurchaseController p,Idempotency i){access=a;purchases=p;idem=i;}
    private Access.Scope authorize(UUID property,String action,UUID target,UUID expected){
        var s=access.scope(property);if(!s.actor().id().equals(expected))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请核对原请求");
        if(!Set.of("create","edit","submit","return","approve","receive","end").contains(action))throw ApiException.invalid("未知采购操作");
        if("create".equals(action)){if(target!=null)throw ApiException.invalid("新建采购没有原单编号");}
        else{if(target==null)throw ApiException.invalid("需要原采购单编号");purchases.detail(property,target);}
        if(Set.of("return","approve").contains(action))s.requireCatalogAdmin();if("receive".equals(action))s.requireStock();return s;
    }
    private String operation(String action,UUID target){return "PURCHASE_"+action.toUpperCase(Locale.ROOT)+(target==null?"":"_"+target);}
    @GetMapping("/{action}/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> receipt(@PathVariable UUID propertyId,@PathVariable String action,@PathVariable String key,@RequestParam(required=false)UUID target,@RequestHeader("X-Expected-Actor")UUID actor){var s=authorize(propertyId,action,target,actor);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(s,operation(action,target),key));}
    @PostMapping("/{action}/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> cancel(@PathVariable UUID propertyId,@PathVariable String action,@PathVariable String key,@RequestParam(required=false)UUID target,@RequestHeader("X-Expected-Actor")UUID actor){var s=authorize(propertyId,action,target,actor);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.cancelOperation(s,operation(action,target),key));}
}
