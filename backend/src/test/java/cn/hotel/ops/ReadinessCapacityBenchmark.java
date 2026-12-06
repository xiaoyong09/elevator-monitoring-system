package cn.hotel.ops;

import java.nio.file.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.context.*;
import static org.assertj.core.api.Assertions.*;

/** Explicitly selected benchmark, excluded from normal *Test regression discovery. */
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT)
class ReadinessCapacityBenchmark {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    record Sample(double milliseconds,int status){}
    @Test void tenStoresOneThousandRoomsOneHundredSessions()throws Exception{
        var f=new OperationsIntegrationTest();f.db=db;f.json=json;f.encoder=encoder;f.port=port;f.fixture();
        var sites=new ArrayList<UUID>();var rooms=new ArrayList<UUID>();var sessions=new ArrayList<OperationsIntegrationTest.Session>();
        // Synthetic data is seeded only in the database guarded by isolatedDatabase().
        for(int store=0;store<10;store++){
            UUID id=UUID.randomUUID();sites.add(id);db.update("INSERT INTO properties(id,tenant_id,name,code,room_count) VALUES(?,?,?, ?,100)",id,f.tenant,"合成容量店"+store,"CAP-"+f.suffix+"-"+store);
            db.update("INSERT INTO memberships(tenant_id,property_id,user_id,role_code) VALUES(?,?,?,'MANAGER')",f.tenant,id,f.managerId);
            for(int room=0;room<100;room++){UUID location=UUID.randomUUID();rooms.add(location);f.location(location,f.tenant,id,"R"+room,"ROOM");}
            UUID location=rooms.get(store*100);
            db.update("INSERT INTO tasks(id,tenant_id,property_id,location_id,title,description,category,priority,status,created_by,due_at) SELECT gen_random_uuid(),?,?,?,'合成容量任务'||n,'isolated benchmark','SERVICE','NORMAL','OPEN',?,now()+interval '1 day' FROM generate_series(1,1000) n",f.tenant,id,location,f.managerId);
        }
        for(int i=0;i<100;i++)sessions.add(f.login(f.managerName));
        var report=new LinkedHashMap<String,Object>();report.put("scope","isolated-local-http-capacity-reference-not-production-or-hotel-acceptance");report.put("stores",10);report.put("rooms",1000);report.put("seededTasks",10000);report.put("sessions",100);report.put("parallelRequests",100);report.put("databasePoolSize",4);report.put("checkedAt",Instant.now().toString());
        var queries=new ArrayList<Sample>();var writes=new ArrayList<Sample>();
        for(int round=0;round<3;round++){
            try(var pool=Executors.newVirtualThreadPerTaskExecutor()){
                var gate=new CountDownLatch(1);var futures=new ArrayList<Future<Sample>>();
                for(int i=0;i<100;i++){final int n=i;futures.add(pool.submit(()->{gate.await();long start=System.nanoTime();var response=sessions.get(n).raw("GET","/properties/"+sites.get(n%10)+"/task-records?status=ALL",null,null,false,null);if(response.statusCode()==200)assertThat(json.readTree(response.body()).get("total").asInt()).isEqualTo(1000);return new Sample((System.nanoTime()-start)/1e6,response.statusCode());}));}
                gate.countDown();for(var future:futures)queries.add(future.get(30,TimeUnit.SECONDS));
            }
        }
        // All writes are real HTTP task commands against distinct rooms, not a DB-only timing loop.
        try(var pool=Executors.newVirtualThreadPerTaskExecutor()){
            var gate=new CountDownLatch(1);var futures=new ArrayList<Future<Sample>>();
            for(int i=0;i<100;i++){final int n=i;futures.add(pool.submit(()->{gate.await();long start=System.nanoTime();var body=Map.of("locationId",rooms.get(n%10*100+n/10),"title","合成并发报事"+n,"description","容量验证，不是酒店实测","category","SERVICE","priority","NORMAL","dueAt",Instant.now().plusSeconds(3600).toString());var response=sessions.get(n).raw("POST","/properties/"+sites.get(n%10)+"/tasks",json.writeValueAsString(body),UUID.randomUUID().toString(),true,"application/json",f.managerId);return new Sample((System.nanoTime()-start)/1e6,response.statusCode());}));}
            gate.countDown();for(var future:futures)writes.add(future.get(30,TimeUnit.SECONDS));
        }
        report.put("queries",summary(queries,2000));report.put("taskWrites",summary(writes,3000));report.put("exactCreatedTasks",db.queryForObject("SELECT count(*) FROM tasks WHERE tenant_id=? AND title LIKE '合成并发报事%'",Integer.class,f.tenant));
        report.put("success",queries.stream().allMatch(s->s.status==200)&&writes.stream().allMatch(s->s.status==200));
        Path dest=Path.of(System.getProperty("ops.benchmark.report","../.local/readiness-capacity-benchmark.json")).toAbsolutePath();Files.createDirectories(dest.getParent());Files.writeString(dest,json.writerWithDefaultPrettyPrinter().writeValueAsString(report));
        assertThat(report.get("success")).isEqualTo(true);assertThat(report.get("exactCreatedTasks")).isEqualTo(100);
    }
    Map<String,Object> summary(List<Sample> data,int target){var values=data.stream().mapToDouble(Sample::milliseconds).sorted().toArray();double p95=values[(int)Math.ceil(values.length*.95)-1];return Map.of("samples",data.size(),"failures",data.stream().filter(s->s.status!=200).count(),"p50Ms",values[(int)Math.ceil(values.length*.5)-1],"p95Ms",p95,"maxMs",values[values.length-1],"targetP95Ms",target,"targetMet",p95<=target&&data.stream().allMatch(s->s.status==200));}
}
