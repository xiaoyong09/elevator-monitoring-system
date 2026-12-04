package cn.hotel.ops;

import java.math.BigDecimal;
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
class CountedReturnPostingIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    ReturnPostingIntegrationTest r;OperationsIntegrationTest f;
    OperationsIntegrationTest.Session counter,countReviewer;UUID counterId,countReviewerId,debit,credit,fact;
    @BeforeEach void fixture()throws Exception{
        r=new ReturnPostingIntegrationTest();r.db=db;r.json=json;r.encoder=encoder;r.port=port;r.fixture();f=r.f;
        counterId=f.user(f.tenant,"count-operator","STOREKEEPER",f.site);counter=f.login("count-operator-"+f.suffix);
        countReviewerId=f.user(f.tenant,"count-owner","HQ",f.site);countReviewer=f.login("count-owner-"+f.suffix);
        r.returned(2);fact=r.verified(1);
    }
    String root(){return r.root();}
    UUID count(UUID location,int amount)throws Exception{
        UUID id=UUID.fromString(counter.post(f.path("/stock-counts"),Map.of("itemId",f.item,"locationId",location),200).get("id").asText());
        counter.post(f.path("/stock-counts/"+id+"/submit"),Map.of("version",0,"countedQuantity",amount,"note","逐端实际清点，保留原退库差异依据"),200);
        countReviewer.post(f.path("/stock-counts/"+id+"/approve"),Map.of("version",1,"note","独立核对清点凭单，重定该端余额"),200);return id;
    }
    void both(int a,int b)throws Exception{debit=count(f.storeA,a);credit=count(f.storeB,b);}
    Map<String,Object> body(UUID c)throws Exception{
        var source=f.manager.get(root()+"/source/"+c+"?linkCounts=true",200);
        var result=new LinkedHashMap<String,Object>(Map.of("caseId",c,"sourceSha256",source.get("sourceSha256").asText(),"reason","两端已实盘，核对原误记，仅修正有效退库量，库存不再增减","ledgerReference","酒店主账两端核对单C1","confirmedInternalPosting",true,"confirmedCountsRebased",true));
        result.put("debitCountId",debit);result.put("creditCountId",credit);return result;
    }
    UUID request()throws Exception{return UUID.fromString(r.post(f.manager,root(),body(fact),f.managerId,200,UUID.randomUUID().toString()).get("id").asText());}
    String balances()throws Exception{return json.writeValueAsString(db.queryForList("SELECT * FROM stock_balances WHERE property_id=? ORDER BY location_id",f.site));}
    void approve(UUID id)throws Exception{r.approve(id);}
    @Test void bothRebasedCountsCorrectEffectiveReturnWithoutStockOrConsumptionChanges()throws Exception{
        both(6,4);String before=balances();long movements=db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=?",Long.class,f.site);
        UUID id=request();approve(id);assertThat(balances()).isEqualTo(before);
        assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=?",Long.class,f.site)).isEqualTo(movements);
        assertThat(db.queryForObject("SELECT quantity FROM stock_movements WHERE id=?",BigDecimal.class,r.returned)).isEqualByComparingTo("2");
        assertThat(db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,r.returned)).isEqualByComparingTo("1");
        assertThat(db.queryForMap("SELECT status,posting_mode,movement_id FROM material_return_postings WHERE id=?",id)).containsEntry("status","POSTED").containsEntry("posting_mode","COUNT_LINKED").containsEntry("movement_id",null);
        assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=? AND kind='CONSUME'",Integer.class,f.site)).isZero();
    }
    @Test void zeroDifferenceCountsAlsoRebaseBothSidesAndDoNotCreateFakeMovements()throws Exception{
        both(7,3);String before=balances();approve(request());assertThat(balances()).isEqualTo(before);
        assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=? AND kind IN ('RETURN_REVERSAL','COUNT_GAIN','COUNT_LOSS')",Integer.class,f.site)).isZero();
    }
    @Test void oneSidedCountCannotBypassDirectBlockingOrPretendTheOtherSideIsCounted()throws Exception{
        debit=count(f.storeA,6);credit=UUID.randomUUID();var source=f.manager.get(root()+"/source/"+fact+"?linkCounts=true",200).get("source");
        assertThat(source.get("countLinkReady").asBoolean()).isFalse();assertThat(source.get("creditCount").isNull()).isTrue();
        r.post(f.manager,root(),body(fact),f.managerId,409,UUID.randomUUID().toString());
        r.post(f.manager,root(),r.requestBody(fact),f.managerId,409,UUID.randomUUID().toString());
    }
    @Test void bothCountsAndExplicitNoStockAdjustmentConfirmationAreRequired()throws Exception{
        both(6,4);var b=body(fact);b.put("confirmedCountsRebased",false);r.post(f.manager,root(),b,f.managerId,400,UUID.randomUUID().toString());
        b.put("confirmedCountsRebased",true);b.remove("creditCountId");r.post(f.manager,root(),b,f.managerId,400,UUID.randomUUID().toString());
        b=body(fact);b.put("debitCountId",credit);b.put("creditCountId",debit);r.post(f.manager,root(),b,f.managerId,409,UUID.randomUUID().toString());
    }
    @Test void countFromWrongItemOrStoreIsNotAcceptedAsEndpointEvidence()throws Exception{
        both(6,4);var b=body(fact);b.put("debitCountId",UUID.randomUUID());r.post(f.manager,root(),b,f.managerId,409,UUID.randomUUID().toString());
        f.manager.get("/properties/"+f.site2+"/material-return-postings/source/"+fact+"?linkCounts=true",404);
        f.staff.get(root()+"/source/"+fact+"?linkCounts=true",403);r.post(f.manager,root(),body(fact),r.approverId,409,UUID.randomUUID().toString());
    }
    @Test void originalCountActorsCannotApproveOrRejectEvenAfterRolePromotion()throws Exception{
        both(6,4);UUID id=request();db.update("UPDATE memberships SET role_code='MANAGER' WHERE property_id=? AND user_id=?",f.site,counterId);
        for(var who:List.of(counter,countReviewer)){
            UUID actor=who==counter?counterId:countReviewerId;
            r.post(who,root()+"/"+id+"/approve",r.decision(),actor,409,UUID.randomUUID().toString());
            r.post(who,root()+"/"+id+"/reject",r.decision(),actor,409,UUID.randomUUID().toString());
            assertThat(who.get(root()+"?caseId="+fact,200).get("records").get(0).get("canDecide").asBoolean()).isFalse();
        }
        r.post(r.verifier,root()+"/"+id+"/approve",r.decision(),r.verifierId,409,UUID.randomUUID().toString());approve(id);
    }
    @Test void latestSameBalanceCountAfterRequestInvalidatesApprovalButAllowsRejectAndResubmit()throws Exception{
        both(6,4);UUID id=request();UUID old=debit;debit=count(f.storeA,6);
        r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,409,UUID.randomUUID().toString());
        r.post(r.approver,root()+"/"+id+"/reject",r.decision(),r.approverId,200,UUID.randomUUID().toString());approve(request());
        assertThat(db.queryForObject("SELECT debit_count_id FROM material_return_postings WHERE id=?",UUID.class,id)).isEqualTo(old);
    }
    @Test void changedStockInvalidatesPendingCountSnapshotAndCannotSilentlyRebase()throws Exception{
        both(6,4);UUID id=request();f.manager.post(f.path("/stock-movements"),f.moveBody("RECEIPT",1,null,f.storeA),200);String after=balances();
        r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,409,UUID.randomUUID().toString());
        r.post(f.manager,root()+"/"+id+"/cancel",r.decision(),f.managerId,200,UUID.randomUUID().toString());assertThat(balances()).isEqualTo(after);
    }
    @Test void physicallyEarlierCountCannotStandForSubsequentPhysicalEvidence()throws Exception{
        both(6,4);db.update("UPDATE stock_counts SET counted_at=(SELECT created_at-interval '1 minute' FROM stock_movements WHERE id=?) WHERE id=?",r.returned,debit);
        assertThat(f.manager.get(root()+"/source/"+fact+"?linkCounts=true",200).get("source").get("countLinkReady").asBoolean()).isFalse();
        r.post(f.manager,root(),body(fact),f.managerId,409,UUID.randomUUID().toString());
    }
    @Test void duplicateRequestAndLostDecisionResponseRetainOriginalReceiptExactlyOnce()throws Exception{
        both(6,4);var b=body(fact);String requestKey=UUID.randomUUID().toString();var first=r.post(f.manager,root(),b,f.managerId,200,requestKey);
        assertThat(r.post(f.manager,root(),b,f.managerId,200,requestKey)).isEqualTo(first);UUID id=UUID.fromString(first.get("id").asText());
        r.post(f.manager,root(),b,f.managerId,409,UUID.randomUUID().toString());String key=UUID.randomUUID().toString();var decision=r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,200,key);
        assertThat(decision.get("movementId").asText()).isEqualTo("NONE");assertThat(r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,200,key)).isEqualTo(decision);
        var receipt=r.approver.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,r.approverId);
        assertThat(receipt.headers().firstValue("Cache-Control").orElse("")).contains("no-store");assertThat(json.readTree(receipt.body()).get("result")).isEqualTo(decision);
        db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,r.approverId);
        assertThat(r.approver.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,r.approverId).statusCode()).isEqualTo(403);
    }
    @Test void concurrentDecisionsProduceOneEffectiveCorrectionAndNoStockMovement()throws Exception{
        both(6,4);UUID id=request();String before=balances(),route=root()+"/"+id+"/approve",body=json.writeValueAsString(r.decision());var pool=Executors.newFixedThreadPool(2);
        try{var a=pool.submit(()->r.approver.raw("POST",route,body,UUID.randomUUID().toString(),true,"application/json",r.approverId).statusCode());var b=pool.submit(()->r.approver.raw("POST",route,body,UUID.randomUUID().toString(),true,"application/json",r.approverId).statusCode());assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);}finally{pool.shutdownNow();}
        assertThat(balances()).isEqualTo(before);assertThat(db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,r.returned)).isEqualByComparingTo("1");
    }
    @Test void countAndOriginalStockFactsRemainFrozenEvenAfterRejectedRequest()throws Exception{
        both(6,4);UUID id=request();r.post(r.approver,root()+"/"+id+"/reject",r.decision(),r.approverId,200,UUID.randomUUID().toString());
        assertThatThrownBy(()->db.update("UPDATE stock_counts SET counted_quantity=99 WHERE id=?",debit)).isInstanceOf(Exception.class);
        assertThatThrownBy(()->db.update("DELETE FROM stock_counts WHERE id=?",credit)).isInstanceOf(Exception.class);
        UUID movement=db.queryForObject("SELECT movement_id FROM stock_counts WHERE id=?",UUID.class,debit);
        assertThatThrownBy(()->db.update("UPDATE stock_movements SET quantity=99 WHERE id=?",movement)).isInstanceOf(Exception.class);
        assertThatThrownBy(()->db.update("UPDATE material_return_postings SET posting_mode='DIRECT',debit_count_id=null,credit_count_id=null WHERE id=?",id)).isInstanceOf(Exception.class);
    }
    @Test void auditFailureRollsBackEffectiveQuantityAndOriginalKeyCanRetry()throws Exception{
        both(6,4);UUID id=request();String fn="count_return_fault_"+UUID.randomUUID().toString().replace("-","");
        db.execute("CREATE FUNCTION "+fn+"() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.object_id='"+id+"'::uuid AND NEW.action='MATERIAL_RETURN_POSTED' THEN RAISE EXCEPTION 'count linked audit fault'; END IF; RETURN NEW; END $$");db.execute("CREATE TRIGGER "+fn+" BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION "+fn+"()");String key=UUID.randomUUID().toString(),before=balances();
        try{r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,500,key);}finally{db.execute("DROP TRIGGER "+fn+" ON audit_events");db.execute("DROP FUNCTION "+fn+"()");}
        assertThat(db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,r.returned)).isEqualByComparingTo("2");assertThat(balances()).isEqualTo(before);
        r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,200,key);
    }
    @Test void partialFactsShareOriginalCountsWithoutExceedingOriginalReturnAndCapacityReopens()throws Exception{
        both(5,5);approve(request());UUID second=r.verified(1);var b=body(second);UUID id=UUID.fromString(r.post(f.manager,root(),b,f.managerId,200,UUID.randomUUID().toString()).get("id").asText());approve(id);
        assertThat(db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,r.returned)).isEqualByComparingTo("0");
        var back=new LinkedHashMap<>(f.moveBody("RETURN",5,f.storeB,f.storeA));back.put("sourceMovementId",r.transfer);f.manager.post(f.path("/stock-movements"),back,200);back.put("quantity",1);f.manager.post(f.path("/stock-movements"),back,409);
    }
    @Test void databaseRejectsForgedCountLinkAndUnlinkedMovementWithoutController()throws Exception{
        both(6,4);var source=f.manager.get(root()+"/source/"+fact+"?linkCounts=true",200);String content=json.writeValueAsString(source.get("source"));
        assertThatThrownBy(()->db.update("INSERT INTO material_return_postings(id,tenant_id,property_id,case_id,source_content,source_sha256,requested_by,reason,ledger_reference,posting_mode,debit_count_id,credit_count_id) VALUES(?,?,?,?,?,encode(sha256(convert_to(?,'UTF8')),'hex'),?,'forged','forged','COUNT_LINKED',?,?)",UUID.randomUUID(),f.tenant,f.site,fact,content,content,f.managerId,credit,debit)).isInstanceOf(Exception.class);
        r.databaseRejectsUnlinkedReturnReversalAndPublicMovementApiCannotBypassApproval();
    }
    @Test void databaseCannotFinalizeCountedCorrectionWithoutImmutableNoStockAudit()throws Exception{
        both(6,4);UUID id=request();String before=balances();
        assertThatThrownBy(()->db.update("UPDATE material_return_postings SET status='POSTED',version=1,decided_by=?,decided_at=now(),decision_note='no linked immutable audit' WHERE id=?",r.approverId,id)).isInstanceOf(Exception.class);
        assertThat(db.queryForObject("SELECT status FROM material_return_postings WHERE id=?",String.class,id)).isEqualTo("REVIEW");
        assertThat(balances()).isEqualTo(before);assertThat(db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,r.returned)).isEqualByComparingTo("2");
    }
}
