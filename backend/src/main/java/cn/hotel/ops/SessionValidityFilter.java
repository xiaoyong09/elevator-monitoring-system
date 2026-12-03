package cn.hotel.ops;

import java.io.IOException;
import java.util.Set;
import jakarta.servlet.*;
import jakarta.servlet.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.filter.OncePerRequestFilter;

/** Validate database epoch on every authenticated request, including documentation and media. */
class SessionValidityFilter extends OncePerRequestFilter {
    private final JdbcTemplate db;
    SessionValidityFilter(JdbcTemplate db){this.db=db;}
    @Override protected void doFilterInternal(HttpServletRequest request,HttpServletResponse response,FilterChain chain)throws ServletException,IOException {
        var authentication=SecurityContextHolder.getContext().getAuthentication();
        if(authentication!=null&&authentication.getPrincipal() instanceof SessionIdentity identity){
            var rows=db.queryForList("SELECT enabled,auth_version,password_change_required FROM app_users WHERE tenant_id=? AND id=?",identity.tenantId(),identity.id());
            if(rows.isEmpty()||!Boolean.TRUE.equals(rows.getFirst().get("enabled"))||((Number)rows.getFirst().get("auth_version")).intValue()!=identity.authVersion()){
                SecurityContextHolder.clearContext();var session=request.getSession(false);if(session!=null)session.invalidate();
                write(response,401,"SESSION_REVOKED","账号状态或密码已变更，请重新登录");return;
            }
            if(Boolean.TRUE.equals(rows.getFirst().get("password_change_required"))&&!Set.of("/api/auth/me","/api/auth/csrf","/api/auth/password","/api/auth/logout").contains(request.getServletPath())){
                write(response,403,"PASSWORD_CHANGE_REQUIRED","请先修改临时密码，再使用业务功能");return;
            }
        }
        chain.doFilter(request,response);
    }
    private void write(HttpServletResponse response,int status,String code,String message)throws IOException{
        response.setStatus(status);response.setContentType("application/json;charset=UTF-8");
        response.setHeader("Cache-Control","no-store");response.getWriter().write("{\"code\":\""+code+"\",\"message\":\""+message+"\"}");
    }
}
