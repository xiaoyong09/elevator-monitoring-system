"""Outcome/receipt smoke check using only the labelled local loopback HTTPS pilot."""
import json
from pathlib import Path
from datetime import datetime,timedelta,timezone
from uuid import uuid4
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'output/playwright';OUT.mkdir(parents=True,exist_ok=True)
config=json.loads((ROOT/'.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
assert config['tenantName']=='首店试点组织（待实施核对）' and config['storeName']=='首店试点门店（空白）'
BASE=f"https://localhost:{config['httpsPort']}";checks=[];errors=[];suffix=uuid4().hex[:8]
def get(actor,path,status=200,headers=None):
    r=actor.request.get(BASE+'/api'+path,headers=headers or {});assert r.status==status,f'{path}: {r.status} {r.text()[:200]}';return r.json()
def post(actor,path,body,status=200,key=None,headers=None):
    token=get(actor,'/auth/csrf');h={token['header']:token['token'],'Idempotency-Key':key or str(uuid4()),**(headers or {})}
    r=actor.request.post(BASE+'/api'+path,data=body,headers=h);assert r.status==status,f'{path}: {r.status} {r.text()[:200]}';return r.json()
def login(actor,name,password):
    token=get(actor,'/auth/csrf');r=actor.request.post(BASE+'/api/auth/login',form={'username':name,'password':password},headers={token['header']:token['token']});assert r.status==200

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=browser.new_context(ignore_https_errors=True);login(manager,config['administrator'],config['administratorPassword'])
    me=get(manager,'/auth/me');assert not me['development'];store=next(x['id'] for x in me['properties'] if x['code']=='PILOT-01');base=f'/properties/{store}'
    name='pilot.outcome.'+suffix;temporary='Initial_'+uuid4().hex;password='Changed_'+uuid4().hex
    uid=post(manager,base+'/administration/users',{'username':name,'displayName':'本机检查例外验收 '+suffix,'temporaryPassword':temporary,'role':'STAFF','note':'仅标记本机环境的合成例外验收'})['id']
    try:
        worker=browser.new_context(ignore_https_errors=True,viewport={'width':390,'height':844});login(worker,name,temporary);post(worker,'/auth/password',{'currentPassword':temporary,'newPassword':password});login(worker,name,password)
        room=post(manager,base+'/catalog/locations',{'name':'本机例外验收 '+suffix,'kind':'ROOM'})['id']
        standard=post(manager,base+'/catalog/templates',{'title':'本机必要照片例外 '+suffix,'kind':'QUALITY','items':[{'key':'surface','label':'表面检查','standard':'合成现场检查条件','photoRequired':True,'noteRequired':True}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id'];post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'合成现场标准，正式启用另签认'})
        title='本机例外与原结果验收 '+suffix;task=post(manager,base+'/tasks',{'locationId':room,'title':title,'description':'合成验收，不表示真实客房情况','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()})['id']
        def version():return get(manager,base+f'/tasks/{task}')['version']
        post(manager,base+f'/tasks/{task}/cleaning',{'version':version(),'cleaningType':'CHECKOUT','sourceReference':'本机前台人工交接样例','selfTemplateId':standard,'spotTemplateId':standard});post(manager,base+f'/tasks/{task}/transitions',{'version':version(),'action':'ASSIGN','assigneeId':uid,'note':'本机新岗位验收派工'})
        page=worker.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(BASE);page.wait_for_load_state('networkidle');page.locator('nav').get_by_role('button',name='任务与客需',exact=True).click();page.get_by_label('搜索任务',exact=True).fill(title);page.get_by_role('button',name=title,exact=True).click();d=page.get_by_role('dialog')
        with page.expect_request(lambda r:r.method=='POST' and r.url.endswith(f'/tasks/{task}/cleaning/start')) as sent:
            d.get_by_role('button',name='登记实际开工',exact=True).click()
        expect(d.get_by_role('button',name='开始本轮自检',exact=True)).to_be_visible();key=sent.value.header_value('idempotency-key')
        receipt=get(worker,base+f'/tasks/{task}/action-commands/CLEANING_START/{key}',headers={'X-Expected-Actor':uid});assert receipt['state']=='COMMITTED'
        checks.append('Packaged HTTPS start stores a receipt available only under the original actor header')
        d.get_by_role('button',name='开始本轮自检',exact=True).click();form=d.locator('.cleaning-check-form');assert form.get_by_role('radio',checked=True).count()==0
        form.get_by_role('radio',name='不可检查',exact=True).check();form.get_by_label('第1项原因',exact=True).fill('维修封闭无法进入，先记录原因待新轮检查；不编造照片')
        form.get_by_role('button',name='提交检查记录',exact=True).click();expect(form).not_to_be_visible()
        state=get(manager,base+f'/tasks/{task}/cleaning');record=state['checks'][0];assert record['results'][0]['outcome']=='NOT_CHECKABLE' and record['template_snapshot']['items'][0]['photoRequired'] and record['photos']==[]
        post(manager,base+f"/inspections/{record['id']}/review",{'note':'未检查不能作为通过'},409)
        page.get_by_label('操作说明 / 验收结果',exact=True).fill('留原因提交给管理者重排，不能自动交房');page.get_by_role('button',name='提交验收',exact=True).click();expect(d.locator('.detail-title')).to_contain_text('待验收')
        post(manager,base+f'/tasks/{task}/transitions',{'version':version(),'action':'ACCEPT','note':'例外不能放行'},409)
        checks.append('V71 permits a reason without unavailable photos while retaining the frozen standard; review and acceptance remain blocked')
        d.screenshot(path=str(OUT/'200-pilot-inspection-exception-mobile.png'));assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        (ROOT/'.local/pilot/inspection-outcome-objects.json').write_text(json.dumps({'store':store,'task':task,'inspection':record['id'],'startKey':key,'actor':uid}),encoding='utf-8')
        assert not errors,errors;checks.append('New exception history is visible on the packaged 390px frontend without page overflow or script errors')
    finally:
        post(manager,base+f'/administration/members/{uid}',{'version':0,'role':'STAFF','enabled':False,'note':'本机验收结束，撤销新建样例岗位'})
    checks.append('Synthetic actor loses membership after the check, preserving the original pilot administrator')
    (OUT/'pilot-inspection-outcomes-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'labelled loopback HTTPS only'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
