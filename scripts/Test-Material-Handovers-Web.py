"""Development-only cleaning job linkage and independent inspection acceptance.
Creates one labelled blank store, revokes its temporary roles in finally.
"""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173'
SAMPLE='工作车交接验收 '+uuid4().hex[:10]
checks,errors=[],[]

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

def check_pass(page,button):
    dialog=page.get_by_role('dialog')
    dialog.get_by_role('button',name=button,exact=True).click()
    form=dialog.locator('.cleaning-check-form')
    form.get_by_role('radio',name='现场检查通过',exact=True).check()
    form.get_by_label('第1项现场说明',exact=True).fill('本轮可见表面已现场逐项核对，合成验收样例')
    form.get_by_role('button',name='提交检查记录',exact=True).click()
    expect(form).not_to_be_visible()

def review(page,note):
    page.once('dialog',lambda dialog:dialog.accept(note))
    page.get_by_role('dialog').get_by_role('button',name='复核本次检查',exact=True).click()
    expect(page.get_by_role('dialog').get_by_role('button',name='复核本次检查',exact=True)).to_have_count(0)


def supply_panel(page):
    panel=page.get_by_role('dialog').locator('section[aria-label="本房补物"]')
    expect(panel).to_be_visible()
    return panel


def approve_ui(page,source,required=True):
    panel=supply_panel(page)
    panel.get_by_role('button',name='配置本房补物清单',exact=True).click()
    form=panel.locator('form.supply-approval')
    form.get_by_label('本房获配工作车或楼层库位',exact=True).select_option(source)
    for name in ['饮用水','拖鞋']:
        row=form.locator('.supply-approval-item').filter(has_text=name)
        row.locator('input[type="checkbox"]').first.check()
        row.get_by_label(name+'批准数量',exact=True).fill('2' if name=='饮用水' else '1')
        if required and name=='饮用水':row.get_by_role('checkbox',name='缺货未补齐时阻止清洁验收',exact=True).check()
    form.get_by_label('补物清单批准依据',exact=True).fill('仅免费客用品合成标准；水为必需、拖鞋可另行补送；原工作车已建账')
    form.get_by_role('button',name='批准本房补物清单',exact=True).click()
    expect(panel).to_contain_text('获配库位')
    expect(panel.locator('.room-supply-summary article')).to_have_count(2)


def fill_actual(page,placed,missing):
    panel=supply_panel(page)
    panel.get_by_role('button',name='核对本次实际补物',exact=True).click()
    form=panel.locator('form.supply-confirm-form')
    for name in ['饮用水','拖鞋']:
        row=form.locator('article.supply-confirm-line').filter(has_text=name)
        expect(row.get_by_label(name+'实际补放数量',exact=True)).to_have_value('2' if name=='饮用水' else '1')
        row.get_by_role('button',name=name+'实际量减一',exact=True).click()
        row.get_by_role('button',name='剩余标准量标为缺货',exact=True).click()
        row.get_by_label(name+'缺货或补物说明',exact=True).fill('合成样例：原库位待补货，当前处理人联系并补送')
    expect(form.get_by_label('饮用水实际补放数量',exact=True)).to_have_value('1')
    expect(form.get_by_label('拖鞋实际补放数量',exact=True)).to_have_value('0')
    form.get_by_role('checkbox',name='我已核对实际补放和缺货数量，建议值不是已使用数量',exact=True).check()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    form.get_by_label('饮用水实际补放数量',exact=True).scroll_into_view_if_needed()
    page.screenshot(path=str(OUT/'178-room-supply-mobile-confirm.png'))
    form.get_by_role('button',name='确认实际补物并扣账',exact=True).click()
    expect(form).not_to_be_visible()
    expect(panel).to_contain_text('首次实际确认')


def supplement_ui(page,name):
    panel=supply_panel(page)
    panel.get_by_role('button',name='登记原缺货实际补送',exact=True).click()
    form=panel.locator('form.supply-confirm-form')
    form.get_by_label(name+'实际补放数量',exact=True).fill('1')
    form.get_by_role('checkbox',name='我已核对实际补放和缺货数量，建议值不是已使用数量',exact=True).check()
    form.get_by_role('button',name='确认原缺货补送并扣账',exact=True).click()
    expect(form).not_to_be_visible()
    expect(panel).to_contain_text('原缺货补送')


def create_cleaning(manager,room,title,kind='CHECKOUT'):
    task=post(manager,base+'/tasks',{'locationId':room,'title':title,'description':'前台人工确认的开发清洁场景','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()})['id']
    post(manager,base+f'/tasks/{task}/cleaning',{'version':0,'cleaningType':kind,'sourceReference':'前台开发确认 '+title,'selfTemplateId':standard,'spotTemplateId':standard})
    version=get(manager,base+f'/tasks/{task}')['version']
    post(manager,base+f'/tasks/{task}/transitions',{'version':version,'action':'ASSIGN','assigneeId':cleaner_id,'note':'安排当前保洁实际处理'})
    return task


def material_dialog(page):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.locator('nav').get_by_role('button',name='任务与客需',exact=True).click()
    page.get_by_role('button',name='工作车与补送交接',exact=True).click()
    return page.get_by_role('dialog',name='工作车与补送交接',exact=True)


def propose_ui(page,kind,recipient,source=None):
    dialog=page.get_by_role('dialog')
    dialog.get_by_role('button',name='发起物资或责任交接',exact=True).click()
    form=dialog.locator('form')
    form.get_by_label('物资交接类型',exact=True).select_option(kind)
    form.get_by_label('交接工作车库位',exact=True).select_option(cart)
    form.get_by_label('本次指定接收人',exact=True).select_option(recipient)
    if source:
        form.get_by_label('领物原发放库位',exact=True).select_option(source)
        form.get_by_role('checkbox',name='饮用水 · 瓶',exact=True).check()
        form.get_by_label('饮用水本次领物数量',exact=True).fill('5')
    form.get_by_label('物资交接来源与责任说明',exact=True).fill('开发样例：核对原库位、实物数量和接手责任')
    form.get_by_role('button',name='预览原交接清单',exact=True).click()
    expect(dialog.locator('.material-handover-form')).to_contain_text('饮用水')
    dialog.get_by_role('button',name='确认发起本交接',exact=True).click()
    expect(dialog.locator('.material-handover-form')).to_have_count(0)


def accept_ui(page):
    dialog=page.get_by_role('dialog')
    page.once('dialog',lambda popup:popup.accept('本人逐项核对实物、数量及原交接责任后接收'))
    dialog.get_by_role('button',name='本人核对并接收交接',exact=True).click()
    expect(dialog.get_by_role('button',name='本人核对并接收交接',exact=True)).to_have_count(0)


def balance(page,location):
    return float(next((r['quantity'] for r in get(page,base+'/stock')['balances'] if r['item_id']==water and r['location_id']==location),0))


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me')
    assert me['development'],'Only development data may be used'
    original=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-MATERIAL-'+uuid4().hex[:9],'name':SAMPLE,'roomCount':1,'note':'工作车与关闭任务补送开发样例'})['id']
    base=f'/properties/{store}'
    grants=[]
    try:
        for uid,role in [(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅新店临时岗位'})
            grants.append((uid,role))
        username='material-'+uuid4().hex[:12]
        temporary='Temporary_'+uuid4().hex
        personal='Personal_'+uuid4().hex
        recipient=post(manager,base+'/administration/users',{'username':username,'displayName':SAMPLE+' 接手员工','temporaryPassword':temporary,'role':'STAFF','validUntil':None,'note':'专用新店补送接手开发账号'})['id']
        grants.append((recipient,'STAFF'))
        room=post(manager,base+'/catalog/locations',{'name':'交接301','kind':'ROOM'})['id']
        origin=post(manager,base+'/catalog/locations',{'name':'物料原库','kind':'STORE'})['id']
        cart=post(manager,base+'/catalog/locations',{'name':'交接工作车A','kind':'STORE'})['id']
        water=post(manager,base+'/catalog/items',{'code':'WATER','name':'饮用水','unit':'瓶','referencePrice':'2','minimumQuantity':'0'})['id']
        post(manager,base+'/stock-movements',{'itemId':water,'toLocationId':origin,'kind':'RECEIPT','quantity':'10','note':'样例原库实收入库'})
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 品质标准','kind':'QUALITY','items':[{'key':'surface','label':'可见表面清洁','standard':'表面无明显污渍','noteRequired':True,'failurePriority':'HIGH'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'合成验收标准'})
        worker=login(browser,'cleaner',True)
        supervisor=login(browser,'supervisor')
        enter(manager);enter(worker);enter(supervisor)
        d=material_dialog(manager)
        propose_ui(manager,'ISSUE',cleaner_id,origin)
        assert balance(manager,origin)==10 and balance(manager,cart)==0
        close(manager)
        checks.append('Manager previews exact issue list and proposes it without moving stock or recording room consumption')
        d=material_dialog(worker)
        expect(d).to_contain_text('饮用水：5 瓶')
        assert worker.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        d.screenshot(path=str(OUT/'182-material-issue-mobile.png'))
        accept_ui(worker);close(worker)
        assert balance(manager,origin)==5 and balance(manager,cart)==5
        movements=get(manager,base+'/stock-movements')
        assert len([m for m in movements if m['kind']=='TRANSFER'])==1
        assert not [m for m in movements if m['kind']=='CONSUME']
        checks.append('Designated worker accepts on a 390px screen; exactly one original-store to cart TRANSFER is posted and no CONSUME is inferred')
        title=SAMPLE+' 已验收待补'
        task=create_cleaning(manager,room,title)
        supply_path=base+f'/tasks/{task}/cleaning/supplies'
        post(manager,supply_path+'/approve',{'version':get(manager,base+f'/tasks/{task}')['version'],'storeId':cart,'note':'普通水待补单列，不冒充清洁完成','items':[{'itemId':water,'suggestedQuantity':2,'requiredForAcceptance':False}]})
        worker.get_by_role('button',name='刷新数据',exact=True).click()
        d=open_task(worker,title)
        d.get_by_role('button',name='登记实际开工',exact=True).click()
        expect(d.get_by_role('button',name='核对本次实际补物',exact=True)).to_be_visible()
        state=get(worker,supply_path)
        post(worker,supply_path+'/initial',{'version':state['taskVersion'],'round':1,'note':'实补一瓶，另一瓶等待后续补送','lines':[{'planItemId':state['items'][0]['id'],'placedQuantity':1,'missingQuantity':1,'note':'样例交班后继续补送'}]})
        close(worker);worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        check_pass(worker,'开始本轮自检');action(worker,'提交验收','清洁已自检，普通缺货单列');close(worker)
        supervisor.get_by_role('button',name='刷新数据',exact=True).click();open_task(supervisor,title)
        review(supervisor,'独立核对本轮自检');check_pass(supervisor,'开始本轮抽检');close(supervisor)
        manager.get_by_role('button',name='刷新数据',exact=True).click();open_task(manager,title)
        review(manager,'独立核对本轮抽检');action(manager,'验收并关闭','普通缺货继续跟进');close(manager)
        frozen=get(manager,base+f'/tasks/{task}/cleaning')['job']['acceptance_snapshot']
        checks.append('Original cleaner records actual placement and missing separately; independent self/spot reviews close cleaning while optional shortage remains')

        receiver=browser.new_context(viewport={'width':390,'height':844}).new_page()
        receiver.on('pageerror',lambda error:errors.append(str(error)))
        receiver.goto(BASE);receiver.get_by_label('账号',exact=True).fill(username);receiver.get_by_label('密码',exact=True).fill(temporary);receiver.get_by_role('button',name='登录工作台',exact=True).click()
        receiver.get_by_label('当前密码',exact=True).fill(temporary);receiver.get_by_label('新密码',exact=True).fill(personal);receiver.get_by_label('确认新密码',exact=True).fill(personal);receiver.get_by_role('button',name='更新密码并重新登录',exact=True).click()
        receiver.get_by_label('账号',exact=True).fill(username);receiver.get_by_label('密码',exact=True).fill(personal);receiver.get_by_role('button',name='登录工作台',exact=True).click()
        expect(receiver.get_by_label('当前门店',exact=True)).to_be_visible();enter(receiver)
        d=material_dialog(worker);propose_ui(worker,'CART_TRANSFER',recipient);close(worker)
        assert balance(manager,cart)==4
        d=material_dialog(receiver);expect(d).to_contain_text('饮用水：4 瓶');accept_ui(receiver);close(receiver)
        assert balance(manager,cart)==4
        checks.append('Original holder proposes complete cart balances and new employee accepts; only custody changes, with no duplicate stock movement')
        get(receiver,base+f'/tasks/{task}',404);get(receiver,base+f'/material-handovers/supply-tasks/{task}',404)
        checks.append('Accepting a cart does not grant access to the previous cleaner task or its closed shortage portal')
        manager.get_by_role('button',name='刷新数据',exact=True).click()
        q=manager.locator('details.room-supplies');q.locator('summary').click();q.get_by_role('button',name='交接301 · 饮用水',exact=True).click()
        manager.get_by_role('dialog').get_by_role('button',name='交接原缺货补送责任',exact=True).click()
        form=manager.get_by_role('dialog').locator('form')
        expect(form.get_by_label('交接工作车库位',exact=True)).to_have_count(0)
        form.get_by_label('本次指定接收人',exact=True).select_option(recipient)
        form.get_by_label('物资交接来源与责任说明',exact=True).fill('原清洁已验收，仅移交原缺货一瓶的补送责任')
        form.get_by_role('button',name='预览原交接清单',exact=True).click()
        expect(manager.get_by_role('dialog').locator('.material-handover-form')).to_contain_text('原缺货尚待补 1 瓶')
        manager.get_by_role('dialog').get_by_role('button',name='确认发起本交接',exact=True).click();close(manager)
        d=material_dialog(receiver);accept_ui(receiver);close(receiver)
        get(receiver,base+f'/tasks/{task}',404);get(receiver,base+f'/tasks/{task}/cleaning',404)
        checks.append('Manager proposes only original outstanding shortage; acceptance grants a narrow supply portal while original cleaning details remain inaccessible')
        worker.get_by_role('button',name='刷新数据',exact=True).click()
        expect(worker.locator('details.room-supplies')).to_contain_text('客房缺货待补 · 0项')
        receiver.get_by_role('button',name='刷新数据',exact=True).click()
        q=receiver.locator('details.room-supplies');q.locator('summary').click();q.get_by_role('button',name='交接301 · 饮用水',exact=True).click()
        d=receiver.get_by_role('dialog',name='原缺货专用补送',exact=True)
        expect(d).to_contain_text('不提供原任务照片')
        expect(d.locator('.cleaning-task')).to_have_count(0)
        assert receiver.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        expect(d.locator('.supply-followup-title>span')).to_have_css('white-space','nowrap')
        d.screenshot(path=str(OUT/'183-material-closed-supplement-mobile.png'))
        supplement_ui(receiver,'饮用水');close(receiver)
        assert balance(manager,cart)==3
        assert get(manager,base+f'/tasks/{task}/cleaning')['job']['acceptance_snapshot']==frozen
        assert get(manager,base+f'/tasks/{task}')['assignee_id']==cleaner_id
        receiver.get_by_role('button',name='刷新数据',exact=True).click()
        expect(receiver.locator('details.room-supplies')).to_contain_text('客房缺货待补 · 0项')
        checks.append('New employee fulfills the original one-unit shortage, clears current responsibility queue and leaves original cleaner and acceptance snapshot unchanged')
        post(worker,base+'/stock-movements',{'itemId':water,'fromLocationId':cart,'kind':'CONSUME','quantity':1,'note':'employee may not write generic stock'},403)
        checks.append('Employees retain no generic stock write permission after cart and supplement responsibility handovers')
        assert not errors,errors
    finally:
        for uid,role in grants:
            member=next(x for x in get(manager,base+'/administration')['members'] if x['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'结束新样例店临时岗位，保留全部原历史'})
    get(receiver,base+'/material-handovers',403)
    checks.append('Zero page exceptions; cleanup revokes only the fresh sample-store memberships and immediately blocks old sessions')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Recipient-acknowledged cart issue, custody and original closed-shortage responsibility; no return/count/physical scan/AI'}
    (OUT/'material-handovers-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
