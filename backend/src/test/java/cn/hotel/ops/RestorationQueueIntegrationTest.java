package cn.hotel.ops;

import java.util.*;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import com.fasterxml.jackson.databind.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.context.*;
import static org.assertj.core.api.Assertions.*;

/** Uses the real original restoration command; queue reads never manufacture a business fact. */
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT)
class RestorationQueueIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    SupplyReinstatementIntegrationTest r;OperationsIntegrationTest f;UUID id;
    @BeforeEach void fixture()throws Exception{r=new SupplyReinstatementIntegrationTest();r.db=db;r.json=json;r.encoder=encoder;r.port=port;r.fixture();f=r.f;r.corrected(3,2);}
    String queue(){return f.path("/supply-corrections");}
    JsonNode detail(OperationsIntegrationTest.Session actor)throws Exception{return actor.get(queue()+"/RESTORATION/"+id,200);}
    JsonNode list(OperationsIntegrationTest.Session actor,String filter)throws Exception{return actor.get(queue()+"?kind=RESTORATION"+filter,200);}
    void request()throws Exception{id=r.request(1,0,false);}
    void cancel()throws Exception{r.post(r.requester,r.requesterId,r.root()+"/"+id+"/cancel",r.decision(),200,UUID.randomUUID().toString());}
    @Test void originalRequestIsDiscoveredWithExactEvidenceAndSharedApprovalRules()throws Exception{
        request();var q=list(r.owner,"");assertThat(q.get("total").asInt()).isEqualTo(1);assertThat(q.get("summary").get("pending").asInt()).isEqualTo(1);assertThat(q.get("summary").get("independent_pending").asInt()).isEqualTo(1);assertThat(q.get("actorId").asText()).isEqualTo(r.ownerId.toString());var d=detail(r.owner);assertThat(d.get("readiness").asText()).isEqualTo("READY");assertThat(d.get("canApprove").asBoolean()).isTrue();assertThat(d.get("source")).isEqualTo(r.requester.get(r.root()+"?reversalId="+r.reversal,200).get("records").get(0).get("source"));assertThat(d.get("reversal_id").asText()).isEqualTo(r.reversal.toString());assertThat(d.get("ledger_reference").asText()).isEqualTo("主账待处理R1");assertThat(q.toString()).doesNotContain("referencePrice","source_content","decision_note","evidence");
    }
    @Test void filtersAndUnfilteredCountsCoverAllThreeKinds()throws Exception{
        request();UUID missing=f.missingRequest(f.staff,r.task,1);var q=r.owner.get(queue()+"?status=ALL",200);assertThat(q.get("total").asInt()).isEqualTo(3);assertThat(q.get("summary").get("pending").asInt()).isEqualTo(2);assertThat(list(r.owner,"&participation=TO_REVIEW").get("total").asInt()).isEqualTo(1);assertThat(list(r.requester,"&participation=MINE").get("total").asInt()).isEqualTo(1);assertThat(list(r.requester,"&participation=TO_REVIEW").get("total").asInt()).isZero();assertThat(list(f.manager,"&participation=TO_REVIEW").get("total").asInt()).isZero();assertThat(r.owner.get(queue()+"?kind=MISSING",200).get("records").get(0).get("id").asText()).isEqualTo(missing.toString());
    }
    @Test void employeeAndSupervisorCannotReadRestorationOrItsCountsPricesOrEvidence()throws Exception{
        request();for(var actor:List.of(f.staff,f.supervisor)){var q=list(actor,"&status=ALL");assertThat(q.get("total").asInt()).isZero();assertThat(q.get("summary").get("pending").asInt()).isZero();actor.get(queue()+"/RESTORATION/"+id,404);assertThat(actor.get(queue()+"?status=ALL",200).toString()).doesNotContain(id.toString(),"referencePrice","ledger_reference","reduceMissing");}
    }
    @Test void propertyAndTenantIsolationAlsoApplyToKnownIdAndSummary()throws Exception{
        request();f.outsider.get(queue(),403);var q=f.manager.get("/properties/"+f.site2+"/supply-corrections?kind=RESTORATION&status=ALL",200);assertThat(q.get("total").asInt()).isZero();assertThat(q.get("summary").get("pending").asInt()).isZero();f.manager.get("/properties/"+f.site2+"/supply-corrections/RESTORATION/"+id,404);r.owner.get(queue()+"/MISSING/"+id,404);
    }
    @Test void originalRecorderRequesterAndReversalApproverAllRemainExcludedAfterPromotion()throws Exception{
        request();db.update("UPDATE memberships SET role_code='MANAGER' WHERE property_id=? AND user_id=?",f.site,f.staffId);for(var actor:List.of(f.staff,f.manager,r.requester)){var d=detail(actor);assertThat(d.get("canApprove").asBoolean()).isFalse();assertThat(d.get("canReject").asBoolean()).isFalse();assertThat(d.get("canCancel").asBoolean()).isTrue();assertThat(list(actor,"&participation=TO_REVIEW").get("total").asInt()).isZero();assertThat(list(actor,"").get("summary").get("independent_pending").asInt()).isZero();}assertThat(detail(r.owner).get("canApprove").asBoolean()).isTrue();
    }
    @Test void bothLatestPhysicalCountParticipantsAreExcludedConsistently()throws Exception{
        r.count(19);id=r.request(1,0,true);db.update("UPDATE memberships SET role_code='MANAGER' WHERE property_id=? AND user_id=?",f.site,r.counterId);for(var actor:List.of(r.counter,r.countOwner)){assertThat(detail(actor).get("canApprove").asBoolean()).isFalse();assertThat(list(actor,"&participation=TO_REVIEW").get("total").asInt()).isZero();assertThat(list(actor,"").get("summary").get("independent_pending").asInt()).isZero();}assertThat(detail(r.owner).get("canApprove").asBoolean()).isTrue();
    }
    @Test void originalAbsorbedCountParticipantsRemainExcludedWhenLatestCountDiffers()throws Exception{
        // Use a separate fixture line so the original reversal is already count-absorbed.
        UUID room=UUID.randomUUID();f.location(room,f.tenant,f.site,"402","ROOM");f.room=room;r.task=f.supplyTask(false,4);f.supplyRecord(r.task,4,0);r.line=f.placementLine(r.task,"INITIAL");UUID original=r.count(16);var preview=f.staff.get(f.placementReversals(r.task)+"/source/"+r.line+"?linkCount=true",200);r.reversal=UUID.fromString(f.staff.post(f.placementReversals(r.task),Map.of("receiptLineId",r.line,"quantity",1,"restoreMissing",0,"sourceSha256",preview.get("sourceSha256").asText(),"reason","实盘吸收的原冲正","evidence","原记录误判","confirmedNotIssued",true,"absorbedCountId",original),200).get("id").asText());f.placementApprove(f.manager,r.task,r.reversal);
        var formerCounter=r.counter;UUID formerId=r.counterId;var formerOwner=r.countOwner; r.counter=f.manager;r.counterId=f.managerId;r.countOwner=r.requester;r.countOwnerId=r.requesterId;r.count(16);id=r.request(1,0,true);db.update("UPDATE memberships SET role_code='MANAGER' WHERE property_id=? AND user_id=?",f.site,formerId);for(var actor:List.of(formerCounter,formerOwner)){assertThat(detail(actor).get("canReject").asBoolean()).isFalse();assertThat(list(actor,"&participation=TO_REVIEW").get("total").asInt()).isZero();}
    }
    @Test void changedSourceDisablesApprovalButKeepsOriginalEvidenceAndIndependentRejection()throws Exception{
        request();var before=detail(r.owner).get("source");f.manager.post(f.path("/stock-movements"),f.moveBody("RECEIPT",1,null,f.storeA),200);var d=detail(r.owner);assertThat(d.get("readiness").asText()).isEqualTo("SOURCE_CHANGED");assertThat(d.get("source")).isEqualTo(before);assertThat(d.get("canApprove").asBoolean()).isFalse();assertThat(d.get("canReject").asBoolean()).isTrue();assertThat(list(r.owner,"&participation=TO_REVIEW").get("total").asInt()).isEqualTo(1);r.post(r.owner,r.ownerId,r.root()+"/"+id+"/approve",r.decision(),409,UUID.randomUUID().toString());r.post(r.owner,r.ownerId,r.root()+"/"+id+"/reject",r.decision(),200,UUID.randomUUID().toString());assertThat(detail(r.owner).get("status").asText()).isEqualTo("REJECTED");
    }
    @Test void inactiveSourceAndLaterCountAreExplainedAndCannotApprove()throws Exception{
        request();db.update("UPDATE items SET enabled=false WHERE id=?",f.item);assertThat(detail(r.owner).get("readiness").asText()).isEqualTo("INACTIVE_SOURCE");cancel();db.update("UPDATE items SET enabled=true WHERE id=?",f.item);request();r.count(19);assertThat(detail(r.owner).get("readiness").asText()).isEqualTo("SOURCE_CHANGED");assertThat(detail(r.owner).get("canApprove").asBoolean()).isFalse();
    }
    @Test void terminalApprovalReusesOriginalPrivateCommandWithoutAnySecondBusinessWrite()throws Exception{
        request();String key=UUID.randomUUID().toString();var d=detail(r.owner);var first=r.post(r.owner,r.ownerId,r.root()+"/"+id+"/approve",r.decision(),200,key);assertThat(r.post(r.owner,r.ownerId,r.root()+"/"+id+"/approve",r.decision(),200,key)).isEqualTo(first);assertThat(list(r.owner,"").get("total").asInt()).isZero();var end=detail(r.owner);assertThat(end.get("readiness").asText()).isEqualTo("FINAL");assertThat(end.get("reversalEffective").asInt()).isEqualTo(2);assertThat(end.get("canApprove").asBoolean()).isFalse();assertThat(end.get("canReject").asBoolean()).isFalse();assertThat(end.get("canCancel").asBoolean()).isFalse();assertThat(end.get("source")).isEqualTo(d.get("source"));assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=? AND kind='SUPPLY_REINSTATEMENT'",Integer.class,f.site)).isEqualTo(1);assertThat(list(r.owner,"&status=APPROVED").get("total").asInt()).isEqualTo(1);
    }
    @Test void paginationRetainsAllHistoryAndEqualTimeRecordsHaveStableOrdering()throws Exception{
        String fn="queue_tie_"+UUID.randomUUID().toString().replace("-","");db.execute("CREATE FUNCTION "+fn+"() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.property_id='"+f.site+"'::uuid THEN NEW.requested_at='2026-12-01T00:00:00Z'; END IF; RETURN NEW; END $$");db.execute("CREATE TRIGGER "+fn+" BEFORE INSERT ON cleaning_supply_reinstatements FOR EACH ROW EXECUTE FUNCTION "+fn+"()");try{for(int i=0;i<24;i++){request();cancel();}}finally{db.execute("DROP TRIGGER "+fn+" ON cleaning_supply_reinstatements");db.execute("DROP FUNCTION "+fn+"()");}request();var a=list(r.owner,"&status=ALL");var b=list(r.owner,"&status=ALL&page=1");assertThat(a.get("total").asInt()).isEqualTo(25);assertThat(a.get("records").size()).isEqualTo(20);assertThat(b.get("records").size()).isEqualTo(5);assertThat(a.get("records").get(0).get("id").asText()).isEqualTo(id.toString());var ids=new HashSet<String>();for(var page:List.of(a,b))for(var row:page.get("records"))assertThat(ids.add(row.get("id").asText())).isTrue();assertThat(list(r.owner,"&status=ALL")).isEqualTo(a);assertThat(list(r.owner,"&status=ALL&page=2").get("records").isEmpty()).isTrue();
    }
    @Test void literalSearchRoleExpiryAndRevocationApplyToCurrentSession()throws Exception{
        request();assertThat(list(r.owner,"&search="+URLEncoder.encode("饮用水",StandardCharsets.UTF_8)).get("total").asInt()).isEqualTo(1);for(String value:List.of("%","_","' OR true --"))assertThat(list(r.owner,"&search="+URLEncoder.encode(value,StandardCharsets.UTF_8)).get("total").asInt()).isZero();db.update("UPDATE memberships SET role_code='SUPERVISOR' WHERE property_id=? AND user_id=?",f.site,r.ownerId);assertThat(list(r.owner,"").get("total").asInt()).isZero();r.owner.get(queue()+"/RESTORATION/"+id,404);db.update("UPDATE memberships SET role_code='HQ',valid_until=now()-interval '1 second' WHERE property_id=? AND user_id=?",f.site,r.ownerId);r.owner.get(queue(),403);
    }
    @Test void queueReadsHaveNoBusinessEffectsAndIndexRemainsValid()throws Exception{
        request();String stock=r.balance();int audit=db.queryForObject("SELECT count(*) FROM audit_events WHERE property_id=?",Integer.class,f.site);for(int i=0;i<3;i++){list(r.owner,"");detail(r.owner);}assertThat(r.balance()).isEqualTo(stock);assertThat(db.queryForObject("SELECT count(*) FROM audit_events WHERE property_id=?",Integer.class,f.site)).isEqualTo(audit);assertThat(db.queryForObject("SELECT indisvalid AND indisready FROM pg_index WHERE indexrelid='supply_restoration_queue'::regclass",Boolean.class)).isTrue();
    }
}
