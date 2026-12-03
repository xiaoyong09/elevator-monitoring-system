package cn.hotel.ops;

import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.constraints.*;
import org.springframework.stereotype.Component;

@Component
class InspectionScope {
    static final Set<String> ROLES=Set.of("MANAGER","SUPERVISOR","STAFF","ENGINEER","STOREKEEPER","HQ");
    static final Set<String> KINDS=Set.of("ROOM","PUBLIC","STORE","PLANT");
    static final Set<String> MODES=Set.of("ROUTINE","SELF","SPOT");
    record Rules(@NotEmpty @Size(max=4) List<@NotNull String> locationKinds,@NotEmpty @Size(max=6) List<@NotNull String> roles,@NotEmpty @Size(max=3) List<@NotNull String> modes){}
    private final ObjectMapper json;
    InspectionScope(ObjectMapper json){this.json=json;}
    Rules defaults(){return new Rules(List.of("ROOM","PUBLIC","STORE","PLANT"),List.of("MANAGER","SUPERVISOR","STAFF","ENGINEER","STOREKEEPER","HQ"),List.of("ROUTINE","SELF","SPOT"));}
    Rules read(Object value){try{return json.readValue(value.toString(),Rules.class);}catch(Exception e){throw new IllegalStateException(e);}}
    Rules validate(Rules input){
        var rules=input==null?defaults():input;
        if(!valid(rules.locationKinds(),KINDS)||!valid(rules.roles(),ROLES)||!valid(rules.modes(),MODES))throw ApiException.invalid("适用位置类型、岗位或检查方式无效，不能重复或为空");
        if(rules.modes().contains("SPOT")&&Collections.disjoint(rules.roles(),Set.of("MANAGER","SUPERVISOR","HQ")))throw ApiException.invalid("主管抽检至少需要一个管理岗位可执行");
        return rules;
    }
    boolean roleAllowed(Rules rules,Access.Scope scope){return rules.roles().contains(scope.role())&&(!rules.modes().equals(List.of("SPOT"))||scope.manager());}
    void require(Rules rules,Access.Scope scope,String kind,String mode){
        if(!roleAllowed(rules,scope)||"SPOT".equals(mode)&&!scope.manager())throw ApiException.forbidden();
        if(!MODES.contains(mode)||!rules.modes().contains(mode)||!rules.locationKinds().contains(kind))throw ApiException.invalid("本模板不适用于所选位置类型或检查方式，请重新选择");
    }
    private boolean valid(List<String> values,Set<String> allowed){return values!=null&&!values.isEmpty()&&allowed.containsAll(values)&&new HashSet<>(values).size()==values.size();}
}
