package cn.hotel.ops;

import java.io.IOException;
import jakarta.servlet.*;
import jakarta.servlet.http.*;
import org.springframework.web.filter.OncePerRequestFilter;

class LoginRateLimitFilter extends OncePerRequestFilter {
    private final LoginRateLimiter limiter;
    LoginRateLimitFilter(LoginRateLimiter limiter){this.limiter=limiter;}
    @Override protected void doFilterInternal(HttpServletRequest request,HttpServletResponse response,FilterChain chain)throws ServletException,IOException{
        if("POST".equals(request.getMethod())&&"/api/auth/login".equals(request.getServletPath())){
            String username=request.getParameter("username");
            if(username==null||username.length()>100){write(response,401,"INVALID_CREDENTIALS","账号或密码不正确");return;}
            LoginRateLimiter.Decision decision;
            try{decision=limiter.reserve(username,request.getRemoteAddr());}
            catch(org.springframework.dao.DataAccessException e){write(response,503,"LOGIN_UNAVAILABLE","登录服务暂时不可用，请稍后重试");return;}
            if(!decision.allowed()){
                response.setHeader("Retry-After",Integer.toString(decision.retryAfterSeconds()));
                write(response,429,"LOGIN_RATE_LIMITED","登录尝试过于频繁，请稍后重试");return;
            }
        }
        chain.doFilter(request,response);
    }
    private static void write(HttpServletResponse response,int status,String code,String message)throws IOException{
        response.setStatus(status);response.setContentType("application/json;charset=UTF-8");response.setHeader("Cache-Control","no-store");
        response.getWriter().write("{\"code\":\""+code+"\",\"message\":\""+message+"\"}");
    }
}
