package cn.hotel.ops;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/task-commands")
class TaskCommandController {
    private final Access access;private final Idempotency idem;private final TaskService tasks;private final Journal journal;
    TaskCommandController(Access access,Idempotency idem,TaskService tasks,Journal journal){this.access=access;this.idem=idem;this.tasks=tasks;this.journal=journal;}
    record Cancel(@NotBlank @Size(max=1000) String note){}
    @GetMapping("/{key}") ResponseEntity<Map<String,Object>> receipt(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor") UUID expectedActor){
        var scope=scope(propertyId,expectedActor);return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(visible(scope,idem.taskReceipt(scope,key)));
    }
    @PostMapping("/{key}/cancel") @Transactional
    ResponseEntity<Map<String,Object>> cancel(@PathVariable UUID propertyId,@PathVariable String key,@RequestHeader("X-Expected-Actor") UUID expectedActor,@Valid @RequestBody Cancel note){
        var scope=scope(propertyId,expectedActor);var result=idem.cancelTaskCommand(scope,key);
        if(Boolean.TRUE.equals(result.get("changed")))journal.record(scope,UUID.randomUUID(),"TASK_COMMAND_CANCELLED",Map.of("requestKey",key,"note",note.note(),"doesNotCancelExistingTask",true));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(visible(scope,result));
    }
    private Access.Scope scope(UUID propertyId,UUID expectedActor){var scope=access.scope(propertyId);if(!scope.actor().id().equals(expectedActor))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新登录核对草稿");return scope;}
    private Map<String,Object> visible(Access.Scope scope,Map<String,Object> receipt){
        if(!"COMMITTED".equals(receipt.get("state")))return Map.of("state",receipt.get("state"));
        @SuppressWarnings("unchecked") var result=(Map<String,Object>)receipt.get("result");
        var task=tasks.detail(scope.propertyId(),UUID.fromString(result.get("id").toString()));
        return Map.of("state","COMMITTED","task",Map.of("id",task.get("id"),"title",task.get("title"),"status",task.get("status"),"version",task.get("version")));
    }
}
