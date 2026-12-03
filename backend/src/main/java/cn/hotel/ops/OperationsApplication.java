package cn.hotel.ops;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class OperationsApplication {
    public static void main(String[] args) {
        var context=SpringApplication.run(OperationsApplication.class,args);
        if(context.getEnvironment().matchesProfiles("bootstrap"))System.exit(SpringApplication.exit(context));
    }
}
