package cn.hotel.ops;

import java.nio.charset.StandardCharsets;
import java.util.*;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Profile;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

@Component @Profile("dev & !pilot & !bootstrap")
class DevelopmentSeed implements ApplicationRunner {
    private final JdbcTemplate db;private final PasswordEncoder encoder;private final String password;
    DevelopmentSeed(JdbcTemplate db,PasswordEncoder encoder,@Value("${ops.demo-password}")String password){this.db=db;this.encoder=encoder;this.password=password;}
    static UUID id(String value){return UUID.nameUUIDFromBytes(("hotel-ops-demo:"+value).getBytes(StandardCharsets.UTF_8));}
    @Override @Transactional public void run(ApplicationArguments args){
        if(password.length()<16)throw new IllegalStateException("Development seed requires OPS_DEMO_PASSWORD of at least 16 characters");
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM tenants WHERE id=?)",Boolean.class,id("tenant")))){
            db.update("INSERT INTO tenant_administrators(tenant_id,user_id) VALUES(?,?) ON CONFLICT DO NOTHING",id("tenant"),id("manager"));return;
        }
        UUID tenant=id("tenant"),other=id("other-tenant");
        db.update("INSERT INTO tenants(id,name) VALUES(?,?),(?,?)",tenant,"样例酒店管理集团（开发数据）",other,"隔离验证客户（开发数据）");
        for(String name:List.of("manager","supervisor","cleaner","engineer","stock")){
            String display=switch(name){case "manager"->"陈店长";case "supervisor"->"周主管";case "cleaner"->"李阿姨";case "engineer"->"王工程师";default->"林库管";};
            db.update("INSERT INTO app_users(id,tenant_id,username,display_name,password_hash) VALUES(?,?,?,?,?)",id(name),tenant,name,display,encoder.encode(password));
        }
        db.update("INSERT INTO tenant_administrators(tenant_id,user_id) VALUES(?,?)",tenant,id("manager"));
        db.update("INSERT INTO app_users(id,tenant_id,username,display_name,password_hash) VALUES(?,?,?,?,?)",id("outsider"),other,"outsider","其他客户管理员",encoder.encode(password));
        for(int n=1;n<=2;n++){
            String site="site"+n;UUID property=id(site);
            db.update("INSERT INTO properties(id,tenant_id,name,code,room_count) VALUES(?,?,?,?,?)",property,tenant,n==1?"深圳湾样板店（演示）":"南山验证店（演示）","DEMO-0"+n,n==1?39:52);
            for(String user:List.of("manager","supervisor","cleaner","engineer","stock")){
                if(n==2&&!Set.of("manager","supervisor").contains(user))continue;
                String role=switch(user){case "manager"->"MANAGER";case "supervisor"->"SUPERVISOR";case "cleaner"->"STAFF";case "engineer"->"ENGINEER";default->"STOREKEEPER";};
                db.update("INSERT INTO memberships(tenant_id,property_id,user_id,role_code) VALUES(?,?,?,?)",tenant,property,id(user),role);
            }
            for(String location:List.of("301","302","308","走廊","总仓","楼层库")){
                String kind=location.equals("总仓")||location.equals("楼层库")?"STORE":location.equals("走廊")?"PUBLIC":"ROOM";
                db.update("INSERT INTO locations(id,tenant_id,property_id,name,kind) VALUES(?,?,?,?,?)",id(site+location),tenant,property,location,kind);
            }
            db.update("INSERT INTO assets(id,tenant_id,property_id,location_id,name,code,model,warranty_until) VALUES(?,?,?,?,?,?,?,current_date+180)",id(site+"ac"),tenant,property,id(site+"308"),"308空调","AC-308","待现场确认型号（样例）");
            for(int k=1;k<=3;k++){
                String item="item"+k;String itemName=k==1?"瓶装水 550ml":k==2?"环保拖鞋":"清洁剂";
                db.update("INSERT INTO items(id,tenant_id,property_id,code,name,unit,reference_price,minimum_quantity) VALUES(?,?,?,?,?,?,?,?)",id(site+item),tenant,property,"SKU-00"+k,itemName,k==1?"瓶":k==2?"双":"升",k==1?1.2:k==2?2.5:18,20);
                int received=n==1?120:180,consumed=k*8*n;
                db.update("INSERT INTO stock_balances(tenant_id,property_id,item_id,location_id,quantity) VALUES(?,?,?,?,?)",tenant,property,id(site+item),id(site+"总仓"),received-consumed);
                db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,to_location_id,kind,quantity,reference_unit_price,note,actor_id) VALUES(?,?,?,?,?,'RECEIPT',?,?,'开发样例期初收货',?)",id(site+item+"received"),tenant,property,id(site+item),id(site+"总仓"),received,k==1?1.2:k==2?2.5:18,id("manager"));
                db.update("INSERT INTO stock_movements(id,tenant_id,property_id,item_id,from_location_id,kind,quantity,reference_unit_price,note,actor_id) VALUES(?,?,?,?,?,'CONSUME',?,?,'开发样例班次耗用',?)",id(site+item+"used"),tenant,property,id(site+item),id(site+"总仓"),consumed,k==1?1.2:k==2?2.5:18,id("manager"));
            }
            String safety="[{\"key\":\"passage\",\"label\":\"通道未见堆物或明显阻挡\"},{\"key\":\"water\",\"label\":\"地面未见积水与明显滑倒风险\"}]";
            String quality="[{\"key\":\"surface\",\"label\":\"床面与可见表面清洁\"},{\"key\":\"supplies\",\"label\":\"规定备品齐全、外观完好\"}]";
            for(String kind:List.of("safety","quality"))db.update("INSERT INTO inspection_template_series(id,tenant_id,property_id,last_version) VALUES(?,?,?,1)",id(site+kind),tenant,property);
            db.update("INSERT INTO inspection_templates(id,tenant_id,property_id,series_id,title,kind,version,items,published,state) VALUES(?,?,?,?,'公区可见问题巡查（演示标准）','SAFETY',1,?::jsonb,true,'PUBLISHED')",id(site+"safety"),tenant,property,id(site+"safety"),safety);
            db.update("INSERT INTO inspection_templates(id,tenant_id,property_id,series_id,title,kind,version,items,published,state) VALUES(?,?,?,?,'客房外观自检（演示标准）','QUALITY',1,?::jsonb,true,'PUBLISHED')",id(site+"quality"),tenant,property,id(site+"quality"),quality);
            for(int k=1;k<=3;k++){
                UUID task=id(site+"task"+k);String category=k==1?"SAFETY":k==2?"MAINTENANCE":"CLEANING";
                String title=k==1?"走廊堆放杂物待清理":k==2?"308空调制冷待检查":"301退房清洁";
                db.update("INSERT INTO tasks(id,tenant_id,property_id,location_id,asset_id,title,description,category,priority,status,created_by,assignee_id,due_at) VALUES(?,?,?,?,?,?,?,?,?,'IN_PROGRESS',?,?,now()+interval '2 hours')",
                    task,tenant,property,id(site+(k==1?"走廊":k==2?"308":"301")),k==2?id(site+"ac"):null,title,"开发样例任务，需现场核实后才能作为正式记录",category,k==1?"HIGH":"NORMAL",id("manager"),id(n==2?"supervisor":k==2?"engineer":"cleaner"));
                db.update("INSERT INTO task_events(id,tenant_id,property_id,task_id,actor_id,action,to_status,note) VALUES(?,?,?,?,?,'SEED','IN_PROGRESS','开发样例初始化')",UUID.randomUUID(),tenant,property,task,id("manager"));
                if(k==1)db.update("INSERT INTO findings(id,tenant_id,property_id,task_id,severity) VALUES(?,?,?,?,'HIGH')",id(site+"finding"),tenant,property,task);
            }
        }
        db.update("INSERT INTO properties(id,tenant_id,name,code,room_count) VALUES(?,?,?,'OTHER-01',20)",id("other-site"),other,"其他客户隔离店（演示）");
        db.update("INSERT INTO memberships(tenant_id,property_id,user_id,role_code) VALUES(?,?,?,'MANAGER')",other,id("other-site"),id("outsider"));
        db.update("INSERT INTO locations(id,tenant_id,property_id,name,kind) VALUES(?,?,?,'101','ROOM')",id("other-room"),other,id("other-site"));
    }
}
