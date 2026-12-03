package cn.hotel.ops;

import org.springframework.boot.*;
import org.springframework.context.annotation.Profile;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

/** An explicit non-web mode. Secrets come from the environment, never command-line arguments. */
@Component @Profile("bootstrap")
class BootstrapRunner implements ApplicationRunner {
    private final InitialTenantBootstrap bootstrap;private final Environment env;
    BootstrapRunner(InitialTenantBootstrap bootstrap,Environment env){this.bootstrap=bootstrap;this.env=env;}
    @Override public void run(ApplicationArguments arguments){
        if(env.matchesProfiles("dev","pilot")||!"none".equals(env.getProperty("spring.main.web-application-type")))throw new IllegalStateException("Bootstrap requires only its dedicated non-web profile");
        var result=bootstrap.initialize(required("OPS_INITIAL_TENANT"),required("OPS_INITIAL_STORE"),required("OPS_INITIAL_STORE_CODE"),Integer.parseInt(required("OPS_INITIAL_ROOMS")),required("OPS_INITIAL_USERNAME"),required("OPS_INITIAL_DISPLAY_NAME"),required("OPS_INITIAL_PASSWORD"));
        System.out.println("Initial installation "+(result.created()?"created":"already initialized; existing password preserved")+"; tenant="+result.tenantId()+" property="+result.propertyId()+" administrator="+result.adminId());
    }
    private String required(String name){String value=env.getProperty(name);if(value==null||value.isBlank())throw new IllegalStateException("Missing required bootstrap environment variable: "+name);return value;}
}
