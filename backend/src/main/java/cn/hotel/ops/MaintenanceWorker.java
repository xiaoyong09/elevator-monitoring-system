package cn.hotel.ops;

import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.*;
import org.springframework.stereotype.Component;

@Component
@EnableScheduling
@ConditionalOnProperty(name="ops.maintenance-worker-enabled",havingValue="true",matchIfMissing=true)
class MaintenanceWorker {
    private final MaintenanceScheduler scheduler;
    MaintenanceWorker(MaintenanceScheduler scheduler){this.scheduler=scheduler;}
    @Scheduled(fixedDelayString="${ops.maintenance-delay-ms:15000}",initialDelayString="${ops.maintenance-delay-ms:15000}")
    public void run(){try{scheduler.scan();}catch(Exception e){LoggerFactory.getLogger(getClass()).error("Maintenance scan failed",e);}}
}
