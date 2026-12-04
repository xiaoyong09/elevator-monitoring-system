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
class OmittedPostingIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    OperationsIntegrationTest f;OperationsIntegrationTest.Session verifier,approver;UUID verifierId,approverId,task,plan,fact;
    @BeforeEach void fixture()throws Exception{f=new OperationsIntegrationTest();f.db=db;f.json=json;f.encoder=encoder;f.port=port;f.fixture();verifierId=f.user(f.tenant,"omitted-verifier","HQ",f.site);verifier=f.login("omitted-verifier-"+f.suffix);approverId=f.user(f.tenant,"omitted-owner","MANAGER",f.site);approver=f.login("omitted-owner-"+f.suffix);f.receipt(10);task=f.supplyTask(false,3);f.supplyRecord(task,1,2);plan=f.supplyLine(task,f.item);fact=verified(1);}
    String root(){return f.path("/material-omitted-postings");}
    UUID verified(int quantity)throws Exception{var source=f.staff.get(f.path("/material-correction-cases/source/OMITTED_PLACEMENT/"+plan),200);UUID id=UUID.fromString(f.staff.post(f.path("/material-correction-cases"),Map.of("kind","OMITTED_PLACEMENT","sourceId",plan,"sourceSha256",source.get("sourceSha256").asText(),"quantity",quantity,"actualAt",Instant.now().toString(),"reason","已实际放入但遗漏记录","evidence","核对房间及原清点凭单，未重复扣账","confirmedShadowOnly",true),200).get("id").asText());verifier.post(f.path("/material-correction-cases/"+id+"/verify"),Map.of("version",0,"note","独立核对实际漏记事实，入账另行审批","mainLedgerReference","酒店原主账核对单F1"),200);return id;}
    Map<String,Object> body(UUID id)throws Exception{var source=f.manager.get(root()+"/source/"+id,200);return new LinkedHashMap<>(Map.of("caseId",id,"sourceSha256",source.get("sourceSha256").asText(),"reason","确认未另记补送，按原缺货补记实际漏记","ledgerReference","酒店主账待处理凭单P1","confirmedNotPreviouslyPosted",true));}
    JsonNode post(OperationsIntegrationTest.Session who,String path,Object body,UUID actor,int expected,String key)throws Exception{var r=who.raw("POST",path,json.writeValueAsString(body),key,true,"application/json",actor);assertThat(r.statusCode()).as(r.body()).isEqualTo(expected);return json.readTree(r.body());}
    UUID request(UUID id)throws Exception{return UUID.fromString(post(f.manager,root(),body(id),f.managerId,200,UUID.randomUUID().toString()).get("id").asText());}
    Map<String,Object> decision(){return Map.of("version",0,"note","独立确认原余量、实际漏记及未重复扣账","confirmedOriginalShortage",true);}
    void approve(UUID id)throws Exception{post(approver,root()+"/"+id+"/approve",decision(),approverId,200,UUID.randomUUID().toString());}
    long remaining(){return db.queryForObject("SELECT cleaning_supply_remaining(?)",Long.class,plan);}
    @Test void verifiedFactDoesNotPostUntilSeparateIndependentApprovalThenUpdatesStockAndShortage()throws Exception{
        assertThat(remaining()).isEqualTo(2);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("9");String original=json.writeValueAsString(db.queryForList("SELECT * FROM cleaning_supply_receipt_lines WHERE plan_item_id=?",plan));UUID id=request(fact);assertThat(remaining()).isEqualTo(2);approve(id);
        assertThat(remaining()).isEqualTo(1);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");assertThat(json.writeValueAsString(db.queryForList("SELECT * FROM cleaning_supply_receipt_lines WHERE plan_item_id=?",plan))).isEqualTo(original);
        assertThat(db.queryForObject("SELECT count(*) FROM cleaning_supply_receipts WHERE task_id=?",Integer.class,task)).isEqualTo(1);
        var view=f.manager.get(f.supplies(task),200).get("items").get(0);assertThat(view.get("placed_quantity").asInt()).isEqualTo(2);assertThat(view.get("omitted_posted_quantity").asInt()).isEqualTo(1);
        assertThat(db.queryForObject("SELECT sum(effective_quantity) FROM effective_consumption_movements WHERE property_id=?",BigDecimal.class,f.site)).isEqualByComparingTo("2");
    }
    @Test void currentReferencePriceIsFrozenExplicitlyAndHistoricalActualTimeIsNotStockTimestamp()throws Exception{
        db.update("UPDATE items SET reference_price=7 WHERE id=?",f.item);UUID id=request(fact);approve(id);var m=db.queryForMap("SELECT m.* FROM stock_movements m JOIN material_omitted_postings p ON p.movement_id=m.id WHERE p.id=?",id);
        assertThat((BigDecimal)m.get("reference_unit_price")).isEqualByComparingTo("7");assertThat(m.get("entered_unit")).isEqualTo("瓶");assertThat((BigDecimal)m.get("conversion_factor")).isEqualByComparingTo("1");assertThat(db.queryForObject("SELECT source_content::jsonb->>'priceBasis' FROM material_omitted_postings WHERE id=?",String.class,id)).contains("NOT_HISTORICAL_COST");
    }
    @Test void originalParticipantsCannotApproveOrRejectEvenAfterPromotion()throws Exception{
        UUID id=request(fact);for(var session:List.of(f.manager,verifier))post(session,root()+"/"+id+"/approve",decision(),session==f.manager?f.managerId:verifierId,409,UUID.randomUUID().toString());
        db.update("UPDATE memberships SET role_code='MANAGER' WHERE property_id=? AND user_id=?",f.site,f.staffId);
        post(f.staff,root()+"/"+id+"/approve",decision(),f.staffId,409,UUID.randomUUID().toString());post(f.staff,root()+"/"+id+"/reject",decision(),f.staffId,409,UUID.randomUUID().toString());approve(id);
    }
    @Test void roleTenantExpectedActorAndExplicitConfirmationsAreRequired()throws Exception{
        f.staff.get(root()+"/source/"+fact,403);f.outsider.get(root()+"/source/"+fact,403);f.manager.get("/properties/"+f.site2+"/material-omitted-postings/source/"+fact,404);
        var b=body(fact);post(f.manager,root(),b,approverId,409,UUID.randomUUID().toString());b.put("confirmedNotPreviouslyPosted",false);post(f.manager,root(),b,f.managerId,400,UUID.randomUUID().toString());UUID id=request(fact);var d=new LinkedHashMap<>(decision());d.put("confirmedOriginalShortage",false);post(approver,root()+"/"+id+"/approve",d,approverId,400,UUID.randomUUID().toString());
    }
    @Test void laterApprovedCountIncludingZeroDifferenceBlocksDirectOmittedPosting()throws Exception{
        UUID count=UUID.fromString(f.manager.post(f.path("/stock-counts"),Map.of("itemId",f.item,"locationId",f.storeA),200).get("id").asText());f.manager.post(f.path("/stock-counts/"+count+"/submit"),Map.of("version",0,"countedQuantity",9,"note","零差异清点也重定余额"),200);verifier.post(f.path("/stock-counts/"+count+"/approve"),Map.of("version",1,"note","独立实盘批准"),200);
        assertThat(f.manager.get(root()+"/source/"+fact,200).get("source").get("countBlocked").asBoolean()).isTrue();post(f.manager,root(),body(fact),f.managerId,409,UUID.randomUUID().toString());assertThat(remaining()).isEqualTo(2);
    }
    @Test void newRealSupplementInvalidatesOldPostingSnapshotAndCannotBeDoubleCounted()throws Exception{
        UUID id=request(fact);f.staff.post(f.supplies(task)+"/supplement",f.supplyReceipt(task,List.of(f.supplyLineBody(plan,2,0))),200);
        post(approver,root()+"/"+id+"/approve",decision(),approverId,409,UUID.randomUUID().toString());post(approver,root()+"/"+id+"/reject",decision(),approverId,200,UUID.randomUUID().toString());post(f.manager,root(),body(fact),f.managerId,409,UUID.randomUUID().toString());assertThat(remaining()).isZero();
    }
    @Test void quantityBeyondOriginalShortageStaysShadowOnly()throws Exception{
        UUID extra=verified(3);post(f.manager,root(),body(extra),f.managerId,409,UUID.randomUUID().toString());assertThat(db.queryForObject("SELECT status FROM material_correction_cases WHERE id=?",String.class,extra)).isEqualTo("VERIFIED");assertThat(remaining()).isEqualTo(2);
    }
    @Test void insufficientStockDoesNotPartiallyPostOrCreateNegativeBalance()throws Exception{
        f.manager.post(f.path("/stock-movements"),f.moveBody("CONSUME",9,f.storeA,null),200);post(f.manager,root(),body(fact),f.managerId,409,UUID.randomUUID().toString());assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("0");assertThat(remaining()).isEqualTo(2);
    }
    @Test void sameRequestAndDecisionKeysReplayOnceWithPrivateOriginalReceipt()throws Exception{
        var b=body(fact);String key=UUID.randomUUID().toString();var first=post(f.manager,root(),b,f.managerId,200,key);assertThat(post(f.manager,root(),b,f.managerId,200,key)).isEqualTo(first);UUID id=UUID.fromString(first.get("id").asText());key=UUID.randomUUID().toString();var result=post(approver,root()+"/"+id+"/approve",decision(),approverId,200,key);assertThat(post(approver,root()+"/"+id+"/approve",decision(),approverId,200,key)).isEqualTo(result);
        var receipt=approver.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,approverId);assertThat(receipt.statusCode()).isEqualTo(200);assertThat(receipt.headers().firstValue("Cache-Control").orElse("")).contains("no-store");assertThat(json.readTree(receipt.body()).get("result")).isEqualTo(result);assertThat(remaining()).isEqualTo(1);
    }
    @Test void concurrentDecisionsProduceOneMovementAndOneShortageReduction()throws Exception{
        UUID id=request(fact);String path=root()+"/"+id+"/approve",body=json.writeValueAsString(decision());var pool=Executors.newFixedThreadPool(2);try{var a=pool.submit(()->approver.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",approverId).statusCode());var b=pool.submit(()->approver.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",approverId).statusCode());assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);}finally{pool.shutdownNow();}assertThat(remaining()).isEqualTo(1);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");
    }
    @Test void auditFailureRollsBackStockShortageAndKeyMayRetry()throws Exception{
        UUID id=request(fact);String fn="omitted_fault_"+UUID.randomUUID().toString().replace("-","");db.execute("CREATE FUNCTION "+fn+"() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.object_id='"+id+"'::uuid AND NEW.action='MATERIAL_OMITTED_POSTED' THEN RAISE EXCEPTION 'omitted audit fault'; END IF; RETURN NEW; END $$");db.execute("CREATE TRIGGER "+fn+" BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION "+fn+"()");String key=UUID.randomUUID().toString();try{post(approver,root()+"/"+id+"/approve",decision(),approverId,500,key);}finally{db.execute("DROP TRIGGER "+fn+" ON audit_events");db.execute("DROP FUNCTION "+fn+"()");}assertThat(remaining()).isEqualTo(2);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("9");post(approver,root()+"/"+id+"/approve",decision(),approverId,200,key);
    }
    @Test void duplicateFactPostingAndRevokedApproverAreBlocked()throws Exception{
        UUID id=request(fact);post(f.manager,root(),body(fact),f.managerId,409,UUID.randomUUID().toString());db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,approverId);post(approver,root()+"/"+id+"/approve",decision(),approverId,403,UUID.randomUUID().toString());approver.get(root()+"?caseId="+fact,403);
    }
    @Test void cancellationAllowsNewRequestAndHistoryPaginationDoesNotHideOldRecords()throws Exception{
        for(int i=0;i<21;i++){UUID id=request(fact);post(f.manager,root()+"/"+id+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());}var page=f.manager.get(root()+"?caseId="+fact+"&page=1",200);assertThat(page.get("total").asInt()).isEqualTo(21);assertThat(page.get("records").size()).isEqualTo(1);f.manager.get(root()+"?caseId="+fact+"&page=-1",400);approve(request(fact));
    }
    @Test void stockAndReferenceChangesInvalidatePendingSnapshot()throws Exception{
        UUID id=request(fact);db.update("UPDATE items SET reference_price=8 WHERE id=?",f.item);post(approver,root()+"/"+id+"/approve",decision(),approverId,409,UUID.randomUUID().toString());post(approver,root()+"/"+id+"/reject",decision(),approverId,200,UUID.randomUUID().toString());approve(request(fact));
    }
    @Test void disabledItemOrStoreCannotPostAndHistoricalFactsAreRetained()throws Exception{
        db.update("UPDATE items SET enabled=false WHERE id=?",f.item);post(f.manager,root(),body(fact),f.managerId,409,UUID.randomUUID().toString());db.update("UPDATE items SET enabled=true WHERE id=?",f.item);UUID id=request(fact);approve(id);assertThatThrownBy(()->db.update("DELETE FROM material_omitted_postings WHERE id=?",id)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("UPDATE stock_movements SET quantity=99 WHERE id=(SELECT movement_id FROM material_omitted_postings WHERE id=?)",id)).isInstanceOf(Exception.class);
    }
    @Test void databaseCannotPostWithoutStockTaskAndImmutableAudit()throws Exception{
        UUID id=request(fact);assertThatThrownBy(()->db.update("UPDATE material_omitted_postings SET status='POSTED',version=1,decided_by=?,decided_at=now(),decision_note='bypass',movement_id=? WHERE id=?",approverId,UUID.randomUUID(),id)).isInstanceOf(Exception.class);assertThat(remaining()).isEqualTo(2);
    }
    @Test void actualTimeBeforeApprovedPlanBlocksPostingWithoutDestroyingShadowFact()throws Exception{
        var source=f.staff.get(f.path("/material-correction-cases/source/OMITTED_PLACEMENT/"+plan),200);UUID before=UUID.fromString(f.staff.post(f.path("/material-correction-cases"),Map.of("kind","OMITTED_PLACEMENT","sourceId",plan,"sourceSha256",source.get("sourceSha256").asText(),"quantity",1,"actualAt",Instant.now().minusSeconds(3600).toString(),"reason","较早实际时间需另核对","evidence","原凭单","confirmedShadowOnly",true),200).get("id").asText());verifier.post(f.path("/material-correction-cases/"+before+"/verify"),Map.of("version",0,"note","只核事实不改时间","mainLedgerReference","OLD"),200);post(f.manager,root(),body(before),f.managerId,409,UUID.randomUUID().toString());
    }
    @Test void twoDifferentFactsCannotConsumeMoreThanSharedOriginalShortage()throws Exception{
        UUID second=verified(2),a=request(fact),b=request(second);approve(a);post(approver,root()+"/"+b+"/approve",decision(),approverId,409,UUID.randomUUID().toString());assertThat(remaining()).isEqualTo(1);
    }
    @Test void actualSupplementAfterPostingCanOnlyFillRemainingQuantity()throws Exception{
        approve(request(fact));f.staff.post(f.supplies(task)+"/supplement",f.supplyReceipt(task,List.of(f.supplyLineBody(plan,2,0))),409);f.staff.post(f.supplies(task)+"/supplement",f.supplyReceipt(task,List.of(f.supplyLineBody(plan,1,0))),200);assertThat(remaining()).isZero();assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("7");
    }
    @Test void laterCountAfterRequestInvalidatesApprovalButKeepsOriginalWithdrawalAvailable()throws Exception{
        UUID id=request(fact);UUID count=UUID.fromString(f.manager.post(f.path("/stock-counts"),Map.of("itemId",f.item,"locationId",f.storeA),200).get("id").asText());f.manager.post(f.path("/stock-counts/"+count+"/submit"),Map.of("version",0,"countedQuantity",8,"note","漏记实际出库已由实盘吸收"),200);verifier.post(f.path("/stock-counts/"+count+"/approve"),Map.of("version",1,"note","批准实盘重定当前余额"),200);
        post(approver,root()+"/"+id+"/approve",decision(),approverId,409,UUID.randomUUID().toString());post(f.manager,root()+"/"+id+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");assertThat(remaining()).isEqualTo(2);
    }
    @Test void closedCleaningMayRecordHistoricalOmissionWithoutReopeningOrRewritingAcceptance()throws Exception{
        UUID standard=db.queryForObject("SELECT self_template_id FROM cleaning_jobs WHERE task_id=?",UUID.class,task);f.supplyChecksReady(task,standard);f.cleaningMove(f.manager,task,"ACCEPT",200);String frozen=db.queryForObject("SELECT acceptance_snapshot::text FROM cleaning_jobs WHERE task_id=?",String.class,task);approve(request(fact));assertThat(db.queryForObject("SELECT status FROM tasks WHERE id=?",String.class,task)).isEqualTo("CLOSED");assertThat(db.queryForObject("SELECT acceptance_snapshot::text FROM cleaning_jobs WHERE task_id=?",String.class,task)).isEqualTo(frozen);
    }
    @Test void missingCorrectionCannotEraseAlreadyPostedOmission()throws Exception{
        UUID correction=f.missingRequest(f.manager,task,0);approve(request(fact));verifier.post(f.cleaningPath(task)+"/supply-missing-corrections/"+correction+"/approve",Map.of("version",0,"note","不得抹掉实际漏记入账"),409);
    }
}
