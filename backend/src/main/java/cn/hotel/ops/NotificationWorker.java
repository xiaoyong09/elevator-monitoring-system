package cn.hotel.ops;

import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.*;
import org.springframework.stereotype.Component;

@Component
@EnableScheduling
@ConditionalOnProperty(name="ops.notifications-worker-enabled",havingValue="true",matchIfMissing=true)
class NotificationWorker {
    private final NotificationDispatch dispatch;private final TaskReminderScheduler reminders;
    NotificationWorker(NotificationDispatch dispatch,TaskReminderScheduler reminders){this.dispatch=dispatch;this.reminders=reminders;}
    @Scheduled(fixedDelayString="${ops.notifications-dispatch-delay-ms:5000}",initialDelayString="${ops.notifications-dispatch-delay-ms:5000}")
    public void dispatch(){try{dispatch.runBatch(100);}catch(Exception e){LoggerFactory.getLogger(getClass()).error("Notification worker failed",e);}}
    @Scheduled(fixedDelayString="${ops.notifications-reminder-delay-ms:15000}",initialDelayString="${ops.notifications-reminder-delay-ms:15000}")
    public void remind(){try{reminders.scan();}catch(Exception e){LoggerFactory.getLogger(getClass()).error("Task reminder worker failed",e);}}
}
