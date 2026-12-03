package cn.hotel.ops;

import java.net.*;
import java.net.http.*;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;
import com.fasterxml.jackson.databind.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import static org.assertj.core.api.Assertions.*;

/** Real PostgreSQL counters and real HTTP security; existing developer accounts are never changed. */
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT)
class PilotFoundationIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){
        String url=System.getenv("OPS_DB_URL");
        if(url==null||!url.endsWith("/hotel_ops_test"))throw new IllegalStateException("Use the isolated hotel_ops_test database");
        r.add("server.servlet.session.cookie.secure",()->false);
        r.add("ops.login-rate-limit-enabled",()->true);
        r.add("ops.notifications-worker-enabled",()->false);
        r.add("ops.membership-expiry-enabled",()->false);
        r.add("ops.maintenance-worker-enabled",()->false);
        r.add("ops.patrol-reminder-worker-enabled",()->false);
        r.add("ops.storage",()->"../.local/pilot-test-uploads");
    }
    @Autowired JdbcTemplate db;
    @Autowired LoginRateLimiter limiter;
    @Autowired InitialTenantBootstrap bootstrap;
    @Autowired ObjectMapper json;
    @LocalServerPort int port;

    @Test void pilotLoginAccountLimitPersistsAcrossClientAddresses(){
        String account="account-"+UUID.randomUUID();
        for(int i=0;i<10;i++)assertThat(limiter.reserve(account,"ip-"+UUID.randomUUID()).allowed()).isTrue();
        var denied=limiter.reserve(account,"ip-"+UUID.randomUUID());
        assertThat(denied.allowed()).isFalse();assertThat(denied.retryAfterSeconds()).isBetween(1,900);
        assertThat(db.queryForObject("SELECT attempts FROM login_rate_limits WHERE bucket_sha256=?",Integer.class,LoginRateLimiter.hash("account:"+account))).isEqualTo(11);
    }
    @Test void pilotLoginAddressLimitCoversRotatingUnknownAccounts(){
        String address="ip-"+UUID.randomUUID();
        for(int i=0;i<60;i++)assertThat(limiter.reserve("unknown-"+UUID.randomUUID(),address).allowed()).isTrue();
        assertThat(limiter.reserve("unknown-"+UUID.randomUUID(),address).allowed()).isFalse();
    }
    @Test void pilotLoginExpiredWindowResetsWithoutChangingSystemClock(){
        String account="account-"+UUID.randomUUID(),address="ip-"+UUID.randomUUID();
        for(int i=0;i<11;i++)limiter.reserve(account,address);
        db.update("UPDATE login_rate_limits SET window_started_at=now()-interval '16 minutes' WHERE bucket_sha256 IN (?,?)",LoginRateLimiter.hash("account:"+account),LoginRateLimiter.hash("address:"+address));
        assertThat(limiter.reserve(account,address).allowed()).isTrue();
        assertThat(db.queryForObject("SELECT attempts FROM login_rate_limits WHERE bucket_sha256=?",Integer.class,LoginRateLimiter.hash("account:"+account))).isEqualTo(1);
    }
    @Test void pilotLoginConcurrentReservationsNeverExceedAccountCapacity()throws Exception{
        String account="concurrent-"+UUID.randomUUID();
        try(var executor=Executors.newVirtualThreadPerTaskExecutor()){
            var calls=new ArrayList<Callable<Boolean>>();
            for(int i=0;i<16;i++)calls.add(()->limiter.reserve(account,"ip-"+UUID.randomUUID()).allowed());
            int allowed=0;for(var future:executor.invokeAll(calls))if(future.get())allowed++;
            assertThat(allowed).isEqualTo(10);
        }
    }
    @Test void pilotLoginHttpRequiresCsrfThenReturnsExplicitRateLimit()throws Exception{
        // Isolate the shared loopback bucket for this fixture without touching other bucket identities.
        db.update("DELETE FROM login_rate_limits WHERE bucket_sha256=?",LoginRateLimiter.hash("address:127.0.0.1"));
        var cookies=new CookieManager(null,CookiePolicy.ACCEPT_ALL);
        var client=HttpClient.newBuilder().cookieHandler(cookies).connectTimeout(Duration.ofSeconds(5)).build();
        String base="http://127.0.0.1:"+port,account="unknown-"+UUID.randomUUID();
        String body="username="+account+"&password=not-a-real-credential";
        var noCsrf=client.send(HttpRequest.newBuilder(URI.create(base+"/api/auth/login")).header("Content-Type","application/x-www-form-urlencoded").POST(HttpRequest.BodyPublishers.ofString(body)).build(),HttpResponse.BodyHandlers.ofString());
        assertThat(noCsrf.statusCode()).isEqualTo(403);
        var token=json.readTree(client.send(HttpRequest.newBuilder(URI.create(base+"/api/auth/csrf")).GET().build(),HttpResponse.BodyHandlers.ofString()).body());
        for(int i=0;i<10;i++)assertThat(client.send(HttpRequest.newBuilder(URI.create(base+"/api/auth/login")).header("Content-Type","application/x-www-form-urlencoded").header(token.get("header").asText(),token.get("token").asText()).POST(HttpRequest.BodyPublishers.ofString(body)).build(),HttpResponse.BodyHandlers.ofString()).statusCode()).isEqualTo(401);
        var denied=client.send(HttpRequest.newBuilder(URI.create(base+"/api/auth/login")).header("Content-Type","application/x-www-form-urlencoded").header(token.get("header").asText(),token.get("token").asText()).POST(HttpRequest.BodyPublishers.ofString(body)).build(),HttpResponse.BodyHandlers.ofString());
        assertThat(denied.statusCode()).isEqualTo(429);assertThat(denied.headers().firstValue("Retry-After")).isPresent();
        assertThat(json.readTree(denied.body()).get("code").asText()).isEqualTo("LOGIN_RATE_LIMITED");
        assertThat(denied.headers().firstValue("Cache-Control").orElse("")).contains("no-store");
    }
    @Test void pilotBootstrapRefusesExistingInstallationWithoutAnyMutation(){
        long tenants=db.queryForObject("SELECT count(*) FROM tenants",Long.class),users=db.queryForObject("SELECT count(*) FROM app_users",Long.class);
        if(tenants==0){UUID tenant=UUID.randomUUID();db.update("INSERT INTO tenants(id,name) VALUES(?,?)",tenant,"bootstrap-refusal-"+tenant);tenants++;}
        assertThatThrownBy(()->bootstrap.initialize("组织","门店","PILOT",10,"pilot.admin","管理员","Random_"+UUID.randomUUID())).isInstanceOf(IllegalStateException.class).hasMessageContaining("empty installation");
        assertThat(db.queryForObject("SELECT count(*) FROM tenants",Long.class)).isEqualTo(tenants);
        assertThat(db.queryForObject("SELECT count(*) FROM app_users",Long.class)).isEqualTo(users);
        assertThat(db.queryForObject("SELECT count(*) FROM installation_bootstrap",Long.class)).isZero();
    }
    @Test void pilotBootstrapRejectsInvalidIdentityAndOverlongUtf8Passwords(){
        assertThatThrownBy(()->bootstrap.initialize("组织","门店","PILOT",10,"pilot.admin","管理员","短密码")).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(()->bootstrap.initialize("组织","门店","PILOT",10,"pilot.admin","管理员","汉".repeat(25))).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(()->bootstrap.initialize("组织","门店","bad code",10,"pilot.admin","管理员","Random_"+UUID.randomUUID())).isInstanceOf(IllegalArgumentException.class);
        assertThat(db.queryForObject("SELECT count(*) FROM installation_bootstrap",Long.class)).isZero();
    }
}
