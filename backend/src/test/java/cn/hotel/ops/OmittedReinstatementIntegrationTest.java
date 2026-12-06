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
class OmittedReinstatementIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    OmittedReversalIntegrationTest c;OmittedPostingIntegrationTest r;OperationsIntegrationTest f;UUID reversal,ownerId;OperationsIntegrationTest.Session owner;
    @BeforeEach void fixture()throws Exception{c=new OmittedReversalIntegrationTest();c.db=db;c.json=json;c.encoder=encoder;c.port=port;c.fixture();r=c.r;f=c.f;ownerId=f.user(f.tenant,"reinstatement-owner","HQ",f.site);owner=f.login("reinstatement-owner-"+f.suffix);}
    String root(){return f.path("/material-omitted-reinstatements");}
    void corrected(boolean linked)throws Exception{if(linked)c.count(7);reversal=c.request(2,linked);c.approve(reversal);}
    Map<String,Object> body(int quantity,boolean linked)throws Exception{var source=f.manager.get(root()+"/source/"+reversal+"?linkCount="+linked,200);var b=new LinkedHashMap<String,Object>(Map.of("reversalId",reversal,"quantity",quantity,"sourceSha256",source.get("sourceSha256").asText(),"reason","已批准纠正多冲回，恢复原真实补放","evidence","核对原放入、原误纠正与主账凭单，不是新补送","ledgerReference","误纠正恢复核对单R2","confirmedOriginalPlacement",true));if(linked&&!source.get("source").get("countBoundary").isNull())b.put("absorbedCountId",source.get("source").get("countBoundary").get("id").asText());return b;}
    UUID request(int quantity,boolean linked)throws Exception{return UUID.fromString(r.post(f.manager,root(),body(quantity,linked),f.managerId,200,UUID.randomUUID().toString()).get("id").asText());}
    Map<String,Object> decision(){return Map.of("version",0,"note","独立核对原误纠正、真实补放、待补量及实盘处理","confirmedTreatment",true);}
    void approve(UUID id)throws Exception{r.post(owner,root()+"/"+id+"/approve",decision(),ownerId,200,UUID.randomUUID().toString());}
    long residual(){return db.queryForObject("SELECT material_omitted_reversal_effective(?)",Long.class,reversal);}
    String balance(){return db.queryForMap("SELECT quantity,version FROM stock_balances WHERE item_id=? AND location_id=?",f.item,f.storeA).toString();}
    @Test void directPartialRestorationDebitsOriginalStockAndReducesShortageWithoutRewritingFacts()throws Exception{
        corrected(false);String original=json.writeValueAsString(db.queryForMap("SELECT * FROM material_omitted_reversals WHERE id=?",reversal));UUID id=request(1,false);assertThat(c.effective()).isZero();approve(id);assertThat(residual()).isEqualTo(1);assertThat(c.effective()).isEqualTo(1);assertThat(r.remaining()).isEqualTo(1);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");assertThat(json.writeValueAsString(db.queryForMap("SELECT * FROM material_omitted_reversals WHERE id=?",reversal))).isEqualTo(original);assertThat(db.queryForObject("SELECT count(*) FROM cleaning_supply_receipts WHERE task_id=?",Integer.class,r.task)).isEqualTo(1);
        var m=db.queryForMap("SELECT * FROM stock_movements WHERE id=(SELECT movement_id FROM material_omitted_reinstatements WHERE id=?)",id);assertThat(m).containsEntry("kind","OMITTED_REINSTATEMENT").containsEntry("from_location_id",f.storeA).containsEntry("to_location_id",null);assertThat(db.queryForObject("SELECT sum(effective_quantity) FROM effective_consumption_movements WHERE property_id=?",BigDecimal.class,f.site)).isEqualByComparingTo("2");
    }
    @Test void fullAndCumulativeRestorationCannotExceedOriginalApprovedCorrection()throws Exception{
        corrected(false);approve(request(1,false));approve(request(1,false));assertThat(residual()).isZero();assertThat(c.effective()).isEqualTo(2);assertThat(r.remaining()).isZero();r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("7");
    }
    @Test void originalPriceAndBaseUnitAreRetainedWhenCatalogPriceChanges()throws Exception{
        corrected(false);db.update("UPDATE items SET reference_price=99 WHERE id=?",f.item);approve(request(1,false));var m=db.queryForMap("SELECT * FROM stock_movements WHERE property_id=? AND kind='OMITTED_REINSTATEMENT'",f.site);assertThat((BigDecimal)m.get("reference_unit_price")).isEqualByComparingTo("2");assertThat(m.get("entered_unit")).isEqualTo("瓶");assertThat((BigDecimal)m.get("conversion_factor")).isEqualByComparingTo("1");
    }
    @Test void laterZeroDifferenceCountBlocksDirectAndPreservesStockAndVersionWithExplicitLink()throws Exception{
        corrected(false);c.count(9);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());String before=balance();UUID id=request(1,true);approve(id);assertThat(balance()).isEqualTo(before);assertThat(c.effective()).isEqualTo(1);assertThat(r.remaining()).isEqualTo(1);assertThat(db.queryForObject("SELECT movement_id FROM material_omitted_reinstatements WHERE id=?",UUID.class,id)).isNull();
    }
    @Test void countAbsorbedCorrectionUsesOriginalPhysicalBoundaryBeforeItsOwnApproval()throws Exception{
        corrected(true);var source=f.manager.get(root()+"/source/"+reversal+"?linkCount=true",200).get("source");assertThat(Instant.parse(source.get("countBoundary").get("approvedAt").asText())).isBefore(db.queryForObject("SELECT decided_at FROM material_omitted_reversals WHERE id=?",java.sql.Timestamp.class,reversal).toInstant());String before=balance();r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());approve(request(1,true));assertThat(balance()).isEqualTo(before);assertThat(c.effective()).isEqualTo(1);
    }
    @Test void countAbsorbedOriginalPostingAndItsCorrectionNeverInventAStockDebit()throws Exception{
        // Use an explicitly count-absorbed original posting, then correct and restore it.
        CountedOmittedPostingIntegrationTest counted=new CountedOmittedPostingIntegrationTest();counted.db=db;counted.json=json;counted.encoder=encoder;counted.port=port;counted.fixture();c.r=counted.r;r=counted.r;c.f=counted.f;f=counted.f;counted.countId=counted.count(8);c.posting=counted.request();r.approve(c.posting);c.counter=counted.counter;c.countReviewer=counted.countReviewer;c.countReviewerId=counted.countReviewerId;
        c.reviewerId=f.user(f.tenant,"new-correction-owner","MANAGER",f.site);c.reviewer=f.login("new-correction-owner-"+f.suffix);ownerId=f.user(f.tenant,"new-restoration-owner","HQ",f.site);owner=f.login("new-restoration-owner-"+f.suffix);reversal=c.request(1,true);c.approve(reversal);String before=balance();approve(request(1,true));assertThat(balance()).isEqualTo(before);assertThat(c.effective()).isEqualTo(1);assertThat(r.remaining()).isEqualTo(1);
    }
    @Test void latestLinkedCountCanHaveZeroCurrentStockWithoutExtraDebit()throws Exception{
        corrected(false);c.count(0);String before=balance();approve(request(1,true));assertThat(balance()).isEqualTo(before);assertThat(c.effective()).isEqualTo(1);
    }
    @Test void originalFactPostingCorrectionApplicantAndCountActorsCannotDecide()throws Exception{
        corrected(true);UUID id=request(1,true);for(var session:List.of(f.manager,r.verifier,r.approver,c.reviewer,c.countReviewer)){UUID actor=session==f.manager?f.managerId:session==r.verifier?r.verifierId:session==r.approver?r.approverId:session==c.reviewer?c.reviewerId:c.countReviewerId;r.post(session,root()+"/"+id+"/approve",decision(),actor,409,UUID.randomUUID().toString());r.post(session,root()+"/"+id+"/reject",decision(),actor,409,UUID.randomUUID().toString());}approve(id);
    }
    @Test void originalCountParticipantRemainsExcludedAfterNewCountAndRolePromotion()throws Exception{
        corrected(true);UUID originalCounter=db.queryForObject("SELECT id FROM app_users WHERE username=?",UUID.class,"inventory-stock-"+f.suffix);db.update("UPDATE memberships SET role_code='MANAGER' WHERE user_id=? AND property_id=?",originalCounter,f.site);UUID id=request(1,true);r.post(c.counter,root()+"/"+id+"/approve",decision(),originalCounter,409,UUID.randomUUID().toString());approve(id);
    }
    @Test void explicitConfirmationWholeQuantityAndMatchingCountAreRequired()throws Exception{
        corrected(false);var b=body(1,false);b.put("confirmedOriginalPlacement",false);r.post(f.manager,root(),b,f.managerId,400,UUID.randomUUID().toString());b=body(1,false);b.put("quantity",1.5);r.post(f.manager,root(),b,f.managerId,400,UUID.randomUUID().toString());c.count(9);b=body(1,true);b.put("absorbedCountId",UUID.randomUUID());r.post(f.manager,root(),b,f.managerId,409,UUID.randomUUID().toString());UUID id=request(1,true);var d=new LinkedHashMap<>(decision());d.put("confirmedTreatment",false);r.post(owner,root()+"/"+id+"/approve",d,ownerId,400,UUID.randomUUID().toString());
    }
    @Test void newerCountAndOppositeStockChangesInvalidatePendingButPermitRejectResubmit()throws Exception{
        corrected(false);UUID id=request(1,false);c.count(9);r.post(owner,root()+"/"+id+"/approve",decision(),ownerId,409,UUID.randomUUID().toString());r.post(owner,root()+"/"+id+"/reject",decision(),ownerId,200,UUID.randomUUID().toString());id=request(1,true);c.count(9);r.post(owner,root()+"/"+id+"/approve",decision(),ownerId,409,UUID.randomUUID().toString());r.post(f.manager,root()+"/"+id+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());approve(request(1,true));
    }
    @Test void realSupplementConsumesShortageAndBlocksStaleOrExcessiveRestoration()throws Exception{
        corrected(false);UUID id=request(2,false);f.staff.post(f.supplies(r.task)+"/supplement",f.supplyReceipt(r.task,List.of(f.supplyLineBody(r.plan,1,0))),200);r.post(owner,root()+"/"+id+"/approve",decision(),ownerId,409,UUID.randomUUID().toString());r.post(owner,root()+"/"+id+"/reject",decision(),ownerId,200,UUID.randomUUID().toString());r.post(f.manager,root(),body(2,false),f.managerId,409,UUID.randomUUID().toString());approve(request(1,false));assertThat(r.remaining()).isZero();
    }
    @Test void currentStockInsufficiencyAndWrongScopeOrActorBlock()throws Exception{
        corrected(false);f.manager.post(f.path("/stock-movements"),f.moveBody("CONSUME",9,f.storeA,null),200);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());f.manager.get("/properties/"+f.site2+"/material-omitted-reinstatements/source/"+reversal,404);f.staff.get(root()+"?reversalId="+reversal,403);r.post(f.manager,root(),body(1,false),ownerId,409,UUID.randomUUID().toString());
    }
    @Test void pendingCorrectionAndRestorationMutuallyExcludeAtOriginalPosting()throws Exception{
        // Leave some original effective quantity for another correction request.
        reversal=c.request(1,false);c.approve(reversal);UUID id=request(1,false);r.post(f.manager,c.root(),c.body(1,false),f.managerId,409,UUID.randomUUID().toString());r.post(f.manager,root()+"/"+id+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());UUID other=c.request(1,false);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());r.post(f.manager,c.root()+"/"+other+"/cancel",c.decision(),f.managerId,200,UUID.randomUUID().toString());
    }
    @Test void requestAndApprovalReplayOnceAndReceiptIsPrivateNoStoreAndRevocable()throws Exception{
        corrected(false);var b=body(1,false);String key=UUID.randomUUID().toString();var result=r.post(f.manager,root(),b,f.managerId,200,key);assertThat(r.post(f.manager,root(),b,f.managerId,200,key)).isEqualTo(result);UUID id=UUID.fromString(result.get("id").asText());key=UUID.randomUUID().toString();var approved=r.post(owner,root()+"/"+id+"/approve",decision(),ownerId,200,key);assertThat(r.post(owner,root()+"/"+id+"/approve",decision(),ownerId,200,key)).isEqualTo(approved);var response=owner.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,ownerId);assertThat(response.statusCode()).isEqualTo(200);assertThat(response.headers().firstValue("Cache-Control").orElse("")).contains("no-store");assertThat(json.readTree(response.body()).get("result")).isEqualTo(approved);
        UUID otherId=f.user(f.tenant,"other-restore-owner","HQ",f.site);var other=f.login("other-restore-owner-"+f.suffix);response=other.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,otherId);assertThat(json.readTree(response.body()).get("state").asText()).isEqualTo("NOT_FOUND");db.update("UPDATE memberships SET enabled=false WHERE user_id=? AND property_id=?",ownerId,f.site);response=owner.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,ownerId);assertThat(response.statusCode()).isEqualTo(403);
    }
    @Test void concurrentApprovalsRestoreOnlyOnce()throws Exception{
        corrected(false);UUID id=request(1,false);var pool=Executors.newFixedThreadPool(2);try{String path=root()+"/"+id+"/approve",body=json.writeValueAsString(decision());var a=pool.submit(()->owner.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",ownerId).statusCode());var b=pool.submit(()->owner.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",ownerId).statusCode());assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);}finally{pool.shutdownNow();}assertThat(residual()).isEqualTo(1);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");
    }
    @Test void auditFailureRollsBackStockShortageAndOriginalKeyCanRetry()throws Exception{
        corrected(false);UUID id=request(1,false);String before=balance(),fn="restore_fault_"+UUID.randomUUID().toString().replace("-","");db.execute("CREATE FUNCTION "+fn+"() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.object_id='"+id+"'::uuid AND NEW.action='MATERIAL_OMITTED_REINSTATEMENT_APPROVED' THEN RAISE EXCEPTION 'restoration audit fault'; END IF; RETURN NEW; END $$");db.execute("CREATE TRIGGER "+fn+" BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION "+fn+"()");String key=UUID.randomUUID().toString();try{r.post(owner,root()+"/"+id+"/approve",decision(),ownerId,500,key);}finally{db.execute("DROP TRIGGER "+fn+" ON audit_events");db.execute("DROP FUNCTION "+fn+"()");}assertThat(balance()).isEqualTo(before);assertThat(residual()).isEqualTo(2);assertThat(r.remaining()).isEqualTo(2);r.post(owner,root()+"/"+id+"/approve",decision(),ownerId,200,key);
    }
    @Test void publicMovementApiAndDatabaseCannotForgeRestorationWithoutAtomicEvidence()throws Exception{
        corrected(false);f.manager.post(f.path("/stock-movements"),f.moveBody("OMITTED_REINSTATEMENT",1,f.storeA,null),400);assertThatThrownBy(()->db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,kind,quantity,reference_unit_price,note,actor_id) VALUES(?,?,?,?,?,'OMITTED_REINSTATEMENT',1,2,'forged',?)",UUID.randomUUID(),f.tenant,f.site,f.item,f.storeA,ownerId)).isInstanceOf(Exception.class);UUID id=request(1,false);assertThatThrownBy(()->db.update("UPDATE material_omitted_reinstatements SET status='APPROVED',version=1,decided_by=?,decided_at=now(),decision_note='no movement or audit',movement_id=? WHERE id=?",ownerId,UUID.randomUUID(),id)).isInstanceOf(Exception.class);
    }
    @Test void originalFactsNewHistoryAndCountsAreImmutableAndPaginationComplete()throws Exception{
        corrected(true);UUID id=request(1,true);approve(id);assertThatThrownBy(()->db.update("UPDATE material_omitted_reinstatements SET quantity=2 WHERE id=?",id)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("DELETE FROM material_omitted_reversals WHERE id=?",reversal)).isInstanceOf(Exception.class);for(int i=0;i<20;i++){UUID pending=request(1,true);r.post(f.manager,root()+"/"+pending+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());}var page=f.manager.get(root()+"?reversalId="+reversal+"&page=1",200);assertThat(page.get("total").asInt()).isEqualTo(21);assertThat(page.get("records").size()).isEqualTo(1);
    }
    @Test void pendingRestorationBlocksAcceptanceAndSnapshotRetainsBothSteps()throws Exception{
        corrected(false);UUID standard=db.queryForObject("SELECT self_template_id FROM cleaning_jobs WHERE task_id=?",UUID.class,r.task);f.supplyChecksReady(r.task,standard);UUID id=request(1,false);assertThat(f.manager.get(f.cleaningPath(r.task),200).get("acceptanceBlockers").toString()).contains("误纠正恢复");f.cleaningMove(f.manager,r.task,"ACCEPT",409);approve(id);f.cleaningMove(f.manager,r.task,"ACCEPT",200);var frozen=f.manager.get(f.cleaningPath(r.task),200).get("job").get("acceptance_snapshot");assertThat(frozen.get("omittedCorrectionReinstatements").get(0).get("id").asText()).isEqualTo(id.toString());assertThat(frozen.get("omittedPostings").get(0).get("effective_quantity").asInt()).isEqualTo(1);approve(request(1,false));assertThat(f.manager.get(f.cleaningPath(r.task),200).get("job").get("acceptance_snapshot").toString()).isEqualTo(frozen.toString());
    }
    @Test void pendingRestorationBlocksReceptionAndResolutionChangesSourceHash()throws Exception{
        corrected(false);UUID standard=db.queryForObject("SELECT self_template_id FROM cleaning_jobs WHERE task_id=?",UUID.class,r.task);f.supplyChecksReady(r.task,standard);f.cleaningMove(f.manager,r.task,"ACCEPT",200);String path=f.path("/cleaning-reception/"+r.task);var before=f.manager.get(path,200);UUID id=request(1,false);var pending=f.manager.get(path,200);assertThat(pending.get("source").get("pendingCorrections").asInt()).isEqualTo(1);r.post(f.manager,root()+"/"+id+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());var after=f.manager.get(path,200);assertThat(after.get("source").get("pendingCorrections").asInt()).isZero();assertThat(after.get("sourceSha256").asText()).isNotEqualTo(before.get("sourceSha256").asText());
    }
    @Test void subsequentOriginalCorrectionUsesRestoredEffectivePlacementAndReportShowsBothFacts()throws Exception{
        corrected(false);UUID id=request(1,false);approve(id);UUID second=c.request(1,false);c.approve(second);assertThat(c.effective()).isZero();assertThat(residual()).isEqualTo(1);var view=db.queryForMap("SELECT reversed_quantity,effective_quantity,corrections::text FROM effective_consumption_movements WHERE id=(SELECT movement_id FROM material_omitted_postings WHERE id=?)",c.posting);assertThat((BigDecimal)view.get("effective_quantity")).isEqualByComparingTo("0");assertThat(view.get("corrections").toString()).contains(id.toString()).contains(reversal.toString()).contains("effectiveQuantity");
    }
    @Test void inactiveCatalogAndCancelledOriginalTaskCannotRestorePlacement()throws Exception{
        corrected(false);db.update("UPDATE items SET enabled=false WHERE id=?",f.item);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());db.update("UPDATE items SET enabled=true WHERE id=?",f.item);db.update("UPDATE locations SET enabled=false WHERE id=?",f.storeA);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());db.update("UPDATE locations SET enabled=true WHERE id=?",f.storeA);db.update("UPDATE tasks SET status='CANCELLED' WHERE id=?",r.task);r.post(f.manager,root(),body(1,false),f.managerId,409,UUID.randomUUID().toString());assertThat(residual()).isEqualTo(2);
    }
    @Test void physicallyEarlierCountCannotAbsorbCorrectionCreditThatOccurredLater()throws Exception{
        corrected(false);UUID count=c.count(9);db.update("UPDATE stock_counts SET counted_at=material_omitted_reinstatement_boundary(?)-interval '1 minute' WHERE id=?",reversal,count);r.post(f.manager,root(),body(1,true),f.managerId,409,UUID.randomUUID().toString());assertThat(residual()).isEqualTo(2);
    }
    @Test void unapprovedOriginalCorrectionCannotBeRestoredAndStockChangeInvalidatesPending()throws Exception{
        UUID pending=c.request(2,false);f.manager.get(root()+"/source/"+pending,409);c.approve(pending);reversal=pending;UUID id=request(1,false);f.manager.post(f.path("/stock-movements"),f.moveBody("RECEIPT",1,null,f.storeA),200);r.post(owner,root()+"/"+id+"/approve",decision(),ownerId,409,UUID.randomUUID().toString());String before=balance();r.post(owner,root()+"/"+id+"/reject",decision(),ownerId,200,UUID.randomUUID().toString());assertThat(balance()).isEqualTo(before);assertThat(c.effective()).isZero();
    }

}
