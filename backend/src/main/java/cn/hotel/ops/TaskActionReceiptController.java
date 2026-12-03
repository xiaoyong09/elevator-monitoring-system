package cn.hotel.ops;

import java.util.*;
import org.springframework.http.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

/** A receipt reports a past transaction; it never bypasses current task or actor permissions. */
@RestController
@RequestMapping("/api/properties/{propertyId}/tasks/{taskId}/action-commands")
class TaskActionReceiptController {
    private final Access access;private final TaskService tasks;private final Idempotency idem;
    TaskActionReceiptController(Access access,TaskService tasks,Idempotency idem){this.access=access;this.tasks=tasks;this.idem=idem;}
    @GetMapping("/{kind}/{key}") @Transactional(readOnly=true)
    ResponseEntity<Map<String,Object>> receipt(@PathVariable UUID propertyId,@PathVariable UUID taskId,@PathVariable String kind,@PathVariable String key,@RequestHeader("X-Expected-Actor") UUID actor){
        var scope=access.scope(propertyId);
        if(!scope.actor().id().equals(actor))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");
        var task=tasks.detail(propertyId,taskId);
        String operation=switch(kind){case "TRANSITION"->"TASK_TRANSITION_"+taskId;case "CLEANING_START"->{if(!"CLEANING".equals(task.get("category")))throw ApiException.invalid("仅清洁作业支持开工请求");yield "CLEANING_START_"+taskId;}default->throw ApiException.invalid("未知任务操作类型");};
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(idem.operationReceipt(scope,operation,key));
    }
}
