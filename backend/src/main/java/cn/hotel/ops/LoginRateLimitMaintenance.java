package cn.hotel.ops;

import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.*;
import org.springframework.stereotype.Component;

@Component @ConditionalOnWebApplication @EnableScheduling
class LoginRateLimitMaintenance {
    private final JdbcTemplate db;
    LoginRateLimitMaintenance(JdbcTemplate db){this.db=db;}
    @Scheduled(fixedDelay=3600000,initialDelay=3600000)
    public void clean(){db.update("DELETE FROM login_rate_limits WHERE window_started_at<now()-interval '24 hours'");}
}
