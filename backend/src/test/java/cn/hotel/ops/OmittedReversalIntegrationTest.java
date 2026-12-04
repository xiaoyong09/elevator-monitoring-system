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
class OmittedReversalIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    OmittedPostingIntegrationTest r;OperationsIntegrationTest f;OperationsIntegrationTest.Session reviewer,counter,countReviewer;UUID reviewerId,countReviewerId,posting;
    @BeforeEach void fixture()throws Exception{r=new OmittedPostingIntegrationTest();r.db=db;r.json=json;r.encoder=encoder;r.port=port;r.fixture();f=r.f;r.fact=r.verified(2);posting=r.request(r.fact);r.approve(posting);reviewerId=f.user(f.tenant,"omitted-correction-owner","MANAGER",f.site);reviewer=f.login("omitted-correction-owner-"+f.suffix);counter=f.stockKeeper();countReviewerId=f.user(f.tenant,"omitted-count-owner","HQ",f.site);countReviewer=f.login("omitted-count-owner-"+f.suffix);}
    String root(){return f.path("/material-omitted-reversals");}
    Map<String,Object> body(int quantity,boolean linked)throws Exception{var source=f.manager.get(root()+"/source/"+posting+"?linkCount="+linked,200);var b=new LinkedHashMap<String,Object>(Map.of("postingId",posting,"quantity",quantity,"sourceSha256",source.get("sourceSha256").asText(),"reason","原漏记入账中有未实际发生的多记","evidence","核对原凭单和房间记录，不是实物退回","ledgerReference","酒店主账纠正凭单R1","confirmedNotPhysicalReturn",true));if(linked&&!source.get("source").get("countBoundary").isNull())b.put("absorbedCountId",source.get("source").get("countBoundary").get("id").asText());return b;}
    UUID request(int quantity,boolean linked)throws Exception{return UUID.fromString(r.post(f.manager,root(),body(quantity,linked),f.managerId,200,UUID.randomUUID().toString()).get("id").asText());}
    Map<String,Object> decision(){return Map.of("version",0,"note","独立核对原多记、恢复待补及实盘处理方式","confirmedTreatment",true);}
    void approve(UUID id)throws Exception{r.post(reviewer,root()+"/"+id+"/approve",decision(),reviewerId,200,UUID.randomUUID().toString());}
    UUID count(int quantity)throws Exception{UUID id=UUID.fromString(counter.post(f.path("/stock-counts"),Map.of("itemId",f.item,"locationId",f.storeA),200).get("id").asText());counter.post(f.path("/stock-counts/"+id+"/submit"),Map.of("version",0,"countedQuantity",quantity,"note","原入账后实际清点"),200);countReviewer.post(f.path("/stock-counts/"+id+"/approve"),Map.of("version",1,"note","独立核对原库位实盘"),200);return id;}
    long effective(){return db.queryForObject("SELECT material_omitted_effective(?)",Long.class,posting);}
    @Test void directPartialCorrectionRestoresOriginalStockAndShortageButKeepsOriginalPostingAndReceipt()throws Exception{
        String original=json.writeValueAsString(db.queryForMap("SELECT * FROM material_omitted_postings WHERE id=?",posting)),movement=json.writeValueAsString(db.queryForMap("SELECT m.* FROM stock_movements m JOIN material_omitted_postings p ON p.movement_id=m.id WHERE p.id=?",posting));UUID id=request(1,false);assertThat(r.remaining()).isZero();approve(id);
        assertThat(effective()).isEqualTo(1);assertThat(r.remaining()).isEqualTo(1);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");assertThat(json.writeValueAsString(db.queryForMap("SELECT * FROM material_omitted_postings WHERE id=?",posting))).isEqualTo(original);assertThat(json.writeValueAsString(db.queryForMap("SELECT m.* FROM stock_movements m JOIN material_omitted_postings p ON p.movement_id=m.id WHERE p.id=?",posting))).isEqualTo(movement);
        assertThat(f.manager.get(f.supplies(r.task),200).get("items").get(0).get("omitted_posted_quantity").asInt()).isEqualTo(1);
        assertThat(db.queryForObject("SELECT sum(effective_quantity) FROM effective_consumption_movements WHERE property_id=?",BigDecimal.class,f.site)).isEqualByComparingTo("2");
    }
    @Test void correctionRetainsOriginalReferencePriceAndBaseUnitEvenWhenCurrentCatalogPriceChanges()throws Exception{
        db.update("UPDATE items SET reference_price=99 WHERE id=?",f.item);approve(request(1,false));var m=db.queryForMap("SELECT * FROM stock_movements WHERE property_id=? AND kind='OMITTED_REVERSAL'",f.site);assertThat((BigDecimal)m.get("reference_unit_price")).isEqualByComparingTo("2");assertThat(m.get("entered_unit")).isEqualTo("瓶");assertThat((BigDecimal)m.get("conversion_factor")).isEqualByComparingTo("1");
    }
    @Test void zeroDifferenceCountRequiresExplicitLinkAndNeverRestoresCountedStockTwice()throws Exception{
        UUID c=count(7);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());String before=json.writeValueAsString(db.queryForList("SELECT * FROM stock_balances WHERE property_id=?",f.site));UUID id=request(1,true);approve(id);assertThat(json.writeValueAsString(db.queryForList("SELECT * FROM stock_balances WHERE property_id=?",f.site))).isEqualTo(before);assertThat(r.remaining()).isEqualTo(1);assertThat(effective()).isEqualTo(1);assertThat(db.queryForMap("SELECT absorbed_count_id,movement_id FROM material_omitted_reversals WHERE id=?",id)).containsEntry("absorbed_count_id",c).containsEntry("movement_id",null);
    }
    @Test void nonzeroCountAlsoPreservesRebasedStockAndCorrectsNetConsumptionOnly()throws Exception{
        count(9);approve(request(2,true));assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("9");assertThat(r.remaining()).isEqualTo(2);assertThat(effective()).isZero();assertThat(db.queryForObject("SELECT sum(effective_quantity) FROM effective_consumption_movements WHERE property_id=?",BigDecimal.class,f.site)).isEqualByComparingTo("1");
    }
    @Test void allOriginalFactAndPostingParticipantsCannotApproveAfterPromotion()throws Exception{
        UUID id=request(1,false);for(var session:List.of(f.manager,r.verifier,r.approver)){UUID actor=session==f.manager?f.managerId:session==r.verifier?r.verifierId:r.approverId;r.post(session,root()+"/"+id+"/approve",decision(),actor,409,UUID.randomUUID().toString());}
        db.update("UPDATE memberships SET role_code='MANAGER' WHERE user_id=? AND property_id=?",f.staffId,f.site);r.post(f.staff,root()+"/"+id+"/reject",decision(),f.staffId,409,UUID.randomUUID().toString());approve(id);
    }
    @Test void countParticipantsAlsoCannotDecideLinkedCorrectionAndTheirFrozenHistoryIsRetained()throws Exception{
        UUID c=count(8),id=request(1,true);r.post(countReviewer,root()+"/"+id+"/approve",decision(),countReviewerId,409,UUID.randomUUID().toString());approve(id);assertThatThrownBy(()->db.update("UPDATE stock_counts SET counted_quantity=99 WHERE id=?",c)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("UPDATE stock_movements SET quantity=99 WHERE id=(SELECT movement_id FROM stock_counts WHERE id=?)",c)).isInstanceOf(Exception.class);
    }
    @Test void newCountAfterRequestInvalidatesDirectSourceButAllowsWithdrawal()throws Exception{
        UUID id=request(1,false);count(7);r.post(reviewer,root()+"/"+id+"/approve",decision(),reviewerId,409,UUID.randomUUID().toString());r.post(f.manager,root()+"/"+id+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());approve(request(1,true));
    }
    @Test void latestSameBalanceCountInvalidatesLinkedRequestAndRejectResubmitRetainsOriginalCount()throws Exception{
        UUID original=count(7),id=request(1,true);UUID latest=count(7);r.post(reviewer,root()+"/"+id+"/approve",decision(),reviewerId,409,UUID.randomUUID().toString());r.post(reviewer,root()+"/"+id+"/reject",decision(),reviewerId,200,UUID.randomUUID().toString());UUID next=request(1,true);approve(next);assertThat(db.queryForObject("SELECT absorbed_count_id FROM material_omitted_reversals WHERE id=?",UUID.class,id)).isEqualTo(original);assertThat(db.queryForObject("SELECT absorbed_count_id FROM material_omitted_reversals WHERE id=?",UUID.class,next)).isEqualTo(latest);
    }
    @Test void wrongCountAndCountPhysicallyBeforeOriginalPostingCannotBeLinked()throws Exception{
        UUID c=count(7);var b=body(1,true);b.put("absorbedCountId",UUID.randomUUID());r.post(f.manager,root(),b,f.managerId,409,UUID.randomUUID().toString());db.update("UPDATE stock_counts SET counted_at=(SELECT m.created_at-interval '1 minute' FROM material_omitted_postings p JOIN stock_movements m ON m.id=p.movement_id WHERE p.id=?) WHERE id=?",posting,c);r.post(f.manager,root(),body(1,true),f.managerId,409,UUID.randomUUID().toString());
    }
    @Test void rolePropertyExpectedActorAndExplicitConfirmationAreRequired()throws Exception{
        f.staff.get(root()+"/source/"+posting,403);f.outsider.get(root()+"/source/"+posting,403);f.manager.get("/properties/"+f.site2+"/material-omitted-reversals/source/"+posting,404);var b=body(1,false);r.post(f.manager,root(),b,reviewerId,409,UUID.randomUUID().toString());b.put("confirmedNotPhysicalReturn",false);r.post(f.manager,root(),b,f.managerId,400,UUID.randomUUID().toString());UUID id=request(1,false);var d=new LinkedHashMap<>(decision());d.put("confirmedTreatment",false);r.post(reviewer,root()+"/"+id+"/approve",d,reviewerId,400,UUID.randomUUID().toString());
    }
    @Test void partialCorrectionsAccumulateWithoutExceedingOriginalEffectiveQuantity()throws Exception{
        approve(request(1,false));approve(request(1,false));assertThat(effective()).isZero();assertThat(r.remaining()).isEqualTo(2);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("9");
    }
    @Test void originalRequestAndDecisionKeysReplayOnceAndReceiptIsPrivateAndNoncached()throws Exception{
        var b=body(1,false);String key=UUID.randomUUID().toString();var first=r.post(f.manager,root(),b,f.managerId,200,key);assertThat(r.post(f.manager,root(),b,f.managerId,200,key)).isEqualTo(first);UUID id=UUID.fromString(first.get("id").asText());key=UUID.randomUUID().toString();var result=r.post(reviewer,root()+"/"+id+"/approve",decision(),reviewerId,200,key);assertThat(r.post(reviewer,root()+"/"+id+"/approve",decision(),reviewerId,200,key)).isEqualTo(result);var response=reviewer.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,reviewerId);assertThat(response.headers().firstValue("Cache-Control").orElse("")).contains("no-store");assertThat(json.readTree(response.body()).get("result")).isEqualTo(result);db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,reviewerId);assertThat(reviewer.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,reviewerId).statusCode()).isEqualTo(403);
    }
    @Test void concurrentDecisionsRestoreStockAndShortageExactlyOnce()throws Exception{
        UUID id=request(1,false);String path=root()+"/"+id+"/approve",body=json.writeValueAsString(decision());var pool=Executors.newFixedThreadPool(2);try{var a=pool.submit(()->reviewer.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",reviewerId).statusCode());var b=pool.submit(()->reviewer.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",reviewerId).statusCode());assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);}finally{pool.shutdownNow();}assertThat(r.remaining()).isEqualTo(1);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");
    }
    @Test void auditFailureRollsBackStockNetPlacementAndOriginalKeyRetries()throws Exception{
        UUID id=request(1,false);String fn="omitted_reversal_fault_"+UUID.randomUUID().toString().replace("-","");db.execute("CREATE FUNCTION "+fn+"() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.object_id='"+id+"'::uuid AND NEW.action='MATERIAL_OMITTED_REVERSAL_APPROVED' THEN RAISE EXCEPTION 'omitted correction audit fault'; END IF; RETURN NEW; END $$");db.execute("CREATE TRIGGER "+fn+" BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION "+fn+"()");String key=UUID.randomUUID().toString();try{r.post(reviewer,root()+"/"+id+"/approve",decision(),reviewerId,500,key);}finally{db.execute("DROP TRIGGER "+fn+" ON audit_events");db.execute("DROP FUNCTION "+fn+"()");}assertThat(effective()).isEqualTo(2);assertThat(r.remaining()).isZero();assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("7");r.post(reviewer,root()+"/"+id+"/approve",decision(),reviewerId,200,key);
    }
    @Test void correctionStockCannotBeForgedThroughPublicApiOrUnlinkedDatabaseInsert()throws Exception{
        f.manager.post(f.path("/stock-movements"),f.moveBody("OMITTED_REVERSAL",1,null,f.storeA),400);assertThatThrownBy(()->db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,to_location_id,kind,quantity,reference_unit_price,note,actor_id) VALUES(?,?,?,?,?,'OMITTED_REVERSAL',1,2,'forged',?)",UUID.randomUUID(),f.tenant,f.site,f.item,f.storeA,reviewerId)).isInstanceOf(Exception.class);UUID id=request(1,false);assertThatThrownBy(()->db.update("UPDATE material_omitted_reversals SET status='APPROVED',version=1,decided_by=?,decided_at=now(),decision_note='no evidence',movement_id=? WHERE id=?",reviewerId,UUID.randomUUID(),id)).isInstanceOf(Exception.class);
    }
    @Test void correctionHistoryAndOriginalPostingRemainImmutableAndDuplicatePendingIsRejected()throws Exception{
        UUID id=request(1,false);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());approve(id);assertThatThrownBy(()->db.update("DELETE FROM material_omitted_reversals WHERE id=?",id)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("UPDATE stock_movements SET quantity=99 WHERE id=(SELECT movement_id FROM material_omitted_reversals WHERE id=?)",id)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("UPDATE material_omitted_postings SET quantity=1 WHERE id=?",posting)).isInstanceOf(Exception.class);
    }
    @Test void correctionRestoresOnlyHistoricalShortageAndDoesNotAutomaticallyMakePhysicalDelivery()throws Exception{
        approve(request(1,false));assertThat(db.queryForObject("SELECT count(*) FROM cleaning_supply_receipts WHERE task_id=?",Integer.class,r.task)).isEqualTo(1);f.staff.post(f.supplies(r.task)+"/supplement",f.supplyReceipt(r.task,List.of(f.supplyLineBody(r.plan,1,0))),200);assertThat(r.remaining()).isZero();assertThat(effective()).isEqualTo(1);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("7");
    }
    @Test void linkedCorrectionChangesNoStockVersionsAndEffectiveReportsShowOriginalCorrections()throws Exception{
        count(7);approve(request(1,true));var view=db.queryForMap("SELECT effective_quantity,reversed_quantity,corrections::text FROM effective_consumption_movements WHERE id=(SELECT movement_id FROM material_omitted_postings WHERE id=?)",posting);assertThat((BigDecimal)view.get("effective_quantity")).isEqualByComparingTo("1");assertThat(((Number)view.get("reversed_quantity")).longValue()).isEqualTo(1);assertThat(view.get("corrections").toString()).contains(posting.toString());
    }
    @Test void closedCleaningCorrectionPreservesOriginalAcceptanceAndShowsNewPendingShortage()throws Exception{
        UUID standard=db.queryForObject("SELECT self_template_id FROM cleaning_jobs WHERE task_id=?",UUID.class,r.task);f.supplyChecksReady(r.task,standard);f.cleaningMove(f.manager,r.task,"ACCEPT",200);String frozen=db.queryForObject("SELECT acceptance_snapshot::text FROM cleaning_jobs WHERE task_id=?",String.class,r.task);approve(request(1,false));assertThat(db.queryForObject("SELECT status FROM tasks WHERE id=?",String.class,r.task)).isEqualTo("CLOSED");assertThat(db.queryForObject("SELECT acceptance_snapshot::text FROM cleaning_jobs WHERE task_id=?",String.class,r.task)).isEqualTo(frozen);assertThat(r.remaining()).isEqualTo(1);
    }
    @Test void stockChangeInvalidatesPendingCorrectionAndInactiveCatalogCannotBeBypassed()throws Exception{
        UUID id=request(1,false);f.manager.post(f.path("/stock-movements"),f.moveBody("RECEIPT",1,null,f.storeA),200);r.post(reviewer,root()+"/"+id+"/approve",decision(),reviewerId,409,UUID.randomUUID().toString());r.post(reviewer,root()+"/"+id+"/reject",decision(),reviewerId,200,UUID.randomUUID().toString());db.update("UPDATE items SET enabled=false WHERE id=?",f.item);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());assertThat(effective()).isEqualTo(2);
    }
    @Test void correctionHistoryPaginationRetainsWithdrawnRequestsAndWholeQuantityIsRequired()throws Exception{
        var b=body(1,false);b.put("quantity",1.5);r.post(f.manager,root(),b,f.managerId,400,UUID.randomUUID().toString());for(int i=0;i<21;i++){UUID id=request(1,false);r.post(f.manager,root()+"/"+id+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());}var page=f.manager.get(root()+"?postingId="+posting+"&page=1",200);assertThat(page.get("total").asInt()).isEqualTo(21);assertThat(page.get("records").size()).isEqualTo(1);f.manager.get(root()+"?postingId="+posting+"&page=-1",400);
    }
    @Test void pendingCorrectionBlocksAcceptanceAndNewSnapshotRetainsOriginalPostingAndCorrectionEvidence()throws Exception{
        UUID standard=db.queryForObject("SELECT self_template_id FROM cleaning_jobs WHERE task_id=?",UUID.class,r.task);f.supplyChecksReady(r.task,standard);UUID pending=request(1,false);assertThat(f.manager.get(f.cleaningPath(r.task),200).get("acceptanceBlockers").toString()).contains("已入账漏记纠正");f.cleaningMove(f.manager,r.task,"ACCEPT",409);r.post(f.manager,root()+"/"+pending+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());UUID correction=request(1,false);approve(correction);f.cleaningMove(f.manager,r.task,"ACCEPT",200);var snapshot=f.manager.get(f.cleaningPath(r.task),200).get("job").get("acceptance_snapshot");assertThat(snapshot.get("omittedPostings").get(0).get("id").asText()).isEqualTo(posting.toString());assertThat(snapshot.get("omittedPostings").get(0).get("effective_quantity").asInt()).isEqualTo(1);assertThat(snapshot.get("omittedPostingReversals").get(0).get("id").asText()).isEqualTo(correction.toString());String frozen=snapshot.toString();approve(request(1,false));assertThat(f.manager.get(f.cleaningPath(r.task),200).get("job").get("acceptance_snapshot").toString()).isEqualTo(frozen);
    }
    @Test void closedRoomReceptionBlocksPendingCorrectionAndResolvedHistoryChangesSourceHash()throws Exception{
        UUID standard=db.queryForObject("SELECT self_template_id FROM cleaning_jobs WHERE task_id=?",UUID.class,r.task);f.supplyChecksReady(r.task,standard);f.cleaningMove(f.manager,r.task,"ACCEPT",200);String path=f.path("/cleaning-reception/"+r.task);var before=f.manager.get(path,200);UUID correction=request(1,false);var pending=f.manager.get(path,200);assertThat(pending.get("source").get("pendingCorrections").asInt()).isEqualTo(1);assertThat(pending.get("source").get("blockers").toString()).contains("补物纠错");r.post(f.manager,root()+"/"+correction+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());var after=f.manager.get(path,200);assertThat(after.get("source").get("pendingCorrections").asInt()).isZero();assertThat(after.get("sourceSha256").asText()).isNotEqualTo(before.get("sourceSha256").asText());
    }
}
