package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/supply-corrections")
class SupplyCorrectionQueueController {
    private final Access access;
    private final JdbcTemplate db;
    private final CleaningWorkflow cleaning;
    private final SupplyReinstatementRules restorations;

    SupplyCorrectionQueueController(Access access, JdbcTemplate db, CleaningWorkflow cleaning, SupplyReinstatementRules restorations) {
        this.access=access; this.db=db; this.cleaning=cleaning; this.restorations=restorations;
    }

    // Every branch selects the original immutable request; this queue creates no new business fact.
    private static final String FROM = """
        FROM (
          SELECT c.id,c.tenant_id,c.property_id,c.task_id,'MISSING' AS kind,c.plan_item_id AS source_id,
            c.missing_quantity AS quantity,NULL::integer AS restore_missing,c.status,c.version,
            c.source_content,c.source_sha256,c.reason,c.evidence,c.requested_by,c.requested_at,
            c.decided_by,c.decided_at,c.decision_note,i.item_name,i.unit,NULL::uuid AS absorbed_count_id,0::integer AS absorbed_quantity
          FROM cleaning_supply_missing_corrections c JOIN cleaning_supply_items i ON i.id=c.plan_item_id
          WHERE c.tenant_id=? AND c.property_id=?
          UNION ALL
          SELECT c.id,c.tenant_id,c.property_id,c.task_id,'PLACEMENT' AS kind,c.receipt_line_id AS source_id,
            c.quantity,c.restore_missing,c.status,c.version,c.source_content,c.source_sha256,c.reason,c.evidence,
            c.requested_by,c.requested_at,c.decided_by,c.decided_at,c.decision_note,i.item_name,i.unit,c.absorbed_count_id,c.absorbed_quantity
          FROM cleaning_supply_placement_reversals c JOIN cleaning_supply_receipt_lines l ON l.id=c.receipt_line_id
          JOIN cleaning_supply_items i ON i.id=l.plan_item_id WHERE c.tenant_id=? AND c.property_id=?
          UNION ALL
          SELECT c.id,c.tenant_id,c.property_id,c.task_id,'RESTORATION' AS kind,c.reversal_id AS source_id,
            c.quantity,c.shortage_quantity,c.status,c.version,c.source_content,c.source_sha256,c.reason,c.evidence,
            c.requested_by,c.requested_at,c.decided_by,c.decided_at,c.decision_note,i.item_name,i.unit,c.absorbed_count_id,0::integer AS absorbed_quantity
          FROM cleaning_supply_reinstatements c JOIN cleaning_supply_placement_reversals r ON r.id=c.reversal_id
          JOIN cleaning_supply_receipt_lines l ON l.id=r.receipt_line_id JOIN cleaning_supply_items i ON i.id=l.plan_item_id
          WHERE c.tenant_id=? AND c.property_id=? AND ?
        ) c
        JOIN tasks t ON t.id=c.task_id AND t.tenant_id=c.tenant_id AND t.property_id=c.property_id
        JOIN locations room ON room.id=t.location_id
        JOIN app_users requester ON requester.id=c.requested_by
        LEFT JOIN app_users decider ON decider.id=c.decided_by
        LEFT JOIN app_users original ON original.id=COALESCE(c.source_content::jsonb->>'originalActorId',c.source_content::jsonb->>'initialActorId')::uuid AND original.tenant_id=c.tenant_id
        LEFT JOIN material_supply_responsibilities delegation ON delegation.task_id=t.id
        LEFT JOIN app_users responsible ON responsible.id=CASE WHEN t.status='CLOSED'
            THEN COALESCE(delegation.responsible_id,t.assignee_id) ELSE t.assignee_id END
        """;
    private static final String SELECT = """
        SELECT c.*,t.title AS task_title,t.status AS task_status,room.name AS room_name,
          requester.display_name AS requester_name,decider.display_name AS decider_name,
          responsible.display_name AS responsible_name,original.display_name AS original_actor_name,t.assignee_id,t.created_by
        """;
    private static final String ORIGINAL_ACTOR = "COALESCE(c.source_content::jsonb->>'originalActorId',c.source_content::jsonb->>'initialActorId')";

    // The same participant set drives summary counts, filters and detail controls.
    private static final String INDEPENDENT = "? AND c.requested_by<>? AND ? NOT IN ("
        +ORIGINAL_ACTOR+",COALESCE(c.source_content::jsonb->>'reversalRequesterId',''),COALESCE(c.source_content::jsonb->>'reversalApproverId',''),"
        +"COALESCE(c.source_content::jsonb->'countBoundary'->>'counterId',''),COALESCE(c.source_content::jsonb->'countBoundary'->>'approvedBy',''),"
        +"COALESCE(c.source_content::jsonb->'reversalCount'->>'counterId',''),COALESCE(c.source_content::jsonb->'reversalCount'->>'approvedBy',''))";

    @GetMapping
    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,
        @RequestParam(defaultValue="REVIEW") String status,@RequestParam(defaultValue="ALL") String kind,
        @RequestParam(defaultValue="ALL") String participation,@RequestParam(defaultValue="") String search,
        @RequestParam(defaultValue="0") int page) {
        var s=access.scope(propertyId);
        if(!Set.of("REVIEW","APPROVED","REJECTED","CANCELLED","ALL").contains(status)
            ||!Set.of("MISSING","PLACEMENT","RESTORATION","ALL").contains(kind)
            ||!Set.of("ALL","TO_REVIEW","MINE").contains(participation)
            ||search.length()>100||page<0||page>10000) throw ApiException.invalid("请核对纠错筛选条件或页码");
        var args=scopeArgs(s);
        String visible=visibility(s,args);
        var counts=db.queryForMap("SELECT count(*) FILTER(WHERE c.status='REVIEW') AS pending,"
            +"count(*) FILTER(WHERE c.status='REVIEW' AND c.requested_by=?) AS my_pending,"
            +"count(*) FILTER(WHERE c.status='REVIEW' AND "+INDEPENDENT+") AS independent_pending "
            +FROM+visible,summaryArgs(s,args));
        String where=visible;
        if(!"ALL".equals(status)){where+=" AND c.status=?";args.add(status);}
        if(!"ALL".equals(kind)){where+=" AND c.kind=?";args.add(kind);}
        if("MINE".equals(participation)){where+=" AND c.requested_by=?";args.add(s.actor().id());}
        if("TO_REVIEW".equals(participation)){
            where+=" AND c.status='REVIEW' AND "+INDEPENDENT;
            args.add(s.catalogAdmin());args.add(s.actor().id());args.add(s.actor().id().toString());
        }
        if(!search.isBlank()){
            where+=" AND (strpos(lower(room.name),lower(?))>0 OR strpos(lower(t.title),lower(?))>0 OR strpos(lower(c.item_name),lower(?))>0)";
            for(int i=0;i<3;i++)args.add(search.trim());
        }
        long total=db.queryForObject("SELECT count(*) "+FROM+where,Long.class,args.toArray());
        args.add(page*20);
        var rows=db.queryForList(SELECT+FROM+where+" ORDER BY CASE WHEN c.status='REVIEW' THEN 0 ELSE 1 END,"
            +"CASE WHEN c.status='REVIEW' THEN c.requested_at END ASC,"
            +"CASE WHEN c.status<>'REVIEW' THEN c.requested_at END DESC,c.id,c.kind LIMIT 20 OFFSET ?",args.toArray());
        for(var row:rows) enrich(s,row,false);
        return Map.of("records",rows,"total",total,"pageSize",20,"summary",counts,"actorId",s.actor().id());
    }

    @GetMapping("/{kind}/{id}")
    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> detail(@PathVariable UUID propertyId,@PathVariable String kind,@PathVariable UUID id) {
        var s=access.scope(propertyId);
        if(!Set.of("MISSING","PLACEMENT","RESTORATION").contains(kind))throw ApiException.invalid("未知纠错类型");
        var args=scopeArgs(s);
        String where=visibility(s,args)+" AND c.kind=? AND c.id=?";
        args.add(kind);args.add(id);
        var row=access.one(SELECT+FROM+where,args.toArray());
        enrich(s,row,true);
        return row;
    }

    private List<Object> scopeArgs(Access.Scope s){return new ArrayList<>(List.of(s.actor().tenantId(),s.propertyId(),s.actor().tenantId(),s.propertyId(),s.actor().tenantId(),s.propertyId(),s.catalogAdmin()));}
    private String visibility(Access.Scope s,List<Object> args){
        if(s.manager())return " WHERE true";
        args.add(s.actor().id());args.add(s.actor().id());args.add(s.actor().id());
        // Match MaterialResponsibility.supplyTask visibility, including only the closed-task supply delegation.
        return " WHERE (t.assignee_id=? OR t.created_by=? OR (t.status='CLOSED' AND COALESCE(delegation.responsible_id,t.assignee_id)=?))";
    }
    private Object[] summaryArgs(Access.Scope s,List<Object> args){
        var summary=new ArrayList<Object>(List.of(s.actor().id(),s.catalogAdmin(),s.actor().id(),s.actor().id().toString()));
        summary.addAll(args);return summary.toArray();
    }
    private void enrich(Access.Scope s,Map<String,Object> row,boolean detail){
        var saved=cleaning.read(row.remove("source_content").toString());
        String savedHash=row.remove("source_sha256").toString();
        boolean restoration="RESTORATION".equals(row.get("kind")),placement="PLACEMENT".equals(row.get("kind")),pending="REVIEW".equals(row.get("status"));
        String original=Objects.toString(saved.get(placement||restoration?"originalActorId":"initialActorId"),"");
        boolean independent=s.catalogAdmin()&&!s.actor().id().equals(row.get("requested_by"))&&!s.actor().id().toString().equals(original);
        if(row.get("absorbed_count_id")!=null){var count=cleaning.read(cleaning.write(saved.get("countBoundary")));independent=independent&&!s.actor().id().toString().equals(count.get("counterId"))&&!s.actor().id().toString().equals(count.get("approvedBy"));}
        if(restoration)independent=s.catalogAdmin()&&restorations.independent(s.actor().id(),saved,(UUID)row.get("requested_by"));
        String readiness="FINAL";
        Map<String,Object> live=null;
        if(pending){
            String current=restoration?db.queryForObject("SELECT cleaning_supply_reinstatement_source(?,?)",String.class,row.get("source_id"),row.get("absorbed_count_id")!=null):db.queryForObject("SELECT "+(placement?"cleaning_supply_placement_source":"cleaning_supply_missing_source")+"(?)",String.class,row.get("source_id"));
            live=current==null?null:cleaning.read(current);
            if(placement&&row.get("absorbed_count_id")==null&&Boolean.TRUE.equals(db.queryForObject("SELECT cleaning_supply_reversal_counted(?)",Boolean.class,row.get("source_id"))))readiness="PHYSICAL_COUNT";
            else if("CANCELLED".equals(row.get("task_status")))readiness="CANCELLED_TASK";
            else if(current==null)readiness="SOURCE_UNAVAILABLE";
            else if((placement||restoration)&&(!Boolean.TRUE.equals(live.get("itemEnabled"))||!Boolean.TRUE.equals(live.get("storeEnabled"))))readiness="INACTIVE_SOURCE";
            else if(!savedHash.equals(PhotoEvidenceStorage.hash(current.getBytes(StandardCharsets.UTF_8))))readiness="SOURCE_CHANGED";
            else if(restoration){
                try{restorations.ready(live,((Number)row.get("quantity")).intValue(),((Number)row.get("restore_missing")).intValue());readiness="READY";}
                catch(ApiException e){readiness="INVALID_TREATMENT";row.put("readinessMessage",e.getMessage());}
            } else readiness="READY";
        }
        row.put("readiness",readiness);
        row.put("canApprove",pending&&independent&&"READY".equals(readiness));
        row.put("canReject",pending&&independent);
        row.put("canCancel",pending&&(s.catalogAdmin()||s.actor().id().equals(row.get("requested_by"))));
        row.put("requiresIndependentReviewer",pending&&!independent);
        row.put("canOpenTask",s.manager()||s.actor().id().equals(row.get("assignee_id"))||s.actor().id().equals(row.get("created_by")));
        row.remove("assignee_id");row.remove("created_by");
        if(detail){if(restoration){row.put("reversalEffective",db.queryForObject("SELECT cleaning_supply_reversal_effective(?)",Long.class,row.get("source_id")));row.put("reversal_id",row.get("source_id"));row.put("shortage_quantity",row.get("restore_missing"));row.put("ledger_reference",db.queryForObject("SELECT ledger_reference FROM cleaning_supply_reinstatements WHERE id=?",String.class,row.get("id")));row.put("canDecide",pending&&independent);row.put("actorId",s.actor().id());}row.put("source",saved);row.put("sourceSha256",savedHash);if(live!=null)row.put("currentSource",live);}
        else {row.remove("evidence");row.remove("decision_note");}
    }
}
