package cn.hotel.ops;

import java.time.*;
import java.time.temporal.ChronoUnit;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
class OperatingDenominatorService {
    static final String VERSION="operating-day-v1";
    static final ZoneId ZONE=ZoneId.of("Asia/Shanghai");
    private final JdbcTemplate db;
    OperatingDenominatorService(JdbcTemplate db){this.db=db;}
    record Range(LocalDate start,LocalDate end){}
    Range range(LocalDate start,LocalDate end){
        if(end==null)end=LocalDate.now(ZONE).minusDays(1);
        if(start==null)start=end.minusDays(29);
        if(start.isAfter(end)||ChronoUnit.DAYS.between(start,end)>365)throw ApiException.invalid("日期范围应在366天以内");
        return new Range(start,end);
    }
    Map<String,Object> summary(UUID tenant,UUID property,LocalDate start,LocalDate end){
        var range=range(start,end);
        var rows=db.queryForList("SELECT id,business_date::text AS day,available_rooms,occupied_room_nights,cleaned_rooms FROM operating_denominators WHERE tenant_id=? AND property_id=? AND business_date BETWEEN ? AND ? AND status='APPROVED' ORDER BY business_date",tenant,property,range.start(),range.end());
        Set<String> dates=new HashSet<>();long nights=0,available=0,cleaned=0;
        for(var r:rows){dates.add(r.get("day").toString());nights+=((Number)r.get("occupied_room_nights")).longValue();available+=((Number)r.get("available_rooms")).longValue();cleaned+=((Number)r.get("cleaned_rooms")).longValue();}
        var missing=range.start().datesUntil(range.end().plusDays(1)).map(LocalDate::toString).filter(d->!dates.contains(d)).toList();
        boolean complete=missing.isEmpty();var result=new LinkedHashMap<String,Object>();
        result.put("metricVersion",VERSION);result.put("start",range.start());result.put("end",range.end());result.put("timezone","Asia/Shanghai");
        result.put("expectedDays",ChronoUnit.DAYS.between(range.start(),range.end())+1);result.put("approvedDays",rows.size());result.put("missingDates",missing);
        result.put("coverage",complete?"COMPLETE":rows.isEmpty()?"MISSING":"PARTIAL");
        result.put("occupiedRoomNights",complete?nights:null);result.put("availableRoomNights",complete?available:null);result.put("cleanedRooms",complete?cleaned:null);
        result.put("approvedPartialTotals",Map.of("occupiedRoomNights",nights,"availableRoomNights",available,"cleanedRooms",cleaned));
        result.put("approvedRecords",rows);
        result.put("notes",List.of("上海已结束营业日，人工据原凭证登记并由不同店长/HQ核对；未接PMS或自动验真。",
            "入住间夜按房间每夜去重，不是人数、床夜或钟点房次数；清洁房数按当日已完成清洁的房间去重，不是清扫次数。",
            "缺少任何一天则完整期间总分母为null；已核对的零保留为零。部分累计不能用作整个区间分母。"));
        return result;
    }
}
