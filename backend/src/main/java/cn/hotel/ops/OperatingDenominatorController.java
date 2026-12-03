package cn.hotel.ops;

import java.time.*;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}/operating-denominators")
class OperatingDenominatorController {
    private final Access access;private final JdbcTemplate db;private final Idempotency idem;
    private final Journal journal;private final OperatingDenominatorService service;
    OperatingDenominatorController(Access access,JdbcTemplate db,Idempotency idem,Journal journal,OperatingDenominatorService service){this.access=access;this.db=db;this.idem=idem;this.journal=journal;this.service=service;}
    record Request(@NotNull LocalDate businessDate,@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=WholeNumber.class) Integer availableRooms,@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=WholeNumber.class) Integer occupiedRoomNights,@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=WholeNumber.class) Integer cleanedRooms,
                   @NotBlank @Size(max=1000) String sourceReference,@NotBlank @Size(max=2000) String note){}
    record Decision(@NotNull @Min(0) @com.fasterxml.jackson.databind.annotation.JsonDeserialize(using=WholeNumber.class) Integer version,@NotBlank @Size(max=2000) String note){}
    public static class WholeNumber extends com.fasterxml.jackson.databind.deser.std.StdDeserializer<Integer> {
        public WholeNumber(){super(Integer.class);}
        @Override public Integer deserialize(com.fasterxml.jackson.core.JsonParser parser,com.fasterxml.jackson.databind.DeserializationContext context)throws java.io.IOException{
            if(parser.currentToken()!=com.fasterxml.jackson.core.JsonToken.VALUE_NUMBER_INT)throw com.fasterxml.jackson.databind.JsonMappingException.from(parser,"房量、间夜和版本必须为整数，不截断小数");
            return parser.getIntValue();
        }
    }
    @GetMapping @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    Map<String,Object> list(@PathVariable UUID propertyId,@RequestParam(required=false) LocalDate start,@RequestParam(required=false) LocalDate end,
                            @RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="20") int limit){
        var s=scope(propertyId);var range=service.range(start,end);
        if(offset<0||offset>10000||limit<1||limit>100)throw ApiException.invalid("每页1至100条，起点0至10000");
        var rows=db.queryForList("SELECT d.*,u.display_name AS requester_name,a.display_name AS decider_name,v.display_name AS voider_name FROM operating_denominators d JOIN app_users u ON u.id=d.requested_by LEFT JOIN app_users a ON a.id=d.decided_by LEFT JOIN app_users v ON v.id=d.voided_by WHERE d.tenant_id=? AND d.property_id=? AND d.business_date BETWEEN ? AND ? ORDER BY d.business_date DESC,d.requested_at DESC,d.id LIMIT ? OFFSET ?",s.actor().tenantId(),propertyId,range.start(),range.end(),limit+1,offset);
        return Map.of("records",rows.size()>limit?rows.subList(0,limit):rows,"hasMore",rows.size()>limit,"actorId",s.actor().id(),"canApprove",s.catalogAdmin(),"summary",service.summary(s.actor().tenantId(),propertyId,range.start(),range.end()));
    }
    @PostMapping @Transactional
    Map<String,Object> request(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Request input){
        var s=live(propertyId);
        return idem.execute(s,"OPERATING_DENOMINATOR_REQUEST",key,input,()->{
            if(!input.businessDate().isBefore(LocalDate.now(OperatingDenominatorService.ZONE)))throw ApiException.invalid("仅可登记上海时区已结束营业日，今日和未来不能作为完整日分母");
            serialize(s,input.businessDate());
            var p=access.one("SELECT room_count FROM properties WHERE tenant_id=? AND id=? FOR SHARE",s.actor().tenantId(),propertyId);
            int capacity=((Number)p.get("room_count")).intValue();
            if(capacity<1||input.availableRooms()>capacity||input.occupiedRoomNights()>input.availableRooms()||input.cleanedRooms()>capacity)throw ApiException.invalid("须满足0≤入住间夜≤可售房量≤登记时客房容量，去重清洁房数不得超过容量");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM operating_denominators WHERE tenant_id=? AND property_id=? AND business_date=? AND status IN ('REVIEW','APPROVED'))",Boolean.class,s.actor().tenantId(),propertyId,input.businessDate())))throw ApiException.conflict("该营业日已有待核对或有效分母，请先处理或独立作废，不能重复计入");
            UUID id=UUID.randomUUID();
            db.update("INSERT INTO operating_denominators(id,tenant_id,property_id,business_date,room_capacity,available_rooms,occupied_room_nights,cleaned_rooms,source_reference,request_note,requested_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",id,s.actor().tenantId(),propertyId,input.businessDate(),capacity,input.availableRooms(),input.occupiedRoomNights(),input.cleanedRooms(),input.sourceReference().trim(),input.note().trim(),s.actor().id());
            journal.record(s,id,"OPERATING_DENOMINATOR_REQUESTED",Map.of("businessDate",input.businessDate(),"roomCapacity",capacity,"availableRooms",input.availableRooms(),"occupiedRoomNights",input.occupiedRoomNights(),"cleanedRooms",input.cleanedRooms(),"sourceReference",input.sourceReference().trim(),"note",input.note().trim(),"metricVersion",OperatingDenominatorService.VERSION));
            return result(id,0,"REVIEW");
        });
    }
    @PostMapping("/{id}/{action:approve|reject|cancel|void}") @Transactional
    Map<String,Object> decide(@PathVariable UUID propertyId,@PathVariable UUID id,@PathVariable String action,
        @RequestHeader(value="Idempotency-Key",required=false) String key,@Valid @RequestBody Decision input){
        var s=live(propertyId);if(!action.equals("cancel"))s.requireCatalogAdmin();
        return idem.execute(s,"OPERATING_DENOMINATOR_"+action+"_"+id,key,input,()->{
            var initial=access.one("SELECT business_date FROM operating_denominators WHERE tenant_id=? AND property_id=? AND id=?",s.actor().tenantId(),propertyId,id);
            serialize(s,((java.sql.Date)initial.get("business_date")).toLocalDate());
            var d=access.one("SELECT * FROM operating_denominators WHERE tenant_id=? AND property_id=? AND id=? FOR UPDATE",s.actor().tenantId(),propertyId,id);
            if(((Number)d.get("version")).intValue()!=input.version())throw ApiException.conflict("分母状态已变化，请刷新核对");
            String state;
            if(action.equals("void")){
                if(!"APPROVED".equals(d.get("status")))throw ApiException.conflict("仅已核对分母可作废");
                independent(s,d);state="VOID";
                db.update("UPDATE operating_denominators SET status='VOID',version=version+1,voided_by=?,voided_at=now(),void_note=? WHERE id=?",s.actor().id(),input.note().trim(),id);
            }else{
                if(!"REVIEW".equals(d.get("status")))throw ApiException.conflict("仅待核对分母可审核或取消，不能覆盖原结论");
                if(action.equals("cancel")){if(!s.actor().id().equals(d.get("requested_by")))throw ApiException.forbidden();state="CANCELLED";}
                else{independent(s,d);state=action.equals("approve")?"APPROVED":"REJECTED";}
                db.update("UPDATE operating_denominators SET status=?,version=version+1,decided_by=?,decided_at=now(),decision_note=? WHERE id=?",state,s.actor().id(),input.note().trim(),id);
            }
            journal.record(s,id,"OPERATING_DENOMINATOR_"+state,Map.of("businessDate",d.get("business_date").toString(),"note",input.note().trim(),"version",input.version()+1,"metricVersion",OperatingDenominatorService.VERSION,"doesNotCertifyPms",true));
            return result(id,input.version()+1,state);
        });
    }
    private void independent(Access.Scope s,Map<String,Object> d){if(s.actor().id().equals(d.get("requested_by")))throw ApiException.conflict("登记人不能自审或自行作废已核对分母，请其他店长/HQ核对原凭证");}
    private Access.Scope scope(UUID p){var s=access.scope(p);s.requireManager();return s;}
    private Access.Scope live(UUID p){var s=scope(p);access.one("SELECT id FROM app_users WHERE tenant_id=? AND id=? AND enabled FOR SHARE",s.actor().tenantId(),s.actor().id());access.one("SELECT user_id FROM memberships WHERE tenant_id=? AND property_id=? AND user_id=? FOR SHARE",s.actor().tenantId(),p,s.actor().id());return scope(p);}
    private void serialize(Access.Scope s,LocalDate day){db.queryForList("SELECT pg_advisory_xact_lock(hashtextextended(?,0))",s.actor().tenantId()+"/"+s.propertyId()+"/"+day);}
    private Map<String,Object> result(UUID id,int version,String status){return Map.of("id",id,"version",version,"status",status);}
}
