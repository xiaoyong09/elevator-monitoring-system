package cn.hotel.ops;

import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/** Cleaning checks extend the existing task engine; a task closure is not a PMS room-state update. */
@Service
class CleaningWorkflow {
    private final JdbcTemplate db; private final Access access; private final ObjectMapper json; private final InspectionScope scopes;private final CleaningEvidence evidence;
    CleaningWorkflow(JdbcTemplate db,Access access,ObjectMapper json,InspectionScope scopes,CleaningEvidence evidence){this.db=db;this.access=access;this.json=json;this.scopes=scopes;this.evidence=evidence;}

    Map<String,Object> task(Access.Scope s,UUID id,boolean lock){
        var t=access.one("SELECT * FROM tasks WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        visible(s,t);
        if(!"CLEANING".equals(t.get("category")))throw ApiException.invalid("仅客房清洁任务可登记清洁作业");
        if(lock){
            lockLocation(s,(UUID)t.get("location_id"));
            t=access.one("SELECT * FROM tasks WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),id);
            visible(s,t);
        }
        return t;
    }
    void lockLocation(Access.Scope s,UUID location){access.one("SELECT id FROM locations WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),s.propertyId(),location);}
    void lockIfCleaning(Access.Scope s,UUID id){
        var rows=db.queryForList("SELECT location_id FROM tasks WHERE tenant_id=? AND property_id=? AND id=? AND category='CLEANING'",s.actor().tenantId(),s.propertyId(),id);
        if(!rows.isEmpty())lockLocation(s,(UUID)rows.getFirst().get("location_id"));
    }
    Map<String,Object> job(Access.Scope s,UUID id){
        var rows=db.queryForList("SELECT j.*,self_template_snapshot::text AS self_template_snapshot,spot_template_snapshot::text AS spot_template_snapshot,acceptance_snapshot::text AS acceptance_snapshot FROM cleaning_jobs j WHERE tenant_id=? AND property_id=? AND task_id=?",s.actor().tenantId(),s.propertyId(),id);
        return rows.isEmpty()?null:rows.getFirst();
    }
    Map<String,Object> required(Access.Scope s,Map<String,Object> t){var j=job(s,(UUID)t.get("id"));if(j==null)throw ApiException.conflict("请先由管理者登记清洁类型、来源与自检/抽检标准");return j;}
    void version(Map<String,Object> t,int version){if(((Number)t.get("version")).intValue()!=version)throw ApiException.conflict("清洁任务已变化，请刷新后操作");}
    void requireSelfScope(Access.Scope s,Map<String,Object> t,Map<String,Object> j){
        var self=read(j.get("self_template_snapshot").toString());
        scopes.require(scopes.read(write(self.get("applicability"))),s,access.location(s,(UUID)t.get("location_id")).get("kind").toString(),"SELF");
    }
    void requireSupplyScope(Access.Scope s,Map<String,Object> t){
        // Pre-replay authorization must not take a shared location lock before the receipt's
        // exclusive location lock: two simultaneous receipts would both try to upgrade it.
        var j=required(s,t);var self=read(j.get("self_template_snapshot").toString());
        var location=access.one("SELECT kind,enabled FROM locations WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),t.get("location_id"));
        if(!Boolean.TRUE.equals(location.get("enabled")))throw ApiException.conflict("该位置已停用，请先核对现场安排");
        scopes.require(scopes.read(write(self.get("applicability"))),s,location.get("kind").toString(),"SELF");
    }
    Map<String,Object> template(Access.Scope s,UUID id,String mode,String locationKind){
        var identity=access.one("SELECT series_id FROM inspection_templates WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        access.one("SELECT id FROM inspection_template_series WHERE tenant_id=? AND property_id=? AND id=? FOR SHARE",s.actor().tenantId(),s.propertyId(),identity.get("series_id"));
        var t=access.one("SELECT * FROM inspection_templates WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        var rules=scopes.read(t.get("applicability"));
        if(!Boolean.TRUE.equals(t.get("published"))||!"QUALITY".equals(t.get("kind"))||!rules.modes().contains(mode)||!rules.locationKinds().contains(locationKind))throw ApiException.invalid("请选择适用本位置和检查方式的已发布品质标准");
        if("SPOT".equals(mode)&&Collections.disjoint(rules.roles(),Set.of("MANAGER","SUPERVISOR","HQ")))throw ApiException.invalid("抽检标准需允许管理岗位执行");
        return Map.of("id",id,"title",t.get("title"),"kind",t.get("kind"),"version",t.get("version"),"items",readList(t.get("items").toString()),"applicability",rules);
    }
    Map<String,Object> inspectionTask(Access.Scope s,UUID id){
        var record=access.one("SELECT cleaning_task_id FROM inspections WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),s.propertyId(),id);
        return record.get("cleaning_task_id")==null?null:task(s,(UUID)record.get("cleaning_task_id"),true);
    }
    void requireServiceAvailable(Access.Scope s,Map<String,Object> t){
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_service_exceptions e JOIN tasks source ON source.id=e.task_id WHERE e.tenant_id=? AND e.property_id=? AND source.location_id=? AND e.status='OPEN')",Boolean.class,s.actor().tenantId(),s.propertyId(),t.get("location_id"))))throw ApiException.conflict("本房有未解除的勿扰或拒绝服务，先由管理者核对联系许可；到期不能自动恢复或放行");
    }
    void validateInspection(Access.Scope s,Map<String,Object> t,UUID templateId,int templateVersion,UUID location,String mode,Integer round,Integer version){
        requireServiceAvailable(s,t);var j=required(s,t);
        if(round==null||version==null)throw ApiException.invalid("关联检查需要本轮编号与任务版本");
        version(t,version);
        if(!Objects.equals(j.get("round_number"),round))throw ApiException.conflict("清洁已进入新一轮，请重新检查");
        if(!Objects.equals(t.get("location_id"),location))throw ApiException.invalid("检查位置必须属于本次清洁任务");
        if(j.get("started_at")==null||!Objects.equals(j.get("started_by"),t.get("assignee_id")))throw ApiException.conflict("当前处理人尚未登记本轮实际开工");
        if("SELF".equals(mode)){
            if(!s.actor().id().equals(t.get("assignee_id")))throw ApiException.forbidden();
            if(!Set.of("IN_PROGRESS","REWORK").contains(t.get("status")))throw ApiException.conflict("自检须在本轮处理期间提交");
        }else if("SPOT".equals(mode)){
            s.requireManager();
            if(s.actor().id().equals(j.get("started_by")))throw ApiException.conflict("主管抽检必须独立于本轮清洁人员");
            if(!"REVIEW".equals(t.get("status")))throw ApiException.conflict("请先由处理人提交清洁验收，再执行主管抽检");
        }else throw ApiException.invalid("清洁作业仅关联员工自检或主管抽检");
        String prefix="SELF".equals(mode)?"self":"spot";
        var frozen=read(j.get(prefix+"_template_snapshot").toString());
        if(!templateId.equals(j.get(prefix+"_template_id"))||((Number)frozen.get("version")).intValue()!=templateVersion)throw ApiException.conflict("请使用本次清洁登记时确定的标准版本");
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM inspections WHERE cleaning_task_id=? AND cleaning_round=? AND mode=?)",Boolean.class,t.get("id"),round,mode)))throw ApiException.conflict("本轮已有此检查记录；返工后须按新一轮检查，不能覆盖原记录");
    }
    List<Map<String,Object>> checks(Access.Scope s,UUID task){
        var records=db.queryForList("SELECT i.id,i.status,i.mode,i.cleaning_round,i.created_at,i.reviewed_at,i.review_note,i.reviewed_by,i.inspector_id,i.template_version,i.results::text AS results,i.template_snapshot::text AS template_snapshot,i.template_snapshot->>'title' AS title,l.name AS location_name,u.display_name AS inspector,r.display_name AS reviewer FROM inspections i JOIN locations l ON l.id=i.location_id JOIN app_users u ON u.id=i.inspector_id LEFT JOIN app_users r ON r.id=i.reviewed_by WHERE i.tenant_id=? AND i.property_id=? AND i.cleaning_task_id=? ORDER BY i.cleaning_round DESC,i.created_at DESC LIMIT 101",s.actor().tenantId(),s.propertyId(),task);
        for(var r:records){r.put("results",readList(r.get("results").toString()));r.put("template_snapshot",read(r.get("template_snapshot").toString()));r.put("photos",evidence.photos(s,(UUID)r.get("id")));}
        return records;
    }
    List<Map<String,Object>> blockers(Access.Scope s,Map<String,Object> t){
        return db.queryForList("SELECT x.id,x.title,x.category,f.severity,f.status,l.name AS location_name FROM findings f JOIN tasks x ON x.id=f.task_id JOIN locations l ON l.id=x.location_id LEFT JOIN inspections i ON i.id=f.inspection_id WHERE f.tenant_id=? AND f.property_id=? AND x.location_id=? AND f.status<>'RESOLVED' AND (f.severity='CRITICAL' OR i.cleaning_task_id IS NOT NULL) ORDER BY x.created_at,x.id",s.actor().tenantId(),s.propertyId(),t.get("location_id"));
    }
    List<String> reasons(Access.Scope s,Map<String,Object> t,Map<String,Object> j,boolean acceptance){
        var reasons=new ArrayList<String>();
        try{requireServiceAvailable(s,t);}catch(ApiException e){reasons.add(e.getMessage());}
        if(j==null){reasons.add("尚未登记清洁类型、来源及检查标准");return reasons;}
        if(j.get("started_at")==null||!Objects.equals(j.get("started_by"),t.get("assignee_id")))reasons.add("当前处理人尚未登记本轮实际开工");
        for(String mode:acceptance?List.of("SELF","SPOT"):List.of("SELF")){
            var rows=db.queryForList("SELECT status,inspector_id FROM inspections WHERE cleaning_task_id=? AND cleaning_round=? AND mode=?",t.get("id"),j.get("round_number"),mode);
            String label=mode.equals("SELF")?"员工自检":"主管抽检";
            if(rows.isEmpty())reasons.add("本轮尚未提交"+label);
            else if(acceptance&&!"ACCEPTED".equals(rows.getFirst().get("status")))reasons.add(label+"尚未完成独立复核");
            else if(acceptance&&Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM inspections i,jsonb_array_elements(i.results) r WHERE i.cleaning_task_id=? AND i.cleaning_round=? AND i.mode=? AND r->>'outcome' IN ('NOT_CHECKABLE','NOT_APPLICABLE'))",Boolean.class,t.get("id"),j.get("round_number"),mode)))reasons.add(label+"含不可检查或不适用项目，不能作为本轮清洁完成依据");
            if(!rows.isEmpty()&&mode.equals("SELF")&&!Objects.equals(rows.getFirst().get("inspector_id"),t.get("assignee_id")))reasons.add("自检人员与当前处理人不符，请重新开工检查");
        }
        if(acceptance){
            if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_supply_reinstatements WHERE task_id=? AND status='REVIEW')",Boolean.class,t.get("id")))reasons.add("本房原补物冲正恢复仍待独立核实");
            if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_supply_placement_reversals WHERE task_id=? AND status='REVIEW')",Boolean.class,t.get("id")))reasons.add("本房实际补物误记冲正仍待独立核实");
            if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_supply_missing_corrections WHERE task_id=? AND status='REVIEW')",Boolean.class,t.get("id")))reasons.add("本房缺货误报更正仍待独立核实");
            if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=? AND r.status='REVIEW')",Boolean.class,t.get("id")))reasons.add("本房已入账漏记纠正仍待独立核实");
            if(db.queryForObject("SELECT EXISTS(SELECT 1 FROM material_omitted_reinstatements x JOIN material_omitted_reversals r ON r.id=x.reversal_id JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=? AND x.status='REVIEW')",Boolean.class,t.get("id")))reasons.add("本房漏记误纠正恢复仍待独立核实");
            Long requiredMissing=db.queryForObject("SELECT count(*) FROM cleaning_supply_items p WHERE p.task_id=? AND p.required_for_acceptance AND cleaning_supply_remaining(p.id)>0",Long.class,t.get("id"));
            if(requiredMissing>0)reasons.add("本房交付必需品仍有缺货待补，请在原补物清单确认实际补送");
            if(!blockers(s,t).isEmpty())reasons.add("本位置仍有清洁检查缺陷或重大隐患未消除");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM assets WHERE tenant_id=? AND property_id=? AND location_id=? AND status='OUT_OF_SERVICE')",Boolean.class,s.actor().tenantId(),s.propertyId(),t.get("location_id"))))reasons.add("本位置仍有停用设备待核实");
        }
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM cleaning_supply_plans p WHERE p.task_id=? AND NOT EXISTS(SELECT 1 FROM cleaning_supply_receipts r WHERE r.task_id=p.task_id AND r.kind='INITIAL'))",Boolean.class,t.get("id"))))reasons.add("本房补物清单尚未确认实际数量，不补的项目也须确认零");
        return reasons;
    }
    void beforeTransition(Access.Scope s,Map<String,Object> t,String action){
        if(!"CLEANING".equals(t.get("category")))return;
        if(Set.of("RESUME","SUBMIT","ACCEPT").contains(action))requireServiceAvailable(s,t);
        if(Set.of("SUBMIT","ACCEPT").contains(action)){
            var j=required(s,t);var problems=reasons(s,t,j,"ACCEPT".equals(action));
            if(!problems.isEmpty())throw ApiException.conflict(String.join("；",problems));
            if("ACCEPT".equals(action))evidence.requireJobIntact(s,(UUID)t.get("id"),((Number)j.get("round_number")).intValue());
            if("SUBMIT".equals(action)&&!s.actor().id().equals(t.get("assignee_id")))throw ApiException.conflict("清洁验收须由本轮实际处理人提交");
        }
    }
    void afterTransition(Access.Scope s,Map<String,Object> t,String action,UUID assignee,String note){
        if(!"CLEANING".equals(t.get("category")))return;
        var j=job(s,(UUID)t.get("id"));if(j==null)return;
        if("REJECT".equals(action)||"ASSIGN".equals(action)&&j.get("started_at")!=null&&!Objects.equals(t.get("assignee_id"),assignee)){
            db.update("UPDATE cleaning_jobs SET round_number=round_number+1,started_at=NULL,started_by=NULL WHERE task_id=?",t.get("id"));
        }
        if("ACCEPT".equals(action)){
            var evidence=new LinkedHashMap<String,Object>();evidence.put("schemaVersion","cleaning-acceptance-v1");evidence.put("round",j.get("round_number"));evidence.put("startedBy",j.get("started_by"));evidence.put("startedAt",j.get("started_at").toString());evidence.put("reviewerId",s.actor().id());evidence.put("reviewerName",s.actor().displayName());evidence.put("acceptedAt",java.time.Instant.now().toString());evidence.put("note",note);evidence.put("checks",checks(s,(UUID)t.get("id")).stream().filter(c->Objects.equals(c.get("cleaning_round"),j.get("round_number"))).toList());
            evidence.put("supplyReceipts",db.queryForList("SELECT r.id,r.kind,r.round_number,r.actor_id,r.created_at,l.plan_item_id,l.placed_quantity,l.missing_quantity,l.stock_movement_id,p.item_id,p.item_name,p.unit,p.required_for_acceptance,c.store_id FROM cleaning_supply_receipts r JOIN cleaning_supply_receipt_lines l ON l.receipt_id=r.id JOIN cleaning_supply_items p ON p.id=l.plan_item_id JOIN cleaning_supply_plans c ON c.task_id=r.task_id WHERE r.task_id=? ORDER BY r.created_at,r.id,p.id",t.get("id")));
            evidence.put("placementReversals",db.queryForList("SELECT id,receipt_line_id,quantity,restore_missing,source_sha256,requested_by,decided_by,stock_movement_id FROM cleaning_supply_placement_reversals WHERE task_id=? AND status='APPROVED' ORDER BY id",t.get("id")));
            evidence.put("missingCorrections",db.queryForList("SELECT id,plan_item_id,missing_quantity,source_sha256,requested_by,decided_by,decided_at,applied_revision FROM cleaning_supply_missing_corrections WHERE task_id=? AND status='APPROVED' ORDER BY plan_item_id,applied_revision",t.get("id")));
            evidence.put("omittedPostings",db.queryForList("SELECT id,case_id,plan_item_id,posting_mode,absorbed_count_id,quantity,material_omitted_effective(id) AS effective_quantity,source_sha256,requested_by,decided_by,decided_at,movement_id FROM material_omitted_postings WHERE task_id=? AND status='POSTED' ORDER BY id",t.get("id")));
            evidence.put("omittedPostingReversals",db.queryForList("SELECT r.id,r.posting_id,r.quantity,r.source_sha256,r.requested_by,r.decided_by,r.decided_at,r.movement_id,r.absorbed_count_id FROM material_omitted_reversals r JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=? AND r.status='APPROVED' ORDER BY r.id",t.get("id")));
            evidence.put("placementReinstatements",db.queryForList("SELECT x.id,x.reversal_id,x.quantity,x.shortage_quantity,x.source_sha256,x.requested_by,x.decided_by,x.decided_at,x.movement_id,x.absorbed_count_id FROM cleaning_supply_reinstatements x WHERE x.task_id=? AND x.status='APPROVED' ORDER BY x.id",t.get("id")));
            evidence.put("omittedCorrectionReinstatements",db.queryForList("SELECT x.id,x.reversal_id,r.posting_id,x.quantity,x.source_sha256,x.requested_by,x.decided_by,x.decided_at,x.movement_id,x.absorbed_count_id FROM material_omitted_reinstatements x JOIN material_omitted_reversals r ON r.id=x.reversal_id JOIN material_omitted_postings p ON p.id=r.posting_id WHERE p.task_id=? AND x.status='APPROVED' ORDER BY x.id",t.get("id")));
            db.update("UPDATE cleaning_jobs SET active=false,acceptance_snapshot=?::jsonb WHERE task_id=?",write(evidence),t.get("id"));
        }else if("CANCEL".equals(action))db.update("UPDATE cleaning_jobs SET active=false WHERE task_id=?",t.get("id"));
    }
    Map<String,Object> view(Access.Scope s,Map<String,Object> t){
        var response=new LinkedHashMap<String,Object>();var j=job(s,(UUID)t.get("id"));
        response.put("job",j);response.put("acceptanceBlockers",reasons(s,t,j,true));response.put("submissionBlockers",reasons(s,t,j,false));
        if(j!=null){
            j.put("self_template_snapshot",read(j.get("self_template_snapshot").toString()));j.put("spot_template_snapshot",read(j.get("spot_template_snapshot").toString()));
            if(j.get("acceptance_snapshot")!=null)j.put("acceptance_snapshot",read(j.get("acceptance_snapshot").toString()));
            var records=checks(s,(UUID)t.get("id"));response.put("historyTruncated",records.size()>100);response.put("checks",records.size()>100?records.subList(0,100):records);response.put("findings",blockers(s,t));
        }else{response.put("checks",List.of());response.put("findings",List.of());}
        return response;
    }
    void bump(UUID task){db.update("UPDATE tasks SET version=version+1,updated_at=now() WHERE id=?",task);}
    void visible(Access.Scope s,Map<String,Object> t){if(!s.manager()&&!s.actor().id().equals(t.get("created_by"))&&!s.actor().id().equals(t.get("assignee_id")))throw ApiException.missing();}
    Map<String,Object> read(String value){try{return json.readValue(value,Map.class);}catch(Exception e){throw new IllegalStateException(e);}}
    List<Map<String,Object>> readList(String value){try{return json.readValue(value,List.class);}catch(Exception e){throw new IllegalStateException(e);}}
    String write(Object value){try{return json.writeValueAsString(value);}catch(Exception e){throw new IllegalStateException(e);}}
}
