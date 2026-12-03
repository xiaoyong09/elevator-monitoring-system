package cn.hotel.ops;

import java.math.*;
import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class GroupReferenceValuation {
    static final String VERSION="group-reference-current-v2";
    private final JdbcTemplate db;
    GroupReferenceValuation(JdbcTemplate db){this.db=db;}
    Map<String,Object> summary(UUID tenant,UUID property,LocalDate start,LocalDate end,boolean visible){
        if(!visible)return Map.of("financeVisible",false,"valuationVersion",VERSION,"coverage","RESTRICTED");
        var zone=ZoneId.of("Asia/Shanghai");
        var from=Timestamp.from(start.atStartOfDay(zone).toInstant());var to=Timestamp.from(end.plusDays(1).atStartOfDay(zone).toInstant());
        String joins=" FROM effective_consumption_movements m JOIN items i ON i.id=m.item_id LEFT JOIN group_reference_price_items a ON a.tenant_id=m.tenant_id AND a.item_id=m.item_id AND a.property_id=m.property_id AND a.status='APPROVED' LEFT JOIN group_reference_prices p ON p.id=a.price_id AND p.status='APPROVED' AND p.unit=i.unit AND p.unit=a.item_snapshot->>'unit' WHERE m.tenant_id=? AND m.property_id=? AND m.effective_quantity>0 AND m.created_at>=? AND m.created_at<?";
        var totals=db.queryForMap("SELECT count(*) AS total,count(p.id) AS priced,COALESCE(sum(m.effective_quantity*p.unit_price),0) AS amount"+joins,tenant,property,from,to);
        long count=((Number)totals.get("total")).longValue(),priced=((Number)totals.get("priced")).longValue();
        var groups=db.queryForList("SELECT i.id AS item_id,i.code,i.name,i.unit,sum(m.effective_quantity)::text AS quantity,count(*) AS movement_count,p.id AS price_id,p.code AS group_code,p.name AS group_name,p.unit_price::text AS unit_price,p.version AS price_version,p.decided_at AS price_approved_at,p.source_reference,sum(m.effective_quantity*p.unit_price) AS group_amount"+joins+" GROUP BY i.id,p.id ORDER BY i.code,i.id LIMIT 201",tenant,property,from,to);
        for(var row:groups)if(row.get("group_amount") instanceof BigDecimal amount)row.put("group_amount",money(amount));
        boolean complete=count>0&&count==priced;var result=new LinkedHashMap<String,Object>();
        result.put("financeVisible",true);result.put("valuationVersion",VERSION);result.put("valuationBasis","CURRENT_APPROVED_EXPLICIT_ITEM_SET");
        result.put("coverage",count==0?"NO_CONSUMPTION":complete?"COMPLETE":"INCOMPLETE");result.put("complete",complete);
        result.put("movementCount",count);result.put("pricedMovementCount",priced);result.put("unpricedMovementCount",count-priced);
        result.put("amount",complete?money((BigDecimal)totals.get("amount")):null);result.put("pricedPartialAmount",money((BigDecimal)totals.get("amount")));
        result.put("records",groups.size()>200?groups.subList(0,200):groups);result.put("truncated",groups.size()>200);
        result.put("priceIds",db.query("SELECT DISTINCT p.id"+joins+" AND p.id IS NOT NULL ORDER BY p.id",(r,n)->r.getObject(1,UUID.class),tenant,property,from,to));
        result.put("notes",List.of("按本次查询时有效、明确逐项审核的集团价格重估所选已登记耗用，不还原耗用当时历史集团价格。",
            "使用流水已换算的基本单位数量，一对一单位，不把录入箱数当基本单位数量；同名同码不自动归类。",
            "人民币含税、不含运费的管理参考金额，非采购实际成本或付款。仅合计有价格的部分不能当作全部耗用。",
            "精确十进制数量×价格，合计后四舍五入至分；分项显示独立舍入，总额不强制等于显示分项相加。"));
        return result;
    }
    private String money(BigDecimal amount){return amount.setScale(2,RoundingMode.HALF_UP).toPlainString();}
}
