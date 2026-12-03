package cn.hotel.ops;

import java.nio.file.*;
import org.springframework.boot.*;
import org.springframework.context.annotation.Profile;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;
import org.springframework.jdbc.core.JdbcTemplate;

@Component @Profile("pilot")
class PilotEnvironmentValidation implements ApplicationRunner {
    private final Environment env;private final JdbcTemplate db;
    PilotEnvironmentValidation(Environment env,JdbcTemplate db){this.env=env;this.db=db;}
    @Override public void run(ApplicationArguments arguments)throws Exception{
        if(env.matchesProfiles("dev","bootstrap","test"))throw new IllegalStateException("Pilot cannot run with development, test or bootstrap profiles");
        if(!env.getProperty("server.ssl.enabled",Boolean.class,false)||!env.getProperty("server.servlet.session.cookie.secure",Boolean.class,false)||!env.getProperty("ops.login-rate-limit-enabled",Boolean.class,false))throw new IllegalStateException("Pilot requires HTTPS, Secure session cookies and login rate limiting");
        String database=env.getRequiredProperty("spring.datasource.url");
        if(database.endsWith("/hotel_ops")||database.endsWith("/hotel_ops_test"))throw new IllegalStateException("Pilot requires a dedicated database");
        Path storage=Path.of(env.getRequiredProperty("ops.storage"));
        if(!storage.isAbsolute()||!Files.isDirectory(storage)||!Files.isWritable(storage))throw new IllegalStateException("Pilot photo storage must be an existing writable absolute directory");
        if(!Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM installation_bootstrap WHERE singleton)",Boolean.class)))throw new IllegalStateException("Pilot installation has not completed its initial offline bootstrap");
    }
}
