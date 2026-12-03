package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Shared PostgreSQL counters also cover unknown usernames and requests after application restart. */
@Service
class LoginRateLimiter {
    private final JdbcTemplate db;private final boolean enabled;
    LoginRateLimiter(JdbcTemplate db,@Value("${ops.login-rate-limit-enabled:true}")boolean enabled){this.db=db;this.enabled=enabled;}
    record Decision(boolean allowed,int retryAfterSeconds){}
    @Transactional Decision reserve(String username,String address){
        if(!enabled)return new Decision(true,0);
        // Always lock in this order. Address limits cover username rotation; account limits cover IP rotation.
        int addressRemaining=reserveBucket("address:"+address,60);
        int accountRemaining=reserveBucket("account:"+username,10);
        return new Decision(addressRemaining==0&&accountRemaining==0,Math.max(addressRemaining,accountRemaining));
    }
    private int reserveBucket(String source,int maximum){
        String hash=hash(source);
        var row=db.queryForMap("INSERT INTO login_rate_limits(bucket_sha256,attempts) VALUES(?,1) ON CONFLICT(bucket_sha256) DO UPDATE SET attempts=CASE WHEN login_rate_limits.window_started_at<=now()-interval '15 minutes' THEN 1 ELSE LEAST(login_rate_limits.attempts+1,1000000) END,window_started_at=CASE WHEN login_rate_limits.window_started_at<=now()-interval '15 minutes' THEN now() ELSE login_rate_limits.window_started_at END RETURNING attempts,GREATEST(1,ceil(extract(epoch FROM window_started_at+interval '15 minutes'-now())))::integer AS retry_after",hash);
        return ((Number)row.get("attempts")).intValue()<=maximum?0:((Number)row.get("retry_after")).intValue();
    }
    static String hash(String value){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));}catch(Exception e){throw new IllegalStateException(e);}}
}
