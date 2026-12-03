package cn.hotel.ops;

import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
class PatrolSummarySource {
    private final PatrolWorkflow patrol;private final JdbcTemplate db;
    PatrolSummarySource(PatrolWorkflow patrol,JdbcTemplate db){this.patrol=patrol;this.db=db;}
    record Snapshot(String content,String hash,Map<String,Object> value){}
    Snapshot capture(Access.Scope s,UUID plan,Instant asOf){
        patrol.plan(s,plan,false);
        String content=db.queryForObject("""
            SELECT jsonb_build_object('format','patrol-summary-source-v1','planId',p.id,'title',p.title,'status',p.status,
             'version',p.version,'startsAt',p.starts_at,'dueAt',p.due_at,'asOf',?::timestamptz,
             'points',(SELECT jsonb_agg(jsonb_build_object('id',x.id,'locationId',x.location_id,'location',x.location_snapshot->>'name',
              'version',x.version,'assigneeId',x.assignee_id,'inspectionId',i.id,'inspectionStatus',i.status,'inspectedAt',i.created_at,
              'reviewedAt',i.reviewed_at,'reviewNote',i.review_note,'results',i.results,
              'lastMissingNote',(SELECT e.note FROM patrol_item_events e WHERE e.item_id=x.id AND e.action='MISSING_NOTE' ORDER BY e.created_at DESC,e.id DESC LIMIT 1),
              'eventCount',(SELECT count(*) FROM patrol_item_events e WHERE e.item_id=x.id),
              'exceptionCount',(SELECT count(*) FROM patrol_exceptions e WHERE e.item_id=x.id),
              'latestException',(SELECT jsonb_build_object('id',e.id,'status',e.status,'kind',e.kind,'itemVersion',e.item_version,'reason',e.reason,
                'followUp',e.follow_up,'version',e.version,'decisionNote',e.decision_note,'evidenceSha256',e.evidence_sha256)
                FROM patrol_exceptions e WHERE e.item_id=x.id ORDER BY e.created_at DESC,e.id DESC LIMIT 1),
              'findings',(SELECT COALESCE(jsonb_agg(jsonb_build_object('id',f.id,'taskId',t.id,'status',f.status,'severity',f.severity,'taskStatus',t.status,'taskVersion',t.version) ORDER BY f.id),'[]'::jsonb)
                FROM findings f JOIN tasks t ON t.id=f.task_id WHERE f.inspection_id=i.id)
             ) ORDER BY x.id) FROM patrol_items x LEFT JOIN inspections i ON i.patrol_item_id=x.id WHERE x.plan_id=p.id))::text
            FROM patrol_plans p WHERE p.tenant_id=? AND p.property_id=? AND p.id=?
            """,String.class,java.sql.Timestamp.from(asOf),s.actor().tenantId(),s.propertyId(),plan);
        if(content.getBytes(java.nio.charset.StandardCharsets.UTF_8).length>512*1024)throw ApiException.invalid("本计划记录过多，请直接查看原巡视明细，摘要不截断依据");
        return new Snapshot(content,PhotoEvidenceStorage.hash(content.getBytes(java.nio.charset.StandardCharsets.UTF_8)),patrol.read(content));
    }
    List<Map<String,Object>> sources(Map<String,Object> snapshot){
        Instant asOf=Instant.parse(snapshot.get("asOf").toString()),due=Instant.parse(snapshot.get("dueAt").toString()),starts=Instant.parse(snapshot.get("startsAt").toString());
        List<Map<String,Object>> result=new ArrayList<>();
        for(var x:(List<Map<String,Object>>)snapshot.get("points")){
            boolean inspected=x.get("inspectionId")!=null,accepted="ACCEPTED".equals(x.get("inspectionStatus")),cancelled="CANCELLED".equals(snapshot.get("status"));
            String state=accepted?"已独立复核":inspected?"已查待复核":cancelled?"取消未查":"DRAFT".equals(snapshot.get("status"))?"计划待批准":asOf.isBefore(starts)?"尚未到开始时间":asOf.isAfter(due)?"逾期未查":"待检查";
            int open=0;boolean critical=false;for(var f:(List<Map<String,Object>>)x.get("findings"))if(!"RESOLVED".equals(f.get("status"))){open++;critical|="CRITICAL".equals(f.get("severity"));}
            String text=x.get("location")+"："+state+"；未消除问题 "+open+" 项";
            if(inspected&&Instant.parse(x.get("inspectedAt").toString()).isAfter(due))text+="；超过原期限后补查";
            Map<String,Object> exception=(Map<String,Object>)x.get("latestException");
            if(exception!=null){text+="；最新异常报告 "+exception.get("status")+"，原安排版本 "+exception.get("itemVersion");if(exception.get("reason")!=null)text+="，原因原文摘录："+excerpt(exception.get("reason"));}
            if(x.get("lastMissingNote")!=null)text+="；最近未查说明原文摘录："+excerpt(x.get("lastMissingNote"));
            Map<String,Object> source=new LinkedHashMap<>();source.put("id",x.get("id"));source.put("locationId",x.get("locationId"));source.put("text",text);source.put("state",state);source.put("openFindings",open);source.put("rank",critical?0:open>0?1:"逾期未查".equals(state)?2:exception!=null?3:4);result.add(source);
        }return result;
    }
    List<String> fallback(Map<String,Object> snapshot){return sources(snapshot).stream().sorted(Comparator.comparingInt(x->((Number)x.get("rank")).intValue())).limit(10).map(x->x.get("id").toString()).toList();}
    String render(Map<String,Object> snapshot,List<String> selected){
        var sources=sources(snapshot);long inspected=((List<Map<String,Object>>)snapshot.get("points")).stream().filter(x->x.get("inspectionId")!=null).count(),accepted=((List<Map<String,Object>>)snapshot.get("points")).stream().filter(x->"ACCEPTED".equals(x.get("inspectionStatus"))).count();
        StringBuilder text=new StringBuilder("截至 "+snapshot.get("asOf")+"，计划“"+snapshot.get("title")+"”：应查 "+sources.size()+"，已查 "+inspected+"，已独立复核 "+accepted+"。原期限 "+snapshot.get("dueAt")+"。\n");
        for(String id:selected){var source=sources.stream().filter(x->id.equals(x.get("id").toString())).findFirst().orElseThrow();text.append("\n[来源 ").append(id).append("] ").append(source.get("text"));}
        text.append("\n\n重点最多10个点位，完整应查见原计划。异常核实不代表检查完成；此摘要不代替现场检查或专业结论。");return text.toString();
    }
    private String excerpt(Object value){String text=value.toString();return text.length()>200?text.substring(0,200)+"（摘录至200字）":text;}
}
