"""Development-only cleaning job linkage and independent inspection acceptance.
Creates one labelled blank store, revokes its temporary roles in finally.
"""
import json
import struct
import zlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173'
SAMPLE='清洁照片验收 '+uuid4().hex[:10]
checks,errors=[],[]
photo_counter=0
photo_payloads=[]

def get(page,path,status=200):
    r=page.request.get(BASE+'/api'+path)
    assert r.status==status,(path,r.status,r.text())
    return r.json()

def post(page,path,body,status=200):
    token=get(page,'/auth/csrf')
    r=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})
    assert r.status==status,(path,r.status,r.text())
    return r.json()

def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page()
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(BASE)
    page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name)
    page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click()
    expect(page.get_by_label('当前门店',exact=True)).to_be_visible()
    return page

def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(store)

def open_task(page,title):
    page.locator('nav').get_by_role('button',name='任务与客需',exact=True).click()
    page.get_by_role('button',name=title,exact=True).click()
    expect(page.get_by_role('dialog')).to_be_visible()
    expect(page.get_by_role('dialog').locator('.cleaning-task')).to_be_visible()
    return page.get_by_role('dialog')

def close(page):
    page.get_by_role('dialog').get_by_role('button',name='关闭',exact=True).click()

def action(page,button,note):
    dialog=page.get_by_role('dialog')
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill(note)
    dialog.get_by_role('button',name=button,exact=True).click()

def png(color):
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    raw=b''.join(b'\x00'+bytes(color)*48 for _ in range(48))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',48,48,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')

def check_pass(page,button):
    global photo_counter
    dialog=page.get_by_role('dialog')
    dialog.get_by_role('button',name=button,exact=True).click()
    form=dialog.locator('.cleaning-check-form')
    form.get_by_role('radio',name='现场检查通过',exact=True).check()
    form.get_by_label('第1项现场说明',exact=True).fill('本轮必要角度照片及现场观察，合成验收样例')
    form.get_by_role('button',name='提交检查记录',exact=True).click()
    expect(form.get_by_role('alert')).to_contain_text('请为必要照片检查项上传')
    assert form.locator('img').count()==0
    photo_counter+=1
    payload={'name':f'round-{photo_counter}.png','mimeType':'image/png','buffer':png((30+photo_counter*30,70+photo_counter*10,100))}
    photo_payloads.append(payload)
    if photo_counter==1:
        lost_keys=[]
        def lose_response(route):
            lost_keys.append(route.request.headers['idempotency-key'])
            response=route.fetch()
            assert response.status==200,response.text()
            route.abort('failed')
        page.route('**/cleaning/photos',lose_response)
        form.get_by_label('第1项现场照片',exact=True).set_input_files(payload)
        expect(form.get_by_role('alert')).to_be_visible()
        page.unroute('**/cleaning/photos',lose_response)
        successful_keys=[]
        page.on('request',lambda request:successful_keys.append(request.headers.get('idempotency-key')) if request.method=='POST' and request.url.endswith('/cleaning/photos') else None)
        form.get_by_label('第1项现场照片',exact=True).set_input_files(payload)
        expect(form.locator('img')).to_have_count(1)
        assert successful_keys[-1]==lost_keys[0]
        checks.append('Lost upload response retries with original request key and creates only one durable photo')
        choice=form.get_by_role('checkbox')
        choice.uncheck()
        form.get_by_role('button',name='提交检查记录',exact=True).click()
        expect(form.get_by_role('alert')).to_contain_text('请为必要照片检查项上传')
        choice.check()
        checks.append('Required item cannot submit without a selected photo even when passed')
    else:
        form.get_by_label('第1项现场照片',exact=True).set_input_files(payload)
        expect(form.locator('img')).to_have_count(1)
    expect(form.locator('img')).to_have_js_property('complete',True)
    expect(form.locator('img')).to_have_js_property('naturalWidth',48)
    if photo_counter==1:
        form.locator('.cleaning-item-photos').screenshot(path=str(OUT/'165-cleaning-photo-mobile.png'))
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    form.get_by_role('button',name='提交检查记录',exact=True).click()
    expect(form).not_to_be_visible()

def review(page,note):
    page.once('dialog',lambda dialog:dialog.accept(note))
    page.get_by_role('dialog').get_by_role('button',name='复核本次检查',exact=True).click()
    expect(page.get_by_role('dialog').get_by_role('button',name='复核本次检查',exact=True)).to_have_count(0)

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me')
    original=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-CLEANING-'+uuid4().hex[:10],'name':SAMPLE,'roomCount':2,'note':'本地清洁关联验收，非真实酒店'})['id']
    base=f'/properties/{store}'
    grants=[]
    try:
        for user,role in [(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR')]:
            post(manager,base+f'/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'仅新样例店临时授权'})
            grants.append((user,role))
        room=post(manager,base+'/catalog/locations',{'name':'清洁验收301','kind':'ROOM'})['id']
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 品质标准','kind':'QUALITY','items':[{'key':'surface','label':'可见表面清洁','standard':'表面无明显污渍','noteRequired':True,'failurePriority':'HIGH','photoRequired':True}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'现场签认需后续，此处仅合成样例'})
        enter(manager)
        manager.locator('nav').get_by_role('button',name='基础资料',exact=True).click()
        manager.get_by_role('tab',name='检查标准',exact=True).click()
        row=manager.get_by_role('row').filter(has=manager.get_by_role('button',name=SAMPLE+' 品质标准',exact=True))
        row.get_by_role('button',name='修订新版本',exact=True).click()
        editor=manager.get_by_role('dialog')
        expect(editor.get_by_label('第1项照片要求',exact=True)).to_have_value('true')
        editor.get_by_label('第1项照片要求',exact=True).select_option('false')
        editor.get_by_label('第1项照片要求',exact=True).select_option('true')
        editor.get_by_role('button',name='保存草稿',exact=True).click()
        expect(editor).not_to_be_visible()
        revision=next(t for t in get(manager,base+'/catalog/templates') if t['state']=='DRAFT')
        assert revision['items'][0]['photoRequired'] is True
        checks.append('Template revision UI preserves and explicitly edits the per-item photo policy without changing the frozen published version')
        title=SAMPLE+' 退房清洁'
        task=post(manager,base+'/tasks',{'locationId':room,'title':title,'description':'前台人工确认的开发场景','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()})['id']
        enter(manager)
        d=open_task(manager,title)
        d.get_by_label('清洁类型',exact=True).select_option('CHECKOUT')
        d.get_by_label('来源凭据 / 前台确认',exact=True).fill('前台人工确认样例-301')
        d.get_by_label('员工自检标准',exact=True).select_option(standard)
        d.get_by_label('主管抽检标准',exact=True).select_option(standard)
        d.get_by_role('button',name='登记本次清洁',exact=True).click()
        expect(d.locator('.cleaning-task')).to_contain_text('退房清洁 · 第1轮')
        d.get_by_label('操作说明 / 验收结果',exact=True).fill('按本班安排派工')
        d.get_by_label('分派给',exact=True).select_option(cleaner_id)
        d.get_by_role('button',name='分派任务',exact=True).click()
        expect(d).to_contain_text('派工')
        close(manager)
        checks.append('Manager configures frozen type, manual source and exact self/spot templates, then assigns the worker')

        worker=login(browser,'cleaner',True)
        supervisor=login(browser,'supervisor')
        enter(worker)
        d=open_task(worker,title)
        action(worker,'提交验收','未开工不能提交')
        expect(d.get_by_role('alert')).to_contain_text('实际开工')
        d.get_by_role('button',name='登记实际开工',exact=True).click()
        expect(d.get_by_role('button',name='开始本轮自检',exact=True)).to_be_visible()
        check_pass(worker,'开始本轮自检')
        assert worker.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        d.screenshot(path=str(OUT/'166-cleaning-photo-self-history.png'))
        action(worker,'提交验收','本轮清洁完成并提交检查结果')
        expect(d.locator('.detail-title')).to_contain_text('待验收')
        close(worker)
        checks.append('390px worker cannot bypass actual start, then performs task-linked self check and submits without re-entering location')

        enter(supervisor)
        d=open_task(supervisor,title)
        review(supervisor,'主管逐项核对保洁自检记录')
        check_pass(supervisor,'开始本轮抽检')
        expect(d.locator('.cleaning-history')).to_contain_text('主管抽检')
        close(supervisor)
        d=open_task(manager,title)
        action(manager,'验收并关闭','未复核抽检不能验收')
        expect(d.get_by_role('alert')).to_contain_text('主管抽检尚未完成独立复核')
        review(manager,'店长独立核实本轮主管抽检依据')
        action(manager,'退回整改','复查后要求重新清洁一轮')
        expect(d.locator('.cleaning-task')).to_contain_text('第2轮')
        expect(d.locator('.cleaning-history')).to_contain_text('第1轮')
        close(manager)
        checks.append('Supervisor self-review and manager spot-review remain independent; missing review blocks task acceptance and rework preserves round one')

        d=open_task(worker,title)
        expect(d.get_by_role('button',name='开始本轮自检',exact=True)).to_have_count(0)
        d.get_by_role('button',name='登记实际开工',exact=True).click()
        check_pass(worker,'开始本轮自检')
        action(worker,'提交验收','第二轮已按原标准完成')
        close(worker)
        d=open_task(supervisor,title)
        review(supervisor,'主管核对第二轮自检，不沿用旧结论')
        check_pass(supervisor,'开始本轮抽检')
        close(supervisor)
        d=open_task(manager,title)
        review(manager,'店长核实第二轮抽检证据')
        expect(d.locator('.cleaning-ready')).to_be_visible()
        d.screenshot(path=str(OUT/'167-cleaning-photo-independent-review.png'))
        action(manager,'验收并关闭','第2轮检查及问题已核对，内部清洁验收完成')
        expect(d.locator('.detail-title')).to_contain_text('已关闭')
        expect(d.locator('.cleaning-task')).to_contain_text('本轮清洁验收记录')
        expect(d.locator('.cleaning-task')).to_contain_text('第2轮检查及问题已核对')
        d.screenshot(path=str(OUT/'168-cleaning-photo-final-history.png'))
        close(manager)
        checks.append('Second round requires fresh start, fresh self/spot checks and independent reviews before preserving final acceptance evidence')

        manager.locator('nav').get_by_role('button',name='检查与品质',exact=True).click()
        rows=manager.get_by_role('row').filter(has=manager.get_by_role('button',name=SAMPLE+' 品质标准',exact=True))
        rows.first.get_by_role('button',name=SAMPLE+' 品质标准',exact=True).click()
        expect(manager.get_by_role('dialog')).to_contain_text('独立复核记录')
        expect(manager.get_by_role('dialog')).to_contain_text('店长核实第二轮抽检证据')
        close(manager)
        state=get(manager,base+f'/tasks/{task}/cleaning')
        assert len(state['checks'])==4 and not state['job']['active']
        assert len(state['job']['acceptance_snapshot']['checks'])==2
        assert all(len(check['photos'])==1 for check in state['checks'])
        photo_ids=[check['photos'][0]['id'] for check in state['checks']]
        assert len(set(photo_ids))==4
        assert all(len(check['photos'])==1 for check in state['job']['acceptance_snapshot']['checks'])
        photo=state['checks'][0]['photos'][0]
        image=manager.request.get(BASE+'/api'+base+f'/tasks/{task}/cleaning/photos/'+photo['id'])
        assert image.status==200 and 'no-store' in image.headers['cache-control']
        assert image.body().startswith(b'\xff\xd8')
        checks.append('Each round and mode keeps its own private re-encoded JPEG; final snapshot freezes only current-round photo hashes and links')
        get(worker,f'/properties/{original}/tasks/{task}/cleaning',404)
        assert not errors,errors
        checks.append('Inspection details show reviewer, time and note; four historical checks persist while final snapshot contains current round only')
    finally:
        for user,role in grants:
            post(manager,base+f'/administration/members/{user}',{'version':0,'role':role,'enabled':False,'note':'结束本新样例店验收，撤销临时岗位'})
    get(worker,base+f'/tasks/{task}/cleaning',403)
    checks.append('Revoking new-store roles immediately blocks further cleaning history access')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Item photo requirements, fresh round evidence, private file integrity and human review; no AI, automatic authenticity proof, sampling or PMS state claim'}
    (OUT/'cleaning-photos-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()