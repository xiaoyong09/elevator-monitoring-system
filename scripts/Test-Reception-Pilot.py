"""Packaged HTTPS smoke acceptance; only the labelled local pilot installation is allowed."""
import json
from pathlib import Path
from datetime import datetime,timezone,timedelta
from uuid import uuid4
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
config=json.loads((ROOT/'.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
assert config['tenantName']=='首店试点组织（待实施核对）' and config['storeName']=='首店试点门店（空白）'
BASE=f"https://localhost:{config['httpsPort']}";checks=[];errors=[];suffix=uuid4().hex[:8]
def get(context,path):
    r=context.request.get(BASE+'/api'+path);assert r.status==200,f'{path}: HTTP {r.status}';return r.json()
def post(context,path,body,key=None):
    csrf=get(context,'/auth/csrf');r=context.request.post(BASE+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':key or str(uuid4())});assert r.status==200,f'{path}: HTTP {r.status} {r.text()[:200]}';return r.json()
def login(context,name,password):
    csrf=get(context,'/auth/csrf');r=context.request.post(BASE+'/api/auth/login',form={'username':name,'password':password},headers={csrf['header']:csrf['token']});assert r.status==200,f'login HTTP {r.status}'

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=browser.new_context(ignore_https_errors=True,viewport={'width':1440,'height':1000})
    login(manager,config['administrator'],config['administratorPassword']);me=get(manager,'/auth/me');assert not me['development']
    store=next(x['id'] for x in me['properties'] if x['code']=='PILOT-01');base=f'/properties/{store}';members=[]
    try:
        actors=[]
        for role in ['STAFF','SUPERVISOR']:
            name='pilot.acceptance.'+role.lower()+'.'+suffix;temporary='Initial_'+uuid4().hex;password='Changed_'+uuid4().hex
            uid=post(manager,base+'/administration/users',{'username':name,'displayName':'本机部署验收'+role+' '+suffix,'temporaryPassword':temporary,'role':role,'note':'仅本机标记试点的合成验收岗位'})['id'];members.append((uid,role))
            actor=browser.new_context(ignore_https_errors=True);login(actor,name,temporary);post(actor,'/auth/password',{'currentPassword':temporary,'newPassword':password});login(actor,name,password);actors.append(actor)
        worker,supervisor=actors
        room=post(manager,base+'/catalog/locations',{'name':'本机前台接收验收房 '+suffix,'kind':'ROOM'})['id']
        template=post(manager,base+'/catalog/templates',{'title':'本机打包验收品质标准 '+suffix,'kind':'QUALITY','items':[{'key':'surface','label':'可见表面','standard':'合成流程检查，不代表真实质量'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{template}/publish',{'editVersion':0,'note':'仅本机合成流程验证'})
        task=post(manager,base+'/tasks',{'locationId':room,'title':'本机打包前台接收验收 '+suffix,'description':'合成流程，不代表真实酒店','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()})['id']
        def version():return get(manager,base+f'/tasks/{task}')['version']
        def transition(actor,action,assignee=None):return post(actor,base+f'/tasks/{task}/transitions',{'version':version(),'action':action,'assigneeId':assignee,'note':'本机打包合成流程'})
        post(manager,base+f'/tasks/{task}/cleaning',{'version':version(),'cleaningType':'CHECKOUT','sourceReference':'本机前台人工来源验收','selfTemplateId':template,'spotTemplateId':template});transition(manager,'ASSIGN',members[0][0]);post(worker,base+f'/tasks/{task}/cleaning/start',{'version':version()})
        def check(actor,mode):return post(actor,base+'/inspections',{'templateId':template,'templateVersion':1,'locationId':room,'mode':mode,'results':[{'key':'surface','passed':True,'note':'合成样例'}],'cleaningTaskId':task,'cleaningRound':1,'cleaningTaskVersion':version()})['id']
        self_id=check(worker,'SELF');post(supervisor,base+f'/inspections/{self_id}/review',{'note':'本机独立自检复核'});transition(worker,'SUBMIT');spot=check(supervisor,'SPOT');post(manager,base+f'/inspections/{spot}/review',{'note':'本机独立主管复核'});transition(manager,'ACCEPT');original_version=version()
        checks.append('Packaged runtime account can register and independently complete a new cleaning using the new migration and sequence permissions')
        permission=next(x for x in get(manager,base+'/cleaning-reception/permissions')['records'] if x['user_id']==me['id'])
        post(manager,base+f"/cleaning-reception/permissions/{me['id']}",{'version':permission['version'],'enabled':True,'note':'本机管理员人工接收验收职责，独立于清洁人员'})
        page=manager.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(BASE);page.wait_for_load_state('networkidle');page.locator('nav').get_by_role('button',name='清洁交接与接收',exact=True).click();page.get_by_label('搜索接收房间或任务',exact=True).fill(suffix)
        expect(page.locator('.reception-card')).to_have_count(1);page.get_by_role('button',name='查看交接与核对',exact=True).click();dialog=page.get_by_role('dialog',name='人工接收与交接记录',exact=True)
        dialog.get_by_label('当前人工来源 / 交接凭据',exact=True).fill('本机HTTPS前台当前人工来源')
        dialog.get_by_label('接收依据 / 差异及跟进安排',exact=True).fill('合成现场核对，仅验收打包流程与持久化')
        dialog.get_by_role('checkbox',name='已核对当前人工来源、房间及现场状态，确认本次接收',exact=True).check();dialog.get_by_role('button',name='保存人工接收',exact=True).click();expect(dialog.locator('.reception-state')).to_have_text('当前依据已接收')
        checks.append('Bundled production frontend performs explicit manual reception over HTTPS and preserves the named receiver')
        record=get(manager,base+f'/cleaning-reception/{task}');assert record['total']==1 and record['latest']['received_by']==me['id'] and version()==original_version
        records=get(manager,base+'/task-records?search='+suffix);assert records['total']==0
        records=get(manager,base+'/task-records?status=ALL&search='+suffix);assert records['total']==1
        inspections=get(manager,base+'/inspection-records?search='+suffix);assert inspections['total']==2
        checks.append('Packaged paged task and inspection APIs retain matching totals and acceptance does not mutate the closed task')
        objects={'store':store,'task':task,'reception':record['latest']['id']};(ROOT/'.local/pilot/reception-acceptance-objects.json').write_text(json.dumps(objects),encoding='utf-8')
        dialog.screenshot(path=str(ROOT/'output/playwright/197-pilot-reception-https.png'))
        assert not errors,errors
    finally:
        for uid,role in members:post(manager,base+f'/administration/members/{uid}',{'version':0,'role':role,'enabled':False,'note':'本机合成验收结束，撤销新建岗位'})
    checks.append('New synthetic cleaning actors lose their store memberships after acceptance; original administrator remains usable')
    (ROOT/'output/playwright/pilot-reception-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'labelled loopback HTTPS pilot only'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
