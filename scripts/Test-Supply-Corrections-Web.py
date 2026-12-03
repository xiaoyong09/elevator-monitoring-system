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
SAMPLE='缺货更正与复盘验收 '+uuid4().hex[:10]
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


def correction_panel(page):
    panel=supply_panel(page)
    panel.get_by_role('button',name='核对缺货误报与更正',exact=True).click()
    result=panel.locator('section[aria-label="缺货误报更正"]')
    expect(result).to_be_visible()
    return result


def correction_request(page,quantity):
    panel=correction_panel(page)
    panel.get_by_label('选择原缺货更正项目',exact=True).select_option(plan_item)
    form=panel.locator('form.missing-correction-form')
    expect(form.get_by_label('核实后的原缺货总量',exact=True)).to_have_value('')
    form.get_by_label('核实后的原缺货总量',exact=True).fill(str(quantity))
    form.get_by_label('原缺货误报原因',exact=True).fill('开发样例：首次缺货量误报，按原记录及现场重新核对')
    form.get_by_label('更正现场与原记录依据',exact=True).fill('核对原领物和实际补房，实际补放不变；不是新增客需')
    form.get_by_role('checkbox',name='已核对原记录与现场，申请核实原缺货误报；不代表新增补放或退库',exact=True).check()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    if quantity==1:form.screenshot(path=str(OUT/'186-supply-missing-correction-mobile.png'))
    form.get_by_role('button',name='提交缺货更正待核实',exact=True).click()
    expect(form).not_to_be_visible()
    expect(panel.locator('article.missing-correction').first).to_contain_text('待独立核实')
    return panel


def correction_approve(page,quantity):
    panel=correction_panel(page)
    page.once('dialog',lambda popup:popup.accept('独立核对原误报原因及现场依据，只确认原缺货更正'))
    panel.locator('article.missing-correction').first.get_by_role('button',name='独立核实缺货更正',exact=True).click()
    expect(supply_panel(page)).to_contain_text('当前核实缺货总量 '+str(quantity))
    if not panel.is_visible():panel=correction_panel(page)
    expect(panel.locator('article.missing-correction').first).to_contain_text('已核实生效')
    return panel


def simple_count(page,quantity):
    panel=reconcile_ui(page)
    panel.get_by_label('本次余量核对工作车',exact=True).select_option(cart)
    fill_count(panel,quantity)
    return panel


def fill_count(panel,quantity):
    form=panel.locator('form.material-count-form')
    expect(form.get_by_label('饮用水现场实盘余量',exact=True)).to_have_value('')
    form.get_by_label('饮用水现场实盘余量',exact=True).fill(str(quantity))
    form.get_by_label('饮用水账实差异原因',exact=True).fill('开发合成实物复盘，原批准余量有疑点，当前实盘需独立核实')
    form.get_by_label('余量实盘与退库说明',exact=True).fill('原批准单现场核对有误，重新实盘当前余量；原未用退回不撤销')
    form.get_by_role('checkbox',name='我已现场逐项实盘；退回量是未用实物，已补房间不重复退库',exact=True).check()
    form.get_by_role('button',name='提交余量待独立核对',exact=True).click()
    expect(form).not_to_be_visible()


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me');assert me['development']
    original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-SUPPLY-CORRECT-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':1,'note':'缺货误报更正与原批准核对关联复盘合成样例'})['id']
    base=f'/properties/{store}';grants=[]
    try:
        for uid,role in [(cleaner_id,'STAFF'),(supervisor_id,'MANAGER')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'只在新样例店临时岗位，用于独立复盘核实'})
            grants.append((uid,role))
        room=post(manager,base+'/catalog/locations',{'name':'更正301','kind':'ROOM'})['id']
        origin=post(manager,base+'/catalog/locations',{'name':'更正原库','kind':'STORE'})['id']
        cart=post(manager,base+'/catalog/locations',{'name':'更正工作车A','kind':'STORE'})['id']
        water=post(manager,base+'/catalog/items',{'code':'WATER','name':'饮用水','unit':'瓶','referencePrice':'2','minimumQuantity':'0'})['id']
        post(manager,base+'/stock-movements',{'itemId':water,'toLocationId':origin,'kind':'RECEIPT','quantity':10,'note':'合成样例原库十瓶'})
        worker=login(browser,'cleaner',True);independent=login(browser,'supervisor')
        enter(manager);enter(worker);enter(independent)
        material_dialog(manager);propose_ui(manager,'ISSUE',cleaner_id,origin);close(manager)
        material_dialog(worker);accept_ui(worker);close(worker)
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 品质标准','kind':'QUALITY','items':[{'key':'surface','label':'可见表面清洁','standard':'表面无明显污渍','noteRequired':True,'failurePriority':'HIGH'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'开发合成标准'})
        title=SAMPLE+' 原清洁';task=create_cleaning(manager,room,title)
        supplies=base+f'/tasks/{task}/cleaning/supplies'
        post(manager,supplies+'/approve',{'version':get(manager,base+f'/tasks/{task}')['version'],'storeId':cart,'note':'原水三瓶上限，普通缺货单列','items':[{'itemId':water,'suggestedQuantity':3,'requiredForAcceptance':False}]})
        worker.get_by_role('button',name='刷新数据',exact=True).click();d=open_task(worker,title)
        d.get_by_role('button',name='登记实际开工',exact=True).click();expect(d.get_by_role('button',name='核对本次实际补物',exact=True)).to_be_visible()
        state=get(worker,supplies);plan_item=state['items'][0]['id']
        post(worker,supplies+'/initial',{'version':state['taskVersion'],'round':1,'note':'合成首次实补一瓶，误报缺两瓶','lines':[{'planItemId':plan_item,'placedQuantity':1,'missingQuantity':2,'note':'后续现场核实应为一瓶缺货'}]})
        close(worker);worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        panel=correction_request(worker,1)
        expect(panel.get_by_role('button',name='独立核实缺货更正',exact=True)).to_have_count(0)
        assert get(manager,supplies)['items'][0]['outstanding_quantity']==2 and balance(manager,cart)==4
        close(worker)
        checks.append('Mobile worker requests correction of original missing two to one with reason and evidence; request alone leaves original shortage and stock unchanged and offers no self-approval')
        manager.get_by_role('button',name='刷新数据',exact=True).click();open_task(manager,title)
        correction_approve(manager,1);close(manager)
        state=get(manager,supplies)
        assert state['items'][0]['original_missing_quantity']==2 and state['items'][0]['missing_quantity']==1
        assert state['records'][0]['lines'][0]['missing_quantity']==2 and balance(manager,cart)==4
        checks.append('Independent manager confirms current missing one; initial receipt still says two, stock and actual room placement remain intact')
        worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        supplement_ui(worker,'饮用水');close(worker)
        assert get(manager,supplies)['items'][0]['outstanding_quantity']==0 and balance(manager,cart)==3
        worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        panel=correction_request(worker,2)
        worker.once('dialog',lambda popup:popup.accept('本人撤回待核实误报更正'))
        panel.locator('article.missing-correction').first.get_by_role('button',name='撤回待核实缺货更正',exact=True).click()
        expect(panel.locator('article.missing-correction').first).to_contain_text('已撤回');close(worker)
        assert get(manager,supplies)['items'][0]['missing_quantity']==1 and balance(manager,cart)==3
        checks.append('Only corrected outstanding quantity can be supplemented; a later withdrawn correction preserves current shortage and stock')
        worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        check_pass(worker,'开始本轮自检');action(worker,'提交验收','缺货更正已核实并补齐');close(worker)
        independent.get_by_role('button',name='刷新数据',exact=True).click();open_task(independent,title)
        review(independent,'独立核实自检');check_pass(independent,'开始本轮抽检');close(independent)
        manager.get_by_role('button',name='刷新数据',exact=True).click();open_task(manager,title)
        review(manager,'独立核实抽检');action(manager,'验收并关闭','原更正及实补已核实');close(manager)
        frozen=get(manager,base+f'/tasks/{task}/cleaning')['job']['acceptance_snapshot']
        assert len(frozen['missingCorrections'])==1
        worker.get_by_role('button',name='刷新数据',exact=True).click()
        worker.locator('.table-toolbar .tabs').get_by_role('button',name='已关闭',exact=True).click()
        open_task(worker,title)
        correction_request(worker,2);close(worker)
        manager.get_by_role('button',name='刷新数据',exact=True).click()
        manager.locator('.table-toolbar .tabs').get_by_role('button',name='已关闭',exact=True).click()
        open_task(manager,title)
        correction_approve(manager,2);close(manager)
        worker.get_by_role('button',name='刷新数据',exact=True).click()
        q=worker.locator('details.room-supplies');q.locator('summary').click();q.get_by_role('button',name='更正301 · 饮用水',exact=True).click()
        expect(worker.get_by_role('dialog',name='原缺货专用补送',exact=True)).to_be_visible()
        supplement_ui(worker,'饮用水');close(worker)
        assert balance(manager,cart)==2
        assert get(manager,base+f'/tasks/{task}/cleaning')['job']['acceptance_snapshot']==frozen
        assert get(manager,base+f'/tasks/{task}')['status']=='CLOSED'
        checks.append('Acceptance freezes approved correction provenance; a later closed-task correction restores only the shortage queue, is fulfilled via narrow portal and leaves original acceptance unchanged')
        panel=simple_count(worker,1);close(worker)
        panel=reconcile_ui(manager);card=panel.locator('article.material-reconciliation').first
        manager.once('dialog',lambda popup:popup.accept('原独立核对，合成实盘一瓶'))
        card.get_by_role('button',name='独立核实并统一过账',exact=True).click();expect(card).to_contain_text('已核对过账');close(manager)
        original_report=get(manager,base+'/material-reconciliations')['records'][0]
        assert balance(manager,cart)==1
        panel=reconcile_ui(worker);panel.locator('article.material-reconciliation').first.get_by_role('button',name='关联原批准单重新实盘',exact=True).click()
        expect(panel).to_contain_text('原退库不自动反向撤销')
        fill_count(panel,2);close(worker)
        records=get(manager,base+'/material-reconciliations')['records'];recheck=records[0]
        assert recheck['source_report_id']==original_report['id'] and balance(manager,cart)==1
        panel=reconcile_ui(manager);card=panel.locator('article.material-reconciliation').first
        expect(card.get_by_role('button',name='独立核实并统一过账',exact=True)).to_have_count(0)
        post(manager,base+f"/material-reconciliations/{recheck['id']}/approve",{'version':0,'note':'原审批人不能核对自己的旧决定'},409)
        close(manager)
        checks.append('Worker starts a fresh physical recheck linked to original approved report; original approver is excluded both in UI and API and no stock changes on submission')
        panel=reconcile_ui(independent);card=panel.locator('article.material-reconciliation').first
        expect(card).to_contain_text('原批准单关联复盘')
        card.screenshot(path=str(OUT/'187-linked-cart-recheck-independent.png'))
        independent.once('dialog',lambda popup:popup.accept('另一管理者独立核对原疑点与当前实物两瓶，原审批保留'))
        card.get_by_role('button',name='独立核实并统一过账',exact=True).click();expect(card).to_contain_text('已核对过账');close(independent)
        assert balance(manager,cart)==2
        latest=get(manager,base+'/material-reconciliations')['records']
        old=next(r for r in latest if r['id']==original_report['id'])
        assert old['source_content']==original_report['source_content'] and old['status']=='APPROVED'
        assert len(old['rechecks'])==1
        moves=get(manager,base+'/stock-movements')
        assert len([m for m in moves if m['kind']=='COUNT_LOSS'])==1
        assert len([m for m in moves if m['kind']=='COUNT_GAIN'])==1
        checks.append('Another authorized manager approves current physical recheck; a separate count gain corrects current balance while original approved report, loss and child reference remain traceable')
        assert not errors,errors
    finally:
        for uid,role in grants:
            member=next(x for x in get(manager,base+'/administration')['members'] if x['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'结束新店临时岗位，保留原更正与复盘历史'})
    get(worker,base+f'/tasks/{task}/cleaning/supply-missing-corrections',403)
    checks.append('Zero page exceptions and 390px overflow; temporary sample-store roles are revoked and existing worker session loses correction access')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Original missing-report correction and linked fresh physical cart recheck; no placed-quantity reversal, original-return reversal or AI'}
    (OUT/'supply-corrections-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
