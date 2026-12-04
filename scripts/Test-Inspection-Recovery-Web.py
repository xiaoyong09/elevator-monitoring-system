"""Development-only lost responses, refresh, exact replay and cancellation of inspections."""
import json
from pathlib import Path
from uuid import uuid4
from datetime import datetime,timedelta,timezone
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'output/playwright';OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173';SAMPLE='检查请求恢复 '+uuid4().hex[:8];checks=[];errors=[];captured=[]
def get(page,path,status=200):
    r=page.request.get(BASE+'/api'+path);assert r.status==status,f'{path}: {r.status}';return r.json()
def post(page,path,body,status=200,key=None):
    token=get(page,'/auth/csrf');r=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':key or str(uuid4())});assert r.status==status,f'{path}: {r.status} {r.text()[:150]}';return r.json()
def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000});page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name);page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword']);page.get_by_role('button',name='登录工作台',exact=True).click();expect(page.get_by_label('当前门店',exact=True)).to_be_visible();assert get(page,'/auth/me')['development'];return page
def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store)
def nav(page,name):
    page.locator('nav').get_by_role('button',name=name,exact=True).click();expect(page.get_by_role('heading',name=name,exact=True)).to_be_visible()
def form(page,outcome='现场检查通过'):
    nav(page,'检查与品质');page.locator('article.template').filter(has_text=SAMPLE).get_by_role('button',name='开始检查',exact=True).click();d=page.get_by_role('dialog');d.get_by_label('检查位置',exact=True).select_option(room);d.get_by_role('radio',name=outcome,exact=True).check()
    if outcome=='发现问题':d.get_by_label('第1项现场说明',exact=True).fill('本机合成污渍，不能用响应丢失重复生成整改')
    return d
def panel(page):return page.get_by_role('region',name='检查操作结果待核对',exact=True).last
def lost(page,path,button,commit=True):
    target=BASE+'/api'+path
    def handler(route):
        if route.request.method=='POST':
            captured.append({'key':route.request.header_value('idempotency-key'),'body':route.request.post_data_json})
            if commit:route.fetch()
            route.abort('failed')
        else:route.continue_()
    page.route(target,handler)
    with page.expect_event('requestfailed',predicate=lambda r:r.url==target and r.method=='POST'):button.click()
    expect(panel(page)).to_be_visible();page.unroute(target)
def reload(page):page.reload();page.wait_for_load_state('networkidle');enter(page);expect(panel(page)).to_be_visible()
def recover(page,action='查询原检查操作结果'):
    panel(page).get_by_role('button',name=action,exact=True).click();expect(panel(page)).to_have_count(0)
def records():return get(manager,base+'/inspection-records')['records']
def raw_check():return {'templateId':standard,'templateVersion':1,'locationId':room,'mode':'SELF','results':[{'key':'surface','passed':True,'note':''}]}
def task_version(task):return get(manager,base+f'/tasks/{task}')['version']
def open_task(page,title):
    nav(page,'任务与客需');page.get_by_role('button',name='全部',exact=True).click();page.get_by_label('搜索任务',exact=True).fill(title);page.get_by_role('button',name=title,exact=True).click();return page.get_by_role('dialog')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,'manager');me=get(manager,'/auth/me');original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01');worker_id=next(x['id'] for x in get(manager,f'/properties/{original}/reference')['people'] if x['role_code']=='STAFF')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-RECOVER-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':1,'note':'仅本机原检查请求验收'})['id'];base=f'/properties/{store}';granted=False
    try:
        post(manager,base+f'/administration/members/{worker_id}',{'version':None,'role':'STAFF','enabled':True,'note':'临时样例岗位'});granted=True
        room=post(manager,base+'/catalog/locations',{'name':'原检查恢复301','kind':'ROOM'})['id'];standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 标准','kind':'QUALITY','items':[{'key':'surface','label':'表面清洁','standard':'现场无可见污渍'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT','ROUTINE']}})['id'];post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'仅合成标准'})
        worker=login(browser,'cleaner',True);enter(worker);enter(manager)
        d=form(worker,'发现问题');lost(worker,base+'/inspections',d.get_by_role('button',name='提交检查记录',exact=True));original_request=captured[-1];assert len(records())==1 and len(get(manager,base+'/findings'))==1
        expect(d.get_by_role('button',name='提交检查记录',exact=True)).to_be_disabled();reload(worker);recover(worker);assert len(records())==1 and len(get(manager,base+'/findings'))==1
        checks.append('Committed defect submission loses its response; refresh finds its original result with one inspection and one defect only')

        before=len(records());d=form(worker);lost(worker,base+'/inspections',d.get_by_role('button',name='提交检查记录',exact=True),False);unsent=captured[-1];reload(worker);recover(worker,'以原编号重试检查操作');assert len(records())==before+1
        assert post(worker,base+'/inspections',unsent['body'],key=unsent['key'])['id'] in [r['id'] for r in records()]
        checks.append('Unsent submission survives refresh and replays its exact immutable key and body')

        accepted=post(worker,base+'/inspections',raw_check())['id'];nav(manager,'检查与品质');row=manager.get_by_role('row').filter(has=manager.get_by_text('待复核',exact=True)).filter(has_text=SAMPLE).first
        # Select the pass record explicitly rather than the earlier unresolved defect.
        rows=manager.locator('tbody tr');index=next(i for i,r in enumerate(records()) if r['id']==accepted);row=rows.nth(index)
        manager.once('dialog',lambda dialog:dialog.accept('本机独立核对，保留原结论'))
        lost(manager,base+f'/inspections/{accepted}/review',row.get_by_role('button',name='复核通过',exact=True));reload(manager);recover(manager);assert next(r for r in records() if r['id']==accepted)['status']=='ACCEPTED'
        checks.append('Independent review response lost; refresh queries the original review without a second conclusion')

        before=len(records());d=form(worker);lost(worker,base+'/inspections',d.get_by_role('button',name='提交检查记录',exact=True),False);expired=captured[-1]
        worker.evaluate("""() => {for (const k of Object.keys(sessionStorage).filter(k=>k.startsWith('hotel-inspection-pending-v1:'))){const p=JSON.parse(sessionStorage[k]);p.createdAt=Date.now()-86400001;sessionStorage[k]=JSON.stringify(p)}}""")
        reload(worker);expect(panel(worker).get_by_role('button',name='以原编号重试检查操作',exact=True)).to_be_disabled();assert worker.evaluate("Object.keys(sessionStorage).filter(k=>k.startsWith('hotel-inspection-pending-v1:')).every(k=>JSON.parse(sessionStorage[k]).body===null)")
        recover(worker,'停止原检查请求并核对结果');assert post(worker,base+'/inspections',expired['body'],409,key=expired['key'])['code']=='COMMAND_CANCELLED';assert len(records())==before
        checks.append('After 24 hours the body is scrubbed; server cancellation prevents a delayed original request before new work')

        d=form(worker);lost(worker,base+'/inspections',d.get_by_role('button',name='提交检查记录',exact=True));before=len(records());reload(worker);recover(worker,'停止原检查请求并核对结果');assert len(records())==before
        checks.append('Stopping an already committed request returns its original result and never removes the inspection')

        before=len(records());d=form(worker)
        worker.evaluate("""() => {const set=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if(k.startsWith('hotel-inspection-pending-v1:'))throw new DOMException('Blocked','QuotaExceededError');return set.call(this,k,v)}}""")
        d.get_by_role('button',name='提交检查记录',exact=True).click();expect(d.get_by_role('alert')).to_contain_text('无法保存');assert len(records())==before;assert panel(worker).count()==0
        d.get_by_role('button',name='关闭',exact=True).click();worker.reload();worker.wait_for_load_state('networkidle');enter(worker)
        checks.append('Unavailable browser storage prevents sending an inspection that could not be recovered')

        title=SAMPLE+' 清洁';task=post(manager,base+'/tasks',{'locationId':room,'title':title,'description':'合成原请求验收','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()})['id']
        post(manager,base+f'/tasks/{task}/cleaning',{'version':task_version(task),'cleaningType':'CHECKOUT','sourceReference':'合成人工交接','selfTemplateId':standard,'spotTemplateId':standard});post(manager,base+f'/tasks/{task}/transitions',{'version':task_version(task),'action':'ASSIGN','assigneeId':worker_id,'note':'合成派工'})
        d=open_task(worker,title);d.get_by_role('button',name='登记实际开工',exact=True).click();d.get_by_role('button',name='开始本轮自检',exact=True).click();check=d.locator('.cleaning-check-form');check.get_by_role('radio',name='现场检查通过',exact=True).check();lost(worker,base+'/inspections',check.get_by_role('button',name='提交检查记录',exact=True))
        reload(worker);recover(worker);d=open_task(worker,title);expect(d).to_contain_text('第1轮 · 员工自检');assert len(get(manager,base+f'/tasks/{task}/cleaning')['checks'])==1;d.get_by_role('button',name='关闭',exact=True).click()
        checks.append('Cleaning check recovery is available even after the original inline form disappears after refresh')

        d=form(worker);lost(worker,base+'/inspections',d.get_by_role('button',name='提交检查记录',exact=True),False);d.get_by_role('button',name='关闭',exact=True).click();nav(worker,'SOP知识');expect(panel(worker)).to_be_visible();worker.screenshot(path=str(OUT/'201-inspection-recovery-mobile.png'),full_page=True);assert worker.evaluate('document.documentElement.scrollWidth<=innerWidth+1');worker.locator('.mobile-logout').click();expect(worker.get_by_label('账号',exact=True)).to_be_visible();assert not worker.evaluate("Object.keys(sessionStorage).some(k=>k.startsWith('hotel-inspection-pending-v1:'))")
        checks.append('Pending request remains visible across pages on mobile; logout scrubs all pending inspection bodies')
        worker=login(browser,'cleaner',True);enter(worker);d=form(worker);lost(worker,base+'/inspections',d.get_by_role('button',name='提交检查记录',exact=True),False)
        post(manager,base+f'/administration/members/{worker_id}',{'version':0,'role':'STAFF','enabled':False,'note':'验证撤权清除请求'});granted=False;worker.reload();worker.wait_for_load_state('networkidle');expect(worker.get_by_label('当前门店',exact=True)).to_be_visible();assert not worker.evaluate("Object.keys(sessionStorage).some(k=>k.startsWith('hotel-inspection-pending-v1:'))")
        checks.append('Reload after membership revocation removes inaccessible pending command bodies')
        assert not errors,errors
    finally:
        if granted:post(manager,base+f'/administration/members/{worker_id}',{'version':0,'role':'STAFF','enabled':False,'note':'合成验收结束，撤销岗位'})
    (OUT/'inspection-recovery-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'development-only inspection recovery'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
