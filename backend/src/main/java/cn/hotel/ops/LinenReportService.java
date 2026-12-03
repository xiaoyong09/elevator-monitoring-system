package cn.hotel.ops;

import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class LinenReportService {
    static final String VERSION="linen-cohort-v1";
    static final ZoneId ZONE=ZoneId.of("Asia/Shanghai");
    static final List<String> COUNTS=List.of("batch_count","sent_quantity","received_quantity","accepted_quantity","held_quantity","outstanding_quantity","closed_shortage_quantity","quality_recovered_quantity","disposed_quantity","unresolved_quality_quantity","in_rewash_quantity","pending_disposal_quantity","disposal_review_quantity","quality_review_quantity");
    private final Access access;private final JdbcTemplate db;
    LinenReportService(Access access,JdbcTemplate db){this.access=access;this.db=db;}
    record Range(LocalDate start,LocalDate end){}
    Range range(LocalDate start,LocalDate end){LocalDate today=LocalDate.now(ZONE);if(end==null)end=today;if(start==null)start=end.minusDays(29);if(start.isAfter(end)||start.isBefore(LocalDate.of(2000,1,1))||end.isAfter(today)||java.time.temporal.ChronoUnit.DAYS.between(start,end)>365)throw ApiException.invalid("原送洗日期须在2000年至今天之间，范围最多366天");return new Range(start,end);}
    List<Map<String,Object>> properties(UUID property){var a=access.actor();if(property!=null)access.scope(property).requireManager();var rows=db.queryForList("SELECT p.id,p.name,p.code,m.role_code FROM properties p JOIN memberships m ON m.tenant_id=p.tenant_id AND m.property_id=p.id WHERE m.tenant_id=? AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','SUPERVISOR','HQ')"+(property==null?"":" AND p.id=?")+" ORDER BY p.code,p.id",property==null?new Object[]{a.tenantId(),a.id()}:new Object[]{a.tenantId(),a.id(),property});if(rows.isEmpty())throw ApiException.forbidden();return rows;}
    private List<Object> args(Range r,UUID property){var a=access.actor();return new ArrayList<>(Arrays.asList(a.tenantId(),a.id(),property,property,java.sql.Timestamp.from(r.start().atStartOfDay(ZONE).toInstant()),java.sql.Timestamp.from(r.end().plusDays(1).atStartOfDay(ZONE).toInstant())));}
    private String cohort(){return """
        WITH permitted AS (SELECT p.id,p.name,p.code,m.role_code FROM properties p JOIN memberships m ON m.tenant_id=p.tenant_id AND m.property_id=p.id WHERE m.tenant_id=? AND m.user_id=? AND m.enabled AND (m.valid_until IS NULL OR m.valid_until>now()) AND m.role_code IN ('MANAGER','SUPERVISOR','HQ') AND (?::uuid IS NULL OR p.id=?)),
        raw AS (SELECT b.*,p.name AS property_name,p.code AS property_code,p.role_code,
         COALESCE((SELECT sum(r.accepted_quantity) FROM linen_rewashes r WHERE r.batch_id=b.id),0)+COALESCE((SELECT sum(q.quantity) FROM linen_quality_releases q WHERE q.batch_id=b.id AND q.status='APPROVED'),0) AS quality_recovered_quantity,
         COALESCE((SELECT sum(d.quantity) FROM linen_disposals d WHERE d.batch_id=b.id AND d.status='DISPOSED'),0) AS disposed_quantity,
         COALESCE((SELECT sum(r.quantity-r.accepted_quantity-r.held_quantity) FROM linen_rewashes r WHERE r.batch_id=b.id),0) AS in_rewash_quantity,
         COALESCE((SELECT sum(d.quantity) FROM linen_disposals d WHERE d.batch_id=b.id AND d.status='APPROVED'),0) AS pending_disposal_quantity,
         COALESCE((SELECT sum(d.quantity) FROM linen_disposals d WHERE d.batch_id=b.id AND d.status='REVIEW'),0) AS disposal_review_quantity,
         COALESCE((SELECT sum(q.quantity) FROM linen_quality_releases q WHERE q.batch_id=b.id AND q.status='REVIEW'),0) AS quality_review_quantity
         FROM linen_batches b JOIN permitted p ON p.id=b.property_id WHERE b.sent_at>=? AND b.sent_at<?),
        facts AS (SELECT raw.*,1::bigint AS batch_count,(accepted_quantity::bigint+held_quantity) AS received_quantity,(sent_quantity::bigint-accepted_quantity-held_quantity) AS outstanding_quantity,
         CASE WHEN status='SHORTAGE_CLOSED' THEN sent_quantity::bigint-accepted_quantity-held_quantity ELSE 0 END AS closed_shortage_quantity,
         held_quantity-quality_recovered_quantity-disposed_quantity AS unresolved_quality_quantity FROM raw)
        """;}
    private String sums(){return String.join(",",COUNTS.stream().map(k->"COALESCE(sum("+k+"),0)::bigint AS "+k).toList());}
    private String classified(){return cohort()+", classified AS (SELECT facts.*,m.id AS mapping_id,m.version AS mapping_version,g.id AS group_spec_id,g.code AS group_code,g.name AS group_name,g.usage_description,g.dimensions,g.material,g.enabled AS group_enabled,g.version AS group_version,m.decided_by AS mapping_approver,m.decided_at AS mapping_approved_at,m.evidence_reference AS mapping_evidence_reference,m.decision_note AS mapping_decision_note FROM facts LEFT JOIN linen_spec_mappings m ON m.spec_id=facts.spec_id AND m.status='ACTIVE' LEFT JOIN linen_group_specs g ON g.id=m.group_spec_id) ";}
    List<Map<String,Object>> snapshotRows(Range r,UUID property){return db.queryForList(classified()+"SELECT id,property_id,property_name,property_code,spec_id,spec_snapshot::text AS specification,batch_reference,sent_at,status,version,mapping_id,mapping_version,group_spec_id,group_code,group_name,usage_description,dimensions,material,group_enabled,group_version,mapping_approver,mapping_approved_at,mapping_evidence_reference,mapping_decision_note,"+String.join(",",COUNTS)+" FROM classified ORDER BY property_code,property_id,spec_id,sent_at,id LIMIT 501",args(r,property).toArray());}
    Map<String,Object> grouped(Range r,UUID property){var scopes=properties(property);var params=args(r,property);var rows=db.queryForList(classified()+"SELECT group_spec_id,group_code,group_name,usage_description,dimensions,material,group_enabled,count(DISTINCT property_id)::bigint AS property_count,count(DISTINCT spec_id)::bigint AS local_spec_count,"+sums()+" FROM classified GROUP BY group_spec_id,group_code,group_name,usage_description,dimensions,material,group_enabled ORDER BY group_code NULLS LAST,group_spec_id LIMIT 201",params.toArray());var coverage=db.queryForMap(classified()+"SELECT count(*)::bigint AS batch_count,COALESCE(sum(sent_quantity),0)::bigint AS sent_quantity,count(*) FILTER(WHERE mapping_id IS NOT NULL)::bigint AS mapped_batch_count,count(*) FILTER(WHERE mapping_id IS NULL)::bigint AS unmapped_batch_count,COALESCE(sum(sent_quantity) FILTER(WHERE mapping_id IS NULL),0)::bigint AS unmapped_sent_quantity FROM classified",params.toArray());var result=metadata(r);result.put("classificationVersion","linen-group-v1");result.put("classificationBasis","CURRENT_APPROVED_MAPPING");result.put("properties",scopes);result.put("coverage",coverage);result.put("records",rows.size()>200?rows.subList(0,200):rows);result.put("truncated",rows.size()>200);result.put("notes",List.of("按当前有效已批映射归类所选原送洗批次，映射调整后旧批次当前分组也会变化；原规格和业务数量不改。","集团规格停用仅阻止新建/批准映射，已有有效映射仍显示并标记停用；撤销映射后回到未映射。","未映射只作待核对工作量，不代表同规格；当前分组不证明不同酒店合同、质量标准或成本可排名。","集团分组只汇总数量，不合并跨店金额；数量仍按原送洗日期选批次及当前关联状态口径。"));return result;}
    Map<String,Object> members(Range r,UUID property,UUID group,boolean unmapped){properties(property);if((group==null&&!unmapped)||(group!=null&&unmapped))throw ApiException.invalid("请选择一个集团规格或明确查询未映射来源");if(group!=null)access.one("SELECT id FROM linen_group_specs WHERE tenant_id=? AND id=?",access.actor().tenantId(),group);var params=args(r,property);if(group!=null)params.add(group);var rows=db.queryForList(classified()+"SELECT property_id,property_name,property_code,spec_id,spec_snapshot::text AS specification,mapping_id,mapping_version,"+sums()+" FROM classified WHERE "+(unmapped?"mapping_id IS NULL":"group_spec_id=?")+" GROUP BY property_id,property_name,property_code,spec_id,spec_snapshot::text,mapping_id,mapping_version ORDER BY property_code,property_id,spec_id LIMIT 201",params.toArray());var result=metadata(r);result.put("classificationVersion","linen-group-v1");result.put("classificationBasis","CURRENT_APPROVED_MAPPING");result.put("records",rows.size()>200?rows.subList(0,200):rows);result.put("truncated",rows.size()>200);return result;}
    private String finance(){return """
         CASE WHEN role_code IN ('MANAGER','HQ') THEN COALESCE((SELECT sum(x.quantity) FROM linen_bills x WHERE x.batch_id=facts.id AND x.status IN ('SUBMITTED','DISPUTED','CONFIRMED')),0) END AS matched_accepted_quantity,
         CASE WHEN role_code IN ('MANAGER','HQ') THEN COALESCE((SELECT sum(x.amount) FROM linen_bills x WHERE x.batch_id=facts.id AND x.status='CONFIRMED'),0) END AS confirmed_bill_amount,
         CASE WHEN role_code IN ('MANAGER','HQ') THEN COALESCE((SELECT sum(x.amount) FROM linen_bills x WHERE x.batch_id=facts.id AND x.status='DISPUTED'),0) END AS disputed_bill_amount
        """;}
    Map<String,Object> report(Range r,UUID property){var scopes=properties(property);var params=args(r,property);var totals=db.queryForMap(cohort()+" SELECT "+sums()+" FROM facts",params.toArray());
        var rows=db.queryForList(cohort()+", priced AS (SELECT facts.*,"+finance()+" FROM facts) SELECT property_id,property_name,property_code,spec_id,spec_snapshot::text AS specification,role_code,"+sums()+",sum(matched_accepted_quantity)::bigint AS matched_accepted_quantity,sum(confirmed_bill_amount)::text AS confirmed_bill_amount,sum(disputed_bill_amount)::text AS disputed_bill_amount FROM priced GROUP BY property_id,property_name,property_code,spec_id,spec_snapshot::text,role_code ORDER BY property_code,property_id,spec_id LIMIT 201",params.toArray());rows.forEach(this::financialShape);
        var result=metadata(r);result.put("properties",scopes);result.put("totals",totals);result.put("records",rows.size()>200?rows.subList(0,200):rows);result.put("truncated",rows.size()>200);return result;
    }
    Map<String,Object> batches(Range r,UUID property,UUID spec,int offset,int limit){access.scope(property).requireManager();if(offset<0||offset>1000000||limit<1||limit>100)throw ApiException.invalid("明细每页1至100条，起始位置0至1000000");var params=args(r,property);if(spec!=null)params.add(spec);params.add(limit+1);params.add(offset);
        var rows=db.queryForList(cohort()+" SELECT id,property_id,spec_id,batch_reference,spec_snapshot::text AS specification,sent_at,status,role_code,"+String.join(",",COUNTS)+","+finance()+" FROM facts"+(spec==null?"":" WHERE spec_id=?")+" ORDER BY sent_at DESC,id DESC LIMIT ? OFFSET ?",params.toArray());rows.forEach(this::financialShape);var result=metadata(r);result.put("records",rows.size()>limit?rows.subList(0,limit):rows);result.put("hasMore",rows.size()>limit);result.put("offset",offset);result.put("limit",limit);return result;
    }
    Map<String,Object> detail(UUID property,UUID id){var s=access.scope(property);s.requireManager();var b=access.one("SELECT id,batch_reference,spec_snapshot::text AS specification,sent_at,status FROM linen_batches WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),property,id);var sources=new LinkedHashMap<String,Object>();boolean truncated=false;
        String[][] queries={
          {"returns","SELECT id,return_reference AS reference,accepted_quantity,held_quantity,received_at FROM linen_returns WHERE batch_id=? ORDER BY received_at,id LIMIT 101"},
          {"rewashes","SELECT id,reference,quantity,accepted_quantity,held_quantity,status,sent_at FROM linen_rewashes WHERE batch_id=? ORDER BY sent_at,id LIMIT 101"},
          {"rewashReturns","SELECT t.id,t.rewash_id,t.reference,t.accepted_quantity,t.held_quantity,t.received_at FROM linen_rewash_returns t WHERE t.batch_id=? ORDER BY t.received_at,t.id LIMIT 101"},
          {"qualityReleases","SELECT id,lot_id,quantity,status,reversed_by_correction_id,requested_at,decided_at FROM linen_quality_releases WHERE batch_id=? ORDER BY requested_at,id LIMIT 101"},
          {"disposals","SELECT id,lot_id,quantity,status,reference,disposal_date::text AS disposal_day,requested_at,recorded_at FROM linen_disposals WHERE batch_id=? ORDER BY requested_at,id LIMIT 101"}};
        for(var q:queries){var records=db.queryForList(q[1],id);if(records.size()>100)truncated=true;sources.put(q[0],records.size()>100?records.subList(0,100):records);}
        if(s.catalogAdmin()){var bills=db.queryForList("SELECT id,bill_number,status,quantity,unit_price::text AS unit_price,amount::text AS amount,confirmed_at,voided_at FROM linen_bills WHERE batch_id=? ORDER BY created_at,id LIMIT 101",id);if(bills.size()>100)truncated=true;sources.put("bills",bills.size()>100?bills.subList(0,100):bills);}
        return Map.of("batch",b,"sources",sources,"truncated",truncated,"financeVisible",s.catalogAdmin(),"metricVersion",VERSION,"observedAt",Instant.now());
    }
    Map<String,Object> dictionary(){properties(null);return Map.of("metricVersion",VERSION,"timezone",ZONE.toString(),"dateBasis","ORIGINAL_SENT_DATE","stateBasis","CURRENT_AT_GENERATION","metrics",metrics(),"notes",notes());}
    List<Map<String,Object>> metrics(){var rows=new ArrayList<Map<String,Object>>();String[][] values={
        {"batch_count","原送洗批次数","批","原送洗日期在筛选范围内的批次数","linen_batches"},
        {"sent_quantity","原送洗件数","件","所选原批次sent_quantity之和","linen_batches"},
        {"received_quantity","原实收件数","件","原合格+原验收待处理","linen_returns"},
        {"accepted_quantity","原合格件数","件","原验收accepted_quantity之和，不含后续改善","linen_returns"},
        {"held_quantity","原验收待处理","件","原验收held_quantity历史之和","linen_returns"},
        {"outstanding_quantity","原未收件数","件","原送洗−原合格−原待处理，含结案短缺","linen_batches"},
        {"closed_shortage_quantity","其中结案短缺","件","SHORTAGE_CLOSED批次的原未收，是未收子集","linen_batches"},
        {"quality_recovered_quantity","后续质量改善","件","全部返洗合格+当前有效已批质量复核（已冲回不计），不重加原实收","linen_rewash_returns/linen_quality_releases"},
        {"disposed_quantity","实际处置件数","件","DISPOSED报损件数，批准尚未执行不计","linen_disposals"},
        {"unresolved_quality_quantity","当前质量未解决","件","原待处理−后续质量改善−实际处置","linen_quality_lots/linen_disposals"},
        {"in_rewash_quantity","其中返洗在途","件","返洗送出−返洗合格−返洗再次待处理，是未解决子集","linen_rewashes"},
        {"pending_disposal_quantity","其中已批待处置","件","APPROVED报损件数，是未解决子集","linen_disposals"},
        {"disposal_review_quantity","其中报损待批","件","REVIEW报损件数，是未解决子集","linen_disposals"},
        {"quality_review_quantity","其中质量待复核","件","REVIEW质量复核件数，是未解决子集","linen_quality_releases"},
        {"matched_accepted_quantity","有效账单已匹配","件","SUBMITTED/DISPUTED/CONFIRMED账单匹配原合格件","linen_bill_allocations"},
        {"unmatched_accepted_quantity","原合格尚未匹配","件","原合格−有效账单匹配；不等于合同允许计费","linen_bill_allocations"},
        {"confirmed_bill_amount","当前待付款候选金额","人民币元","当前CONFIRMED有效账单金额，不等于已付/应付入账","linen_bills"},
        {"disputed_bill_amount","当前差异待复核金额","人民币元","当前DISPUTED账单金额，非已接受的差异额","linen_bills"}};
        for(int i=0;i<values.length;i++){var v=values[i];rows.add(Map.of("code",v[0],"label",v[1],"unit",v[2],"formula",v[3],"source",v[4],"financial",i>=14,"dateBasis","原送洗日期选批次；关联后续按生成时当前状态"));}return rows;
    }
    List<String> notes(){return List.of("日期只筛原送洗批次；关联验收、返洗、报损和账单按本次生成时状态，不是历史时点或期间业务发生量。","本页按本店规格分别列示；集团分组请查看已批映射视图，跨店总件数只供工作量核对，不作排名。","未收含结案短缺；返洗在途、已批待处置、待审批和待复核为未解决子集，不能再次相加。","数量质量整笔冲回后原审批保留，当前有效改善与份额不再包含已冲回记录；旧快照保持保存时结果。","原实收、后续改善和实际处置不能累加为可用库存；无资产期初、入住间夜，库存余额和单位成本不计算。","金额仅店长/HQ可见，不跨店混合汇总；账单候选不是付款或财务核销。","来源明细有分页/截断提示，汇总从全部匹配源记录计算，不取页面前200条相加。");}
    private LinkedHashMap<String,Object> metadata(Range r){var m=new LinkedHashMap<String,Object>();m.put("start",r.start());m.put("end",r.end());m.put("timezone",ZONE.toString());m.put("metricVersion",VERSION);m.put("dateBasis","ORIGINAL_SENT_DATE");m.put("stateBasis","CURRENT_AT_GENERATION");m.put("observedAt",Instant.now());m.put("notes",notes());return m;}
    private void financialShape(Map<String,Object> row){boolean visible=Set.of("MANAGER","HQ").contains(row.remove("role_code"));var f=new LinkedHashMap<String,Object>();if(visible){long matched=((Number)row.get("matched_accepted_quantity")).longValue();f.put("matched_accepted_quantity",matched);f.put("unmatched_accepted_quantity",((Number)row.get("accepted_quantity")).longValue()-matched);f.put("confirmed_bill_amount",row.get("confirmed_bill_amount").toString());f.put("disputed_bill_amount",row.get("disputed_bill_amount").toString());}row.remove("matched_accepted_quantity");row.remove("confirmed_bill_amount");row.remove("disputed_bill_amount");row.put("financeVisible",visible);row.put("finance",visible?f:null);}
}
