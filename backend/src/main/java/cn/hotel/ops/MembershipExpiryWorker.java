package cn.hotel.ops;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.*;
import org.springframework.stereotype.Component;

@Component
@EnableScheduling
@ConditionalOnProperty(name="ops.membership-expiry-enabled",havingValue="true",matchIfMissing=true)
class MembershipExpiryWorker {
    private final MembershipExpiry expiry;
    MembershipExpiryWorker(MembershipExpiry expiry){this.expiry=expiry;}
    @Scheduled(fixedDelayString="${ops.membership-expiry-delay-ms:30000}",initialDelayString="${ops.membership-expiry-delay-ms:30000}")
    public void run(){expiry.expire();}
}
