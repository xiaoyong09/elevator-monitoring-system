package cn.hotel.ops;

import java.util.*;
import org.springframework.stereotype.Component;

/** Replays and receipt lookups use the same current inspection/source visibility. */
@Component
class InspectionCommandAccess {
    private final Access access;private final TaskService tasks;
    InspectionCommandAccess(Access access,TaskService tasks){this.access=access;this.tasks=tasks;}
    void visible(Access.Scope s,UUID inspection){
        var row=access.one("SELECT inspector_id,cleaning_task_id,patrol_item_id FROM inspections WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),inspection);
        if(!s.manager()&&!s.actor().id().equals(row.get("inspector_id")))throw ApiException.missing();
        if(row.get("patrol_item_id")!=null)s.requireManager();
        if(row.get("cleaning_task_id")!=null)tasks.detail(s.propertyId(),(UUID)row.get("cleaning_task_id"));
    }
    void receiptVisible(Access.Scope s,Map<String,Object> receipt){
        if("COMMITTED".equals(receipt.get("state")))visible(s,UUID.fromString(((Map<?,?>)receipt.get("result")).get("id").toString()));
    }
}
