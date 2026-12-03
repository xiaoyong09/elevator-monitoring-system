package cn.hotel.ops;

import java.time.Duration;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.core.userdetails.*;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;

@Configuration
@ConditionalOnWebApplication(type=ConditionalOnWebApplication.Type.SERVLET)
class SecurityConfiguration {
    @Bean UserDetailsService users(JdbcTemplate db) {
        return username -> db.query("SELECT id,tenant_id,username,password_hash,enabled,auth_version FROM app_users WHERE username=?",(rs,i)->
            new SessionIdentity(rs.getObject(1,UUID.class),rs.getObject(2,UUID.class),rs.getString(3),rs.getString(4),rs.getBoolean(5),rs.getInt(6)),username)
            .stream().findFirst().orElseThrow(()->new UsernameNotFoundException("Invalid account"));
    }
    @Bean SecurityFilterChain security(HttpSecurity http,JdbcTemplate db,LoginRateLimiter limiter) throws Exception {
        http.addFilterAfter(new SessionValidityFilter(db),org.springframework.security.web.context.SecurityContextHolderFilter.class);
        http.addFilterAfter(new LoginRateLimitFilter(limiter),org.springframework.security.web.csrf.CsrfFilter.class);
        http.authorizeHttpRequests(a->a.requestMatchers("/","/index.html","/assets/**","/api/auth/csrf","/api/health","/actuator/health","/actuator/health/liveness","/actuator/health/readiness").permitAll().anyRequest().authenticated());
        // Session CSRF token is explicitly fetched by the same-origin client. Never disable CSRF for mutations.
        http.formLogin(f->f.loginProcessingUrl("/api/auth/login")
            .successHandler((req,res,auth)->{ res.setContentType("application/json;charset=UTF-8");res.getWriter().write("{\"authenticated\":true}"); })
            .failureHandler((req,res,e)->write(res,401,"INVALID_CREDENTIALS","账号或密码不正确")));
        http.logout(l->l.logoutUrl("/api/auth/logout").invalidateHttpSession(true).deleteCookies("JSESSIONID")
            .logoutSuccessHandler((req,res,auth)->res.setStatus(204)));
        http.exceptionHandling(e->e.authenticationEntryPoint((req,res,x)->write(res,401,"UNAUTHENTICATED","请先登录"))
            .accessDeniedHandler((req,res,x)->write(res,403,"FORBIDDEN","权限不足或请求验证已过期，请刷新")));
        http.requestCache(c->c.disable());
        http.headers(h->h.contentSecurityPolicy(c->c.policyDirectives("default-src 'self'; frame-ancestors 'none'; object-src 'none'")));
        return http.build();
    }
    private static void write(HttpServletResponse res,int status,String code,String message) throws java.io.IOException {
        res.setStatus(status);res.setContentType("application/json;charset=UTF-8");
        res.getWriter().write("{\"code\":\""+code+"\",\"message\":\""+message+"\"}");
    }
}
