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
SAMPLE='补物冲正验收 '+uuid4().hex[:10]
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


def reversal_panel(page):
    panel=supply_panel(page)
    panel.get_by_role('button',name='核对实际补物误记冲正',exact=True).click()
    result=panel.locator('section[aria-label="实际补物误记冲正"]')
    expect(result).to_be_visible()
    return result


def request_reversal(page,line,restore_missing=0):
    panel=reversal_panel(page)
    panel.get_by_label('选择原实际补物凭单行',exact=True).select_option(line)
    form=panel.locator('form.placement-reversal-form')
    form.get_by_label('本次未实际发出的多记数量',exact=True).fill('1')
    if form.get_by_label('冲正量中仍属原缺货的数量',exact=True).count():
        form.get_by_label('冲正量中仍属原缺货的数量',exact=True).fill(str(restore_missing))
    else:expect(form).to_contain_text('恢复相同数量的原缺货待补')
    form.get_by_label('实际补物多记原因',exact=True).fill('合成验收：原凭单多记一瓶，现场确认该瓶未实际发出')
    form.get_by_label('未实际发出实物的核对依据',exact=True).fill('核对原车实物与房间实际放入量；并非实际发出后又取回')
    form.get_by_role('checkbox',name='已核对本次物品未实际发出，仅纠正多记；已发出后退回不适用',exact=True).check()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    if restore_missing:form.screenshot(path=str(OUT/'188-placement-reversal-mobile.png'))
    form.get_by_role('button',name='提交补物冲正待核实',exact=True).click();expect(form).not_to_be_visible()
    if not panel.is_visible():panel=reversal_panel(page)
    expect(panel.locator('article.placement-reversal').first).to_contain_text('待独立核实')
    return panel


def approve_reversal(page,expected_balance):
    panel=reversal_panel(page)
    page.once('dialog',lambda popup:popup.accept('本人独立核对原凭单与现场未发出实物，确认误记一瓶'))
    panel.locator('article.placement-reversal').first.get_by_role('button',name='独立核实并冲正补物',exact=True).click()
    expect(supply_panel(page)).to_contain_text('获配库位当前余量 '+str(expected_balance))
    if not panel.is_visible():panel=reversal_panel(page)
    expect(panel.locator('article.placement-reversal').first).to_contain_text('已核实冲正')


def latest_line(kind):
    records=get(manager,supplies)['records']
    return next(r['lines'][0]['id'] for r in records if r['kind']==kind)


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me');assert me['development']
    original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    count_reviewer_id=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-PLACEMENT-REV-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':1,'note':'未实际发出补物误记冲正独立合成样例'})['id']
    base=f'/properties/{store}';grants=[]
    try:
        for uid,role in [(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR'),(count_reviewer_id,'MANAGER')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅新样例店临时岗位'})
            grants.append((uid,role))
        room=post(manager,base+'/catalog/locations',{'name':'冲正301','kind':'ROOM'})['id']
        origin=post(manager,base+'/catalog/locations',{'name':'冲正原库','kind':'STORE'})['id']
        cart=post(manager,base+'/catalog/locations',{'name':'冲正工作车A','kind':'STORE'})['id']
        water=post(manager,base+'/catalog/items',{'code':'WATER','name':'饮用水','unit':'瓶','referencePrice':'2','minimumQuantity':'0'})['id']
        post(manager,base+'/stock-movements',{'itemId':water,'toLocationId':origin,'kind':'RECEIPT','quantity':10,'note':'新店原库合成实收十瓶'})
        worker=login(browser,'cleaner',True);supervisor=login(browser,'supervisor')
        enter(manager);enter(worker);enter(supervisor)
        material_dialog(manager);propose_ui(manager,'ISSUE',cleaner_id,origin);close(manager)
        material_dialog(worker);accept_ui(worker);close(worker)
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 品质标准','kind':'QUALITY','items':[{'key':'surface','label':'可见表面清洁','standard':'表面无明显污渍','noteRequired':True,'failurePriority':'HIGH'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'独立样例标准'})
        title=SAMPLE+' 原清洁';task=create_cleaning(manager,room,title)
        supplies=base+f'/tasks/{task}/cleaning/supplies';reversals=base+f'/tasks/{task}/cleaning/supply-placement-reversals'
        post(manager,supplies+'/approve',{'version':get(manager,base+f'/tasks/{task}')['version'],'storeId':cart,'note':'原批准必需品三瓶上限','items':[{'itemId':water,'suggestedQuantity':3,'requiredForAcceptance':True}]})
        worker.get_by_role('button',name='刷新数据',exact=True).click();d=open_task(worker,title)
        d.get_by_role('button',name='登记实际开工',exact=True).click();expect(d.get_by_role('button',name='核对本次实际补物',exact=True)).to_be_visible()
        state=get(worker,supplies);plan_item=state['items'][0]['id']
        post(worker,supplies+'/initial',{'version':state['taskVersion'],'round':1,'note':'合成原凭单登记三瓶，后续发现多记一瓶','lines':[{'planItemId':plan_item,'placedQuantity':3,'missingQuantity':0,'note':'模拟多记，非真实酒店数据'}]})
        close(worker);worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        initial_line=latest_line('INITIAL');panel=request_reversal(worker,initial_line,1)
        expect(panel.get_by_role('button',name='独立核实并冲正补物',exact=True)).to_have_count(0)
        assert balance(manager,cart)==2 and get(manager,supplies)['items'][0]['placed_quantity']==3
        close(worker)
        checks.append('Mobile worker requests one-unit original placement overstatement reversal with missing restoration and manual unissued-evidence confirmation; submission changes no inventory and offers no self-approval')
        manager.get_by_role('button',name='刷新数据',exact=True).click();open_task(manager,title)
        approve_reversal(manager,3);close(manager)
        state=get(manager,supplies);assert state['items'][0]['placed_quantity']==2 and state['items'][0]['outstanding_quantity']==1
        assert state['records'][0]['lines'][0]['placed_quantity']==3 and state['records'][0]['lines'][0]['effective_placed_quantity']==2
        moves=get(manager,base+'/stock-movements');assert len([m for m in moves if m['kind']=='SUPPLY_REVERSAL'])==1
        assert next(m for m in moves if m['kind']=='CONSUME')['quantity']==3
        assert balance(manager,origin)==5
        checks.append('Independent manager approval restores only the original cart balance, retains original three-unit receipt and CONSUME, and updates effective placement two plus essential shortage one')
        worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        supplement_ui(worker,'饮用水');close(worker)
        worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        supplement_line=latest_line('SUPPLEMENT');request_reversal(worker,supplement_line);close(worker)
        manager.get_by_role('button',name='刷新数据',exact=True).click();open_task(manager,title)
        approve_reversal(manager,3);close(manager)
        state=get(manager,supplies);assert state['items'][0]['missing_quantity']==1 and state['items'][0]['outstanding_quantity']==1
        worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        supplement_ui(worker,'饮用水');close(worker)
        assert balance(manager,cart)==2 and get(manager,supplies)['items'][0]['outstanding_quantity']==0
        checks.append('Original shortage supplement overstatement is separately reversed and automatically restores its own remaining shortage; later actual supplementation remains bounded by corrected quantities')
        worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        panel=request_reversal(worker,initial_line)
        worker.once('dialog',lambda popup:popup.accept('本人撤回未核实样例申请'))
        panel.locator('article.placement-reversal').first.get_by_role('button',name='撤回待核实补物冲正',exact=True).click()
        expect(panel.locator('article.placement-reversal').first).to_contain_text('已撤回');close(worker)
        assert balance(manager,cart)==2
        checks.append('Withdrawing a pending reversal preserves original inventory and all previous approved corrections')
        worker.get_by_role('button',name='刷新数据',exact=True).click();open_task(worker,title)
        check_pass(worker,'开始本轮自检');action(worker,'提交验收','实际补齐后按原轮次提交');close(worker)
        supervisor.get_by_role('button',name='刷新数据',exact=True).click();open_task(supervisor,title)
        review(supervisor,'独立核实自检');check_pass(supervisor,'开始本轮抽检');close(supervisor)
        manager.get_by_role('button',name='刷新数据',exact=True).click();open_task(manager,title)
        review(manager,'独立核实抽检');action(manager,'验收并关闭','原冲正与必需缺货均已核对');close(manager)
        frozen=get(manager,base+f'/tasks/{task}/cleaning')['job']['acceptance_snapshot'];assert len(frozen['placementReversals'])==2
        worker.get_by_role('button',name='刷新数据',exact=True).click();worker.locator('.table-toolbar .tabs').get_by_role('button',name='已关闭',exact=True).click();open_task(worker,title)
        request_reversal(worker,latest_line('SUPPLEMENT'));close(worker)
        manager.get_by_role('button',name='刷新数据',exact=True).click();manager.locator('.table-toolbar .tabs').get_by_role('button',name='已关闭',exact=True).click();open_task(manager,title)
        approve_reversal(manager,3);close(manager)
        worker.get_by_role('button',name='刷新数据',exact=True).click();q=worker.locator('details.room-supplies');q.locator('summary').click();q.get_by_role('button',name='冲正301 · 饮用水',exact=True).click()
        expect(worker.get_by_role('dialog',name='原缺货专用补送',exact=True)).to_be_visible();supplement_ui(worker,'饮用水');close(worker)
        assert get(manager,base+f'/tasks/{task}/cleaning')['job']['acceptance_snapshot']==frozen
        assert balance(manager,cart)==2 and get(manager,base+f'/tasks/{task}')['status']=='CLOSED'
        checks.append('Acceptance freezes the original correction evidence; a later closed-task supplement correction restores only shortage handling and leaves original acceptance and closure unchanged')
        day=datetime.now(timezone(timedelta(hours=8))).date().isoformat()
        report=get(manager,base+f'/reports/consumption?start={day}&end={day}')
        assert sum(float(r['quantity']) for r in report['records'])==3
        assert sum(float(r['original_quantity']) for r in report['records'])==6
        manager.locator('nav').get_by_role('button',name='多店比较',exact=True).click()
        manager.get_by_label('搜索比较门店',exact=True).fill(SAMPLE)
        row=manager.get_by_role('row').filter(has=manager.get_by_text(SAMPLE,exact=True));row.get_by_role('button',name='SKU明细',exact=True).click()
        expect(manager.get_by_role('heading',name='追溯原始耗用流水',exact=True)).to_be_visible()
        expect(manager.get_by_text('原登记 3 · 已核实冲正 1（原期间净量）',exact=True)).to_be_visible()
        manager.locator('.drilldown').screenshot(path=str(OUT/'189-placement-reversal-net-consumption.png'))
        checks.append('Live consumption detail shows net three from original six with three approved reversals, preserves each original row and displays original versus reversed quantities in the management drilldown')
        count=post(manager,base+'/stock-counts',{'itemId':water,'locationId':cart})['id']
        post(manager,base+f'/stock-counts/{count}/submit',{'version':0,'countedQuantity':2,'note':'冲正之后重新独立实盘当前余量两瓶'})
        count_reviewer=login(browser,'engineer');enter(count_reviewer)
        post(count_reviewer,base+f'/stock-counts/{count}/approve',{'version':1,'note':'新样例店临时管理岗位独立核对两瓶'})
        worker.get_by_role('button',name='刷新数据',exact=True).click();worker.locator('.table-toolbar .tabs').get_by_role('button',name='已关闭',exact=True).click();open_task(worker,title)
        panel=reversal_panel(worker)
        expect(panel.get_by_label('选择原实际补物凭单行',exact=True).locator('option[value="'+initial_line+'"]')).to_be_enabled()
        panel.get_by_label('选择原实际补物凭单行',exact=True).select_option(initial_line)
        expect(panel.locator('.placement-reversal-form')).to_contain_text('禁止再次恢复库存')
        expect(panel.get_by_role('checkbox',name='已核对原实盘覆盖本次误记的库存，本次不再次恢复账面量',exact=True)).not_to_be_checked()
        expect(panel).to_contain_text('原出库后已有批准实盘')
        get(worker,reversals+'/source/'+initial_line,409)
        close(worker)
        assert balance(manager,cart)==2
        checks.append('A later independently approved count requires explicit count linkage and zero additional stock credit; legacy direct-credit source access remains blocked')
        post(worker,base+'/stock-movements',{'itemId':water,'toLocationId':cart,'kind':'SUPPLY_REVERSAL','quantity':1,'note':'employee cannot bypass independent reversal'},403)
        assert not errors,errors
    finally:
        for uid,role in grants:
            member=next(x for x in get(manager,base+'/administration')['members'] if x['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'结束新样例店临时授权，保留所有原凭单与冲正'})
    get(worker,reversals,403)
    checks.append('Zero page exceptions or 390px overflow; only new sample-store memberships are revoked and old sessions immediately lose reversal access')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Unissued placement and supplement overstatement reversal, original-store credit, effective shortage and original-period net consumption; no physical return or shortage-understatement correction'}
    (OUT/'placement-reversals-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
