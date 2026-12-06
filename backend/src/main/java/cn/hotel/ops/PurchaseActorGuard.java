package cn.hotel.ops;

import java.util.*;
import jakarta.servlet.http.*;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.*;
import org.springframework.web.servlet.config.annotation.*;

/** Optional for old clients; recovery clients always pin the initiating actor. */
@Configuration
class PurchaseActorGuard implements WebMvcConfigurer {
    private final Access access;PurchaseActorGuard(Access access){this.access=access;}
    @Override public void addInterceptors(InterceptorRegistry registry){registry.addInterceptor(new HandlerInterceptor(){
        @Override public boolean preHandle(HttpServletRequest r,HttpServletResponse response,Object handler){
            String expected=r.getHeader("X-Expected-Actor");
            if("POST".equals(r.getMethod())&&expected!=null&&!access.actor().id().toString().equals(expected))throw new ApiException(409,"ACTOR_CHANGED","登录账号已改变，不能替原账号提交采购");return true;
        }
    }).addPathPatterns("/api/properties/*/purchases","/api/properties/*/purchases/**");}
}
