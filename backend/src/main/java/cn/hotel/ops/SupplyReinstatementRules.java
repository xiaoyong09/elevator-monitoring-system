package cn.hotel.ops;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

/** Shared decision rules for the original command and its read-only queue preview. */
@Component
class SupplyReinstatementRules {
    boolean independent(UUID actor,Map<?,?> source,UUID requester){var excluded=new HashSet<String>();excluded.add(requester.toString());for(String k:List.of("originalActorId","reversalRequesterId","reversalApproverId"))excluded.add(source.get(k).toString());for(String k:List.of("countBoundary","reversalCount"))if(source.get(k) instanceof Map<?,?> n){excluded.add(n.get("counterId").toString());excluded.add(n.get("approvedBy").toString());}return !excluded.contains(actor.toString());}
    void ready(Map<String,Object> s,int q,int missing){
        if("CANCELLED".equals(s.get("status"))||!Boolean.TRUE.equals(s.get("itemEnabled"))||!Boolean.TRUE.equals(s.get("storeEnabled")))throw ApiException.conflict("原任务已取消或物料/库位已停用");
        int residual=number(s,"reversalEffective"),residualMissing=number(s,"reversalMissing");if(q>residual||missing>q||missing>number(s,"remaining"))throw ApiException.conflict("恢复量超过原冲正余量或当前待补");
        if("SUPPLEMENT".equals(s.get("receiptKind"))){if(missing!=q)throw ApiException.invalid("原补送恢复必须减少同量原待补");}
        else{if(missing>residualMissing||q-missing>residual-residualMissing)throw ApiException.conflict("恢复待补和非缺货份额须分别在原冲正余量内");if(number(s,"reversalRestoreMissing")>0&&!Objects.equals(s.get("missingRevision"),s.get("reversalMissingRevision")))throw ApiException.conflict("原冲正恢复的缺货已被后续更正重定，须另核对原凭单，不能沿用旧缺货份额");if(number(s,"currentMissing")-missing+number(s,"effectiveInitialPlaced")+q>number(s,"approvedLimit"))throw ApiException.conflict("恢复后超出原批准补物范围");}
        if(Boolean.TRUE.equals(s.get("linkCount"))){if(!(s.get("countBoundary") instanceof Map<?,?> n)||n.get("countedAt")==null||Instant.parse(n.get("countedAt").toString()).isBefore(Instant.parse(s.get("stockBoundaryAt").toString())))throw ApiException.conflict("须关联最新且实际清点不早于原库存影响的实盘");}
        else{if(Boolean.TRUE.equals(s.get("countBlocked"))||s.get("reversalCount")!=null)throw ApiException.conflict("库存已由实盘重定，禁止重复扣库存；须关联最新实盘");if(BigDecimal.valueOf(q).compareTo(new BigDecimal(s.get("balance").toString()))>0)throw ApiException.conflict("原库位库存不足，本次不扣账");}
    }
    private int number(Map<String,Object> s,String key){return new BigDecimal(s.get(key).toString()).intValueExact();}
}
