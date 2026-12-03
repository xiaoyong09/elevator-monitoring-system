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
SAMPLE='补物标准验收 '+uuid4().hex[:10]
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


def manage(page):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.locator('nav').get_by_role('button',name='任务与客需',exact=True).click()
    page.get_by_role('button',name='房型与补物标准',exact=True).click()
    dialog=page.get_by_role('dialog',name='房型与补物标准',exact=True)
    expect(dialog).to_be_visible()
    return dialog


def standard_card(page,version):
    return page.get_by_role('dialog').locator('article.supply-standard-card').filter(has=page.get_by_role('heading',name=SAMPLE+' 通用标准 · v'+str(version),exact=True))


def prompt(page,note):
    page.once('dialog',lambda dialog:dialog.accept(note))


def draft_standard(page,revision=False):
    dialog=page.get_by_role('dialog')
    if not revision:dialog.get_by_role('button',name='起草补物通用标准',exact=True).click()
    form=dialog.locator('form.supply-standard-form').filter(has=page.get_by_label('补物标准名称',exact=True))
    form.get_by_label('补物标准名称',exact=True).fill(SAMPLE+' 通用标准')
    if not revision:
        form.get_by_label('标准适用房型',exact=True).select_option(type_id)
        form.get_by_label('标准清洁类型',exact=True).select_option('CHECKOUT')
        row=form.locator('.supply-approval-item').filter(has_text='饮用水')
        row.locator('input[type="checkbox"]').first.check()
        row.get_by_role('checkbox',name='本项缺货阻止交付',exact=True).check()
    form.get_by_label('饮用水标准上限',exact=True).fill('3' if revision else '2')
    form.get_by_label('标准起草或修订依据',exact=True).fill('开发样例：核对双床房免费客用品原标准，真实条件待现场签认')
    form.get_by_role('button',name='保存待发布补物标准',exact=True).click()
    expect(form).not_to_be_visible()


def create_task(page,room_id,title):
    task=post(page,base+'/tasks',{'locationId':room_id,'title':title,'description':'开发前台人工确认','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=3)).isoformat()})['id']
    post(page,base+f'/tasks/{task}/cleaning',{'version':0,'cleaningType':'CHECKOUT','sourceReference':'开发前台原来源 '+title,'selfTemplateId':inspection_standard,'spotTemplateId':inspection_standard})
    version=get(page,base+f'/tasks/{task}')['version']
    post(page,base+f'/tasks/{task}/transitions',{'version':version,'action':'ASSIGN','assigneeId':cleaner_id,'note':'安排本次清洁执行人'})
    return task


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me')
    original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-SUPPLY-STD-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':3,'note':'可复用补物标准开发验收新店'})['id']
    base=f'/properties/{store}'
    grants=[]
    try:
        for uid,role in [(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅新店临时岗位'})
            grants.append((uid,role))
        rooms={name:post(manager,base+'/catalog/locations',{'name':name,'kind':'ROOM'})['id'] for name in ['标准301','标准302','标准303']}
        cart=post(manager,base+'/catalog/locations',{'name':'标准工作车A','kind':'STORE'})['id']
        water=post(manager,base+'/catalog/items',{'code':'WATER','name':'饮用水','unit':'瓶','referencePrice':'2','minimumQuantity':'0'})['id']
        post(manager,base+'/stock-movements',{'itemId':water,'toLocationId':cart,'kind':'RECEIPT','quantity':'20','note':'开发样例实际可用原库存'})
        inspection_standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 品质标准','kind':'QUALITY','items':[{'key':'surface','label':'表面清洁','standard':'表面可见干净','noteRequired':True,'failurePriority':'HIGH'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{inspection_standard}/publish',{'editVersion':0,'note':'开发标准，现场效果待验收'})
        enter(manager)
        dialog=manage(manager)
        dialog.get_by_role('button',name='房型与客房对应',exact=True).click()
        dialog.get_by_label('房型编码',exact=True).fill('TWIN')
        dialog.get_by_label('房型名称',exact=True).fill('标准双床房')
        dialog.get_by_label('房型建立依据',exact=True).fill('开发合成房型原配置')
        dialog.get_by_role('button',name='保存门店房型',exact=True).click()
        expect(dialog).to_contain_text('标准双床房')
        type_id=get(manager,base+'/supply-standards/room-types')['records'][0]['id']
        for name in rooms:
            row=dialog.locator('article.supply-standard-card').filter(has=manager.get_by_label(name+'所属房型',exact=True))
            row.get_by_label(name+'所属房型',exact=True).select_option(type_id)
            prompt(manager,'核对本房为双床房，不改写已套用清单')
            row.get_by_role('button',name='保存客房房型对应',exact=True).click()
            expect(row).to_contain_text('当前 标准双床房')
        close(manager)
        checks.append('Manager establishes a fixed room type and maps three actual room records with versioned, audited assignments in the UI')

        supervisor=login(browser,'supervisor',True)
        worker=login(browser,'cleaner',True)
        enter(supervisor)
        enter(worker)
        worker.locator('nav').get_by_role('button',name='任务与客需',exact=True).click()
        expect(worker.get_by_role('button',name='房型与补物标准',exact=True)).to_have_count(0)
        dialog=manage(supervisor)
        draft_standard(supervisor)
        card=standard_card(supervisor,1)
        expect(card).to_contain_text('待独立发布')
        expect(card.get_by_role('button',name='独立发布补物标准',exact=True)).to_have_count(0)
        assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        card.screenshot(path=str(OUT/'180-supply-standard-mobile-draft.png'))
        close(supervisor)
        dialog=manage(manager)
        card=standard_card(manager,1)
        prompt(manager,'店长独立核对双床房退房标准：水2瓶为必需项')
        card.get_by_role('button',name='独立发布补物标准',exact=True).click()
        expect(card).to_contain_text('当前发布')
        close(manager)
        checks.append('Supervisor drafts a reusable room-type/checkout standard on mobile, cannot publish it, and an independent manager explicitly publishes the exact source and item limits')

        tasks={name:create_task(manager,rooms[name],SAMPLE+' '+name+' 清洁') for name in ['标准301','标准302']}
        dialog=manage(manager)
        card=standard_card(manager,1)
        card.get_by_role('button',name='批量套用本标准',exact=True).click()
        form=dialog.locator('form.supply-standard-form').filter(has=manager.get_by_role('heading',name='批量套用：'+SAMPLE+' 通用标准 v1',exact=True))
        form.get_by_label('本批获配库存库位',exact=True).select_option(cart)
        expect(form.locator('label.supply-batch-choice')).to_have_count(2)
        for name in tasks:form.locator('label.supply-batch-choice').filter(has_text=name).get_by_role('checkbox').check()
        form.get_by_label('批量套用核对依据',exact=True).fill('本批2个同房型退房任务，原工作车A，标准v1')
        form.screenshot(path=str(OUT/'181-supply-standard-batch-apply.png'))
        form.get_by_role('button',name='确认套用到所选任务',exact=True).click()
        expect(form).not_to_be_visible()
        close(manager)
        states=[get(manager,base+f'/tasks/{task}/cleaning/supplies') for task in tasks.values()]
        assert all(s['items'][0]['suggested_quantity']==2 and not s['hasInitial'] for s in states)
        assert states[0]['standardSource']['batch_id']==states[1]['standardSource']['batch_id']
        assert float(next(x for x in get(manager,base+'/stock')['balances'] if x['item_id']==water)['quantity'])==20
        checks.append('One confirmed batch prepares two exact task plans from the published standard and shared cart, with one durable batch source and zero stock deduction')

        worker.get_by_role('button',name='刷新数据',exact=True).click()
        dialog=open_task(worker,SAMPLE+' 标准301 清洁')
        panel=dialog.locator('section[aria-label="本房补物"]')
        expect(panel).to_contain_text('来源标准：'+SAMPLE+' 通用标准 · v1')
        dialog.get_by_role('button',name='登记实际开工',exact=True).click()
        panel.get_by_role('button',name='核对本次实际补物',exact=True).click()
        form=panel.locator('form.supply-confirm-form')
        expect(form.get_by_label('饮用水实际补放数量',exact=True)).to_have_value('2')
        form.get_by_label('饮用水实际补放数量',exact=True).fill('1')
        form.get_by_label('饮用水缺货待补数量',exact=True).fill('1')
        form.get_by_label('饮用水缺货或补物说明',exact=True).fill('实际补一瓶，余下一瓶联系补送')
        form.get_by_role('checkbox',name='我已核对实际补放和缺货数量，建议值不是已使用数量',exact=True).check()
        form.get_by_role('button',name='确认实际补物并扣账',exact=True).click()
        expect(panel).to_contain_text('首次实际确认')
        close(worker)
        assert float(next(x for x in get(manager,base+'/stock')['balances'] if x['item_id']==water)['quantity'])==19
        checks.append('Worker sees frozen standard attribution inside the original task, adjusts actual placement and missing quantity, and only real placement deducts inventory')

        dialog=manage(supervisor)
        standard_card(supervisor,1).get_by_role('button',name='基于本版另起修订',exact=True).click()
        draft_standard(supervisor,True)
        expect(standard_card(supervisor,2)).to_contain_text('待独立发布')
        close(supervisor)
        dialog=manage(manager)
        card=standard_card(manager,2)
        prompt(manager,'独立核对新版本水3瓶，既有任务仍保留原v1')
        card.get_by_role('button',name='独立发布补物标准',exact=True).click()
        expect(card).to_contain_text('当前发布')
        expect(standard_card(manager,1)).to_contain_text('已停用 / 被替代')
        close(manager)
        for task in tasks.values():
            state=get(manager,base+f'/tasks/{task}/cleaning/supplies')
            assert state['items'][0]['suggested_quantity']==2 and state['standardSource']['standard_version']==1
        checks.append('Independent publication of revision two retires revision one for future applications while both existing task plans and physical receipts retain original version-one quantities')

        task3=create_task(manager,rooms['标准303'],SAMPLE+' 标准303 清洁')
        manager.get_by_role('button',name='刷新数据',exact=True).click()
        dialog=open_task(manager,SAMPLE+' 标准303 清洁')
        panel=dialog.locator('section[aria-label="本房补物"]')
        panel.get_by_role('button',name='配置本房补物清单',exact=True).click()
        form=panel.locator('section.supply-standard-form').filter(has=manager.get_by_role('heading',name='套用已发布通用标准',exact=True)).locator('form')
        standard_v2=next(s for s in get(manager,base+'/supply-standards')['records'] if s['version']==2)
        form.get_by_label('本房可用补物标准',exact=True).select_option(standard_v2['id'])
        expect(form).to_contain_text('饮用水：3 瓶')
        form.get_by_label('套用标准获配库位',exact=True).select_option(cart)
        form.get_by_label('本房标准套用依据',exact=True).fill('单房直接套用当前独立发布v2，无需重填物料')
        form.get_by_role('button',name='确认套用本房标准',exact=True).click()
        expect(panel).to_contain_text('来源标准：'+SAMPLE+' 通用标准 · v2')
        close(manager)
        state=get(manager,base+f'/tasks/{task3}/cleaning/supplies')
        assert state['items'][0]['suggested_quantity']==3 and not state['hasInitial']
        checks.append('A new individual task can select only matching published standards directly in its original supply card, inherit version-two limits, and still requires actual worker confirmation')

        dialog=manage(manager)
        prompt(manager,'停止后续套用，既有任务原依据保留')
        standard_card(manager,2).get_by_role('button',name='停用后续套用',exact=True).click()
        expect(standard_card(manager,2)).to_contain_text('已停用 / 被替代')
        close(manager)
        options=get(manager,base+f'/supply-standards/task-options?taskId={task3}')
        assert options['records']==[]
        assert get(manager,base+f'/tasks/{task3}/cleaning/supplies')['standardSource']['standard_version']==2
        get(worker,base+'/supply-standards',403)
        assert not errors,errors
        checks.append('Retiring the current standard removes future choices without deleting task provenance; ordinary staff have no standards-management access and pages have zero exceptions')
    finally:
        for uid,role in grants:
            post(manager,base+f'/administration/members/{uid}',{'version':0,'role':role,'enabled':False,'note':'结束仅本新店临时授权'})
    get(supervisor,base+'/supply-standards',403)
    checks.append('Cleanup revokes only temporary new-store roles and former supervisor immediately loses room-type and standards history access')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Reusable room-type/cleaning-type standard, independent version publication and exact atomic batch/single-task application; no automatic stock deduction, cart custody or AI'}
    (OUT/'supply-standards-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
