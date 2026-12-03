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
SAMPLE='工作车余量验收 '+uuid4().hex[:10]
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


def reconcile_ui(page):
    d=material_dialog(page)
    d.get_by_role('button',name='班后余量核对与未用退库',exact=True).click()
    return d.locator('section[aria-label="工作车余量核对"]')


def submit_count(page,quantity,returned):
    panel=reconcile_ui(page)
    panel.get_by_label('本次余量核对工作车',exact=True).select_option(cart)
    form=panel.locator('form.material-count-form')
    expect(form.get_by_label('饮用水现场实盘余量',exact=True)).to_have_value('')
    form.get_by_label('饮用水现场实盘余量',exact=True).fill(str(quantity))
    form.get_by_label('饮用水账实差异原因',exact=True).fill('合成现场样例：少一瓶，独立查明后核实，不计为客人使用')
    if returned:form.get_by_label('饮用水第1笔原领物未用退库数量',exact=True).fill(str(returned))
    form.get_by_label('余量实盘与退库说明',exact=True).fill('已现场实盘，退回仅未用实物，原补房与缺货记录保留')
    form.get_by_role('checkbox',name='我已现场逐项实盘；退回量是未用实物，已补房间不重复退库',exact=True).check()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    if quantity==3:form.screenshot(path=str(OUT/'184-cart-reconcile-mobile.png'))
    form.get_by_role('button',name='提交余量待独立核对',exact=True).click()
    expect(form).not_to_be_visible()
    expect(panel.locator('article.material-reconciliation').first).to_contain_text('待独立核对')
    return panel


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me');assert me['development']
    original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-CART-COUNT-'+uuid4().hex[:9],'name':SAMPLE,'roomCount':1,'note':'工作车余量与未用退库独立样例'})['id']
    base=f'/properties/{store}';grants=[]
    try:
        for uid,role in [(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅新店临时岗位'})
            grants.append((uid,role))
        room=post(manager,base+'/catalog/locations',{'name':'余量301','kind':'ROOM'})['id']
        origin=post(manager,base+'/catalog/locations',{'name':'余量原库','kind':'STORE'})['id']
        cart=post(manager,base+'/catalog/locations',{'name':'余量工作车A','kind':'STORE'})['id']
        water=post(manager,base+'/catalog/items',{'code':'WATER','name':'饮用水','unit':'瓶','referencePrice':'2','minimumQuantity':'0'})['id']
        post(manager,base+'/stock-movements',{'itemId':water,'toLocationId':origin,'kind':'RECEIPT','quantity':10,'note':'独立样例原库实收十瓶'})
        worker=login(browser,'cleaner',True);supervisor=login(browser,'supervisor')
        enter(manager);enter(worker);enter(supervisor)
        material_dialog(manager);propose_ui(manager,'ISSUE',cleaner_id,origin);close(manager)
        material_dialog(worker);accept_ui(worker);close(worker)
        issue_movement=next(m['id'] for m in get(manager,base+'/stock-movements') if m['kind']=='TRANSFER')
        checks.append('Recipient accepts five-unit original cart issue; reusable reconciliation entry is available to the current cart holder')
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 品质标准','kind':'QUALITY','items':[{'key':'surface','label':'可见表面清洁','standard':'表面无明显污渍','noteRequired':True,'failurePriority':'HIGH'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'样例原标准'})
        title=SAMPLE+' 原补房清洁';task=create_cleaning(manager,room,title)
        supplies=base+f'/tasks/{task}/cleaning/supplies'
        post(manager,supplies+'/approve',{'version':get(manager,base+f'/tasks/{task}')['version'],'storeId':cart,'note':'样例普通补物清单','items':[{'itemId':water,'suggestedQuantity':2,'requiredForAcceptance':False}]})
        worker.get_by_role('button',name='刷新数据',exact=True).click();d=open_task(worker,title)
        d.get_by_role('button',name='登记实际开工',exact=True).click();expect(d.get_by_role('button',name='核对本次实际补物',exact=True)).to_be_visible()
        state=get(worker,supplies)
        post(worker,supplies+'/initial',{'version':state['taskVersion'],'round':1,'note':'实际补一瓶，缺一瓶待补送','lines':[{'planItemId':state['items'][0]['id'],'placedQuantity':1,'missingQuantity':1,'note':'原缺货仍由当前人员跟进'}]})
        close(worker)
        panel=submit_count(worker,3,2)
        card=panel.locator('article.material-reconciliation').first
        expect(card).to_contain_text('原账 4 · 实盘 3 · 差异 -1.000')
        card.locator('details.material-source').locator('summary').click()
        expect(card).to_contain_text('余量301 / '+title)
        expect(card.get_by_role('button',name='独立核实并统一过账',exact=True)).to_have_count(0)
        assert balance(manager,cart)==4 and balance(manager,origin)==5
        close(worker)
        checks.append('Mobile employee manually counts three remaining units from book four and proposes two unused returns; original room/receipt movements are inherited and submission changes no stock')
        panel=reconcile_ui(supervisor)
        expect(panel.get_by_role('button',name='独立核实并统一过账',exact=True)).to_have_count(0)
        expect(panel.locator('article.material-reconciliation')).to_have_count(0)
        close(supervisor)
        checks.append('Other supervisors cannot inspect personal reconciliation details or approve employee counts; no generic employee inventory writes are granted')
        panel=reconcile_ui(manager);card=panel.locator('article.material-reconciliation').first
        expect(card).to_contain_text('未用退库：饮用水 2 瓶 → 余量原库')
        card.screenshot(path=str(OUT/'185-cart-reconcile-independent-review.png'))
        manager.once('dialog',lambda popup:popup.accept('独立现场核对少一瓶的差异，并实际收到原未用水两瓶'))
        card.get_by_role('button',name='独立核实并统一过账',exact=True).click()
        expect(card).to_contain_text('已核对过账');close(manager)
        assert balance(manager,cart)==1 and balance(manager,origin)==7
        movements=get(manager,base+'/stock-movements')
        assert len([m for m in movements if m['kind']=='COUNT_LOSS' and float(m['quantity'])==1])==1
        ret=next(m for m in movements if m['kind']=='RETURN')
        assert ret['source_movement_id']==issue_movement and float(ret['quantity'])==2
        assert len([m for m in movements if m['kind']=='CONSUME'])==1
        assert get(manager,supplies)['items'][0]['outstanding_quantity']==1
        checks.append('Independent manager approval posts a distinct one-unit count loss and exact two-unit original-route RETURN atomically; original consumption and outstanding room shortage stay unchanged')
        panel=submit_count(worker,1,0)
        assert balance(manager,cart)==1
        pending=get(manager,base+'/material-reconciliations')['records'][0]
        post(manager,base+'/stock-movements',{'itemId':water,'fromLocationId':cart,'kind':'CONSUME','quantity':1,'note':'样例核对期间发生新库存流水'})
        close(worker)
        panel=reconcile_ui(manager);card=panel.locator('article.material-reconciliation').first
        manager.once('dialog',lambda popup:popup.accept('旧来源已变化，不能覆盖新库存'))
        card.get_by_role('button',name='独立核实并统一过账',exact=True).click()
        expect(panel.get_by_role('alert')).to_contain_text('原余额、流水或责任已变化')
        expect(card).to_contain_text('待独立核对')
        manager.once('dialog',lambda popup:popup.accept('退回旧来源，请重新实盘'))
        card.get_by_role('button',name='退回原余量核对',exact=True).click()
        expect(card).to_contain_text('已退回');close(manager)
        assert balance(manager,cart)==0
        checks.append('Live stock movement invalidates an old submitted source; UI blocks approval and permits a documented rejection without overwriting current stock')
        panel=submit_count(worker,0,0);card=panel.locator('article.material-reconciliation').first
        worker.once('dialog',lambda popup:popup.accept('本人取消本次未过账实盘'))
        card.get_by_role('button',name='取消待核对余量单',exact=True).click()
        expect(card).to_contain_text('已取消');close(worker)
        assert balance(manager,cart)==0
        checks.append('Zero-balance items still require explicit physical confirmation; cancellation preserves all source history and does not create inventory facts')
        panel=reconcile_ui(manager)
        panel.get_by_label('本次余量核对工作车',exact=True).select_option(cart)
        form=panel.locator('form.material-count-form')
        form.get_by_label('饮用水现场实盘余量',exact=True).fill('0')
        form.get_by_label('余量实盘与退库说明',exact=True).fill('管理者自行实盘，仍须另一店长核实')
        form.get_by_role('checkbox',name='我已现场逐项实盘；退回量是未用实物，已补房间不重复退库',exact=True).check()
        form.get_by_role('button',name='提交余量待独立核对',exact=True).click();expect(form).not_to_be_visible()
        card=panel.locator('article.material-reconciliation').first
        expect(card.get_by_role('button',name='独立核实并统一过账',exact=True)).to_have_count(0)
        manager.once('dialog',lambda popup:popup.accept('取消管理者样例实盘'))
        card.get_by_role('button',name='取消待核对余量单',exact=True).click();expect(card).to_contain_text('已取消');close(manager)
        checks.append('A manager who submits a recovery count is also excluded from approving their own record')
        assert not errors,errors
    finally:
        for uid,role in grants:
            member=next(x for x in get(manager,base+'/administration')['members'] if x['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'结束新店临时样例岗位，保留历史'})
    get(worker,base+'/material-reconciliations',403)
    checks.append('All pages have zero runtime errors and mobile overflow; cleanup revokes only fresh-store sample memberships and immediately blocks old sessions')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Whole-cart physical count, independent discrepancy review and unused original-issue returns; no batch identity, shift attendance or automatic daily closing'}
    (OUT/'cart-reconciliations-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
