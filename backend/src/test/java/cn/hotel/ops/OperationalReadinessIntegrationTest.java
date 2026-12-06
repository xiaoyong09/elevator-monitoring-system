package cn.hotel.ops;

import java.math.BigDecimal;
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
class OperationalReadinessIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@Autowired TaskReminderScheduler taskReminderScheduler;@Autowired NotificationDispatch notificationDispatch;@LocalServerPort int port;
    OperationsIntegrationTest f;
    @BeforeEach void fixture()throws Exception{f=new OperationsIntegrationTest();f.db=db;f.json=json;f.encoder=encoder;f.port=port;f.fixture();}
    String receipt(String action,UUID target,String key){return f.path("/purchases/commands/"+action+"/"+key)+(target==null?"":"?target="+target);}
    JsonNode getReceipt(OperationsIntegrationTest.Session actor,UUID actorId,String action,UUID target,String key,int status)throws Exception{var r=actor.raw("GET",receipt(action,target,key),null,null,false,null,actorId);assertThat(r.statusCode()).as(r.body()).isEqualTo(status);assertThat(r.headers().firstValue("Cache-Control").orElse("")).contains("no-store");return json.readTree(r.body());}
    @Test void purchaseCreationReceiptIsPrivateAndCanBeRecoveredAfterAnotherLogin()throws Exception{
        String key=UUID.randomUUID().toString();var result=f.staff.post(f.path("/purchases"),f.purchaseBody(5),key,200);
        var again=f.login("staff-"+f.suffix);assertThat(getReceipt(again,f.staffId,"create",null,key,200).get("result")).isEqualTo(result);
        assertThat(getReceipt(f.manager,f.managerId,"create",null,key,200).get("state").asText()).isEqualTo("NOT_FOUND");
    }
    @Test void receiveReceiptAndRetryAddExactlyOneReceiptMovementAndQuantity()throws Exception{
        UUID id=f.purchaseApproved(5);var stock=f.stockKeeper();UUID stockId=db.queryForObject("SELECT id FROM app_users WHERE username=?",UUID.class,"inventory-stock-"+f.suffix);String key=UUID.randomUUID().toString();var body=f.purchaseReceipt(2,2,"R1");
        var result=stock.post(f.path("/purchases/"+id+"/receive"),body,key,200);
        assertThat(getReceipt(stock,stockId,"receive",id,key,200).get("result")).isEqualTo(result);
        assertThat(stock.post(f.path("/purchases/"+id+"/receive"),body,key,200)).isEqualTo(result);
        assertThat(db.queryForObject("SELECT count(*) FROM purchase_receipts WHERE purchase_id=?",Integer.class,id)).isEqualTo(1);assertThat(f.receivedStock()).isEqualTo(2);
    }
    @Test void cancellationStopsLateRequestAndCannotUndoCommittedReceipt()throws Exception{
        String key=UUID.randomUUID().toString(),url=receipt("create",null,key)+"/cancel";
        var cancelled=f.staff.raw("POST",url,"{}",null,true,"application/json",f.staffId);assertThat(cancelled.statusCode()).isEqualTo(200);assertThat(json.readTree(cancelled.body()).get("state").asText()).isEqualTo("CANCELLED");
        f.staff.post(f.path("/purchases"),f.purchaseBody(2),key,409);assertThat(db.queryForObject("SELECT count(*) FROM purchase_requests WHERE property_id=?",Integer.class,f.site)).isZero();
        key=UUID.randomUUID().toString();f.staff.post(f.path("/purchases"),f.purchaseBody(2),key,200);cancelled=f.staff.raw("POST",receipt("create",null,key)+"/cancel","{}",null,true,"application/json",f.staffId);assertThat(json.readTree(cancelled.body()).get("state").asText()).isEqualTo("COMMITTED");
    }
    @Test void changedActorRevokedRoleAndUnknownActionCannotAccessOrReplay()throws Exception{
        String key=UUID.randomUUID().toString();var wrong=f.staff.raw("POST",f.path("/purchases"),json.writeValueAsString(f.purchaseBody(2)),key,true,"application/json",f.managerId);assertThat(wrong.statusCode()).isEqualTo(409);assertThat(db.queryForObject("SELECT count(*) FROM purchase_requests WHERE property_id=?",Integer.class,f.site)).isZero();
        f.staff.get(receipt("other",null,key),400); // Missing expected actor is rejected before action lookup.
        db.update("UPDATE memberships SET enabled=false WHERE user_id=? AND property_id=?",f.staffId,f.site);var gone=f.staff.raw("GET",receipt("create",null,key),null,null,false,null,f.staffId);assertThat(gone.statusCode()).isEqualTo(403);
    }
    @Test void receiptDoesNotRevealAnotherStoreOrPurchase()throws Exception{
        UUID id=f.purchaseDraft(f.staff,2);var other=f.login(f.managerName);String key=UUID.randomUUID().toString();
        var r=other.raw("GET","/properties/"+f.site2+"/purchases/commands/submit/"+key+"?target="+id,null,null,false,null,f.managerId);assertThat(r.statusCode()).isEqualTo(404);
        f.supervisor.get(f.path("/purchases/records"),200);f.supervisor.get(f.path("/audit-records?search=%25"),200);
    }
    @Test void purchasePaginationIsCompleteStableAndKeepsPricesRestricted()throws Exception{
        for(int i=0;i<23;i++)f.purchaseDraft(f.staff,2);db.update("UPDATE purchase_requests SET created_at='2026-12-01T00:00:00Z' WHERE property_id=?",f.site);
        var a=f.staff.get(f.path("/purchases/records?page=0"),200);var b=f.staff.get(f.path("/purchases/records?page=1"),200);assertThat(a.get("total").asInt()).isEqualTo(23);assertThat(a.get("records").size()).isEqualTo(20);assertThat(b.get("records").size()).isEqualTo(3);
        var ids=new HashSet<String>();for(var n:a.get("records"))ids.add(n.get("id").asText());for(var n:b.get("records"))assertThat(ids.add(n.get("id").asText())).isTrue();assertThat(a.toString()).doesNotContain("agreed_unit_price","supplier_name");
        assertThat(f.manager.get(f.path("/purchases/records?search=%25"),200).get("total").asInt()).isZero();f.manager.get(f.path("/purchases/records?page=-1"),400);f.manager.get(f.path("/purchases/records?status=OTHER"),400);
    }
    @Test void auditHistoryPreservesRedactionAndDoesNotSearchHiddenPayloads()throws Exception{
        for(int i=0;i<23;i++)db.update("INSERT INTO audit_events(id,tenant_id,property_id,actor_id,object_id,action,details,created_at) VALUES(?,?,?,?,?,'PURCHASE_APPROVED','{\"supplier\":\"secret-payload\",\"unitPrice\":99}', '2026-12-01T16:01:00Z')",UUID.randomUUID(),f.tenant,f.site,f.managerId,UUID.randomUUID());
        var a=f.supervisor.get(f.path("/audit-records?search=PURCHASE_APPROVED&start=2026-12-02&end=2026-12-02"),200);assertThat(a.get("total").asInt()).isEqualTo(23);assertThat(a.get("records").size()).isEqualTo(20);assertThat(a.toString()).doesNotContain("secret-payload","unitPrice");assertThat(a.get("records").get(0).get("details").get("redacted").asBoolean()).isTrue();
        assertThat(f.manager.get(f.path("/audit-records?search=PURCHASE_APPROVED&page=1"),200).get("records").size()).isEqualTo(3);assertThat(f.supervisor.get(f.path("/audit-records?search=secret-payload"),200).get("total").asInt()).isZero();f.staff.get(f.path("/audit-records"),403);f.manager.get(f.path("/audit-records?start=2026-12-03&end=2026-12-01"),400);
    }
    @Test void notificationHistoryUsesCurrentTaskVisibilityAndRecipient()throws Exception{
        UUID task=f.create(f.staff,"SERVICE");for(int i=0;i<23;i++){UUID event=UUID.randomUUID();db.update("INSERT INTO outbox(id,tenant_id,property_id,object_id,event_type,payload) VALUES(?,?,?,?,'TASK_CREATED','{}')",event,f.tenant,f.site,task);db.update("INSERT INTO inbox_notifications(id,tenant_id,property_id,outbox_id,task_id,recipient_id,kind) VALUES(?,?,?,?,?,?,'TASK_CREATED')",UUID.randomUUID(),f.tenant,f.site,event,task,f.staffId);}
        var notices=f.staff.get(f.path("/notification-records"),200);assertThat(notices.get("total").asInt()).isEqualTo(23);assertThat(notices.get("unread").asInt()).isEqualTo(23);assertThat(f.staff.get(f.path("/notification-records?search=not-present"),200).get("unread").asInt()).isEqualTo(23);assertThat(f.staff.get(f.path("/notification-records?page=1"),200).get("records").size()).isEqualTo(3);assertThat(f.manager.get(f.path("/notification-records"),200).get("total").asInt()).isZero();
        assertThat(f.manager.get(f.path("/notification-delivery-records?search=现场报事"),200).get("total").asInt()).isGreaterThanOrEqualTo(23);f.staff.get(f.path("/notification-delivery-records"),403);
        f.staff.get(f.path("/notification-records?status=FAILED"),400);db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,f.staffId);f.staff.get(f.path("/notification-records"),403);
    }
    @Test void reviewerPreflightExcludesOriginalParticipantsAndRevokedOrExpiredManagers()throws Exception{
        var x=new OmittedReinstatementIntegrationTest();x.db=db;x.json=json;x.encoder=encoder;x.port=port;x.fixture();x.corrected(false);UUID id=x.request(1,false);var own=x.f.manager.get(x.f.path("/correction-reviewers/reinstatement/"+id),200);
        assertThat(own.get("records").toString()).contains(x.ownerId.toString()).doesNotContain(x.f.managerId.toString(),x.c.reviewerId.toString());
        for(var candidate:own.get("records"))db.update("UPDATE memberships SET valid_until=now()-interval '1 minute' WHERE user_id=? AND property_id=?",UUID.fromString(candidate.get("id").asText()),x.f.site);
        assertThat(x.f.manager.get(x.f.path("/correction-reviewers/reinstatement/"+id),200).get("available").asBoolean()).isFalse();x.f.staff.get(x.f.path("/correction-reviewers/reinstatement/"+id),403);
        x.f.manager.get("/properties/"+x.f.site2+"/correction-reviewers/reinstatement/"+id,404);
    }
    @Test void syntheticShiftSequencePreservesOneReceiptAndBalanceAcrossLogicalDays()throws Exception{
        var stock=f.stockKeeper();for(int day=0;day<4;day++){
            UUID id=f.purchaseApproved(5);String key=UUID.randomUUID().toString();var body=f.purchaseReceipt(2,2,"NIGHT-"+day);var result=stock.post(f.path("/purchases/"+id+"/receive"),body,key,200);assertThat(stock.post(f.path("/purchases/"+id+"/receive"),body,key,200)).isEqualTo(result);f.receivePurchase(stock,id,3,3,"DAY-"+day);
            assertThat(f.receivedStock()).isEqualTo((day+1)*5);assertThat(db.queryForObject("SELECT count(*) FROM purchase_receipts WHERE purchase_id=?",Integer.class,id)).isEqualTo(2);
        }
        assertThat(db.queryForObject("SELECT count(*) FROM stock_balances WHERE property_id=? AND quantity<0",Integer.class,f.site)).isZero();
    }
    @Test void cancellationRacingLateCreationHasOneTerminalResult()throws Exception{
        String key=UUID.randomUUID().toString();var gate=new CountDownLatch(1);
        try(var pool=Executors.newVirtualThreadPerTaskExecutor()){
            var write=pool.submit(()->{gate.await();return f.staff.raw("POST",f.path("/purchases"),json.writeValueAsString(f.purchaseBody(2)),key,true,"application/json",f.staffId);});
            var stop=pool.submit(()->{gate.await();return f.staff.raw("POST",receipt("create",null,key)+"/cancel","{}",null,true,"application/json",f.staffId);});gate.countDown();
            var w=write.get(20,TimeUnit.SECONDS);var c=stop.get(20,TimeUnit.SECONDS);assertThat(c.statusCode()).isEqualTo(200);
            String state=json.readTree(c.body()).get("state").asText();assertThat(state).isIn("COMMITTED","CANCELLED");assertThat(w.statusCode()).isEqualTo(state.equals("COMMITTED")?200:409);
            assertThat(db.queryForObject("SELECT count(*) FROM purchase_requests WHERE property_id=?",Integer.class,f.site)).isEqualTo(state.equals("COMMITTED")?1:0);
        }
    }
    @Test void receivedCommandCannotBeReplayedOrReadAfterStockRoleDowngrade()throws Exception{
        UUID id=f.purchaseApproved(2);var stock=f.stockKeeper();UUID stockId=db.queryForObject("SELECT id FROM app_users WHERE username=?",UUID.class,"inventory-stock-"+f.suffix);String key=UUID.randomUUID().toString();var body=f.purchaseReceipt(2,1,"one");stock.post(f.path("/purchases/"+id+"/receive"),body,key,200);
        db.update("UPDATE memberships SET role_code='STAFF' WHERE property_id=? AND user_id=?",f.site,stockId);
        assertThat(stock.raw("GET",receipt("receive",id,key),null,null,false,null,stockId).statusCode()).isEqualTo(404);stock.post(f.path("/purchases/"+id+"/receive"),body,key,403);assertThat(f.receivedStock()).isEqualTo(1);
    }
    @Test void overnightRosterAndMissingDutyEscalationAreExercisedInSyntheticCycle()throws Exception{
        f.adjacentOvernightShiftsAreAllowedAndCancellationIsVersionedAndAudited();
        // A new independent fixture avoids reusing the overnight roster in the gap scenario.
        var other=new OperationsIntegrationTest();other.db=db;other.json=json;other.encoder=encoder;other.port=port;other.taskReminderScheduler=taskReminderScheduler;other.notificationDispatch=notificationDispatch;other.fixture();other.dutyGapFailsWithoutBroadcastAndRecoversAgainstCurrentRosterWithoutDuplicates();
    }
}
