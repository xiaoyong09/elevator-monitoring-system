package cn.hotel.ops;

import java.io.Serializable;
import java.util.*;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.userdetails.UserDetails;

record SessionIdentity(UUID id,UUID tenantId,String username,String password,boolean enabled,int authVersion) implements UserDetails,Serializable {
    @Override public Collection<? extends GrantedAuthority> getAuthorities(){return List.of(new SimpleGrantedAuthority("ROLE_USER"));}
    @Override public String getUsername(){return username;}
    @Override public String getPassword(){return password;}
    @Override public boolean isEnabled(){return enabled;}
}
