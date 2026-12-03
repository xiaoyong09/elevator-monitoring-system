package cn.hotel.ops;

import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/** The only configured delivery adapter. Persistence means locally available, not external delivery or read. */
@Service
class LocalInboxDelivery {
    private final JdbcTemplate db;
    LocalInboxDelivery(JdbcTemplate db){this.db=db;}
    void deliver(UUID event,UUID tenant,UUID property,UUID task,UUID recipient,String kind){
        db.update("INSERT INTO inbox_notifications(id,tenant_id,property_id,outbox_id,task_id,recipient_id,kind) VALUES(?,?,?,?,?,?,?) ON CONFLICT(outbox_id,recipient_id) DO NOTHING",UUID.randomUUID(),tenant,property,event,task,recipient,kind);
    }
}
