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
class SingleCountReturnPostingIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    CountedReturnPostingIntegrationTest c;ReturnPostingIntegrationTest r;OperationsIntegrationTest f;UUID count;
    @BeforeEach void fixture()throws Exception{c=new CountedReturnPostingIntegrationTest();c.db=db;c.json=json;c.encoder=encoder;c.port=port;c.fixture();r=c.r;f=c.f;}
    String root(){return r.root();}
    void counted(boolean debit,int amount)throws Exception{count=c.count(debit?f.storeA:f.storeB,amount);}
    Map<String,Object> body()throws Exception{
        var preview=f.manager.get(root()+"/source/"+c.fact+"?singleCount=true",200);var source=preview.get("source");
        return new LinkedHashMap<>(Map.of("caseId",c.fact,"sourceSha256",preview.get("sourceSha256").asText(),"reason","明确保留实盘端，仅补差未实盘端，原事实不覆盖","ledgerReference","单端主账核对单S1","confirmedInternalPosting",true,"confirmedCountsRebased",true,"singleCountId",source.get("singleCount").get("id").asText(),"singleCountSide",source.get("singleCountSide").asText()));
    }
    UUID request()throws Exception{return UUID.fromString(r.post(f.manager,root(),body(),f.managerId,200,UUID.randomUUID().toString()).get("id").asText());}
    Map<String,Object> balance(UUID location){return db.queryForMap("SELECT quantity,version FROM stock_balances WHERE item_id=? AND location_id=?",f.item,location);}
    @Test void receivingSideCountPreservesBalanceAndVersionWhileRestoringOnlySendingSide()throws Exception{
        counted(true,6);var before=balance(f.storeA);int creditVersion=(int)balance(f.storeB).get("version");UUID id=request();r.approve(id);
        assertThat(balance(f.storeA)).isEqualTo(before);assertThat(f.supplyBalance(f.item,f.storeB)).isEqualByComparingTo("4");assertThat(balance(f.storeB).get("version")).isEqualTo(creditVersion+1);
        var movement=db.queryForMap("SELECT * FROM stock_movements WHERE id=(SELECT movement_id FROM material_return_postings WHERE id=?)",id);assertThat(movement).containsEntry("kind","RETURN_REVERSAL_SINGLE").containsEntry("from_location_id",null).containsEntry("to_location_id",f.storeB).containsEntry("source_movement_id",r.returned);assertThat((BigDecimal)movement.get("reference_unit_price")).isEqualByComparingTo("2");assertThat(db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,r.returned)).isEqualByComparingTo("1");
    }
    @Test void sendingSideCountPreservesBalanceAndVersionWhileDebitingOnlyReceivingSide()throws Exception{
        counted(false,4);var before=balance(f.storeB);UUID id=request();r.approve(id);assertThat(balance(f.storeB)).isEqualTo(before);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("6");
        assertThat(db.queryForMap("SELECT from_location_id,to_location_id FROM stock_movements WHERE id=(SELECT movement_id FROM material_return_postings WHERE id=?)",id)).containsEntry("from_location_id",f.storeA).containsEntry("to_location_id",null);
    }
    @Test void zeroDifferenceAndZeroCurrentCountedStockStillDoNotRestoreCountedSide()throws Exception{
        counted(true,7);f.manager.post(f.path("/stock-movements"),f.moveBody("CONSUME",7,f.storeA,null),200);var before=balance(f.storeA);r.approve(request());assertThat(balance(f.storeA)).isEqualTo(before);assertThat(f.supplyBalance(f.item,f.storeB)).isEqualByComparingTo("4");
    }
    @Test void explicitSideCountAndAcknowledgementAreRequiredWithoutBroadeningLegacyLink()throws Exception{
        counted(true,6);var b=body();b.put("confirmedCountsRebased",false);r.post(f.manager,root(),b,f.managerId,400,UUID.randomUUID().toString());b=body();b.remove("singleCountSide");r.post(f.manager,root(),b,f.managerId,400,UUID.randomUUID().toString());b=body();b.put("singleCountSide","CREDIT");r.post(f.manager,root(),b,f.managerId,409,UUID.randomUUID().toString());b=body();b.put("singleCountId",UUID.randomUUID());r.post(f.manager,root(),b,f.managerId,409,UUID.randomUUID().toString());
        c.debit=count;c.credit=UUID.randomUUID();r.post(f.manager,root(),c.body(c.fact),f.managerId,409,UUID.randomUUID().toString());r.post(f.manager,root(),r.requestBody(c.fact),f.managerId,409,UUID.randomUUID().toString());f.manager.get(root()+"/source/"+c.fact+"?linkCounts=true&singleCount=true",400);
    }
    @Test void bothCountedEndpointsCannotUseSingleMode()throws Exception{counted(true,6);c.count(f.storeB,4);var b=body();r.post(f.manager,root(),b,f.managerId,409,UUID.randomUUID().toString());}
    @Test void noCountAndTooEarlyPhysicalCountCannotCreateMixedBaseline()throws Exception{
        assertThat(f.manager.get(root()+"/source/"+c.fact+"?singleCount=true",200).get("source").get("singleCountReady").asBoolean()).isFalse();
        UUID id=UUID.fromString(c.counter.post(f.path("/stock-counts"),Map.of("itemId",f.item,"locationId",f.storeA),200).get("id").asText());c.counter.post(f.path("/stock-counts/"+id+"/submit"),Map.of("version",0,"countedQuantity",6,"note","早期清点不吸收之后退库"),200);db.update("UPDATE stock_counts SET counted_at=(SELECT created_at-interval '1 minute' FROM stock_movements WHERE id=?) WHERE id=?",r.returned,id);c.countReviewer.post(f.path("/stock-counts/"+id+"/approve"),Map.of("version",1,"note","原清点已早于退库"),200);r.post(f.manager,root(),body(),f.managerId,409,UUID.randomUUID().toString());
    }
    @Test void countParticipantsCannotDecideAfterPromotionAndCurrentRolesAreRequired()throws Exception{
        counted(true,6);UUID id=request();db.update("UPDATE memberships SET role_code='MANAGER' WHERE property_id=? AND user_id=?",f.site,c.counterId);for(var who:List.of(c.counter,c.countReviewer)){UUID actor=who==c.counter?c.counterId:c.countReviewerId;for(String action:List.of("approve","reject"))r.post(who,root()+"/"+id+"/"+action,r.decision(),actor,409,UUID.randomUUID().toString());}
        db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,r.approverId);r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,403,UUID.randomUUID().toString());
    }
    @Test void newerSameBalanceCountInvalidatesPendingAndRetainsRejectedSnapshot()throws Exception{
        counted(true,6);UUID old=count,id=request();counted(true,6);r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,409,UUID.randomUUID().toString());r.post(r.approver,root()+"/"+id+"/reject",r.decision(),r.approverId,200,UUID.randomUUID().toString());r.approve(request());assertThat(db.queryForObject("SELECT single_count_id FROM material_return_postings WHERE id=?",UUID.class,id)).isEqualTo(old);
    }
    @Test void oppositeEndpointCountAfterRequestForcesResubmissionInTwoSidedMode()throws Exception{
        counted(true,6);UUID id=request();c.count(f.storeB,4);String before=c.balances();r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,409,UUID.randomUUID().toString());assertThat(c.balances()).isEqualTo(before);r.post(f.manager,root()+"/"+id+"/cancel",r.decision(),f.managerId,200,UUID.randomUUID().toString());
    }
    @Test void stockChangesAtEitherSideInvalidatePendingAndNegativeDebitIsBlocked()throws Exception{
        counted(false,4);UUID id=request();f.manager.post(f.path("/stock-movements"),f.moveBody("CONSUME",7,f.storeA,null),200);r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,409,UUID.randomUUID().toString());r.post(r.approver,root()+"/"+id+"/reject",r.decision(),r.approverId,200,UUID.randomUUID().toString());r.post(f.manager,root(),body(),f.managerId,409,UUID.randomUUID().toString());
    }
    @Test void originalRequestAndDecisionReplayOnceWithPrivateNoStoreReceipt()throws Exception{
        counted(true,6);var b=body();String key=UUID.randomUUID().toString();var requested=r.post(f.manager,root(),b,f.managerId,200,key);assertThat(r.post(f.manager,root(),b,f.managerId,200,key)).isEqualTo(requested);UUID id=UUID.fromString(requested.get("id").asText());key=UUID.randomUUID().toString();var result=r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,200,key);assertThat(r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,200,key)).isEqualTo(result);
        var receipt=r.approver.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,r.approverId);assertThat(receipt.statusCode()).isEqualTo(200);assertThat(receipt.headers().firstValue("Cache-Control").orElse("")).contains("no-store");assertThat(json.readTree(receipt.body()).get("result")).isEqualTo(result);assertThat(f.supplyBalance(f.item,f.storeB)).isEqualByComparingTo("4");
    }
    @Test void concurrentApprovalsCreateOneSingleEndpointMovement()throws Exception{
        counted(false,4);UUID id=request();var pool=Executors.newFixedThreadPool(2);try{String path=root()+"/"+id+"/approve",body=json.writeValueAsString(r.decision());var a=pool.submit(()->r.approver.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",r.approverId).statusCode());var b=pool.submit(()->r.approver.raw("POST",path,body,UUID.randomUUID().toString(),true,"application/json",r.approverId).statusCode());assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);}finally{pool.shutdownNow();}assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=? AND kind='RETURN_REVERSAL_SINGLE'",Integer.class,f.site)).isEqualTo(1);
    }
    @Test void auditFailureRollsBackStockAndKeyCanRetry()throws Exception{
        counted(true,6);UUID id=request();String before=c.balances(),fn="single_fault_"+UUID.randomUUID().toString().replace("-","");db.execute("CREATE FUNCTION "+fn+"() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.object_id='"+id+"'::uuid AND NEW.action='MATERIAL_RETURN_POSTED' THEN RAISE EXCEPTION 'single posting audit fault'; END IF; RETURN NEW; END $$");db.execute("CREATE TRIGGER "+fn+" BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION "+fn+"()");String key=UUID.randomUUID().toString();try{r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,500,key);}finally{db.execute("DROP TRIGGER "+fn+" ON audit_events");db.execute("DROP FUNCTION "+fn+"()");}assertThat(c.balances()).isEqualTo(before);r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,200,key);
    }
    @Test void linkedCountOriginalFactsAndPostedMovementCannotBeOverwritten()throws Exception{
        counted(true,6);UUID id=request();r.approve(id);assertThatThrownBy(()->db.update("UPDATE stock_counts SET count_note='changed' WHERE id=?",count)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("UPDATE material_return_postings SET single_count_side='CREDIT' WHERE id=?",id)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("DELETE FROM stock_movements WHERE id=(SELECT movement_id FROM material_return_postings WHERE id=?)",id)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("DELETE FROM stock_movements WHERE id=?",r.returned)).isInstanceOf(Exception.class);
    }
    @Test void publicApiAndDatabaseCannotInventUnlinkedSingleCorrection()throws Exception{
        counted(true,6);var b=new LinkedHashMap<>(f.moveBody("RETURN_REVERSAL_SINGLE",1,null,f.storeB));b.put("sourceMovementId",r.returned);f.manager.post(f.path("/stock-movements"),b,400);assertThatThrownBy(()->db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,to_location_id,kind,quantity,reference_unit_price,note,actor_id,source_movement_id) VALUES(?,?,?,?,?,'RETURN_REVERSAL_SINGLE',1,2,'forged',?,?)",UUID.randomUUID(),f.tenant,f.site,f.item,f.storeB,r.approverId,r.returned)).isInstanceOf(Exception.class);
        UUID id=request();assertThatThrownBy(()->db.update("UPDATE material_return_postings SET status='POSTED',version=1,decided_by=?,decided_at=now(),decision_note='no audit or movement' WHERE id=?",r.approverId,id)).isInstanceOf(Exception.class);
    }
    @Test void correctionReopensCapacityOnceAndRetainsOriginalPriceWithoutConsumption()throws Exception{
        counted(true,6);db.update("UPDATE items SET reference_price=99 WHERE id=?",f.item);r.approve(request());UUID second=r.verified(1);c.fact=second;r.approve(request());assertThat(db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,r.returned)).isEqualByComparingTo("0");var b=new LinkedHashMap<>(f.moveBody("RETURN",5,f.storeB,f.storeA));b.put("sourceMovementId",r.transfer);f.manager.post(f.path("/stock-movements"),b,200);b.put("quantity",1);f.manager.post(f.path("/stock-movements"),b,409);assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=? AND kind IN ('CONSUME','COUNTED_CONSUME')",Integer.class,f.site)).isZero();assertThat(db.queryForObject("SELECT min(reference_unit_price) FROM stock_movements WHERE property_id=? AND kind='RETURN_REVERSAL_SINGLE'",BigDecimal.class,f.site)).isEqualByComparingTo("2");
    }
    @Test void singlePreviewAndReceiptsRespectPropertyRoleActorAndOriginalRequestOwnership()throws Exception{
        counted(true,6);f.manager.get("/properties/"+f.site2+"/material-return-postings/source/"+c.fact+"?singleCount=true",404);f.staff.get(root()+"/source/"+c.fact+"?singleCount=true",403);r.post(f.manager,root(),body(),r.approverId,409,UUID.randomUUID().toString());UUID id=request();String key=UUID.randomUUID().toString();r.post(r.approver,root()+"/"+id+"/approve",r.decision(),r.approverId,200,key);
        UUID otherId=f.user(f.tenant,"other-single-reviewer","HQ",f.site);var other=f.login("other-single-reviewer-"+f.suffix);var receipt=other.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,otherId);assertThat(receipt.statusCode()).isEqualTo(200);assertThat(json.readTree(receipt.body()).get("state").asText()).isEqualTo("NOT_FOUND");
        db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,r.approverId);receipt=r.approver.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,r.approverId);assertThat(receipt.statusCode()).isEqualTo(403);
    }

}
