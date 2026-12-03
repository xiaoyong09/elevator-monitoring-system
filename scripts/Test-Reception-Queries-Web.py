"""DEVELOPMENT samples: narrow manual reception, lost-response recovery and server-side history queries."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright';OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173';SUFFIX=uuid4().hex[:8];SAMPLE='前台接收与完整查询验收 '+SUFFIX
checks,errors=[],[]

def get(page,path,status=200):
    response=page.request.get(BASE+'/api'+path)
    assert response.status==status,f'{path}: HTTP {response.status} {response.text()[:200]}'
    return response.json()

def post(page,path,body,status=200):
    token=get(page,'/auth/csrf')
    response=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})
    assert response.status==status,f'{path}: HTTP {response.status} {response.text()[:200]}'
    return response.json()

def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name);page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click();expect(page.get_by_label('当前门店',exact=True)).to_be_visible()
    assert get(page,'/auth/me')['development']
    return page

def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(store)

def nav(page,label):
    page.locator('nav').get_by_role('button',name=label,exact=True).click()
    expect(page.get_by_role('heading',name=label,exact=True)).to_be_visible()

def task(title,category='SERVICE',priority='NORMAL'):
    return post(manager,base+'/tasks',{'locationId':room,'title':title,'description':'独立合成样例，非真实酒店操作','category':category,'priority':priority,'dueAt':(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()})['id']

def version(id):return get(manager,base+f'/tasks/{id}')['version']
def move(page,id,action,assignee=None):
    return post(page,base+f'/tasks/{id}/transitions',{'version':version(id),'action':action,'note':'独立样例业务步骤','assigneeId':assignee})

def detail(page):
    page.get_by_role('button',name='查看交接与核对',exact=True).click()
    result=page.get_by_role('dialog',name='人工接收与交接记录',exact=True)
    expect(result.get_by_role('heading',name='历史接收与差异',exact=True)).to_be_visible()
    return result

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,'manager')
    me=get(manager,'/auth/me');original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    staff_id=next(x['id'] for x in people if x['role_code']=='STAFF');supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR');desk_id=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-RECEPTION-'+SUFFIX,'name':SAMPLE,'roomCount':1,'note':'本机独立接收与分页验收样例'})['id'];base=f'/properties/{store}'
    grants=[]
    try:
        for uid,role in [(staff_id,'STAFF'),(supervisor_id,'SUPERVISOR'),(desk_id,'STAFF')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅本次独立新店临时岗位'});grants.append((uid,role))
        room=post(manager,base+'/catalog/locations',{'name':'接收验收301','kind':'ROOM'})['id']
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 清洁标准','kind':'QUALITY','items':[{'key':'surface','label':'表面清洁','standard':'人工观察无可见污渍'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'合成检查标准，待现场另行签认'})
        cleaning=task(SAMPLE+' 退房清洁','CLEANING')
        post(manager,base+f'/tasks/{cleaning}/cleaning',{'version':version(cleaning),'cleaningType':'CHECKOUT','sourceReference':'前台人工退房确认样例-301','selfTemplateId':standard,'spotTemplateId':standard})
        move(manager,cleaning,'ASSIGN',staff_id)
        worker=login(browser,'cleaner');supervisor=login(browser,'supervisor')
        post(worker,base+f'/tasks/{cleaning}/cleaning/start',{'version':version(cleaning)})
        def check(page,mode):
            return post(page,base+'/inspections',{'templateId':standard,'templateVersion':1,'locationId':room,'mode':mode,'results':[{'key':'surface','passed':True,'note':'合成实测'}],'cleaningTaskId':cleaning,'cleaningRound':1,'cleaningTaskVersion':version(cleaning)})['id']
        self_id=check(worker,'SELF');post(supervisor,base+f'/inspections/{self_id}/review',{'note':'独立核对自检'})
        move(worker,cleaning,'SUBMIT');spot=check(supervisor,'SPOT');post(manager,base+f'/inspections/{spot}/review',{'note':'独立核对主管检查'});move(manager,cleaning,'ACCEPT')
        enter(manager);nav(manager,'清洁交接与接收')
        expect(manager.locator('.reception-card')).to_have_count(1)
        manager.get_by_role('button',name='接收人员授权',exact=True).click()
        permissions=manager.get_by_role('dialog',name='接收人员专项授权',exact=True)
        permissions.locator('.reception-permission').filter(has_text='王工程师').get_by_role('button',name='调整授权',exact=True).click()
        permissions.get_by_label('接收授权状态',exact=True).select_option('true');permissions.get_by_label('授权或停用依据',exact=True).fill('指定独立前台接收职责，不扩大工单权限')
        permissions.get_by_role('button',name='保存接收授权',exact=True).click();expect(permissions.locator('form')).to_have_count(0)
        permissions.get_by_role('button',name='关闭',exact=True).click()
        checks.append('Manager assigns a narrow reception duty through the UI after actual cleaning self/spot/review/acceptance')

        desk=login(browser,'engineer',True);enter(desk);nav(desk,'清洁交接与接收');d=detail(desk)
        expect(d.get_by_role('button',name='查看原清洁任务',exact=True)).to_have_count(0)
        get(desk,base+f'/tasks/{cleaning}',404);get(desk,base+f'/tasks/{cleaning}/evidence',404)
        d.get_by_label('当前人工来源 / 交接凭据',exact=True).fill('301当前前台交接样例')
        d.get_by_label('接收依据 / 差异及跟进安排',exact=True).fill('核对当前来源与本轮验收，合成现场确认')
        d.get_by_role('checkbox',name='已核对当前人工来源、房间及现场状态，确认本次接收',exact=True).check()
        target=BASE+'/api'+base+f'/cleaning-reception/{cleaning}'
        def lose(route):
            if route.request.method=='POST':route.fetch();route.abort('failed')
            else:route.continue_()
        desk.route(target,lose)
        with desk.expect_event('requestfailed',predicate=lambda request:request.url==target and request.method=='POST'):
            d.get_by_role('button',name='保存人工接收',exact=True).click()
        expect(desk.get_by_role('region',name='待确认的接收请求',exact=True)).to_be_visible()
        expect(d.get_by_role('alert')).to_be_visible()
        desk.unroute(target);desk.reload();desk.wait_for_load_state('networkidle');enter(desk);nav(desk,'清洁交接与接收');d=detail(desk)
        expect(desk.get_by_role('region',name='待确认的接收请求',exact=True)).to_be_visible()
        d.get_by_role('button',name='核对原请求结果',exact=True).click()
        expect(desk.get_by_role('region',name='待确认的接收请求',exact=True)).to_have_count(0)
        expect(d.locator('.reception-state')).to_have_text('当前依据已接收')
        assert get(desk,base+f'/cleaning-reception/{cleaning}')['total']==1
        assert not desk.evaluate("Object.keys(sessionStorage).some(k=>k.startsWith('hotel-reception-pending-v1:'))")
        d.screenshot(path=str(OUT/'194-reception-mobile-recovered.png'))
        assert desk.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        checks.append('A committed reception response is lost; reload restores the original request, receipt lookup finds one record and clears the tab cache')

        issue=task('本房新增重大隐患样例','SAFETY','CRITICAL')
        d.get_by_role('button',name='重新核对当前依据',exact=True).click();expect(d.locator('.reception-state')).to_have_text('依据变化，需重新核对')
        expect(d.get_by_label('交接处理',exact=True)).to_have_value('DIFFERENCE')
        d.get_by_label('当前人工来源 / 交接凭据',exact=True).fill('301新隐患人工核实')
        d.get_by_label('接收依据 / 差异及跟进安排',exact=True).fill('新隐患交店长跟进，保留原接收，不作为当前放行')
        d.get_by_role('button',name='保存交接差异',exact=True).click();expect(d.locator('.reception-history')).to_have_count(2)
        d.screenshot(path=str(OUT/'195-reception-new-blocker.png'))
        d.get_by_role('button',name='关闭',exact=True).click()
        checks.append('A new critical issue invalidates the old current reception; the receiver can only record a separate difference and original history remains')

        prefix='分页-'+SUFFIX;oldest=task(prefix+'-最早未完')
        for i in range(205):task(prefix+f'-{i:03d}')
        nav(manager,'任务与客需');manager.get_by_label('搜索任务',exact=True).fill(prefix)
        pager=manager.get_by_role('navigation',name='记录分页',exact=True);expect(pager).to_contain_text('共 206 项')
        for i in range(10):
            pager.get_by_role('button',name='下一页',exact=True).click();expect(pager).to_contain_text(f'第 {i+2} / 11 页')
        expect(manager.get_by_role('button',name=prefix+'-最早未完',exact=True)).to_be_visible()
        manager.get_by_label('搜索任务',exact=True).fill(prefix+'-最早未完');expect(pager).to_contain_text('共 1 项');expect(pager).to_contain_text('第 1 / 1 页')
        manager.get_by_label('登记起始日期',exact=True).fill('2099-01-01');expect(pager).to_contain_text('共 0 项')
        checks.append('Server task search, eleven pages and date filtering recover an old open task beyond the legacy 200-row limit')

        nav(manager,'待办与通知');manager.get_by_label('搜索待办任务或位置',exact=True).fill(prefix)
        expect(manager.get_by_role('navigation',name='记录分页',exact=True)).to_contain_text('共 206 项')
        manager.get_by_label('筛选待办',exact=True).select_option('review');expect(manager.get_by_role('navigation',name='记录分页',exact=True)).to_contain_text('共 0 项')
        expect(manager.locator('.inbox-summary').first).to_contain_text('207')
        checks.append('Workbench filters run on the server before pagination; global summary retains all 207 visible open tasks')

        routine=post(manager,base+'/catalog/templates',{'title':'分页检查标准-'+SUFFIX,'kind':'QUALITY','items':[{'key':'surface','label':'可见表面','standard':'合成检查标准'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','MANAGER'],'modes':['ROUTINE']}})['id']
        post(manager,base+f'/catalog/templates/{routine}/publish',{'editVersion':0,'note':'合成分页检查标准'})
        for i in range(105):post(worker,base+'/inspections',{'templateId':routine,'templateVersion':1,'locationId':room,'mode':'ROUTINE','results':[{'key':'surface','passed':True,'note':'合成分页数据'}]})
        nav(manager,'检查与品质');manager.get_by_label('搜索检查记录',exact=True).fill('分页检查标准-'+SUFFIX)
        pager=manager.get_by_role('navigation',name='记录分页',exact=True);expect(pager).to_contain_text('共 105 项')
        for i in range(5):pager.get_by_role('button',name='下一页',exact=True).click();expect(pager).to_contain_text(f'第 {i+2} / 6 页')
        assert manager.locator('tbody tr').count()==5
        manager.get_by_label('筛选检查方式',exact=True).select_option('SPOT');expect(pager).to_contain_text('共 0 项')
        manager.get_by_label('筛选检查方式',exact=True).select_option('ROUTINE');expect(pager).to_contain_text('第 1 / 6 页')
        manager.screenshot(path=str(OUT/'196-inspections-paged-desktop.png'),full_page=True)
        checks.append('Inspection history retrieves all 105 matching checks through six pages and resets page when mode changes')

        post(manager,base+f'/cleaning-reception/permissions/{desk_id}',{'version':0,'enabled':False,'note':'结束本机接收职责验收'})
        get(desk,base+f'/cleaning-reception/{cleaning}',403)
        desk.get_by_role('button',name='刷新接收清单',exact=True).click()
        expect(desk.locator('nav').get_by_role('button',name='清洁交接与接收',exact=True)).to_have_count(0)
        checks.append('Revoking the narrow reception permission blocks the known detail ID and removes the navigation on refresh')
        assert not errors,errors
    finally:
        for uid,role in grants:post(manager,base+f'/administration/members/{uid}',{'version':0,'role':role,'enabled':False,'note':'独立样例验收结束，撤销临时岗位'})
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'development synthetic reception and record paging; no PMS writeback or hotel acceptance'}
    (OUT/'reception-queries-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
