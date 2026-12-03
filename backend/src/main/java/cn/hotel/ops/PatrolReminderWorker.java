package cn.hotel.ops;

import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
@ConditionalOnProperty(name="ops.patrol-reminder-worker-enabled",havingValue="true",matchIfMissing=true)
class PatrolReminderWorker {
    private final PatrolReminderScheduler scheduler;
    PatrolReminderWorker(PatrolReminderScheduler scheduler){this.scheduler=scheduler;}
    @Scheduled(fixedDelayString="${ops.patrol-reminder-delay-ms:10000}",initialDelayString="${ops.patrol-reminder-delay-ms:10000}")
    public void scan(){try{scheduler.scan();}catch(Exception failure){LoggerFactory.getLogger(getClass()).error("Patrol reminder scan failed; uncommitted candidates will retry",failure);}}
}
