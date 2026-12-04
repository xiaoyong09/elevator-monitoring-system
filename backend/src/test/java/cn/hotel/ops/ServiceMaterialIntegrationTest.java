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
class ServiceMaterialIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    OperationsIntegrationTest f;
    @BeforeEach void fixture()throws Exception{f=new OperationsIntegrationTest();f.db=db;f.json=json;f.encoder=encoder;f.port=port;f.fixture();}
    String exception(UUID task){return f.cleaningPath(task)+"/service-exceptions";}
    Map<String,Object> report(UUID task,String kind)throws Exception{return new LinkedHashMap<>(Map.of("version",f.cleaningVersion(task),"kind",kind,"reason","现场勿扰或明确拒绝，不伪记完成","sourceReference","前台联系凭单A1","followupAt",Instant.now().plusSeconds(3600).toString(),"escalationAt",Instant.now().plusSeconds(7200).toString(),"responsibleId",f.supervisorId,"escalationId",f.managerId));}
    String commands(UUID task,String action,String key){return f.supplies(task)+"/commands/"+action+"/"+key;}
    JsonNode command(OperationsIntegrationTest.Session actor,UUID task,String action,String key,UUID expected,boolean cancel,int status)throws Exception{
        var r=actor.raw(cancel?"POST":"GET",commands(task,action,key)+(cancel?"/cancel":""),null,null,cancel,null,expected);assertThat(r.statusCode()).as(r.body()).isEqualTo(status);if(status==200)assertThat(r.headers().firstValue("Cache-Control").orElse("")).contains("no-store");return json.readTree(r.body());
    }
    Map<String,Object> initial(UUID task,int placed,int missing)throws Exception{return f.supplyReceipt(task,List.of(f.supplyLineBody(f.supplyLine(task,f.item),placed,missing)));}
    @Test void supplyInitialReceiptAndReplayDeductExactlyOnce()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,3);String key=UUID.randomUUID().toString();var body=initial(task,1,2);
        assertThat(command(f.staff,task,"initial",key,f.staffId,false,200).get("state").asText()).isEqualTo("NOT_FOUND");
        var first=f.staff.post(f.supplies(task)+"/initial",body,key,200);assertThat(command(f.staff,task,"initial",key,f.staffId,false,200).get("result")).isEqualTo(first);
        assertThat(f.staff.post(f.supplies(task)+"/initial",body,key,200)).isEqualTo(first);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("9");
        assertThat(db.queryForObject("SELECT count(*) FROM cleaning_supply_receipts WHERE task_id=?",Integer.class,task)).isEqualTo(1);
    }
    @Test void supplySupplementReceiptRetainsOriginalResultAndExactStockDeduction()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,3);f.supplyRecord(task,1,2);String key=UUID.randomUUID().toString();var body=initial(task,1,0);
        var first=f.staff.post(f.supplies(task)+"/supplement",body,key,200);assertThat(command(f.staff,task,"supplement",key,f.staffId,false,200).get("result")).isEqualTo(first);f.staff.post(f.supplies(task)+"/supplement",body,key,200);
        assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");assertThat(f.supplyState(task).get("items").get(0).get("outstanding_quantity").asInt()).isEqualTo(1);
    }
    @Test void stoppingUnsentSupplyRejectsLateDeliveryAndKeepsStockAndShortage()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,3);String key=UUID.randomUUID().toString();var body=initial(task,2,1);
        assertThat(command(f.staff,task,"initial",key,f.staffId,true,200).get("state").asText()).isEqualTo("CANCELLED");
        assertThat(f.staff.post(f.supplies(task)+"/initial",body,key,409).get("code").asText()).isEqualTo("COMMAND_CANCELLED");assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("10");
        assertThat(f.supplyState(task).get("hasInitial").asBoolean()).isFalse();
    }
    @Test void stoppingCommittedSupplyReturnsExistingReceiptWithoutReversingStock()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,2);String key=UUID.randomUUID().toString();var first=f.staff.post(f.supplies(task)+"/initial",initial(task,2,0),key,200);
        assertThat(command(f.staff,task,"initial",key,f.staffId,true,200).get("result")).isEqualTo(first);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");
    }
    @Test void supplyRecoveryRechecksActorResponsibilityRoleAndTenant()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,2);String key=UUID.randomUUID().toString();var body=initial(task,1,1);
        assertThat(f.staff.raw("POST",f.supplies(task)+"/initial",json.writeValueAsString(body),key,true,"application/json",f.managerId).statusCode()).isEqualTo(409);
        f.staff.post(f.supplies(task)+"/initial",body,key,200);command(f.staff,task,"initial",key,f.managerId,false,409);command(f.manager,task,"initial",key,f.managerId,false,403);command(f.outsider,task,"initial",key,f.outsiderId,false,403);
        db.update("UPDATE tasks SET assignee_id=? WHERE id=?",f.supervisorId,task);command(f.staff,task,"initial",key,f.staffId,false,404);f.staff.post(f.supplies(task)+"/initial",body,key,404);
    }
    @Test void supplyCancelRacesSubmissionWithOneAuthoritativeStockResult()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,2);String key=UUID.randomUUID().toString(),body=json.writeValueAsString(initial(task,2,0));var gate=new CountDownLatch(1);var pool=Executors.newFixedThreadPool(2);
        try{var a=pool.submit(()->{gate.await();return f.staff.raw("POST",f.supplies(task)+"/initial",body,key,true,"application/json",f.staffId);});var b=pool.submit(()->{gate.await();return f.staff.raw("POST",commands(task,"initial",key)+"/cancel",null,null,true,null,f.staffId);});gate.countDown();var submitted=a.get(20,TimeUnit.SECONDS);var cancelled=b.get(20,TimeUnit.SECONDS);assertThat(cancelled.statusCode()).as(cancelled.body()).isEqualTo(200);String state=json.readTree(cancelled.body()).get("state").asText();assertThat(submitted.statusCode()).isEqualTo("COMMITTED".equals(state)?200:409);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("COMMITTED".equals(state)?"8":"10");}finally{pool.shutdownNow();}
    }
    @Test void closedSupplyDelegateRecoversReceiptWithoutGainingTaskOrPhotoAccess()throws Exception{
        f.receipt(10);f.materialIssueToStaff(5);UUID task=f.materialClosedShortage();var next=f.materialNextWorker();UUID nextId=f.materialNextId();
        UUID cart=f.materialPropose(f.staff,f.materialBody("CART_TRANSFER",f.storeB,null,null,nextId,List.of()));f.materialAccept(next,cart);
        UUID delegation=f.materialPropose(f.manager,f.materialBody("SUPPLY_TRANSFER",f.storeB,null,task,nextId,List.of()));f.materialAccept(next,delegation);
        var body=initial(task,1,0);String key=UUID.randomUUID().toString();var result=next.post(f.supplies(task)+"/supplement",body,key,200);
        assertThat(command(next,task,"supplement",key,nextId,false,200).get("result")).isEqualTo(result);next.get(f.path("/tasks/"+task),404);next.get(f.cleaningPath(task),404);command(f.staff,task,"supplement",key,f.staffId,false,403);
    }
    @Test void countLinkedAuditFailureRollsBackNetCorrectionAndOriginalKeyCanRetry()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,2);f.supplyRecord(task,2,0);countAfter(task,9);UUID line=f.placementLine(task,"INITIAL"),c=UUID.fromString(f.staff.post(f.placementReversals(task),linked(task,line,1),200).get("id").asText());var reviewer=independent();String function="linked_audit_"+UUID.randomUUID().toString().replace("-","");
        db.execute("CREATE FUNCTION "+function+"() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.object_id='"+c+"'::uuid AND NEW.action='SUPPLY_PLACEMENT_REVERSAL_APPROVED' THEN RAISE EXCEPTION 'linked correction audit fault'; END IF; RETURN NEW; END $$");db.execute("CREATE TRIGGER "+function+" BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION "+function+"()");
        String key=UUID.randomUUID().toString(),route=f.placementReversals(task)+"/"+c+"/approve";var body=Map.of("version",0,"note","独立关联核对");try{reviewer.post(route,body,key,500);}finally{db.execute("DROP TRIGGER "+function+" ON audit_events");db.execute("DROP FUNCTION "+function+"()");}
        assertThat(f.supplyState(task).get("items").get(0).get("placed_quantity").asInt()).isEqualTo(2);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("9");reviewer.post(route,body,key,200);assertThat(f.supplyState(task).get("items").get(0).get("placed_quantity").asInt()).isEqualTo(1);
    }
    @Test void doNotDisturbPausesAndBlocksStartResumeInspectionAndSupplyWithoutInventingCompletion()throws Exception{
        f.receipt(10);UUID standard=f.cleaningTemplate(),task=f.cleaningConfigured(standard);f.supplyApprove(task,f.storeA,List.of(f.supplyApprovedItem(f.item,2,false)));f.cleaningStart(task);
        var body=report(task,"DO_NOT_DISTURB");String key=UUID.randomUUID().toString();var result=f.staff.post(exception(task),body,key,200);assertThat(f.staff.post(exception(task),body,key,200)).isEqualTo(result);
        assertThat(f.manager.get(f.path("/tasks/"+task),200).get("status").asText()).isEqualTo("WAITING");f.cleaningMove(f.staff,task,"RESUME",409);f.staff.post(f.cleaningPath(task)+"/start",Map.of("version",f.cleaningVersion(task)),409);
        f.staff.post(f.path("/inspections"),f.cleaningCheck(task,standard,"SELF",true),409);f.staff.post(f.supplies(task)+"/initial",initial(task,2,0),409);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("10");
        assertThat(db.queryForObject("SELECT count(*) FROM inspections WHERE property_id=?",Integer.class,f.site)).isZero();assertThat(f.manager.get(f.path("/cleaning-service-exceptions"),200).get("total").asInt()).isEqualTo(1);
    }
    @Test void declinedServiceResolutionRequiresManagerPermissionAndFreshRound()throws Exception{
        UUID standard=f.cleaningTemplate(),task=f.cleaningConfigured(standard);f.cleaningStart(task);f.staff.post(f.path("/inspections"),f.cleaningCheck(task,standard,"SELF",true),200);UUID id=UUID.fromString(f.staff.post(exception(task),report(task,"SERVICE_DECLINED"),200).get("id").asText());
        String route=exception(task)+"/"+id+"/resolve";var resolution=Map.of("version",0,"note","前台重新联系住客，确认可按酒店规则重新服务","confirmedContactAllowed",true);
        f.staff.post(route,resolution,403);f.manager.post(route,Map.of("version",0,"note","到期不能擅自进入","confirmedContactAllowed",false),400);f.manager.post(route,resolution,200);
        var job=f.manager.get(f.cleaningPath(task),200).get("job");assertThat(job.get("round_number").asInt()).isEqualTo(2);assertThat(job.get("started_at").isNull()).isTrue();f.cleaningMove(f.staff,task,"RESUME",200);f.cleaningMove(f.staff,task,"SUBMIT",409);f.cleaningStart(task);
        f.staff.post(f.path("/inspections"),f.cleaningCheck(task,standard,"SELF",true),200);assertThat(db.queryForObject("SELECT count(*) FROM inspections WHERE cleaning_task_id=?",Integer.class,task)).isEqualTo(2);
    }
    @Test void serviceContactsExposeOnlyCurrentLocalManagementForVisibleCleaningTask()throws Exception{
        UUID task=f.cleaningConfigured(f.cleaningTemplate());var contacts=f.staff.get(exception(task)+"/contacts",200).get("people");assertThat(contacts.size()).isEqualTo(2);for(var p:contacts)assertThat(p.get("role_code").asText()).isIn("MANAGER","SUPERVISOR","HQ");f.outsider.get(exception(task)+"/contacts",403);
        db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,f.supervisorId);assertThat(f.staff.get(exception(task)+"/contacts",200).get("people").size()).isEqualTo(1);
    }
    @Test void serviceExceptionRejectsMissingReasonsInvalidPeopleAndInvalidDeadlines()throws Exception{
        UUID task=f.cleaningConfigured(f.cleaningTemplate());for(String field:List.of("reason","sourceReference")){var b=report(task,"DO_NOT_DISTURB");b.put(field,"");f.staff.post(exception(task),b,400);}
        var b=report(task,"DO_NOT_DISTURB");b.put("followupAt",Instant.now().minusSeconds(1));f.staff.post(exception(task),b,400);
        b=report(task,"DO_NOT_DISTURB");b.put("followupAt",Instant.now().plusSeconds(90000));f.staff.post(exception(task),b,400);
        b=report(task,"DO_NOT_DISTURB");b.put("responsibleId",f.staffId);f.staff.post(exception(task),b,400);
        b=report(task,"UNKNOWN");f.staff.post(exception(task),b,400);
    }
    @Test void serviceExceptionExpiryOnlyEscalatesQueueAndNeverUnlocksRoom()throws Exception{
        UUID task=f.cleaningConfigured(f.cleaningTemplate());var b=report(task,"DO_NOT_DISTURB");b.put("followupAt",Instant.now().plusSeconds(2));b.put("escalationAt",Instant.now().plusMillis(2300));f.staff.post(exception(task),b,200);Thread.sleep(2400);
        var row=f.manager.get(f.path("/cleaning-service-exceptions"),200).get("records").get(0);assertThat(row.get("followup_due").asBoolean()).isTrue();assertThat(row.get("escalation_due").asBoolean()).isTrue();assertThat(row.get("status").asText()).isEqualTo("OPEN");f.cleaningMove(f.staff,task,"RESUME",409);
    }
    @Test void serviceExceptionHistoryIsImmutableAndCancellationDoesNotEraseRoomBlocker()throws Exception{
        UUID task=f.cleaningConfigured(f.cleaningTemplate());UUID id=UUID.fromString(f.staff.post(exception(task),report(task,"SERVICE_DECLINED"),200).get("id").asText());
        assertThatThrownBy(()->db.update("UPDATE cleaning_service_exceptions SET reason='changed' WHERE id=?",id)).isInstanceOf(Exception.class);assertThatThrownBy(()->db.update("DELETE FROM cleaning_service_exceptions WHERE id=?",id)).isInstanceOf(Exception.class);
        f.cleaningMove(f.manager,task,"CANCEL",200);UUID next=f.cleaningConfigured(f.cleaningTemplate());f.staff.post(f.cleaningPath(next)+"/start",Map.of("version",f.cleaningVersion(next)),409);f.outsider.get(exception(task),403);
    }
    @Test void databaseRejectsClosingRoomWithOpenServiceException()throws Exception{
        UUID task=f.cleaningConfigured(f.cleaningTemplate());f.staff.post(exception(task),report(task,"DO_NOT_DISTURB"),200);assertThatThrownBy(()->db.update("UPDATE tasks SET status='CLOSED' WHERE id=?",task)).isInstanceOf(Exception.class);
    }
    OperationsIntegrationTest.Session independent()throws Exception{f.user(f.tenant,"independent","HQ",f.site);return f.login("independent-"+f.suffix);}
    UUID countAfter(UUID task,int quantity)throws Exception{var clerk=f.stockKeeper();UUID count=UUID.fromString(clerk.post(f.path("/stock-counts"),Map.of("itemId",f.item,"locationId",f.storeA),200).get("id").asText());clerk.post(f.path("/stock-counts/"+count+"/submit"),Map.of("version",0,"countedQuantity",quantity,"note","独立实盘原库位，账面按真实余量重定"),200);f.manager.post(f.path("/stock-counts/"+count+"/approve"),Map.of("version",1,"note","现场独立核对实盘"),200);return count;}
    Map<String,Object> linked(UUID task,UUID line,int quantity)throws Exception{var source=f.staff.get(f.placementReversals(task)+"/source/"+line+"?linkCount=true",200);var b=new LinkedHashMap<String,Object>(Map.of("receiptLineId",line,"sourceSha256",source.get("sourceSha256").asText(),"quantity",quantity,"restoreMissing",0,"reason","原补物多记，实物未发出","evidence","核对原凭单与最新实盘，已重定的库存不再恢复","confirmedNotIssued",true));b.put("absorbedCountId",source.get("source").get("countBoundary").get("id").asText());return b;}
    @Test void countLinkedReversalCorrectsConsumptionWithoutCreditingCountedStock()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,3);f.supplyRecord(task,3,0);UUID count=countAfter(task,9),line=f.placementLine(task,"INITIAL");var original=f.supplyBalance(f.item,f.storeA);String frozen=db.queryForObject("SELECT count_note FROM stock_counts WHERE id=?",String.class,count);
        UUID c=UUID.fromString(f.staff.post(f.placementReversals(task),linked(task,line,2),200).get("id").asText());f.manager.post(f.placementReversals(task)+"/"+c+"/approve",Map.of("version",0,"note","原盘点批准人不得自审"),409);
        var reviewer=independent();assertThat(f.manager.get(f.path("/supply-corrections/PLACEMENT/"+c),200).get("canApprove").asBoolean()).isFalse();
        assertThat(f.manager.get(f.path("/supply-corrections?participation=TO_REVIEW"),200).get("total").asInt()).isZero();var detail=reviewer.get(f.path("/supply-corrections/PLACEMENT/"+c),200);assertThat(detail.get("readiness").asText()).isEqualTo("READY");assertThat(detail.get("canApprove").asBoolean()).isTrue();f.placementApprove(reviewer,task,c);
        assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo(original);assertThat(f.supplyState(task).get("items").get(0).get("placed_quantity").asInt()).isEqualTo(1);assertThat(db.queryForObject("SELECT absorbed_quantity FROM cleaning_supply_placement_reversals WHERE id=?",Integer.class,c)).isEqualTo(2);
        assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=? AND kind='SUPPLY_REVERSAL'",Integer.class,f.site)).isZero();assertThat(db.queryForObject("SELECT count_note FROM stock_counts WHERE id=?",String.class,count)).isEqualTo(frozen);
    }
    @Test void zeroDifferencePhysicalCountStillPreventsDoubleStockCredit()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,2);f.supplyRecord(task,2,0);countAfter(task,8);UUID line=f.placementLine(task,"INITIAL"),c=UUID.fromString(f.staff.post(f.placementReversals(task),linked(task,line,1),200).get("id").asText());f.placementApprove(independent(),task,c);assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("8");
    }
    @Test void countedReversalRequiresExplicitLatestCountAndSourceChangesRejectOldApproval()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,2);f.supplyRecord(task,2,0);UUID count=countAfter(task,9),line=f.placementLine(task,"INITIAL");var b=linked(task,line,1);b.remove("absorbedCountId");f.staff.post(f.placementReversals(task),b,409);
        b=linked(task,line,1);b.put("absorbedCountId",UUID.randomUUID());f.staff.post(f.placementReversals(task),b,409);
        UUID c=UUID.fromString(f.staff.post(f.placementReversals(task),linked(task,line,1),200).get("id").asText());
        var other=f.manager;UUID newer=UUID.fromString(other.post(f.path("/stock-counts"),Map.of("itemId",f.item,"locationId",f.storeA),200).get("id").asText());other.post(f.path("/stock-counts/"+newer+"/submit"),Map.of("version",0,"countedQuantity",9,"note","下一次独立实盘"),200);var reviewer=independent();reviewer.post(f.path("/stock-counts/"+newer+"/approve"),Map.of("version",1,"note","独立核对新盘点"),200);
        reviewer.post(f.placementReversals(task)+"/"+c+"/approve",Map.of("version",0,"note","旧关联失效"),409);assertThat(count).isNotEqualTo(newer);
    }
    @Test void countLinkedReversalIsImmutableAndConcurrentApprovalsCorrectOnce()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,3);f.supplyRecord(task,3,0);countAfter(task,10);UUID line=f.placementLine(task,"INITIAL"),c=UUID.fromString(f.staff.post(f.placementReversals(task),linked(task,line,1),200).get("id").asText());var reviewer=independent();var pool=Executors.newFixedThreadPool(2);String route=f.placementReversals(task)+"/"+c+"/approve",body=json.writeValueAsString(Map.of("version",0,"note","独立关联核实"));
        try{var a=pool.submit(()->reviewer.raw("POST",route,body,UUID.randomUUID().toString(),true,"application/json").statusCode());var b=pool.submit(()->reviewer.raw("POST",route,body,UUID.randomUUID().toString(),true,"application/json").statusCode());assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);}finally{pool.shutdownNow();}
        assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("10");assertThatThrownBy(()->db.update("UPDATE cleaning_supply_placement_reversals SET absorbed_quantity=0 WHERE id=?",c)).isInstanceOf(Exception.class);
    }
    String cases(){return f.path("/material-correction-cases");}
    Map<String,Object> caseBody(OperationsIntegrationTest.Session actor,String kind,UUID source,int quantity)throws Exception{var snapshot=actor.get(cases()+"/source/"+kind+"/"+source,200);return new LinkedHashMap<>(Map.of("kind",kind,"sourceId",source,"sourceSha256",snapshot.get("sourceSha256").asText(),"quantity",quantity,"actualAt",Instant.now().minusSeconds(60).toString(),"reason","原物资凭单与实际事实不一致","evidence","现场清点及酒店主账凭单待关联","confirmedShadowOnly",true));}
    Map<String,Object> caseDecision(){return Map.of("version",0,"note","独立核对事实，仅作为酒店现有主账待处理依据","mainLedgerReference","酒店原主账核对单A-01");}
    @Test void omittedPlacementShadowCaseSeparatesActualAndRecordedTimeAndDoesNotPostStock()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,3);f.supplyRecord(task,1,0);UUID plan=f.supplyLine(task,f.item);var body=caseBody(f.staff,"OMITTED_PLACEMENT",plan,1);UUID id=UUID.fromString(f.staff.post(cases(),body,200).get("id").asText());
        var result=f.manager.post(cases()+"/"+id+"/verify",caseDecision(),200);assertThat(result.get("stockPosted").asBoolean()).isFalse();assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo("9");assertThat(f.supplyState(task).get("items").get(0).get("placed_quantity").asInt()).isEqualTo(1);
        assertThat(db.queryForObject("SELECT actual_at<requested_at FROM material_correction_cases WHERE id=?",Boolean.class,id)).isTrue();assertThatThrownBy(()->db.update("UPDATE material_correction_cases SET quantity=2 WHERE id=?",id)).isInstanceOf(Exception.class);
    }
    @Test void shadowCaseRequiresExplicitConfirmationMainLedgerReferenceAndIndependentReviewer()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,3);f.supplyRecord(task,1,0);var body=caseBody(f.staff,"OMITTED_PLACEMENT",f.supplyLine(task,f.item),1);body.put("confirmedShadowOnly",false);f.staff.post(cases(),body,400);body.put("confirmedShadowOnly",true);UUID id=UUID.fromString(f.staff.post(cases(),body,200).get("id").asText());
        db.update("UPDATE memberships SET role_code='MANAGER' WHERE property_id=? AND user_id=?",f.site,f.staffId);f.staff.post(cases()+"/"+id+"/verify",caseDecision(),409);f.manager.post(cases()+"/"+id+"/verify",Map.of("version",0,"note","缺少酒店主账核对编号"),400);f.manager.post(cases()+"/"+id+"/verify",caseDecision(),200);
    }
    UUID returnMovement()throws Exception{f.receipt(10);UUID transfer=UUID.fromString(f.manager.post(f.path("/stock-movements"),f.moveBody("TRANSFER",5,f.storeA,f.storeB),200).get("id").asText());var body=new LinkedHashMap<>(f.moveBody("RETURN",2,f.storeB,f.storeA));body.put("sourceMovementId",transfer);return UUID.fromString(f.manager.post(f.path("/stock-movements"),body,200).get("id").asText());}
    @Test void originalReturnFactCorrectionIsShadowOnlyAndCumulativeQuantityIsBounded()throws Exception{
        UUID original=returnMovement();var clerk=f.stockKeeper();var before=f.supplyBalance(f.item,f.storeA);UUID id=UUID.fromString(clerk.post(cases(),caseBody(clerk,"RETURN_FACT",original,1),200).get("id").asText());f.manager.post(cases()+"/"+id+"/verify",caseDecision(),409);independent().post(cases()+"/"+id+"/verify",caseDecision(),200);
        assertThat(f.supplyBalance(f.item,f.storeA)).isEqualByComparingTo(before);assertThat(db.queryForObject("SELECT quantity FROM stock_movements WHERE id=?",BigDecimal.class,original)).isEqualByComparingTo("2");clerk.post(cases(),caseBody(clerk,"RETURN_FACT",original,2),400);
    }
    @Test void shadowCaseSourceChangeRejectsVerificationAndOtherAccountsCannotReadPrivateCases()throws Exception{
        f.receipt(10);UUID task=f.supplyTask(false,3);f.supplyRecord(task,1,1);UUID id=UUID.fromString(f.staff.post(cases(),caseBody(f.staff,"OMITTED_PLACEMENT",f.supplyLine(task,f.item),1),200).get("id").asText());
        f.staff.post(f.supplies(task)+"/supplement",initial(task,1,0),200);f.manager.post(cases()+"/"+id+"/verify",caseDecision(),409);assertThat(f.supervisor.get(cases(),200).get("total").asInt()).isZero();f.outsider.get(cases(),403);
        db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,f.staffId);f.staff.get(cases(),403);
    }
}
