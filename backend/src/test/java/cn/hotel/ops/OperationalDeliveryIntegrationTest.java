package cn.hotel.ops;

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
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import static org.assertj.core.api.Assertions.*;

@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT)
class OperationalDeliveryIntegrationTest {
    @DynamicPropertySource static void isolated(DynamicPropertyRegistry r){OperationsIntegrationTest.isolatedDatabase(r);}
    @Autowired JdbcTemplate db;@Autowired ObjectMapper json;@Autowired PasswordEncoder encoder;@LocalServerPort int port;
    OperationsIntegrationTest f;
    @BeforeEach void fixture()throws Exception{
        // Compose the existing HTTP fixtures without inheriting and rerunning their 1038 tests.
        f=new OperationsIntegrationTest();f.db=db;f.json=json;f.encoder=encoder;f.port=port;f.fixture();
    }
    String reception(){return f.path("/cleaning-reception");}
    UUID closed()throws Exception{UUID task=f.cleaningReady(f.cleaningTemplate());f.cleaningMove(f.manager,task,"ACCEPT",200);return task;}
    void grant(UUID user)throws Exception{f.manager.post(reception()+"/permissions/"+user,Map.of("enabled",true,"note","指定本店接收职责"),200);}
    Map<String,Object> decision(OperationsIntegrationTest.Session actor,UUID task,String action)throws Exception{
        var view=actor.get(reception()+"/"+task,200);var body=new LinkedHashMap<String,Object>();body.put("sourceSha256",view.get("sourceSha256").asText());body.put("previousId",view.get("latest").isNull()?null:view.get("latest").get("id").asText());body.put("decision",action);body.put("sourceReference","前台本次人工交接单及当前来源时间");body.put("note","核对本房当前现场、原清洁及阻断，差异单独跟进");body.put("confirmedCurrentSource",true);return body;
    }
    @Test void receptionRecordsNamedReceiverAndFrozenSourceWithoutChangingTaskOrInventory()throws Exception{
        UUID task=closed();grant(f.managerId);int version=f.cleaningVersion(task);long stock=db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=?",Long.class,f.site);
        var body=decision(f.manager,task,"RECEIVED");var receipt=f.manager.post(reception()+"/"+task,body,200);var view=f.manager.get(reception()+"/"+task,200);
        assertThat(view.get("state").asText()).isEqualTo("RECEIVED");assertThat(view.get("latest").get("received_by").asText()).isEqualTo(f.managerId.toString());assertThat(view.get("records").get(0).get("source_snapshot").get("round").asInt()).isEqualTo(1);
        assertThat(f.cleaningVersion(task)).isEqualTo(version);assertThat(db.queryForObject("SELECT count(*) FROM stock_movements WHERE property_id=?",Long.class,f.site)).isEqualTo(stock);
        assertThat(db.queryForObject("SELECT count(*) FROM audit_events WHERE object_id=? AND action='CLEANING_RECEPTION_RECORDED'",Integer.class,UUID.fromString(receipt.get("id").asText()))).isEqualTo(1);
    }
    @Test void receptionRequiresExplicitAuthorizationAndRejectsSameWorker()throws Exception{
        UUID task=closed();f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),403);grant(f.staffId);
        var view=f.staff.get(reception()+"/"+task,200);assertThat(view.get("canRecord").asBoolean()).isFalse();f.staff.post(reception()+"/"+task,decision(f.staff,task,"RECEIVED"),409);
        f.supervisor.get(reception(),200);f.supervisor.get(reception()+"/permissions",403);
    }
    @Test void receptionNarrowReceiverDoesNotGainOriginalTaskPhotoOrStockAccess()throws Exception{
        UUID task=closed(),desk=f.user(f.tenant,"desk","STAFF",f.site);grant(desk);var actor=f.login("desk-"+f.suffix);
        var view=actor.get(reception()+"/"+task,200);assertThat(view.get("canOpenTask").asBoolean()).isFalse();assertThat(view.toString()).doesNotContain("self_template_snapshot","storage_key","reference_price");
        actor.get(f.path("/tasks/"+task),404);actor.get(f.path("/tasks/"+task+"/evidence"),404);actor.get(f.path("/stock-movements"),403);actor.post(reception()+"/"+task,decision(actor,task,"RECEIVED"),200);
    }
    @Test void receptionNewCriticalFindingRequiresRecheckEvenAfterItIsResolved()throws Exception{
        UUID task=closed();grant(f.managerId);f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),200);
        var original=f.manager.get(reception()+"/"+task,200);var issueBody=new LinkedHashMap<>(f.taskBody("SAFETY"));issueBody.put("priority","CRITICAL");UUID issue=UUID.fromString(f.manager.post(f.path("/tasks"),issueBody,200).get("id").asText());
        var view=f.manager.get(reception()+"/"+task,200);assertThat(view.get("state").asText()).isEqualTo("NEEDS_RECHECK");assertThat(view.get("canReceive").asBoolean()).isFalse();f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),409);
        db.update("UPDATE findings SET status='RESOLVED' WHERE task_id=?",issue);
        view=f.manager.get(reception()+"/"+task,200);assertThat(view.get("state").asText()).isEqualTo("NEEDS_RECHECK");assertThat(view.get("canReceive").asBoolean()).isTrue();assertThat(view.get("latest")).isEqualTo(original.get("latest"));
        f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),200);assertThat(f.manager.get(reception()+"/"+task,200).get("total").asInt()).isEqualTo(2);
    }
    @Test void receptionDifferenceRetainsOriginalFactsAndCanLaterReceive()throws Exception{
        UUID task=closed();grant(f.managerId);f.manager.post(reception()+"/"+task,decision(f.manager,task,"DIFFERENCE"),200);assertThat(f.manager.get(reception()+"/"+task,200).get("state").asText()).isEqualTo("DIFFERENCE");
        f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),200);var view=f.manager.get(reception()+"/"+task,200);assertThat(view.get("total").asInt()).isEqualTo(2);assertThat(view.get("records").get(1).get("decision").asText()).isEqualTo("DIFFERENCE");
    }
    @Test void receptionStaleSourceAndConcurrentDecisionsAreRejected()throws Exception{
        UUID task=closed();grant(f.managerId);var body=decision(f.manager,task,"RECEIVED");var other=f.login(f.managerName);CountDownLatch gate=new CountDownLatch(1);
        try(var executor=Executors.newVirtualThreadPerTaskExecutor()){
            var a=executor.submit(()->{gate.await();return f.manager.raw("POST",reception()+"/"+task,json.writeValueAsString(body),UUID.randomUUID().toString(),true,"application/json").statusCode();});
            var b=executor.submit(()->{gate.await();return other.raw("POST",reception()+"/"+task,json.writeValueAsString(body),UUID.randomUUID().toString(),true,"application/json").statusCode();});gate.countDown();assertThat(List.of(a.get(20,TimeUnit.SECONDS),b.get(20,TimeUnit.SECONDS))).containsExactlyInAnyOrder(200,409);
        }
        assertThat(db.queryForObject("SELECT count(*) FROM cleaning_receptions WHERE task_id=?",Integer.class,task)).isEqualTo(1);
    }
    @Test void receptionReplayIsOnceOnlyAndRevocationBlocksReplay()throws Exception{
        UUID task=closed();grant(f.managerId);String key=UUID.randomUUID().toString();var body=decision(f.manager,task,"RECEIVED");var first=f.manager.post(reception()+"/"+task,body,key,200);assertThat(f.manager.post(reception()+"/"+task,body,key,200)).isEqualTo(first);
        var changed=new LinkedHashMap<>(body);changed.put("note","不同内容");f.manager.post(reception()+"/"+task,changed,key,409);
        f.manager.post(reception()+"/permissions/"+f.managerId,Map.of("version",0,"enabled",false,"note","本班接收职责停止"),200);f.manager.post(reception()+"/"+task,body,key,403);
    }
    @Test void receptionNewCleaningSupersedesHistoricalReceptionAndOldSource()throws Exception{
        UUID standard=f.cleaningTemplate(),task=f.cleaningReady(standard);f.cleaningMove(f.manager,task,"ACCEPT",200);grant(f.managerId);var body=decision(f.manager,task,"RECEIVED");f.manager.post(reception()+"/"+task,body,200);
        f.cleaningConfigured(standard);assertThat(f.manager.get(reception()+"/"+task,200).get("state").asText()).isEqualTo("NEEDS_RECHECK");assertThat(f.manager.get(reception(),200).get("total").asInt()).isZero();f.manager.post(reception()+"/"+task,body,409);
    }
    @Test void receptionPendingCleaningDisabledRoomAndOutOfServiceEquipmentBlock()throws Exception{
        UUID task=closed();grant(f.managerId);UUID asset=UUID.randomUUID();db.update("INSERT INTO assets(id,tenant_id,property_id,location_id,name,code,status) VALUES(?,?,?,?,?,?,'OUT_OF_SERVICE')",asset,f.tenant,f.site,f.room,"停用设备",asset.toString());
        assertThat(f.manager.get(reception()+"/"+task,200).get("canReceive").asBoolean()).isFalse();f.manager.post(reception()+"/"+task,decision(f.manager,task,"DIFFERENCE"),200);
        db.update("UPDATE assets SET status='ACTIVE',version=version+1 WHERE id=?",asset);db.update("UPDATE locations SET enabled=false,version=version+1 WHERE id=?",f.room);assertThat(f.manager.get(reception()+"/"+task,200).get("canReceive").asBoolean()).isFalse();
    }
    @Test void receptionPermissionBoundsExpiryIsolationAndCsrfApply()throws Exception{
        UUID task=closed();f.outsider.get(reception(),403);f.staff.get(reception(),403);f.manager.get(f.path("/cleaning-reception/permissions"),200);
        f.manager.post(reception()+"/permissions/"+f.staffId,Map.of("enabled",true,"validUntil",Instant.now().minusSeconds(1).toString(),"note","expired"),400);
        f.manager.post(reception()+"/permissions/"+f.outsiderId,Map.of("enabled",true,"note","foreign"),404);
        grant(f.managerId);var expiredBody=decision(f.manager,task,"RECEIVED");db.update("UPDATE cleaning_reception_permissions SET valid_until=now()-interval '1 second' WHERE user_id=?",f.managerId);f.manager.post(reception()+"/"+task,expiredBody,403);
        assertThat(f.manager.raw("POST",reception()+"/permissions/"+f.staffId,"{}",UUID.randomUUID().toString(),false,"application/json").statusCode()).isEqualTo(403);
    }
    @Test void receptionRejectsMissingConfirmationUnclosedTaskAndBadPaging()throws Exception{
        UUID task=closed();grant(f.managerId);var body=decision(f.manager,task,"RECEIVED");body.put("confirmedCurrentSource",false);f.manager.post(reception()+"/"+task,body,400);body.put("decision","FAKE");f.manager.post(reception()+"/"+task,body,400);
        f.manager.get(reception()+"?page=-1",400);f.manager.get(reception()+"/"+task+"?page=10001",400);f.manager.get(reception()+"?search="+"x".repeat(101),400);
        UUID other=f.create(f.manager,"CLEANING");f.manager.post(reception()+"/"+other,body,400);
    }
    @Test void receptionHistoryIsImmutableAndReadOnlyRequestsDoNotAddAudit()throws Exception{
        UUID task=closed();grant(f.managerId);f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),200);long audit=db.queryForObject("SELECT count(*) FROM audit_events WHERE property_id=?",Long.class,f.site);
        f.manager.get(reception(),200);f.manager.get(reception()+"/"+task,200);assertThat(db.queryForObject("SELECT count(*) FROM audit_events WHERE property_id=?",Long.class,f.site)).isEqualTo(audit);
        assertThatThrownBy(()->db.update("UPDATE cleaning_receptions SET note='rewrite' WHERE task_id=?",task)).isInstanceOf(org.springframework.dao.DataAccessException.class);
        assertThatThrownBy(()->db.update("DELETE FROM cleaning_receptions WHERE task_id=?",task)).isInstanceOf(org.springframework.dao.DataAccessException.class);
    }

    @Test void inspectionSupportsNotCheckableAndNotApplicableWithReasonsButNeverTreatsThemAsPass()throws Exception{
        var body=f.inspection(List.of(Map.of("key","passage","outcome","NOT_CHECKABLE","passed",false,"reason","房间正在维修，现场无法进入","note",""),Map.of("key","water","outcome","NOT_APPLICABLE","passed",false,"reason","该区域没有此设施","note","")));
        var submitted=f.staff.post(f.path("/inspections"),body,200);UUID id=UUID.fromString(submitted.get("id").asText());
        assertThat(submitted.get("defectTasks").size()).isZero();assertThat(f.manager.post(f.path("/inspections/"+id+"/review"),Map.of("note","不能把例外当作合格"),409).get("code").asText()).isEqualTo("CONFLICT");
        var row=f.manager.get(f.path("/inspection-records?status=REVIEW"),200);assertThat(row.get("records").get(0).get("results").get(0).get("outcome").asText()).isEqualTo("NOT_CHECKABLE");
    }
    @Test void inspectionExceptionReasonsAreMandatoryAndOutcomeCannotContradictPassed()throws Exception{
        var missing=f.inspection(List.of(Map.of("key","passage","outcome","NOT_CHECKABLE","passed",false,"reason","","note",""),Map.of("key","water","passed",true,"note","")));
        f.staff.post(f.path("/inspections"),missing,400);
        var contradiction=f.inspection(List.of(Map.of("key","passage","outcome","NOT_APPLICABLE","passed",true,"reason","无此设施","note",""),Map.of("key","water","passed",true,"note","")));
        f.staff.post(f.path("/inspections"),contradiction,400);
    }
    @Test void cleaningExceptionsCannotReviewOrAcceptAndReworkRequiresFreshChecks()throws Exception{
        UUID standard=f.cleaningTemplate(),task=f.cleaningConfigured(standard);f.cleaningStart(task);
        var body=new LinkedHashMap<>(f.cleaningCheck(task,standard,"SELF",true));
        body.put("results",List.of(Map.of("key","surface","outcome","NOT_CHECKABLE","reason","维修封闭无法进入","passed",false)));
        var check=f.staff.post(f.path("/inspections"),body,200);UUID id=UUID.fromString(check.get("id").asText());
        f.manager.post(f.path("/inspections/"+id+"/review"),Map.of("note","不得将未查记为通过"),409);
        assertThatThrownBy(()->db.update("UPDATE inspections SET status='ACCEPTED' WHERE id=?",id)).isInstanceOf(org.springframework.dao.DataAccessException.class);
        f.cleaningMove(f.staff,task,"SUBMIT",200);f.cleaningMove(f.manager,task,"ACCEPT",409);f.cleaningMove(f.manager,task,"REJECT",200);
        var state=f.manager.get(f.cleaningPath(task),200);assertThat(state.get("job").get("round_number").asInt()).isEqualTo(2);
        assertThat(state.get("checks").get(0).get("results").get(0).get("outcome").asText()).isEqualTo("NOT_CHECKABLE");
        f.cleaningMove(f.staff,task,"SUBMIT",409);f.cleaningStart(task);
        var recheck=f.staff.post(f.path("/inspections"),f.cleaningCheck(task,standard,"SELF",true),200);
        f.supervisor.post(f.path("/inspections/"+recheck.get("id").asText()+"/review"),Map.of("note","维修结束后本轮重新检查"),200);
        f.cleaningMove(f.staff,task,"SUBMIT",200);
        var spot=f.supervisor.post(f.path("/inspections"),f.cleaningCheck(task,standard,"SPOT",true),200);
        f.manager.post(f.path("/inspections/"+spot.get("id").asText()+"/review"),Map.of("note","独立核对新轮抽检"),200);f.cleaningMove(f.manager,task,"ACCEPT",200);
        assertThat(f.manager.get(f.cleaningPath(task),200).get("job").get("acceptance_snapshot").get("checks").toString()).doesNotContain("NOT_CHECKABLE");
    }
    @Test void inspectionRequiresExplicitOutcomeOrLegacyBooleanAndRejectsUnknownOutcome()throws Exception{
        for(Map<String,Object> item:List.<Map<String,Object>>of(Map.of("key","passage","note",""),Map.of("key","passage","outcome","SKIP","reason","理由"),Map.of("key","passage","outcome","PASS","passed",false))){
            f.staff.post(f.path("/inspections"),f.inspection(List.of(item,Map.of("key","water","passed",true,"note",""))),400);
        }
        var source=new LinkedHashMap<>(f.inspection(f.results(true)));String key=UUID.randomUUID().toString();
        var first=f.staff.post(f.path("/inspections"),source,key,200);assertThat(f.staff.post(f.path("/inspections"),source,key,200)).isEqualTo(first);
    }
    @Test void inspectionExceptionsAllowMissingPhotosButStillBlockPhotoBasedAcceptance()throws Exception{
        UUID standard=f.cleaningPhotoTemplate(),task=f.cleaningConfigured(standard);f.cleaningStart(task);
        var body=new LinkedHashMap<>(f.cleaningCheck(task,standard,"SELF",true));body.put("results",List.of(Map.of("key","surface","outcome","NOT_APPLICABLE","reason","现场该结构与模板不符，待管理者核对","passed",false)));
        var result=f.staff.post(f.path("/inspections"),body,200);assertThat(result.get("defectTasks").isEmpty()).isTrue();
        f.manager.post(f.path("/inspections/"+result.get("id").asText()+"/review"),Map.of("note","不能免除原标准"),409);
    }
    @Test void plannedPatrolCannotUseInspectionExceptionsAsCoverage()throws Exception{
        UUID plan=f.patrolApproved();
        var body=new LinkedHashMap<>(f.patrolInspection(plan,f.room,true));
        body.put("results",List.of(Map.of("key","passage","outcome","NOT_CHECKABLE","reason","无法进入","passed",false),Map.of("key","water","passed",true,"note","")));
        f.supervisor.post(f.path("/inspections"),body,400);
        assertThat(f.patrolDetail(plan).get("counts").get("inspected").asInt()).isZero();
    }

    String actionReceipt(UUID task,String kind,String key){return f.path("/tasks/"+task+"/action-commands/"+kind+"/"+key);}
    String inspectionCommand(String key){return f.path("/inspection-commands/"+key);}
    String reviewCommand(UUID id,String key){return f.path("/inspections/"+id+"/review-commands/"+key);}
    JsonNode inspectionCommand(OperationsIntegrationTest.Session actor,String path,UUID expected,boolean cancel,int status)throws Exception{
        var response=actor.raw(cancel?"POST":"GET",path+(cancel?"/cancel":""),null,null,cancel,null,expected);
        assertThat(response.statusCode()).as(response.body()).isEqualTo(status);
        if(status==200)assertThat(response.headers().firstValue("Cache-Control").orElse("")).contains("no-store");
        return json.readTree(response.body());
    }
    @Test void inspectionSubmitReceiptRetainsOriginalResultAndOnlyOriginalActorCanQuery()throws Exception{
        String key=UUID.randomUUID().toString();var body=f.inspection(f.results(true));
        assertThat(inspectionCommand(f.staff,inspectionCommand(key),f.staffId,false,200).get("state").asText()).isEqualTo("NOT_FOUND");
        var result=f.staff.post(f.path("/inspections"),body,key,200);UUID id=UUID.fromString(result.get("id").asText());
        f.manager.post(f.path("/inspections/"+id+"/review"),Map.of("note","独立现场核对"),200);
        assertThat(inspectionCommand(f.staff,inspectionCommand(key),f.staffId,false,200).get("result")).isEqualTo(result);
        assertThat(inspectionCommand(f.manager,inspectionCommand(key),f.managerId,false,200).get("state").asText()).isEqualTo("NOT_FOUND");
        assertThat(f.staff.post(f.path("/inspections"),body,key,200)).isEqualTo(result);
        assertThat(db.queryForObject("SELECT count(*) FROM audit_events WHERE object_id=? AND action='INSPECTION_SUBMITTED'",Integer.class,id)).isEqualTo(1);
        inspectionCommand(f.staff,inspectionCommand(key),f.managerId,false,409);inspectionCommand(f.outsider,inspectionCommand(key),f.outsiderId,false,403);
    }
    @Test void inspectionReviewReceiptRechecksManagerRoleAndOriginalActor()throws Exception{
        UUID id=UUID.fromString(f.staff.post(f.path("/inspections"),f.inspection(f.results(true)),200).get("id").asText());String key=UUID.randomUUID().toString();
        var result=f.manager.post(f.path("/inspections/"+id+"/review"),Map.of("note","独立复核现场证据"),key,200);
        assertThat(inspectionCommand(f.manager,reviewCommand(id,key),f.managerId,false,200).get("result")).isEqualTo(result);
        assertThat(inspectionCommand(f.supervisor,reviewCommand(id,key),f.supervisorId,false,200).get("state").asText()).isEqualTo("NOT_FOUND");
        inspectionCommand(f.staff,reviewCommand(id,key),f.staffId,false,403);
        db.update("UPDATE memberships SET role_code='STAFF' WHERE property_id=? AND user_id=?",f.site,f.managerId);
        inspectionCommand(f.manager,reviewCommand(id,key),f.managerId,false,403);
    }
    @Test void cancellingUnsentInspectionPreventsLateSubmitAndPreservesNoInventedFacts()throws Exception{
        String key=UUID.randomUUID().toString();
        assertThat(inspectionCommand(f.staff,inspectionCommand(key),f.staffId,true,200).get("state").asText()).isEqualTo("CANCELLED");
        assertThat(inspectionCommand(f.staff,inspectionCommand(key),f.staffId,true,200).get("changed").asBoolean()).isFalse();
        assertThat(f.staff.post(f.path("/inspections"),f.inspection(f.results(false)),key,409).get("code").asText()).isEqualTo("COMMAND_CANCELLED");
        assertThat(inspectionCommand(f.staff,inspectionCommand(key),f.staffId,false,200).get("state").asText()).isEqualTo("CANCELLED");
        assertThat(db.queryForObject("SELECT count(*) FROM inspections WHERE property_id=?",Integer.class,f.site)).isZero();
        assertThat(db.queryForObject("SELECT count(*) FROM findings WHERE property_id=?",Integer.class,f.site)).isZero();
    }
    @Test void cancellingCommittedInspectionReturnsOriginalResultWithoutUndoingIt()throws Exception{
        String key=UUID.randomUUID().toString();var result=f.staff.post(f.path("/inspections"),f.inspection(f.results(true)),key,200);
        assertThat(inspectionCommand(f.staff,inspectionCommand(key),f.staffId,true,200).get("result")).isEqualTo(result);
        assertThat(db.queryForObject("SELECT count(*) FROM inspections WHERE property_id=?",Integer.class,f.site)).isEqualTo(1);
    }
    @Test void cancelledReviewCannotBeExecutedByLateRequestButAnotherFreshReviewIsAllowed()throws Exception{
        UUID id=UUID.fromString(f.staff.post(f.path("/inspections"),f.inspection(f.results(true)),200).get("id").asText());String key=UUID.randomUUID().toString();var body=Map.of("note","独立复核");
        inspectionCommand(f.manager,reviewCommand(id,key),f.managerId,true,200);
        assertThat(f.manager.post(f.path("/inspections/"+id+"/review"),body,key,409).get("code").asText()).isEqualTo("COMMAND_CANCELLED");
        assertThat(db.queryForObject("SELECT status FROM inspections WHERE id=?",String.class,id)).isEqualTo("REVIEW");
        var result=f.manager.post(f.path("/inspections/"+id+"/review"),body,200);
        assertThat(inspectionCommand(f.manager,reviewCommand(id,key),f.managerId,false,200).get("state").asText()).isEqualTo("CANCELLED");
        assertThat(result.get("status").asText()).isEqualTo("ACCEPTED");
    }
    @Test void inspectionCancellationAndConcurrentSubmitHaveOneAuthoritativeOutcome()throws Exception{
        String key=UUID.randomUUID().toString(),body=json.writeValueAsString(f.inspection(f.results(true)));var gate=new CountDownLatch(1);var executor=Executors.newFixedThreadPool(2);
        try{
            var submitted=executor.submit(()->{gate.await();return f.staff.raw("POST",f.path("/inspections"),body,key,true,"application/json",f.staffId);});
            var cancelled=executor.submit(()->{gate.await();return f.staff.raw("POST",inspectionCommand(key)+"/cancel",null,null,true,null,f.staffId);});gate.countDown();
            var submit=submitted.get(20,TimeUnit.SECONDS);var cancel=cancelled.get(20,TimeUnit.SECONDS);assertThat(cancel.statusCode()).as(cancel.body()).isEqualTo(200);
            var outcome=json.readTree(cancel.body());int count=db.queryForObject("SELECT count(*) FROM inspections WHERE property_id=?",Integer.class,f.site);
            if("COMMITTED".equals(outcome.get("state").asText())){assertThat(submit.statusCode()).isEqualTo(200);assertThat(count).isEqualTo(1);assertThat(outcome.get("result")).isEqualTo(json.readTree(submit.body()));}
            else{assertThat(outcome.get("state").asText()).isEqualTo("CANCELLED");assertThat(submit.statusCode()).isEqualTo(409);assertThat(count).isZero();}
        }finally{executor.shutdownNow();}
    }
    @Test void inspectionReceiptsDenyRevokedMembershipAndReassignedCleaningTask()throws Exception{
        UUID standard=f.cleaningTemplate(),task=f.cleaningConfigured(standard);f.staff.post(f.cleaningPath(task)+"/start",Map.of("version",f.cleaningVersion(task)),200);String key=UUID.randomUUID().toString();
        var body=f.cleaningCheck(task,standard,"SELF",true);f.staff.post(f.path("/inspections"),body,key,200);
        inspectionCommand(f.staff,inspectionCommand(key),f.staffId,false,200);
        db.update("UPDATE tasks SET assignee_id=? WHERE id=?",f.supervisorId,task);inspectionCommand(f.staff,inspectionCommand(key),f.staffId,false,404);f.staff.post(f.path("/inspections"),body,key,404);
        db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,f.staffId);inspectionCommand(f.staff,inspectionCommand(key),f.staffId,false,403);
    }
    @Test void inspectionExpectedActorMismatchPreventsSubmissionReviewAndCancellation()throws Exception{
        String key=UUID.randomUUID().toString();
        assertThat(f.staff.raw("POST",f.path("/inspections"),json.writeValueAsString(f.inspection(f.results(true))),key,true,"application/json",f.managerId).statusCode()).isEqualTo(409);
        inspectionCommand(f.staff,inspectionCommand(key),f.managerId,true,409);
        assertThat(db.queryForObject("SELECT count(*) FROM inspections WHERE property_id=?",Integer.class,f.site)).isZero();
        UUID id=UUID.fromString(f.staff.post(f.path("/inspections"),f.inspection(f.results(true)),200).get("id").asText());
        assertThat(f.manager.raw("POST",f.path("/inspections/"+id+"/review"),json.writeValueAsString(Map.of("note","账号已经变化")),key,true,"application/json",f.staffId).statusCode()).isEqualTo(409);
        assertThat(db.queryForObject("SELECT status FROM inspections WHERE id=?",String.class,id)).isEqualTo("REVIEW");
    }
    @Test void inspectionCommandEndpointsValidateKeysHeadersAndCrossPropertyTargets()throws Exception{
        inspectionCommand(f.staff,inspectionCommand("bad"),f.staffId,false,400);f.staff.get(inspectionCommand(UUID.randomUUID().toString()),400);
        inspectionCommand(f.manager,reviewCommand(UUID.randomUUID(),UUID.randomUUID().toString()),f.managerId,false,404);
        String key=UUID.randomUUID().toString();db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,f.staffId);inspectionCommand(f.staff,inspectionCommand(key),f.staffId,true,403);
    }
    JsonNode actionReceipt(OperationsIntegrationTest.Session actor,UUID task,String kind,String key,UUID expected,int status)throws Exception{
        var response=actor.raw("GET",actionReceipt(task,kind,key),null,null,false,null,expected);
        assertThat(response.statusCode()).as(response.body()).isEqualTo(status);
        if(status==200)assertThat(response.headers().firstValue("Cache-Control").orElse("")).contains("no-store");
        return json.readTree(response.body());
    }
    @Test void taskActionReceiptFindsOriginalTransitionOnlyForOriginalActor()throws Exception{
        UUID task=f.create(f.staff,"SERVICE");String key=UUID.randomUUID().toString();
        assertThat(actionReceipt(f.staff,task,"TRANSITION",key,f.staffId,200).get("state").asText()).isEqualTo("NOT_FOUND");
        var body=Map.of("version",0,"action","CLAIM","note","现场实际接单");var original=f.staff.post(f.path("/tasks/"+task+"/transitions"),body,key,200);
        assertThat(actionReceipt(f.staff,task,"TRANSITION",key,f.staffId,200).get("result")).isEqualTo(original);
        assertThat(actionReceipt(f.manager,task,"TRANSITION",key,f.managerId,200).get("state").asText()).isEqualTo("NOT_FOUND");
        assertThat(f.staff.post(f.path("/tasks/"+task+"/transitions"),body,key,200)).isEqualTo(original);
        assertThat(db.queryForObject("SELECT count(*) FROM task_events WHERE task_id=? AND action='CLAIM'",Integer.class,task)).isEqualTo(1);
        actionReceipt(f.staff,task,"TRANSITION",key,f.managerId,409);actionReceipt(f.outsider,task,"TRANSITION",key,f.outsiderId,403);
    }
    @Test void cleaningStartReceiptSurvivesCurrentVersionChangesAndRejectsLostTaskScope()throws Exception{
        UUID task=f.cleaningConfigured(f.cleaningTemplate());String key=UUID.randomUUID().toString();var body=Map.of("version",f.cleaningVersion(task));
        var original=f.staff.post(f.cleaningPath(task)+"/start",body,key,200);
        assertThat(actionReceipt(f.staff,task,"CLEANING_START",key,f.staffId,200).get("result")).isEqualTo(original);
        assertThat(f.staff.post(f.cleaningPath(task)+"/start",body,key,200)).isEqualTo(original);
        db.update("UPDATE tasks SET assignee_id=? WHERE id=?",f.supervisorId,task);actionReceipt(f.staff,task,"CLEANING_START",key,f.staffId,404);
        db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,f.staffId);actionReceipt(f.staff,task,"CLEANING_START",key,f.staffId,403);
    }
    @Test void taskActionCommandsValidateKindsKeysAndExpectedActorBeforeWriting()throws Exception{
        UUID task=f.create(f.staff,"SERVICE");actionReceipt(f.staff,task,"BAD",UUID.randomUUID().toString(),f.staffId,400);actionReceipt(f.staff,task,"TRANSITION","bad",f.staffId,400);actionReceipt(f.staff,task,"CLEANING_START",UUID.randomUUID().toString(),f.staffId,400);
        f.staff.get(actionReceipt(task,"TRANSITION",UUID.randomUUID().toString()),400);
        var body=Map.of("version",0,"action","CLAIM","note","账号切换后不得错误重试");
        assertThat(f.staff.raw("POST",f.path("/tasks/"+task+"/transitions"),json.writeValueAsString(body),UUID.randomUUID().toString(),true,"application/json",f.managerId).statusCode()).isEqualTo(409);
        UUID cleaning=f.cleaningConfigured(f.cleaningTemplate());assertThat(f.staff.raw("POST",f.cleaningPath(cleaning)+"/start",json.writeValueAsString(Map.of("version",f.cleaningVersion(cleaning))),UUID.randomUUID().toString(),true,"application/json",f.managerId).statusCode()).isEqualTo(409);
        assertThat(db.queryForObject("SELECT count(*) FROM task_events WHERE task_id=? AND action='CLAIM'",Integer.class,task)).isZero();
    }

    @Test void receptionCommandReceiptIsScopedToCurrentActorTaskAndAuthorization()throws Exception{
        UUID task=closed();grant(f.managerId);grant(f.supervisorId);String key=UUID.randomUUID().toString();
        assertThat(f.manager.get(reception()+"/"+task+"/commands/"+key,200).get("state").asText()).isEqualTo("NOT_FOUND");
        var result=f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),key,200);
        assertThat(f.manager.get(reception()+"/"+task+"/commands/"+key,200).get("result")).isEqualTo(result);
        assertThat(f.supervisor.get(reception()+"/"+task+"/commands/"+key,200).get("state").asText()).isEqualTo("NOT_FOUND");
        f.manager.get(reception()+"/"+task+"/commands/bad",400);f.outsider.get(reception()+"/"+task+"/commands/"+key,403);
        db.update("UPDATE cleaning_reception_permissions SET enabled=false WHERE property_id=? AND user_id=?",f.site,f.managerId);f.manager.get(reception()+"/"+task+"/commands/"+key,403);
    }
    @Test void receptionHistoryPaginatesAndOriginalSourceChangesRejectOldRequest()throws Exception{
        UUID task=closed();grant(f.managerId);var old=decision(f.manager,task,"RECEIVED");
        UUID asset=UUID.randomUUID();db.update("INSERT INTO assets(id,tenant_id,property_id,location_id,name,code) VALUES(?,?,?,?,?,?)",asset,f.tenant,f.site,f.room,"新增设备",asset.toString());f.manager.post(reception()+"/"+task,old,409);
        for(int i=0;i<21;i++)f.manager.post(reception()+"/"+task,decision(f.manager,task,"DIFFERENCE"),200);
        var history=f.manager.get(reception()+"/"+task+"?page=1",200);assertThat(history.get("total").asInt()).isEqualTo(21);assertThat(history.get("records").size()).isEqualTo(1);assertThat(history.get("records").get(0).get("source_snapshot").get("assets").size()).isEqualTo(1);
    }
    @Test void receptionMembershipRevocationImmediatelyRemovesBoardAndReceipt()throws Exception{
        UUID task=closed(),desk=f.user(f.tenant,"desk","STAFF",f.site);grant(desk);var actor=f.login("desk-"+f.suffix);String key=UUID.randomUUID().toString();actor.post(reception()+"/"+task,decision(actor,task,"RECEIVED"),key,200);
        assertThat(actor.get("/auth/me",200).get("properties").get(0).get("cleaning_reception").asBoolean()).isTrue();
        db.update("UPDATE memberships SET enabled=false WHERE property_id=? AND user_id=?",f.site,desk);actor.get(reception(),403);actor.get(reception()+"/"+task+"/commands/"+key,403);
    }
    @Test void receptionRechecksOriginalPhotoFilesBeforeManualAcceptance()throws Exception{
        UUID task=f.cleaningPhotoReady();f.cleaningMove(f.manager,task,"ACCEPT",200);grant(f.managerId);
        String key=db.queryForObject("SELECT storage_key FROM cleaning_check_photos WHERE task_id=? LIMIT 1",String.class,task);
        var file=java.nio.file.Path.of("../.local/test-uploads").resolve(key);byte[] original=java.nio.file.Files.readAllBytes(file);
        try{
            java.nio.file.Files.write(file,new byte[]{1,2,3});var view=f.manager.get(reception()+"/"+task,200);assertThat(view.get("canReceive").asBoolean()).isFalse();assertThat(view.get("source").get("evidenceIntact").asBoolean()).isFalse();f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),409);
        }finally{java.nio.file.Files.write(file,original);}
        f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),200);
    }
    @Test void receptionOriginalSourceTextAndJsonSnapshotVerifyAgainstStoredHash()throws Exception{
        UUID task=closed();grant(f.managerId);f.manager.post(reception()+"/"+task,decision(f.manager,task,"RECEIVED"),200);
        var row=db.queryForMap("SELECT source_text,source_snapshot::text AS snapshot,source_sha256 FROM cleaning_receptions WHERE task_id=?",task);
        assertThat(LoginRateLimiter.hash(row.get("source_text").toString())).isEqualTo(row.get("source_sha256"));assertThat(json.readTree(row.get("source_text").toString())).isEqualTo(json.readTree(row.get("snapshot").toString()));
    }
    void tasks(int count,String state)throws Exception{
        db.update("INSERT INTO tasks(id,tenant_id,property_id,location_id,title,description,category,priority,status,created_by,assignee_id,due_at,created_at) SELECT gen_random_uuid(),?,?,?,'paged-'||lpad(n::text,4,'0'),'合成分页记录','SERVICE','NORMAL',?,?,?,now()+interval '1 day','2026-01-02T00:00:00Z'::timestamptz FROM generate_series(1,?) n",f.tenant,f.site,f.room,state,f.managerId,f.staffId,count);
    }
    @Test void taskQueriesRecoverBeyondLegacyTwoHundredWithStableOrdering()throws Exception{
        tasks(205,"OPEN");var first=f.manager.get(f.path("/task-records?status=ALL"),200);var last=f.manager.get(f.path("/task-records?status=ALL&page=10"),200);assertThat(first.get("total").asInt()).isEqualTo(205);assertThat(first.get("records").size()).isEqualTo(20);assertThat(last.get("records").size()).isEqualTo(5);
        Set<String> ids=new HashSet<>();for(int page=0;page<=10;page++)for(var row:f.manager.get(f.path("/task-records?status=ALL&page="+page),200).get("records"))assertThat(ids.add(row.get("id").asText())).isTrue();assertThat(ids).hasSize(205);assertThat(f.manager.get(f.path("/tasks"),200).size()).isEqualTo(200);
    }
    @Test void taskQueriesApplyServerStatusSearchAndShanghaiDateBoundaries()throws Exception{
        tasks(21,"OPEN");tasks(2,"CLOSED");var closed=f.manager.get(f.path("/task-records?status=CLOSED&search=paged-0001&start=2026-01-02&end=2026-01-02"),200);assertThat(closed.get("total").asInt()).isEqualTo(1);
        assertThat(f.manager.get(f.path("/task-records?start=2026-01-01&end=2026-01-01"),200).get("total").asInt()).isZero();assertThat(f.manager.get(f.path("/task-records?search=%25"),200).get("total").asInt()).isZero();assertThat(f.manager.get(f.path("/task-records?search=_"),200).get("total").asInt()).isZero();
    }
    @Test void workbenchQueriesFilterBeforePagingAndKeepGlobalCounts()throws Exception{
        tasks(205,"OPEN");tasks(3,"REVIEW");var reviews=f.manager.get(f.path("/workbench-records?filter=review"),200);assertThat(reviews.get("total").asInt()).isEqualTo(3);assertThat(reviews.get("queue").size()).isEqualTo(3);assertThat(reviews.get("counts").get("total_open").asInt()).isEqualTo(208);
        assertThat(f.manager.get(f.path("/workbench-records?filter=unassigned&page=10"),200).get("queue").size()).isEqualTo(5);assertThat(f.staff.get(f.path("/workbench-records?filter=mine"),200).get("total").asInt()).isEqualTo(208);
    }
    @Test void operationalQueriesKeepScopeAndRejectInvalidFiltersWithoutAudit()throws Exception{
        tasks(2,"OPEN");UUID other=f.user(f.tenant,"other","STAFF",f.site);var actor=f.login("other-"+f.suffix);assertThat(actor.get(f.path("/task-records"),200).get("total").asInt()).isZero();assertThat(actor.get(f.path("/workbench-records"),200).get("total").asInt()).isZero();f.outsider.get(f.path("/task-records"),403);f.outsider.get(f.path("/inspection-records"),403);
        for(String url:List.of("/task-records?page=-1","/task-records?status=bad","/task-records?category=bad","/task-records?start=2026-02-02&end=2026-01-01","/workbench-records?filter=bad","/inspection-records?mode=bad","/inspection-records?status=bad","/inspection-records?page=10001","/inspection-records?search="+"x".repeat(101)))f.manager.get(f.path(url),400);
        assertThat(db.queryForObject("SELECT count(*) FROM audit_events WHERE property_id=?",Integer.class,f.site)).isZero();
    }
    @Test void inspectionQueriesRecoverBeyondOneHundredAndRetainReviewDetails()throws Exception{
        db.update("INSERT INTO inspections(id,tenant_id,property_id,template_id,template_version,location_id,inspector_id,results,template_snapshot,mode,created_at) SELECT gen_random_uuid(),?,?,?,?,?,?,'[{\"key\":\"passage\",\"passed\":true}]'::jsonb,'{\"title\":\"分页检查\",\"kind\":\"SAFETY\",\"items\":[]}'::jsonb,'ROUTINE','2026-01-02T00:00:00Z'::timestamptz FROM generate_series(1,105)",f.tenant,f.site,f.template,1,f.room,f.staffId);
        var result=f.manager.get(f.path("/inspection-records?page=5"),200);assertThat(result.get("total").asInt()).isEqualTo(105);assertThat(result.get("records").size()).isEqualTo(5);assertThat(f.staff.get(f.path("/inspection-records?mode=ROUTINE"),200).get("total").asInt()).isEqualTo(105);assertThat(f.supervisor.get(f.path("/inspection-records?mode=SELF"),200).get("total").asInt()).isZero();
        UUID record=UUID.fromString(result.get("records").get(0).get("id").asText());f.manager.post(f.path("/inspections/"+record+"/review"),Map.of("note","独立核对分页记录"),200);var reviewed=f.manager.get(f.path("/inspection-records?status=ACCEPTED"),200).get("records").get(0);assertThat(reviewed.get("review_note").asText()).isEqualTo("独立核对分页记录");assertThat(reviewed.get("reviewer").asText()).isEqualTo("manager");
    }
}
