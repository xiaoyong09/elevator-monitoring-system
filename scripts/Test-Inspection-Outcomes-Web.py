"""DEVELOPMENT-only exception outcomes and task-action recovery. Synthetic data in a new store."""
import json
from datetime import datetime,timedelta,timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'output/playwright';OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173';SAMPLE='检查例外与操作恢复 '+uuid4().hex[:8];checks=[];errors=[]
def get(page,path,status=200):
    r=page.request.get(BASE+'/api'+path);assert r.status==status,f'{path}: {r.status} {r.text()[:150]}';return r.json()
def post(page,path,body,status=200):
    token=get(page,'/auth/csrf');r=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())});assert r.status==status,f'{path}: {r.status} {r.text()[:150]}';return r.json()
def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name);page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword']);page.get_by_role('button',name='登录工作台',exact=True).click();expect(page.get_by_label('当前门店',exact=True)).to_be_visible();assert get(page,'/auth/me')['development'];return page
def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store)
def nav(page,label):
    page.locator('nav').get_by_role('button',name=label,exact=True).click();expect(page.get_by_role('heading',name=label,exact=True)).to_be_visible()
def open_task(page,title):
    nav(page,'任务与客需');page.get_by_role('button',name='全部',exact=True).click();page.get_by_label('搜索任务',exact=True).fill(title);page.get_by_role('button',name=title,exact=True).click();d=page.get_by_role('dialog');expect(d.locator('.detail-title')).to_contain_text(title);return d
def close(page):page.get_by_role('dialog').get_by_role('button',name='关闭',exact=True).click()
def create(title,category='SERVICE'):
    return post(manager,base+'/tasks',{'locationId':room,'title':title,'description':'合成样例，不代表真实酒店事实','category':category,'priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=3)).isoformat()})['id']
def version(task):return get(manager,base+f'/tasks/{task}')['version']
def transition(actor,task,action):return post(actor,base+f'/tasks/{task}/transitions',{'version':version(task),'action':action,'note':'本机合成流程独立核对'})
def lost(page,path,button,commit=True):
    target=BASE+'/api'+path
    def handler(route):
        if route.request.method=='POST':
            if commit:route.fetch()
            route.abort('failed')
        else:route.continue_()
    page.route(target,handler)
    with page.expect_event('requestfailed',predicate=lambda r:r.url==target and r.method=='POST'):
        button.click()
    d=page.get_by_role('dialog');expect(d.get_by_role('region',name='任务操作结果待核对',exact=True)).to_be_visible();expect(d.get_by_role('alert').first).to_be_visible();page.unroute(target)
def recover_after_reload(page,title,retry=False):
    page.reload();page.wait_for_load_state('networkidle');enter(page);d=open_task(page,title)
    panel=d.get_by_role('region',name='任务操作结果待核对',exact=True);expect(panel).to_be_visible()
    panel.get_by_role('button',name='以原编号重试任务操作' if retry else '查询原任务操作结果',exact=True).click();expect(panel).to_have_count(0);return d

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,'manager');me=get(manager,'/auth/me');original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people'];worker_id=next(x['id'] for x in people if x['role_code']=='STAFF');supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-OUTCOME-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':1,'note':'仅本次本机检查例外与恢复验收'})['id'];base=f'/properties/{store}';grants=[]
    try:
        for uid,role in [(worker_id,'STAFF'),(supervisor_id,'SUPERVISOR')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'本机新样例店临时岗位'});grants.append((uid,role))
        room=post(manager,base+'/catalog/locations',{'name':'例外验收301','kind':'ROOM'})['id']
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 品质标准','kind':'QUALITY','items':[{'key':'surface','label':'表面清洁','standard':'现场观察无明显污渍'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT','ROUTINE']}})['id'];post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'合成标准，现场批准另验'})
        worker=login(browser,'cleaner',True);supervisor=login(browser,'supervisor');enter(worker);enter(supervisor);enter(manager)

        nav(worker,'检查与品质');worker.locator('article.template').filter(has_text=SAMPLE).get_by_role('button',name='开始检查',exact=True).click();d=worker.get_by_role('dialog');d.get_by_label('检查位置',exact=True).select_option(room)
        assert d.get_by_role('radio',checked=True).count()==0
        d.get_by_role('radio',name='不适用',exact=True).check();d.get_by_role('button',name='提交检查记录',exact=True).click();assert not d.get_by_label('第1项原因',exact=True).evaluate('(el)=>el.checkValidity()')
        d.get_by_label('第1项原因',exact=True).fill('现场没有此设施，需管理者核对适用标准，不表示现场合格');d.get_by_role('button',name='提交检查记录',exact=True).click();expect(d).not_to_be_visible()
        records=get(worker,base+'/inspection-records');assert records['total']==1 and records['records'][0]['results'][0]['outcome']=='NOT_APPLICABLE'
        assert get(manager,base+'/findings')==[]
        expect(worker.locator('tbody')).to_contain_text('0 个不合格项 · 1 个未检查例外')
        worker.locator('tbody').get_by_role('button',name=SAMPLE+' 品质标准',exact=True).click();d=worker.get_by_role('dialog');expect(d).to_contain_text('原因：现场没有此设施');d.screenshot(path=str(OUT/'198-inspection-exception-mobile.png'));assert worker.evaluate('document.documentElement.scrollWidth<=innerWidth+1');close(worker)
        checks.append('All outcomes start unselected; not-applicable requires a reason, is shown separately from defects, and creates no invented defect')
        record=records['records'][0]['id'];post(manager,base+f'/inspections/{record}/review',{'note':'例外不作为合格'},409)
        checks.append('Independent review cannot turn the unperformed item into an accepted inspection')

        title=SAMPLE+' 清洁';task=create(title,'CLEANING');post(manager,base+f'/tasks/{task}/cleaning',{'version':version(task),'cleaningType':'CHECKOUT','sourceReference':'前台本机人工来源','selfTemplateId':standard,'spotTemplateId':standard});post(manager,base+f'/tasks/{task}/transitions',{'version':version(task),'action':'ASSIGN','assigneeId':worker_id,'note':'合成派工'})
        d=open_task(worker,title);lost(worker,base+f'/tasks/{task}/cleaning/start',d.get_by_role('button',name='登记实际开工',exact=True))
        assert get(manager,base+f'/tasks/{task}/cleaning')['job']['started_at']
        d=recover_after_reload(worker,title);expect(d.get_by_role('button',name='开始本轮自检',exact=True)).to_be_visible()
        assert sum(x['action']=='CLEANING_START' for x in get(manager,base+f'/tasks/{task}')['events'])==1
        checks.append('Committed start response lost; after refresh the original receipt recovers the one start event')
        d.get_by_role('button',name='开始本轮自检',exact=True).click();form=d.locator('.cleaning-check-form');assert form.get_by_role('radio',checked=True).count()==0
        form.get_by_role('radio',name='不可检查',exact=True).check();form.get_by_label('第1项原因',exact=True).fill('维修封闭无法进入，留原原因待管理者重排');form.get_by_role('button',name='提交检查记录',exact=True).click();expect(form).not_to_be_visible()
        d.get_by_label('操作说明 / 验收结果',exact=True).fill('异常原因交管理者核实，不能交房');d.get_by_role('button',name='提交验收',exact=True).click();expect(d.locator('.detail-title')).to_contain_text('待验收');close(worker)
        post(manager,base+f'/tasks/{task}/transitions',{'version':version(task),'action':'ACCEPT','note':'例外不得放行'},409)
        transition(manager,task,'REJECT');d=open_task(worker,title);expect(d.locator('.cleaning-task')).to_contain_text('第2轮');expect(d.locator('.cleaning-history')).to_contain_text('不可检查');close(worker)
        checks.append('Uncheckable cleaning self-check retains the original reason, blocks acceptance and moves to a fresh rework round')

        post(worker,base+f'/tasks/{task}/cleaning/start',{'version':version(task)})
        def check(actor,mode):
            return post(actor,base+'/inspections',{'templateId':standard,'templateVersion':1,'locationId':room,'mode':mode,'results':[{'key':'surface','passed':True,'outcome':'PASS','note':'维修结束本轮重新实际检查'}],'cleaningTaskId':task,'cleaningRound':2,'cleaningTaskVersion':version(task)})['id']
        self_id=check(worker,'SELF');post(supervisor,base+f'/inspections/{self_id}/review',{'note':'独立核对新轮自检'});transition(worker,task,'SUBMIT');spot=check(supervisor,'SPOT');post(manager,base+f'/inspections/{spot}/review',{'note':'独立核对新轮抽检'})
        d=open_task(manager,title);d.get_by_label('操作说明 / 验收结果',exact=True).fill('新轮已实际检查及独立复核后验收')
        lost(manager,base+f'/tasks/{task}/transitions',d.get_by_role('button',name='验收并关闭',exact=True))
        d=recover_after_reload(manager,title);expect(d.locator('.detail-title')).to_contain_text('已关闭');state=get(manager,base+f'/tasks/{task}/cleaning');assert state['job']['acceptance_snapshot']['round']==2 and all(x['results'][0]['outcome']=='PASS' for x in state['job']['acceptance_snapshot']['checks'])
        assert sum(x['action']=='ACCEPT' for x in get(manager,base+f'/tasks/{task}')['events'])==1
        d.screenshot(path=str(OUT/'199-cleaning-rework-acceptance-recovered.png'));close(manager)
        checks.append('Fresh round self/spot checks permit independent acceptance; lost acceptance response recovers after refresh without a second close')

        service_title=SAMPLE+' 报事';service=create(service_title)
        post(manager,base+f'/tasks/{service}/transitions',{'version':0,'action':'ASSIGN','assigneeId':worker_id,'note':'合成恢复场景'})
        d=open_task(worker,service_title);d.get_by_label('操作说明 / 验收结果',exact=True).fill('样例等待外部条件')
        lost(worker,base+f'/tasks/{service}/transitions',d.get_by_role('button',name='等待外部条件',exact=True),commit=False)
        assert get(manager,base+f'/tasks/{service}')['status']=='IN_PROGRESS'
        d=recover_after_reload(worker,service_title,retry=True);expect(d.locator('.detail-title')).to_contain_text('等待条件')
        assert sum(x['action']=='WAIT' for x in get(manager,base+f'/tasks/{service}')['events'])==1
        checks.append('Request lost before reaching the server can be retried after refresh with its original number and content')
        d.get_by_label('操作说明 / 验收结果',exact=True).fill('结果待确认时退出应清除正文');lost(worker,base+f'/tasks/{service}/transitions',d.get_by_role('button',name='恢复处理',exact=True),commit=False);close(worker)
        worker.locator('.mobile-logout').click();expect(worker.get_by_label('账号',exact=True)).to_be_visible();assert not worker.evaluate("Object.keys(sessionStorage).some(k=>k.startsWith('hotel-task-action-pending-v1:'))")
        checks.append('Logout clears pending task-action bodies and prevents another account from inheriting a replay')
        assert not errors,errors
    finally:
        for uid,role in grants:post(manager,base+f'/administration/members/{uid}',{'version':0,'role':role,'enabled':False,'note':'本机合成验收结束，撤销临时岗位'})
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'development-only outcome and task-action recovery'}
    (OUT/'inspection-outcomes-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
