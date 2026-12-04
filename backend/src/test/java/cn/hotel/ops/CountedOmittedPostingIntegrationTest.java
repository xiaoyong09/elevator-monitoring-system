package cn.hotel.ops;

import java.math.BigDecimal;
import java.time.*;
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
class CountedOmittedPostingIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@Autowired ConsumptionReviewService consumption;@LocalServerPort int port;
    OmittedPostingIntegrationTest r;OperationsIntegrationTest f;OperationsIntegrationTest.Session counter,countReviewer;UUID countReviewerId,countId;
    @BeforeEach void fixture()throws Exception{r=new OmittedPostingIntegrationTest();r.db=db;r.json=json;r.encoder=encoder;r.port=port;r.fixture();f=r.f;counter=f.stockKeeper();countReviewerId=f.user(f.tenant,"absorbed-count-owner","MANAGER",f.site);countReviewer=f.login("absorbed-count-owner-"+f.suffix);}
    UUID count(int quantity)throws Exception{UUID id=UUID.fromString(counter.post(f.path("/stock-counts"),Map.of("itemId",f.item,"locationId",f.storeA),200).get("id").asText());counter.post(f.path("/stock-counts/"+id+"/submit"),Map.of("version",0,"countedQuantity",quantity,"note","原漏记实际发生后实际清点原库位"),200);countReviewer.post(f.path("/stock-counts/"+id+"/approve"),Map.of("version",1,"note","独立核对实盘已重定库存"),200);return id;}
    Map<String,Object> body(UUID fact)throws Exception{var source=f.manager.get(r.root()+"/source/"+fact+"?linkCount=true",200);var b=new LinkedHashMap<String,Object>(Map.of("caseId",fact,"sourceSha256",source.get("sourceSha256").asText(),"reason","核对原漏记已由实盘吸收，不重复扣库存","ledgerReference","酒店主账实盘关联单C1","confirmedNotPreviouslyPosted",true,"confirmedCountRebased",true));b.put("absorbedCountId",countId);return b;}
    UUID request()throws Exception{return UUID.fromString(r.post(f.manager,r.root(),body(r.fact),f.managerId,200,UUID.randomUUID().toString()).get("id").asText());}
    String balances()throws Exception{return json.writeValueAsString(db.queryForList("SELECT * FROM stock_balances WHERE property_id=? ORDER BY location_id",f.site));}
    @Test void countedOmissionCreatesOneLabeledConsumptionFactWithoutStockDeductionAndReducesShortage()throws Exception{
        countId=count(8);String before=balances();UUID id=request();assertThat(r.remaining()).isEqualTo(2);r.approve(id);assertThat(balances()).isEqualTo(before);assertThat(r.remaining()).isEqualTo(1);var row=db.queryForMap("SELECT p.posting_mode,p.absorbed_count_id,m.kind,m.quantity FROM material_omitted_postings p JOIN stock_movements m ON m.id=p.movement_id WHERE p.id=?",id);assertThat(row).containsEntry("posting_mode","COUNT_LINKED").containsEntry("absorbed_count_id",countId).containsEntry("kind","COUNTED_CONSUME");assertThat(db.queryForObject("SELECT sum(effective_quantity) FROM effective_consumption_movements WHERE property_id=?",BigDecimal.class,f.site)).isEqualByComparingTo("2");
        var supply=f.manager.get(f.supplies(r.task),200);assertThat(supply.get("items").get(0).get("placed_quantity").asInt()).isEqualTo(2);assertThat(supply.get("records").size()).isEqualTo(1);
    }
    @Test void zeroDifferenceCountCanBeExplicitlyConfirmedWithoutCreatingSecondDeduction()throws Exception{
        countId=count(9);String before=balances();r.approve(request());assertThat(balances()).isEqualTo(before);assertThat(r.remaining()).isEqualTo(1);
    }
    @Test void countedOmissionDoesNotRequireCurrentStockForAnAlreadyAbsorbedPlacement()throws Exception{
        countId=count(0);String before=balances();r.approve(request());assertThat(balances()).isEqualTo(before);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("0");assertThat(r.remaining()).isEqualTo(1);
    }
    @Test void directModeStillBlocksLaterCountAndExplicitCountConfirmationIsRequired()throws Exception{
        countId=count(8);r.post(f.manager,r.root(),r.body(r.fact),f.managerId,409,UUID.randomUUID().toString());var b=body(r.fact);b.put("confirmedCountRebased",false);r.post(f.manager,r.root(),b,f.managerId,400,UUID.randomUUID().toString());b=body(r.fact);b.remove("absorbedCountId");r.post(f.manager,r.root(),b,f.managerId,400,UUID.randomUUID().toString());
    }
    @Test void wrongOrPhysicallyEarlierCountCannotBeUsedToPretendAbsorption()throws Exception{
        countId=count(8);var b=body(r.fact);b.put("absorbedCountId",UUID.randomUUID());r.post(f.manager,r.root(),b,f.managerId,409,UUID.randomUUID().toString());db.update("UPDATE stock_counts SET counted_at=(SELECT actual_at-interval '1 minute' FROM material_correction_cases WHERE id=?) WHERE id=?",r.fact,countId);r.post(f.manager,r.root(),body(r.fact),f.managerId,409,UUID.randomUUID().toString());
    }
    @Test void allOriginalAndCountActorsCannotApproveOrRejectAfterPromotion()throws Exception{
        countId=count(8);UUID id=request();r.post(countReviewer,r.root()+"/"+id+"/approve",r.decision(),countReviewerId,409,UUID.randomUUID().toString());UUID counterId=db.queryForObject("SELECT id FROM app_users WHERE username=?",UUID.class,"inventory-stock-"+f.suffix);db.update("UPDATE memberships SET role_code='MANAGER' WHERE user_id=? AND property_id=?",counterId,f.site);r.post(counter,r.root()+"/"+id+"/reject",r.decision(),counterId,409,UUID.randomUUID().toString());r.post(r.verifier,r.root()+"/"+id+"/approve",r.decision(),r.verifierId,409,UUID.randomUUID().toString());assertThat(countReviewer.get(r.root()+"?caseId="+r.fact,200).get("records").get(0).get("canDecide").asBoolean()).isFalse();r.approve(id);
    }
    @Test void newZeroDifferenceCountInvalidatesPendingLinkAndRejectResubmitRetainsOldFacts()throws Exception{
        countId=count(8);UUID original=countId,id=request();countId=count(8);r.post(r.approver,r.root()+"/"+id+"/approve",r.decision(),r.approverId,409,UUID.randomUUID().toString());r.post(r.approver,r.root()+"/"+id+"/reject",r.decision(),r.approverId,200,UUID.randomUUID().toString());r.approve(request());assertThat(db.queryForObject("SELECT absorbed_count_id FROM material_omitted_postings WHERE id=?",UUID.class,id)).isEqualTo(original);
    }
    @Test void realSupplementChangesOriginalShortageAndInvalidatesCountedRequest()throws Exception{
        countId=count(8);UUID id=request();f.staff.post(f.supplies(r.task)+"/supplement",f.supplyReceipt(r.task,List.of(f.supplyLineBody(r.plan,2,0))),200);r.post(r.approver,r.root()+"/"+id+"/approve",r.decision(),r.approverId,409,UUID.randomUUID().toString());assertThat(r.remaining()).isZero();
    }
    @Test void repeatedOriginalRequestAndDecisionReturnExactOneCountedFactAndPrivateReceipt()throws Exception{
        countId=count(8);var b=body(r.fact);String key=UUID.randomUUID().toString();var first=r.post(f.manager,r.root(),b,f.managerId,200,key);assertThat(r.post(f.manager,r.root(),b,f.managerId,200,key)).isEqualTo(first);UUID id=UUID.fromString(first.get("id").asText());key=UUID.randomUUID().toString();var result=r.post(r.approver,r.root()+"/"+id+"/approve",r.decision(),r.approverId,200,key);assertThat(r.post(r.approver,r.root()+"/"+id+"/approve",r.decision(),r.approverId,200,key)).isEqualTo(result);var receipt=r.approver.raw("GET",r.root()+"/"+id+"/commands/approve/"+key,null,null,false,null,r.approverId);assertThat(receipt.statusCode()).isEqualTo(200);assertThat(receipt.headers().firstValue("Cache-Control").orElse("")).contains("no-store");assertThat(json.readTree(receipt.body()).get("result")).isEqualTo(result);assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=? AND kind='COUNTED_CONSUME'",Integer.class,f.site)).isEqualTo(1);
    }
    @Test void concurrentApprovalsProduceOneFactAndKeepBalanceVersionsUnchanged()throws Exception{
        countId=count(8);String before=balances();UUID id=request();String path=r.root()+"/"+id+"/approve",body=json.writeValueAsString(r.decision());var pool=Executors.newFixedThreadPool(2);try{var a=pool.submit(()->r.approver.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",r.approverId).statusCode());var b=pool.submit(()->r.approver.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",r.approverId).statusCode());assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);}finally{pool.shutdownNow();}assertThat(balances()).isEqualTo(before);assertThat(r.remaining()).isEqualTo(1);
    }
    @Test void auditFailureRollsBackFactAndShortageAndOriginalKeyCanRetry()throws Exception{
        countId=count(8);UUID id=request();String fn="counted_omitted_fault_"+UUID.randomUUID().toString().replace("-","");db.execute("CREATE FUNCTION "+fn+"() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.object_id='"+id+"'::uuid AND NEW.action='MATERIAL_OMITTED_POSTED' THEN RAISE EXCEPTION 'counted omitted audit fault'; END IF; RETURN NEW; END $$");db.execute("CREATE TRIGGER "+fn+" BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION "+fn+"()");String key=UUID.randomUUID().toString(),before=balances();try{r.post(r.approver,r.root()+"/"+id+"/approve",r.decision(),r.approverId,500,key);}finally{db.execute("DROP TRIGGER "+fn+" ON audit_events");db.execute("DROP FUNCTION "+fn+"()");}assertThat(balances()).isEqualTo(before);assertThat(r.remaining()).isEqualTo(2);r.post(r.approver,r.root()+"/"+id+"/approve",r.decision(),r.approverId,200,key);
    }
    @Test void originalCountAndItsMovementAreFrozenAndPublicApiCannotForgeCountedConsumption()throws Exception{
        countId=count(8);r.approve(request());assertThatThrownBy(()->db.update("UPDATE stock_counts SET counted_quantity=99 WHERE id=?",countId)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("UPDATE stock_movements SET quantity=99 WHERE id=(SELECT movement_id FROM stock_counts WHERE id=?)",countId)).isInstanceOf(Exception.class);f.manager.post(f.path("/stock-movements"),f.moveBody("COUNTED_CONSUME",1,f.storeA,null),400);assertThatThrownBy(()->db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,kind,quantity,reference_unit_price,note,actor_id) VALUES(?,?,?,?,?,'COUNTED_CONSUME',1,2,'unlinked',?)",UUID.randomUUID(),f.tenant,f.site,f.item,f.storeA,f.managerId)).isInstanceOf(Exception.class);
    }
    @Test void countedSourceKeepsRoleTenantExpectedActorAndRemainingLimits()throws Exception{
        countId=count(8);f.staff.get(r.root()+"/source/"+r.fact+"?linkCount=true",403);f.outsider.get(r.root()+"/source/"+r.fact+"?linkCount=true",403);f.manager.get("/properties/"+f.site2+"/material-omitted-postings/source/"+r.fact+"?linkCount=true",404);r.post(f.manager,r.root(),body(r.fact),r.approverId,409,UUID.randomUUID().toString());UUID excess=r.verified(3);r.post(f.manager,r.root(),body(excess),f.managerId,409,UUID.randomUUID().toString());
    }
    @Test void correctingCountedFactCannotInventStockCreditAndRetainsOriginalAbsorptionCount()throws Exception{
        countId=count(8);UUID id=request();r.approve(id);UUID reviewerId=f.user(f.tenant,"counted-correction-owner","HQ",f.site);var reviewer=f.login("counted-correction-owner-"+f.suffix);String root=f.path("/material-omitted-reversals");var direct=f.manager.get(root+"/source/"+id,200);var b=new LinkedHashMap<String,Object>(Map.of("postingId",id,"quantity",1,"sourceSha256",direct.get("sourceSha256").asText(),"reason","实盘吸收漏记确认本身多记","evidence","独立核对未实际发生","ledgerReference","CORRECT-C1","confirmedNotPhysicalReturn",true));r.post(f.manager,root,b,f.managerId,409,UUID.randomUUID().toString());var source=f.manager.get(root+"/source/"+id+"?linkCount=true",200);b.put("sourceSha256",source.get("sourceSha256").asText());b.put("absorbedCountId",countId);UUID correction=UUID.fromString(r.post(f.manager,root,b,f.managerId,200,UUID.randomUUID().toString()).get("id").asText());String before=balances();r.post(reviewer,root+"/"+correction+"/approve",Map.of("version",0,"note","关联原实盘，不增加库存，只恢复待补","confirmedTreatment",true),reviewerId,200,UUID.randomUUID().toString());assertThat(balances()).isEqualTo(before);assertThat(r.remaining()).isEqualTo(2);assertThat(db.queryForObject("SELECT material_omitted_effective(?)",Long.class,id)).isZero();assertThat(db.queryForObject("SELECT sum(effective_quantity) FROM effective_consumption_movements WHERE property_id=?",BigDecimal.class,f.site)).isEqualByComparingTo("1");
    }
    @Test void reportsIncludeCountAbsorbedFactsExactlyOnceAndLabelTheirSource()throws Exception{
        countId=count(8);UUID id=request();r.approve(id);LocalDate day=LocalDate.now(ZoneId.of("Asia/Shanghai"));var records=f.manager.get(f.path("/reports/consumption?start="+day+"&end="+day),200).get("records");var expected=db.queryForObject("SELECT movement_id FROM material_omitted_postings WHERE id=?",UUID.class,id);int found=0;for(var record:records){if(record.get("id").asText().equals(expected.toString())){found++;assertThat(record.get("source_kind").asText()).isEqualTo("COUNTED_CONSUME");assertThat(record.get("quantity").asInt()).isEqualTo(1);}}assertThat(found).isEqualTo(1);
    }
    @Test void currentPriceChangeInvalidatesPendingCountLinkButNewRequestFreezesCurrentReference()throws Exception{
        countId=count(8);UUID id=request();db.update("UPDATE items SET reference_price=7 WHERE id=?",f.item);r.post(r.approver,r.root()+"/"+id+"/approve",r.decision(),r.approverId,409,UUID.randomUUID().toString());r.post(r.approver,r.root()+"/"+id+"/reject",r.decision(),r.approverId,200,UUID.randomUUID().toString());UUID next=request();r.approve(next);assertThat(db.queryForObject("SELECT m.reference_unit_price FROM material_omitted_postings p JOIN stock_movements m ON m.id=p.movement_id WHERE p.id=?",BigDecimal.class,next)).isEqualByComparingTo("7");
    }
    @Test void consumptionReviewEvidenceLabelsAbsorbedCountAndDoesNotClaimNewStockDeduction()throws Exception{
        countId=count(8);UUID id=request();r.approve(id);LocalDate day=LocalDate.now(ZoneId.of("Asia/Shanghai"));var capture=consumption.capture(f.tenant,f.site,day,day);UUID movement=db.queryForObject("SELECT movement_id FROM material_omitted_postings WHERE id=?",UUID.class,id);JsonNode entry=null;for(var row:json.readTree(capture.content()))if(row.get("id").asText().equals(movement.toString()))entry=row;assertThat(entry).isNotNull();assertThat(entry.get("sourceKind").asText()).isEqualTo("COUNTED_CONSUME");assertThat(entry.get("stockDeducted").asBoolean()).isFalse();assertThat(entry.get("absorbedCountId").asText()).isEqualTo(countId.toString());
    }
    @Test void acceptanceSnapshotRetainsCountAbsorbedModeAndOriginalCountReference()throws Exception{
        countId=count(8);UUID id=request();r.approve(id);UUID standard=db.queryForObject("SELECT self_template_id FROM cleaning_jobs WHERE task_id=?",UUID.class,r.task);f.supplyChecksReady(r.task,standard);f.cleaningMove(f.manager,r.task,"ACCEPT",200);var snapshot=f.manager.get(f.cleaningPath(r.task),200).get("job").get("acceptance_snapshot");var record=snapshot.get("omittedPostings").get(0);assertThat(record.get("id").asText()).isEqualTo(id.toString());assertThat(record.get("posting_mode").asText()).isEqualTo("COUNT_LINKED");assertThat(record.get("absorbed_count_id").asText()).isEqualTo(countId.toString());
    }
}
