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
class ReturnPostingIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    OperationsIntegrationTest f;OperationsIntegrationTest.Session clerk,verifier,approver;UUID verifierId,approverId,transfer,returned,caseId;
    @BeforeEach void fixture()throws Exception{f=new OperationsIntegrationTest();f.db=db;f.json=json;f.encoder=encoder;f.port=port;f.fixture();clerk=f.stockKeeper();verifierId=f.user(f.tenant,"verifier","HQ",f.site);verifier=f.login("verifier-"+f.suffix);approverId=f.user(f.tenant,"posting-owner","MANAGER",f.site);approver=f.login("posting-owner-"+f.suffix);}
    String root(){return f.path("/material-return-postings");}
    void returned(int amount)throws Exception{f.receipt(10);transfer=UUID.fromString(f.manager.post(f.path("/stock-movements"),f.moveBody("TRANSFER",5,f.storeA,f.storeB),200).get("id").asText());var b=new LinkedHashMap<>(f.moveBody("RETURN",amount,f.storeB,f.storeA));b.put("sourceMovementId",transfer);returned=UUID.fromString(f.manager.post(f.path("/stock-movements"),b,200).get("id").asText());}
    UUID verified(int quantity)throws Exception{var source=clerk.get(f.path("/material-correction-cases/source/RETURN_FACT/"+returned),200);UUID id=UUID.fromString(clerk.post(f.path("/material-correction-cases"),Map.of("kind","RETURN_FACT","sourceId",returned,"sourceSha256",source.get("sourceSha256").asText(),"quantity",quantity,"actualAt",Instant.now().minusSeconds(60).toString(),"reason","原退库登记多记","evidence","核对原退库实际未移动的数量","confirmedShadowOnly",true),200).get("id").asText());verifier.post(f.path("/material-correction-cases/"+id+"/verify"),Map.of("version",0,"note","独立确认原退库多记事实","mainLedgerReference","原酒店主账核对单A1"),200);return id;}
    Map<String,Object> requestBody(UUID c)throws Exception{var source=f.manager.get(root()+"/source/"+c,200);return new LinkedHashMap<>(Map.of("caseId",c,"sourceSha256",source.get("sourceSha256").asText(),"reason","按已核对事实冲回原退库多记，非新实物调拨","ledgerReference","酒店主账调整待处理单B1","confirmedInternalPosting",true));}
    JsonNode post(OperationsIntegrationTest.Session who,String path,Object body,UUID actor,int status,String key)throws Exception{var response=who.raw("POST",path,json.writeValueAsString(body),key,true,"application/json",actor);assertThat(response.statusCode()).as(response.body()).isEqualTo(status);return json.readTree(response.body());}
    UUID request(UUID c)throws Exception{return UUID.fromString(post(f.manager,root(),requestBody(c),f.managerId,200,UUID.randomUUID().toString()).get("id").asText());}
    Map<String,Object> decision(){return Map.of("version",0,"note","独立核对原路径、价格、库存和酒店主账处理凭单","confirmedOriginalPath",true);}
    void approve(UUID p)throws Exception{post(approver,root()+"/"+p+"/approve",decision(),approverId,200,UUID.randomUUID().toString());}
    @Test void verifiedReturnPostsReverseOriginalPathAndKeepsOriginalFactAndConsumptionUnchanged()throws Exception{
        returned(2);caseId=verified(1);UUID posting=request(caseId);String original=json.writeValueAsString(db.queryForMap("SELECT * FROM stock_movements WHERE id=?",returned));approve(posting);
        assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("6");assertThat(f.supplyBalance(f.item,f.storeB)).isEqualByComparingTo("4");assertThat(db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,returned)).isEqualByComparingTo("1");
        assertThat(json.writeValueAsString(db.queryForMap("SELECT * FROM stock_movements WHERE id=?",returned))).isEqualTo(original);assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=? AND kind='CONSUME'",Integer.class,f.site)).isZero();assertThat(db.queryForObject("SELECT status FROM material_correction_cases WHERE id=?",String.class,caseId)).isEqualTo("VERIFIED");
    }
    @Test void postingAndDecisionReplaySameKeyOnceAndReceiptReportsOriginalResult()throws Exception{
        returned(2);caseId=verified(1);var body=requestBody(caseId);String key=UUID.randomUUID().toString();var result=post(f.manager,root(),body,f.managerId,200,key);assertThat(post(f.manager,root(),body,f.managerId,200,key)).isEqualTo(result);UUID id=UUID.fromString(result.get("id").asText());key=UUID.randomUUID().toString();var first=post(approver,root()+"/"+id+"/approve",decision(),approverId,200,key);assertThat(post(approver,root()+"/"+id+"/approve",decision(),approverId,200,key)).isEqualTo(first);
        var receipt=approver.raw("GET",root()+"/"+id+"/commands/approve/"+key,null,null,false,null,approverId);assertThat(receipt.statusCode()).isEqualTo(200);assertThat(receipt.headers().firstValue("Cache-Control").orElse("")).contains("no-store");assertThat(json.readTree(receipt.body()).get("result")).isEqualTo(first);assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=? AND kind='RETURN_REVERSAL'",Integer.class,f.site)).isEqualTo(1);
    }
    @Test void sourceParticipantsAndPostingApplicantCannotApproveEvenAfterPromotion()throws Exception{
        returned(2);caseId=verified(1);UUID id=request(caseId);post(f.manager,root()+"/"+id+"/approve",decision(),f.managerId,409,UUID.randomUUID().toString());post(verifier,root()+"/"+id+"/approve",decision(),verifierId,409,UUID.randomUUID().toString());UUID clerkId=db.queryForObject("SELECT id FROM app_users WHERE username=?",UUID.class,"inventory-stock-"+f.suffix);db.update("UPDATE memberships SET role_code='MANAGER' WHERE user_id=? AND property_id=?",clerkId,f.site);post(clerk,root()+"/"+id+"/approve",decision(),clerkId,409,UUID.randomUUID().toString());approve(id);
    }
    @Test void postingRequiresCurrentStockRoleExpectedActorAndExplicitPostingConfirmation()throws Exception{
        returned(2);caseId=verified(1);var body=requestBody(caseId);body.put("confirmedInternalPosting",false);post(f.manager,root(),body,f.managerId,400,UUID.randomUUID().toString());body.put("confirmedInternalPosting",true);post(f.manager,root(),body,approverId,409,UUID.randomUUID().toString());f.staff.get(root(),403);f.outsider.get(root(),403);clerk.get(root()+"/source/"+caseId,403);post(clerk,root(),body,db.queryForObject("SELECT id FROM app_users WHERE username=?",UUID.class,"inventory-stock-"+f.suffix),403,UUID.randomUUID().toString());
    }
    @Test void postSourceFromAnotherPropertyAndUnverifiedOrOmittedFactAreRejected()throws Exception{
        returned(2);caseId=verified(1);f.manager.get("/properties/"+f.site2+"/material-return-postings/source/"+caseId,404);
        UUID task=f.supplyTask(false,2);f.supplyRecord(task,0,0);var source=f.staff.get(f.path("/material-correction-cases/source/OMITTED_PLACEMENT/"+f.supplyLine(task,f.item)),200);UUID omitted=UUID.fromString(f.staff.post(f.path("/material-correction-cases"),Map.of("kind","OMITTED_PLACEMENT","sourceId",f.supplyLine(task,f.item),"sourceSha256",source.get("sourceSha256").asText(),"quantity",1,"actualAt",Instant.now().minusSeconds(60).toString(),"reason","漏记","evidence","凭单","confirmedShadowOnly",true),200).get("id").asText());f.manager.get(root()+"/source/"+omitted,409);
    }
    void count(OperationsIntegrationTest.Session who,OperationsIntegrationTest.Session reviewer,UUID location,int quantity)throws Exception{UUID id=UUID.fromString(who.post(f.path("/stock-counts"),Map.of("itemId",f.item,"locationId",location),200).get("id").asText());who.post(f.path("/stock-counts/"+id+"/submit"),Map.of("version",0,"countedQuantity",quantity,"note","核对当前实盘基线"),200);reviewer.post(f.path("/stock-counts/"+id+"/approve"),Map.of("version",1,"note","独立核对实盘"),200);}
    @Test void eitherSideApprovedPhysicalCountPreventsDoubleAdjustmentIncludingZeroDifference()throws Exception{
        returned(2);caseId=verified(1);count(clerk,verifier,f.storeA,7);var body=requestBody(caseId);assertThat(f.manager.get(root()+"/source/"+caseId,200).get("source").get("countBlocked").asBoolean()).isTrue();post(f.manager,root(),body,f.managerId,409,UUID.randomUUID().toString());assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("7");
    }
    @Test void laterCountAfterRequestBlocksApprovalAndStillAllowsWithdrawal()throws Exception{
        returned(2);caseId=verified(1);UUID id=request(caseId);count(clerk,verifier,f.storeB,3);post(approver,root()+"/"+id+"/approve",decision(),approverId,409,UUID.randomUUID().toString());post(f.manager,root()+"/"+id+"/cancel",decision(),f.managerId,200,UUID.randomUUID().toString());assertThat(f.supplyBalance(f.item,f.storeB)).isEqualByComparingTo("3");
    }
    @Test void laterStockMovementInvalidatesPendingSourceAndInsufficientStockCannotGoNegative()throws Exception{
        returned(2);caseId=verified(1);UUID id=request(caseId);f.manager.post(f.path("/stock-movements"),f.moveBody("CONSUME",7,f.storeA,null),200);post(approver,root()+"/"+id+"/approve",decision(),approverId,409,UUID.randomUUID().toString());post(approver,root()+"/"+id+"/reject",decision(),approverId,200,UUID.randomUUID().toString());post(f.manager,root(),requestBody(caseId),f.managerId,409,UUID.randomUUID().toString());assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("0");
    }
    @Test void concurrentApprovalsPostExactlyOneAndCannotAlterFrozenHistory()throws Exception{
        returned(2);caseId=verified(1);UUID id=request(caseId);String route=root()+"/"+id+"/approve",body=json.writeValueAsString(decision());var pool=Executors.newFixedThreadPool(2);try{var a=pool.submit(()->approver.raw("POST",route,body,UUID.randomUUID().toString(),true,"application/json",approverId).statusCode());var b=pool.submit(()->approver.raw("POST",route,body,UUID.randomUUID().toString(),true,"application/json",approverId).statusCode());assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);}finally{pool.shutdownNow();}
        assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("6");assertThatThrownBy(()->db.update("UPDATE material_return_postings SET reason='changed' WHERE id=?",id)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("UPDATE stock_movements SET quantity=1 WHERE id=?",returned)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("DELETE FROM material_return_postings WHERE id=?",id)).isInstanceOf(Exception.class);
    }
    @Test void returnCorrectionUsesOriginalReferencePriceWhenCatalogPriceChanges()throws Exception{
        returned(2);caseId=verified(1);db.update("UPDATE items SET reference_price=99 WHERE id=?",f.item);UUID id=request(caseId);approve(id);assertThat(db.queryForObject("SELECT reference_unit_price FROM stock_movements WHERE property_id=? AND kind='RETURN_REVERSAL'",BigDecimal.class,f.site)).isEqualByComparingTo("2");
    }
    @Test void correctedTransferReturnCapacityCanBeReusedButNeverExceeded()throws Exception{
        returned(5);caseId=verified(2);approve(request(caseId));assertThat(db.queryForObject("SELECT stock_transfer_returned(?)",BigDecimal.class,transfer)).isEqualByComparingTo("3");var body=new LinkedHashMap<>(f.moveBody("RETURN",2,f.storeB,f.storeA));body.put("sourceMovementId",transfer);f.manager.post(f.path("/stock-movements"),body,200);body.put("quantity",1);f.manager.post(f.path("/stock-movements"),body,409);assertThat(db.queryForObject("SELECT stock_transfer_returned(?)",BigDecimal.class,transfer)).isEqualByComparingTo("5");
    }
    @Test void postingAuditFaultRollsBackBothBalancesAndOriginalKeyRetries()throws Exception{
        returned(2);caseId=verified(1);UUID id=request(caseId);String fn="return_post_fault_"+UUID.randomUUID().toString().replace("-","");db.execute("CREATE FUNCTION "+fn+"() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.object_id='"+id+"'::uuid AND NEW.action='MATERIAL_RETURN_POSTED' THEN RAISE EXCEPTION 'return posting audit fault'; END IF; RETURN NEW; END $$");db.execute("CREATE TRIGGER "+fn+" BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION "+fn+"()");String key=UUID.randomUUID().toString();try{post(approver,root()+"/"+id+"/approve",decision(),approverId,500,key);}finally{db.execute("DROP TRIGGER "+fn+" ON audit_events");db.execute("DROP FUNCTION "+fn+"()");}assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("7");assertThat(f.supplyBalance(f.item,f.storeB)).isEqualByComparingTo("3");post(approver,root()+"/"+id+"/approve",decision(),approverId,200,key);
    }
    @Test void duplicateCasePostingAndRevokedApproverCannotWriteOrReadReceipt()throws Exception{
        returned(2);caseId=verified(1);UUID id=request(caseId);post(f.manager,root(),requestBody(caseId),f.managerId,409,UUID.randomUUID().toString());db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,approverId);post(approver,root()+"/"+id+"/approve",decision(),approverId,403,UUID.randomUUID().toString());approver.get(root(),403);
    }
    @Test void partialCasesAccumulateWithoutExceedingOriginalReturn()throws Exception{
        returned(3);UUID a=verified(1);approve(request(a));UUID b=verified(2);approve(request(b));assertThat(db.queryForObject("SELECT stock_return_effective(?)",BigDecimal.class,returned)).isEqualByComparingTo("0");assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("5");assertThat(f.supplyBalance(f.item,f.storeB)).isEqualByComparingTo("5");
    }
    @Test void convertedOriginalReturnCorrectsBaseQuantityWithoutInventingPackagingUnits()throws Exception{
        f.receipt(10);transfer=UUID.fromString(f.manager.post(f.path("/stock-movements"),f.moveBody("TRANSFER",6,f.storeA,f.storeB),200).get("id").asText());UUID unit=UUID.fromString(f.manager.post(f.path("/item-units"),Map.of("itemId",f.item,"name","两瓶包装","factor",2,"note","合成包装换算"),200).get("id").asText());var body=new LinkedHashMap<>(f.moveBody("RETURN",1,f.storeB,f.storeA));body.put("sourceMovementId",transfer);body.put("unitId",unit);returned=UUID.fromString(f.manager.post(f.path("/stock-movements"),body,200).get("id").asText());caseId=verified(1);approve(request(caseId));var movement=db.queryForMap("SELECT quantity,entered_quantity,entered_unit,conversion_factor FROM stock_movements WHERE property_id=? AND kind='RETURN_REVERSAL'",f.site);assertThat((BigDecimal)movement.get("quantity")).isEqualByComparingTo("1");assertThat(movement.get("entered_unit")).isEqualTo("瓶");assertThat((BigDecimal)movement.get("conversion_factor")).isEqualByComparingTo("1");
    }
    @Test void databaseRejectsUnlinkedReturnReversalAndPublicMovementApiCannotBypassApproval()throws Exception{
        returned(2);var body=new LinkedHashMap<>(f.moveBody("RETURN_REVERSAL",1,f.storeA,f.storeB));body.put("sourceMovementId",returned);f.manager.post(f.path("/stock-movements"),body,400);
        assertThatThrownBy(()->db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,to_location_id,kind,quantity,reference_unit_price,note,actor_id,source_movement_id) VALUES(?,?,?,?,?,?,'RETURN_REVERSAL',1,2,'unlinked',?,?)",UUID.randomUUID(),f.tenant,f.site,f.item,f.storeA,f.storeB,approverId,returned)).isInstanceOf(Exception.class);
    }
}
