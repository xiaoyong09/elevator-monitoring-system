package cn.hotel.ops;

import java.util.*;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/tasks")
class TaskController {
    private final TaskService tasks;private final Access access;
    TaskController(TaskService tasks,Access access){this.tasks=tasks;this.access=access;}
    @GetMapping List<Map<String,Object>> list(@PathVariable UUID propertyId){return tasks.list(propertyId);}
    @GetMapping("/{id}") Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable UUID id){return tasks.detail(propertyId,id);}
    @PostMapping Map<String,Object> create(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@RequestHeader(value="X-Expected-Actor",required=false) UUID expectedActor,@Valid @RequestBody TaskService.Create r){
        if(expectedActor!=null&&!expectedActor.equals(access.actor().id()))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新登录核对草稿");
        return tasks.create(propertyId,key,r);
    }
    @PostMapping("/{id}/transitions") Map<String,Object> transition(@PathVariable UUID propertyId,@PathVariable UUID id,@RequestHeader(value="Idempotency-Key",required=false)String key,@RequestHeader(value="X-Expected-Actor",required=false)UUID expectedActor,@Valid @RequestBody TaskService.Transition r){
        if(expectedActor!=null&&!expectedActor.equals(access.actor().id()))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，请重新核对原请求");
        return tasks.transition(propertyId,id,key,r);
    }
}
