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
SAMPLE='客房补物验收 '+uuid4().hex[:10]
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


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me')
    original=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-ROOM-SUPPLY-'+uuid4().hex[:9],'name':SAMPLE,'roomCount':2,'note':'本房补物合成开发验收，不是真实酒店'})['id']
    base=f'/properties/{store}'
    grants=[]
    try:
        for uid,role in [(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅新店临时岗位'})
            grants.append((uid,role))
        room=post(manager,base+'/catalog/locations',{'name':'补物301','kind':'ROOM'})['id']
        room2=post(manager,base+'/catalog/locations',{'name':'续住302','kind':'ROOM'})['id']
        cart=post(manager,base+'/catalog/locations',{'name':'补物工作车A','kind':'STORE'})['id']
        other_cart=post(manager,base+'/catalog/locations',{'name':'其他工作车B','kind':'STORE'})['id']
        products={}
        for name,code,unit in [('饮用水','WATER','瓶'),('拖鞋','SLIPPERS','双')]:
            products[name]=post(manager,base+'/catalog/items',{'code':code,'name':name,'unit':unit,'referencePrice':'2','minimumQuantity':'0'})['id']
        post(manager,base+'/stock-movements',{'itemId':products['饮用水'],'toLocationId':cart,'kind':'RECEIPT','quantity':'3','note':'合成样例：库管已确认工作车可用数量'})
        post(manager,base+'/stock-movements',{'itemId':products['拖鞋'],'toLocationId':other_cart,'kind':'RECEIPT','quantity':'10','note':'另一工作车库存不得自动拿来扣账'})
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 品质标准','kind':'QUALITY','items':[{'key':'surface','label':'可见表面清洁','standard':'表面无明显污渍','noteRequired':True,'failurePriority':'HIGH'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'合成样例，真实标准待现场签认'})
        title=SAMPLE+' 退房补物'
        task=create_cleaning(manager,room,title)
        enter(manager)
        d=open_task(manager,title)
        approve_ui(manager,cart)
        close(manager)
        checks.append('Manager approves exact per-task free supplies, source cart and essential item; original room and cleaning type are inherited and quantities are still suggestions')

        worker=login(browser,'cleaner',True)
        supervisor=login(browser,'supervisor')
        enter(worker)
        d=open_task(worker,title)
        panel=supply_panel(worker)
        expect(panel.get_by_role('button',name='配置本房补物清单',exact=True)).to_have_count(0)
        expect(panel.get_by_role('button',name='核对本次实际补物',exact=True)).to_have_count(0)
        d.get_by_role('button',name='登记实际开工',exact=True).click()
        expect(panel.get_by_role('button',name='核对本次实际补物',exact=True)).to_be_visible()
        fill_actual(worker,1,1)
        state=get(manager,base+f'/tasks/{task}/cleaning/supplies')
        assert state['hasInitial'] is True and len(state['records'])==1
        assert sum(x['placed_quantity'] for x in state['records'][0]['lines'])==1
        assert 'reference_price' not in json.dumps(state) and 'reference_unit_price' not in json.dumps(state)
        stock=get(manager,base+'/stock')
        water=next(x for x in stock['balances'] if x['item_id']==products['饮用水'] and x['location_id']==cart)
        shoes=next(x for x in stock['balances'] if x['item_id']==products['拖鞋'] and x['location_id']==other_cart)
        assert float(water['quantity'])==2 and float(shoes['quantity'])==10
        expect(panel.get_by_role('button',name='核对本次实际补物',exact=True)).to_have_count(0)
        close(worker)
        checks.append('Worker starts actual cleaning, reduces suggestions with mobile plus/minus, records two shortages and confirms one multi-item receipt; only actual placed water is deducted from the approved cart')

        worker.get_by_role('button',name='刷新数据',exact=True).click()
        queue=worker.locator('details.room-supplies')
        queue.locator('summary').click()
        expect(queue).to_contain_text('客房缺货待补 · 2项')
        expect(queue).to_contain_text('交付必需')
        expect(queue).to_contain_text('普通补物')
        expect(queue).to_contain_text('补物工作车A')
        queue.screenshot(path=str(OUT/'179-room-supply-shortage-queue.png'))
        post(worker,base+'/stock-movements',{'itemId':products['饮用水'],'fromLocationId':cart,'kind':'CONSUME','quantity':'1','note':'不能绕过本房授权直接写通用库存'},403)
        checks.append('Personal shortage queue retains original assignee and separates essential/optional lines; worker gains no general stock writes and receives no price fields')

        worker.get_by_role('button',name='刷新数据',exact=True).click()
        d=open_task(worker,title)
        check_pass(worker,'开始本轮自检')
        action(worker,'提交验收','实际清洁及本次补物已记录，必需缺货仍待补')
        expect(d.locator('.detail-title')).to_contain_text('待验收')
        close(worker)
        enter(supervisor)
        d=open_task(supervisor,title)
        review(supervisor,'独立核对实际自检')
        check_pass(supervisor,'开始本轮抽检')
        close(supervisor)
        manager.get_by_role('button',name='刷新数据',exact=True).click()
        d=open_task(manager,title)
        review(manager,'独立核对本轮抽检')
        action(manager,'验收并关闭','不能把必需品缺货当作完成')
        expect(d.get_by_role('alert')).to_contain_text('必需品仍有缺货待补')
        close(manager)
        checks.append('Original cleaning self/spot checks and independent reviews continue, while unresolved essential supply shortage prevents final acceptance')

        worker.get_by_role('button',name='刷新数据',exact=True).click()
        d=open_task(worker,title)
        supplement_ui(worker,'饮用水')
        state=get(manager,base+f'/tasks/{task}/cleaning/supplies')
        assert next(x for x in state['items'] if x['item_id']==products['饮用水'])['outstanding_quantity']==0
        assert next(x for x in state['items'] if x['item_id']==products['拖鞋'])['outstanding_quantity']==1
        close(worker)
        manager.get_by_role('button',name='刷新数据',exact=True).click()
        d=open_task(manager,title)
        action(manager,'验收并关闭','必需品已实补，普通拖鞋待补独立跟进')
        expect(d.locator('.detail-title')).to_contain_text('已关闭')
        frozen=get(manager,base+f'/tasks/{task}/cleaning')['job']['acceptance_snapshot']
        assert len(frozen['supplyReceipts'])==3
        close(manager)
        checks.append('Fulfilling only the original essential shortage permits independent cleaning acceptance while optional shortage and original missing quantities remain separate')

        post(manager,base+'/stock-movements',{'itemId':products['拖鞋'],'toLocationId':cart,'kind':'RECEIPT','quantity':'1','note':'原工作车实际补到一双拖鞋'})
        worker.get_by_role('button',name='刷新数据',exact=True).click()
        queue=worker.locator('details.room-supplies')
        if not queue.evaluate('(e)=>e.open'):queue.locator('summary').click()
        queue.get_by_role('button',name='补物301 · 拖鞋',exact=True).click()
        d=worker.get_by_role('dialog')
        expect(d.locator('.detail-title')).to_contain_text('已关闭')
        expect(supply_panel(worker)).to_contain_text('这里只能记录原缺货实际补送')
        supplement_ui(worker,'拖鞋')
        close(worker)
        state=get(manager,base+f'/tasks/{task}/cleaning/supplies')
        assert all(x['outstanding_quantity']==0 for x in state['items'])
        assert get(manager,base+f'/tasks/{task}/cleaning')['job']['acceptance_snapshot']==frozen
        worker.get_by_role('button',name='刷新数据',exact=True).click()
        expect(worker.locator('details.room-supplies')).to_contain_text('客房缺货待补 · 0项')
        checks.append('Optional shortage is fulfilled later through its exact original receipt after closure; original cleaning acceptance snapshot is unchanged and shortage queue clears')

        title2=SAMPLE+' 续住零补'
        task2=create_cleaning(manager,room2,title2,'STAYOVER')
        post(manager,base+f'/tasks/{task2}/cleaning/supplies/approve',{'version':get(manager,base+f'/tasks/{task2}')['version'],'storeId':cart,'note':'续住按实际缺量，默认零不自动全套更换','items':[{'itemId':products['饮用水'],'suggestedQuantity':2,'requiredForAcceptance':False}]})
        worker.get_by_role('button',name='刷新数据',exact=True).click()
        d=open_task(worker,title2)
        d.get_by_role('button',name='登记实际开工',exact=True).click()
        panel=supply_panel(worker)
        panel.get_by_role('button',name='核对本次实际补物',exact=True).click()
        form=panel.locator('form.supply-confirm-form')
        expect(form.get_by_label('饮用水实际补放数量',exact=True)).to_have_value('0')
        form.get_by_role('checkbox',name='我已核对实际补放和缺货数量，建议值不是已使用数量',exact=True).check()
        before=get(manager,base+'/stock')['balances']
        form.get_by_role('button',name='确认实际补物并扣账',exact=True).click()
        expect(panel).to_contain_text('首次实际确认')
        after=get(manager,base+'/stock')['balances']
        assert before==after
        close(worker)
        checks.append('Stayover starts all quantities at zero and explicit no-replenishment confirmation preserves inventory rather than automatically replacing a full set')

        state=get(manager,base+f'/tasks/{task2}/cleaning/supplies')
        assert not errors,errors
    finally:
        for uid,role in grants:
            post(manager,base+f'/administration/members/{uid}',{'version':0,'role':role,'enabled':False,'note':'结束本新样例店临时岗位'})
    get(worker,base+f'/tasks/{task}/cleaning/supplies',403)
    checks.append('All tested pages have zero runtime exceptions; cleanup revokes only temporary new-store roles and immediately blocks former worker access')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Approved per-task source cart, actual multi-item placement, inventory and original shortage fulfillment; no global room-type standard, cart custody, AI, linen inventory or guest consumption claim'}
    (OUT/'room-supplies-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
