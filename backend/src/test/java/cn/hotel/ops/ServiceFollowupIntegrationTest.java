package cn.hotel.ops;

import java.time.Instant;
import java.util.*;
import java.util.concurrent.*;
import com.fasterxml.jackson.databind.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.context.*;
import static org.assertj.core.api.Assertions.*;

@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT)
class ServiceFollowupIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    OperationsIntegrationTest f;UUID task,exception;String base;
    @BeforeEach void fixture()throws Exception{
        f=new OperationsIntegrationTest();f.db=db;f.json=json;f.encoder=encoder;f.port=port;f.fixture();task=f.cleaningConfigured(f.cleaningTemplate());base=f.cleaningPath(task)+"/service-exceptions";
        exception=UUID.fromString(f.staff.post(base,Map.of("version",f.cleaningVersion(task),"kind","DO_NOT_DISTURB","reason","原住客要求勿扰","sourceReference","前台原凭证","followupAt",Instant.now().plusSeconds(3600),"escalationAt",Instant.now().plusSeconds(7200),"responsibleId",f.supervisorId,"escalationId",f.managerId),200).get("id").asText());
    }
    String route(){return base+"/"+exception+"/followups";}
    Map<String,Object> contact(int version){return new LinkedHashMap<>(Map.of("routeVersion",version,"action","CONTACT","outcome","NO_ANSWER","actualAt",Instant.now(),"note","前台人工联系未能接通，原服务限制仍保留"));}
    Map<String,Object> reassign(int version,UUID responsible,UUID escalation){return new LinkedHashMap<>(Map.of("routeVersion",version,"action","REASSIGN","outcome","RESPONSIBILITY_CHANGED","actualAt",Instant.now(),"note","原人员离岗，由新岗位继续人工联系，原期限不覆盖","responsibleId",responsible,"escalationId",escalation,"followupAt",Instant.now().plusSeconds(4000),"escalationAt",Instant.now().plusSeconds(8000)));}
    JsonNode post(OperationsIntegrationTest.Session actor,Object body,UUID expected,int status,String key)throws Exception{var r=actor.raw("POST",route(),json.writeValueAsString(body),key,true,"application/json",expected);assertThat(r.statusCode()).as(r.body()).isEqualTo(status);return json.readTree(r.body());}
    @Test void contactIsImmutableAppendedEvidenceAndDoesNotResolveOrPermitResume()throws Exception{
        String original=db.queryForObject("SELECT row_to_json(e)::text FROM cleaning_service_exceptions e WHERE id=?",String.class,exception);String key=UUID.randomUUID().toString();var body=contact(0);var result=post(f.supervisor,body,f.supervisorId,200,key);assertThat(post(f.supervisor,body,f.supervisorId,200,key)).isEqualTo(result);
        assertThat(db.queryForObject("SELECT row_to_json(e)::text FROM cleaning_service_exceptions e WHERE id=?",String.class,exception)).isEqualTo(original);assertThat(db.queryForObject("SELECT count(*) FROM cleaning_service_contacts WHERE exception_id=?",Integer.class,exception)).isEqualTo(1);f.cleaningMove(f.staff,task,"RESUME",409);
        var history=f.staff.get(route(),200);assertThat(history.get("records").get(0).get("outcome").asText()).isEqualTo("NO_ANSWER");assertThatThrownBy(()->db.update("UPDATE cleaning_service_contacts SET note='changed' WHERE exception_id=?",exception)).isInstanceOf(Exception.class);
    }
    @Test void reassignmentPreservesOriginalDeadlinesAndUpdatesLiveQueueResponsibility()throws Exception{
        UUID next=f.user(f.tenant,"next-contact","MANAGER",f.site);post(f.manager,reassign(0,next,f.managerId),f.managerId,200,UUID.randomUUID().toString());var current=f.manager.get(base,200).get("records").get(0);assertThat(current.get("responsible_id").asText()).isEqualTo(next.toString());assertThat(current.get("original_responsible_id").asText()).isEqualTo(f.supervisorId.toString());assertThat(current.get("route_version").asInt()).isEqualTo(1);assertThat(current.get("original_followup_at")).isNotEqualTo(current.get("followup_at"));
        var event=f.manager.get(route(),200).get("records").get(0);assertThat(event.get("before").get("responsibleName").asText()).isEqualTo("supervisor");assertThat(event.get("after").get("responsibleName").asText()).isEqualTo("next-contact");assertThat(f.manager.get(f.path("/cleaning-service-exceptions"),200).get("records").get(0).get("responsible_id").asText()).isEqualTo(next.toString());
    }
    @Test void revokedOriginalContactIsVisibleAsUnavailableAndCanBeReassignedWithoutUnlockingRoom()throws Exception{
        db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,f.supervisorId);assertThat(f.manager.get(base,200).get("records").get(0).get("responsible_available").asBoolean()).isFalse();UUID next=f.user(f.tenant,"replacement","MANAGER",f.site);post(f.manager,reassign(0,next,f.managerId),f.managerId,200,UUID.randomUUID().toString());assertThat(f.manager.get(base,200).get("records").get(0).get("responsible_available").asBoolean()).isTrue();f.cleaningMove(f.staff,task,"RESUME",409);
    }
    @Test void contactRejectsWrongActorStaffFutureTimeAndInvalidOutcome()throws Exception{
        post(f.staff,contact(0),f.staffId,403,UUID.randomUUID().toString());post(f.manager,contact(0),f.staffId,409,UUID.randomUUID().toString());var b=contact(0);b.put("actualAt",Instant.now().plusSeconds(30));post(f.manager,b,f.managerId,400,UUID.randomUUID().toString());b=contact(0);b.put("outcome","AUTO_RESOLVED");post(f.manager,b,f.managerId,400,UUID.randomUUID().toString());f.outsider.get(route(),403);
    }
    @Test void reassignmentRequiresTwoValidCurrentManagementRolesAndFutureDeadlines()throws Exception{
        post(f.manager,reassign(0,f.staffId,f.managerId),f.managerId,404,UUID.randomUUID().toString());post(f.manager,reassign(0,f.managerId,f.managerId),f.managerId,400,UUID.randomUUID().toString());var b=reassign(0,f.supervisorId,f.managerId);b.put("followupAt",Instant.now().minusSeconds(1));post(f.manager,b,f.managerId,400,UUID.randomUUID().toString());
    }
    @Test void concurrentContactWritersCannotOverwriteOneAnother()throws Exception{
        String body=json.writeValueAsString(contact(0));var pool=Executors.newFixedThreadPool(2);try{var a=pool.submit(()->f.manager.raw("POST",route(),body,UUID.randomUUID().toString(),true,"application/json",f.managerId).statusCode());var b=pool.submit(()->f.supervisor.raw("POST",route(),body,UUID.randomUUID().toString(),true,"application/json",f.supervisorId).statusCode());assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);}finally{pool.shutdownNow();}assertThat(db.queryForObject("SELECT count(*) FROM cleaning_service_contacts WHERE exception_id=?",Integer.class,exception)).isEqualTo(1);
    }
    @Test void resolvedExceptionKeepsContactHistoryButRejectsNewContactOrReassignment()throws Exception{
        post(f.manager,contact(0),f.managerId,200,UUID.randomUUID().toString());f.manager.post(base+"/"+exception+"/resolve",Map.of("version",0,"note","按酒店规则重新核对联系许可","confirmedContactAllowed",true),200);post(f.manager,contact(1),f.managerId,409,UUID.randomUUID().toString());assertThat(f.manager.get(route(),200).get("total").asInt()).isEqualTo(1);assertThat(f.manager.get(f.cleaningPath(task),200).get("job").get("round_number").asInt()).isEqualTo(2);
    }
    @Test void contactHistoryPaginatesAndLiveRevocationBlocksReadAndWrite()throws Exception{
        for(int i=0;i<21;i++)post(f.manager,contact(i),f.managerId,200,UUID.randomUUID().toString());var last=f.manager.get(route()+"?page=1",200);assertThat(last.get("total").asInt()).isEqualTo(21);assertThat(last.get("records").size()).isEqualTo(1);assertThat(last.get("records").get(0).get("route_version").asInt()).isEqualTo(1);db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,f.managerId);f.manager.get(route(),403);post(f.manager,contact(21),f.managerId,403,UUID.randomUUID().toString());
    }
}
