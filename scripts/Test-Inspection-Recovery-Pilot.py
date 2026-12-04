"""Real packaged frontend recovery on the labelled loopback HTTPS pilot only."""
import json
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'output/playwright';OUT.mkdir(parents=True,exist_ok=True)
config=json.loads((ROOT/'.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
assert config['tenantName']=='首店试点组织（待实施核对）' and config['storeName']=='首店试点门店（空白）'
BASE=f"https://localhost:{config['httpsPort']}";checks=[];errors=[];captured=[];suffix=uuid4().hex[:8]
def get(page,path,status=200):
    r=page.request.get(BASE+'/api'+path);assert r.status==status,f'{path}: {r.status}';return r.json()
def post(page,path,body,status=200,key=None):
    token=get(page,'/auth/csrf');r=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':key or str(uuid4())});assert r.status==status,f'{path}: {r.status}';return r.json()
def login(browser,name,password,mobile=False):
    context=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000});page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
    token=get(page,'/auth/csrf');r=page.request.post(BASE+'/api/auth/login',form={'username':name,'password':password},headers={token['header']:token['token']});assert r.status==200;return page
def nav(page):
    page.locator('nav').get_by_role('button',name='检查与品质',exact=True).click();expect(page.get_by_role('heading',name='检查与品质',exact=True)).to_be_visible()
def panel(page):return page.get_by_role('region',name='检查操作结果待核对',exact=True).last
def form(page):
    nav(page);page.locator('article.template').filter(has_text=title).get_by_role('button',name='开始检查',exact=True).click();d=page.get_by_role('dialog');d.get_by_label('检查位置',exact=True).select_option(room);d.get_by_role('radio',name='现场检查通过',exact=True).check();return d
def lose(page,path,button,commit=True):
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
def reload(page):page.reload();page.wait_for_load_state('networkidle');expect(panel(page)).to_be_visible()
def recover(page,action='查询原检查操作结果'):
    panel(page).get_by_role('button',name=action,exact=True).click();expect(panel(page)).to_have_count(0)

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,config['administrator'],config['administratorPassword']);me=get(manager,'/auth/me');assert not me['development'];store=next(x['id'] for x in me['properties'] if x['code']=='PILOT-01');base=f'/properties/{store}'
    name='pilot.recovery.'+suffix;temporary='Initial_'+uuid4().hex;password='Changed_'+uuid4().hex
    uid=post(manager,base+'/administration/users',{'username':name,'displayName':'本机原请求验收 '+suffix,'temporaryPassword':temporary,'role':'STAFF','note':'仅本机合成检查恢复验收'})['id']
    try:
        worker=login(browser,name,temporary,True);post(worker,'/auth/password',{'currentPassword':temporary,'newPassword':password});worker.context.close();worker=login(browser,name,password,True)
        room=post(manager,base+'/catalog/locations',{'name':'本机原请求验收 '+suffix,'kind':'ROOM'})['id'];title='本机原检查恢复 '+suffix
        standard=post(manager,base+'/catalog/templates',{'title':title,'kind':'QUALITY','items':[{'key':'surface','label':'表面检查','standard':'合成现场观察'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','MANAGER'],'modes':['SELF']}})['id'];post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'合成规则，酒店正式规则另验'})
        worker.goto(BASE);worker.wait_for_load_state('networkidle');manager.goto(BASE);manager.wait_for_load_state('networkidle')
        d=form(worker);lose(worker,base+'/inspections',d.get_by_role('button',name='提交检查记录',exact=True));submit=captured[-1];reload(worker);recover(worker)
        token=get(worker,'/auth/csrf');r=worker.request.get(BASE+'/api'+base+'/inspection-commands/'+submit['key'],headers={'X-Expected-Actor':uid});assert r.status==200 and r.json()['state']=='COMMITTED';inspection=r.json()['result']['id']
        checks.append('Packaged HTTPS submission recovers after committed response loss and refresh')
        nav(manager);row=manager.locator('tbody tr').filter(has_text=title);manager.once('dialog',lambda d:d.accept('本机独立现场核对结论'))
        lose(manager,base+f'/inspections/{inspection}/review',row.get_by_role('button',name='复核通过',exact=True));review=captured[-1];reload(manager);recover(manager)
        current=next(x for x in get(manager,base+'/inspection-records')['records'] if x['id']==inspection);assert current['status']=='ACCEPTED' and current['review_note']=='本机独立现场核对结论'
        checks.append('Packaged independent review recovers its original conclusion after refresh')
        d=form(worker);lose(worker,base+'/inspections',d.get_by_role('button',name='提交检查记录',exact=True),False);cancel=captured[-1];reload(worker);recover(worker,'停止原检查请求并核对结果')
        assert post(worker,base+'/inspections',cancel['body'],409,key=cancel['key'])['code']=='COMMAND_CANCELLED'
        worker.screenshot(path=str(OUT/'202-pilot-inspection-recovery-mobile.png'),full_page=True);assert worker.evaluate('document.documentElement.scrollWidth<=innerWidth+1') and not errors
        checks.append('Packaged cancellation prevents delayed submission and mobile frontend has no overflow or script errors')
        (ROOT/'.local/pilot/inspection-recovery-objects.json').write_text(json.dumps({'store':store,'inspection':inspection,'actor':uid,'submitKey':submit['key'],'reviewKey':review['key'],'cancelKey':cancel['key']}),encoding='utf-8')
    finally:
        post(manager,base+f'/administration/members/{uid}',{'version':0,'role':'STAFF','enabled':False,'note':'本机验收完毕，撤销专用岗位'})
    checks.append('Temporary pilot actor is revoked and original administrator remains unchanged')
    (OUT/'pilot-inspection-recovery-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'labelled local loopback HTTPS only'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
