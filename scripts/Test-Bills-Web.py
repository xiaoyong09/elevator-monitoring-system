"""Local DEVELOPMENT purchase bills and independently reviewed receipt matching.

Creates a labelled store, one store location and one sample item. Real HTTP,
PostgreSQL, UI actions and permissions; a lost-response fault only affects transport.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
BASE='http://127.0.0.1:5173'
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
SAMPLE='账单验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
checks,errors=[],[]
SUPPLIER=SAMPLE+' 供应商'


def get(page,path):
    response=page.request.get(BASE+'/api'+path)
    assert response.status==200,f'{path}: HTTP {response.status}'
    return response.json()


def post(page,path,body):
    token=get(page,'/auth/csrf')
    response=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})
    assert response.status==200,f'{path}: HTTP {response.status}'
    return response.json()


def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name);page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click();expect(page.get_by_text('开发样例环境',exact=True)).to_be_visible()
    assert get(page,'/auth/me')['development'],'Development samples required'
    return context,page


def nav(page,name):
    page.locator('nav').get_by_role('button',name=name,exact=True).click()
    expect(page.get_by_role('heading',name=name,exact=True)).to_be_visible()


def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store);nav(page,'账单与匹配')


def card(page,number):
    return page.locator('article.bill-card').filter(has=page.get_by_role('heading',name=number,exact=True))


def raw_post(page,path,body):
    csrf=get(page,'/auth/csrf');return page.request.post(BASE+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':str(uuid4())})


def draft(page,number,quantity,price,amount,allocate):
    page.get_by_role('button',name='登记采购账单',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('已批准且有实收的采购单',exact=True).select_option(purchase)
    dialog.get_by_label('账单供应商原名',exact=True).fill(SUPPLIER);dialog.get_by_label('账单原编号',exact=True).fill(number)
    dialog.get_by_label('原凭证引用与保管位置',exact=True).fill('本机账单样例纸本第1页；仅流程验收，非真实有效发票')
    dialog.get_by_label('账单基本数量',exact=True).fill(str(quantity));dialog.get_by_label('账单基本单位单价',exact=True).fill(price)
    dialog.get_by_label('账单总金额（人民币元）',exact=True).fill(amount)
    dialog.get_by_role('checkbox',name='BILL-DELIVERY',exact=False).check();dialog.get_by_label('匹配数量 BILL-DELIVERY',exact=True).fill(str(allocate))
    dialog.get_by_label('原件核对与登记说明',exact=True).fill('逐项录入原账单，不覆盖采购约定与实际验收')
    dialog.get_by_role('button',name='保存账单草稿',exact=True).click();expect(dialog).not_to_be_visible()
    return next(b for b in get(page,base)['records'] if b['bill_number']==number)


def submit(page,number):
    card(page,number).get_by_role('button',name='提交三方核对',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('提交核对说明',exact=True).fill('核对采购、样例凭证及实收批次数量，提交独立复核')
    dialog.get_by_role('button',name='确认提交核对',exact=True).click()
    return dialog


def confirm_form(page,number,difference=False):
    card(page,number).get_by_role('button',name='独立复核账单',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_role('checkbox',name='已人工核对原凭证有效性、采购条款及实际验收',exact=True).check()
    if difference:
        dialog.get_by_role('checkbox',name='明确接受所列供应商或价格差异，保留原条款',exact=True).check()
        dialog.get_by_label('差异复核与接受依据',exact=True).fill('样例供货价调整书面依据已独立核对，接受价差但保留原采购价，不代表自动付款')
    dialog.get_by_label('独立复核依据',exact=True).fill('核对原件有效、采购及实际验收；交财务继续核对，尚未付款')
    return dialog


def void(page,number):
    card(page,number).get_by_role('button',name='作废账单',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('作废原因与后续核对安排',exact=True).fill('样例核对发现需更换原单，保留历史并释放匹配，不冲回库存或虚构退款')
    dialog.get_by_role('button',name='确认作废账单',exact=True).click();expect(dialog).not_to_be_visible()


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');source=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-BILL-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'账单三方匹配本机验收，无实际支付'})['id'];base=f'/properties/{store}/purchase-bills';pb=f'/properties/{store}/purchases'
    for role in ['STAFF','STOREKEEPER','SUPERVISOR']:
        user=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'明确授予账单样例门店岗位'})
    location=post(manager,f'/properties/{store}/catalog/locations',{'name':'账单样例总仓','kind':'STORE'})['id']
    item=post(manager,f'/properties/{store}/catalog/items',{'code':'BILL-WATER','name':SAMPLE+' 饮用水','unit':'瓶','referencePrice':2,'minimumQuantity':1})['id']
    cleaner_context,cleaner=login(browser,'cleaner',mobile=True)
    purchase=post(cleaner,pb,{'itemId':item,'locationId':location,'quantity':10,'purpose':'账单核对样例采购','expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat()})['id']
    post(cleaner,pb+'/'+purchase+'/submit',{'version':0,'note':'样例申请提交'})
    post(manager,pb+'/'+purchase+'/approve',{'version':1,'quantity':10,'supplierName':SUPPLIER,'orderReference':'BILL-PO','budgetReference':'人工样例预算依据','unitPrice':'1.5000','note':'独立核对采购条款'})
    stock_context,stock=login(browser,'stock',mobile=True)
    receipt=post(stock,pb+'/'+purchase+'/receive',{'version':2,'quantity':10,'deliveryReference':'BILL-DELIVERY','note':'样例实际验收合格10瓶'})['receiptId']
    enter(stock);first=draft(stock,'INV-MATCH',4,'1.5','6.00',4)
    assert get(stock,base+'/receipts?purchaseId='+purchase)['records'][0]['reserved_quantity']==0
    dialog=submit(stock,'INV-MATCH');expect(dialog).not_to_be_visible();assert get(stock,base+'/receipts?purchaseId='+purchase)['records'][0]['reserved_quantity']==4
    assert stock.evaluate('document.documentElement.scrollWidth<=innerWidth+1');stock.screenshot(path=str(OUT/'42-bill-matching-mobile.png'),full_page=True)
    checks.append('Mobile stock clerk records original bill and receipt allocation; draft reserves nothing, submission reserves four actual received units')

    enter(manager);dialog=confirm_form(manager,'INV-MATCH')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    manager.route('**/api/properties/*/purchase-bills/*/confirm',lose_response)
    dialog.get_by_role('button',name='确认复核列为候选',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible()
    manager.unroute('**/api/properties/*/purchase-bills/*/confirm')
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/confirm')) as retry:
        dialog.get_by_role('button',name='确认复核列为候选',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0]
    ready=get(manager,base+'/payables');assert len(ready['records'])==1 and ready['records'][0]['amount']=='6.00' and not ready['paymentIntegrated']
    checks.append('Independent manager confirms original evidence; real lost-response retry yields one six-yuan payable candidate, with no payment integration')

    stock.get_by_role('button',name='刷新账单',exact=True).click();duplicate=draft(stock,'INV-DUPLICATE',7,'1.5','10.50',7)
    dialog=submit(stock,'INV-DUPLICATE');expect(dialog.get_by_role('alert')).to_contain_text('已被其他有效账单占用');dialog.screenshot(path=str(OUT/'43-bill-quantity-conflict.png'));dialog.get_by_role('button',name='返回',exact=True).click()
    void(stock,'INV-DUPLICATE')
    bad={'purchaseId':purchase,'content':{'supplierName':SUPPLIER,'billNumber':' ｉｎｖ-ｍａｔｃｈ ','billDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'evidenceReference':'样例原件','quantity':1,'unitPrice':'1.5','amount':'1.50','allocations':[{'receiptId':receipt,'quantity':1}],'note':'重复编号应拒绝'}}
    assert raw_post(stock,base,bad).status==409
    checks.append('Already matched receipt quantity cannot be allocated again, and normalized supplier plus bill number prevents duplicate bill entry')

    disputed=draft(stock,'INV-DIFFERENCE',3,'1.6','4.80',3);dialog=submit(stock,'INV-DIFFERENCE');expect(dialog).not_to_be_visible()
    manager.get_by_role('button',name='刷新账单',exact=True).click();card(manager,'INV-DIFFERENCE').get_by_role('button',name='独立复核账单',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_role('checkbox',name='已人工核对原凭证有效性、采购条款及实际验收',exact=True).check()
    expect(dialog.get_by_role('button',name='确认复核列为候选',exact=True)).to_be_disabled();dialog.screenshot(path=str(OUT/'44-bill-difference-review.png'));dialog.get_by_role('button',name='返回',exact=True).click()
    assert raw_post(manager,base+'/'+disputed['id']+'/confirm',{'version':1,'evidenceVerified':True,'acceptDifferences':False,'varianceNote':None,'note':'未接受差异不可通过'}).status==409
    dialog=confirm_form(manager,'INV-DIFFERENCE',difference=True);dialog.get_by_role('button',name='确认复核列为候选',exact=True).click();expect(dialog).not_to_be_visible()
    assert get(manager,pb+'/'+purchase)['agreed_unit_price']=='1.5000'
    checks.append('Three units billed at 1.6 instead of 1.5 enter dispute; explicit difference acceptance and reason are required, preserving original purchase price')

    mismatch=draft(stock,'INV-UNRECEIVED',5,'1.5','7.50',3);dialog=submit(stock,'INV-UNRECEIVED');expect(dialog.get_by_role('alert')).to_contain_text('不一致');dialog.get_by_role('button',name='返回',exact=True).click();void(stock,'INV-UNRECEIVED')
    checks.append('A five-unit bill linked to only three received units cannot submit and remains outside payable candidates')

    manager.get_by_role('button',name='刷新账单',exact=True).click();void(manager,'INV-MATCH')
    assert all(b['id']!=first['id'] for b in get(manager,base+'/payables')['records'])
    stock.get_by_role('button',name='刷新账单',exact=True).click();replacement=draft(stock,'INV-MATCH',4,'1.5','6.00',4);dialog=submit(stock,'INV-MATCH');expect(dialog).not_to_be_visible()
    assert get(stock,base+'/receipts?purchaseId='+purchase)['records'][0]['reserved_quantity']==7
    assert sum(b['quantity'] for b in get(manager,f'/properties/{store}/stock')['balances'])==10
    checks.append('Owner void removes an earlier candidate and releases its quantity while keeping history; replacement bill can reserve it and inventory stays ten')

    own_content={'supplierName':SUPPLIER,'billNumber':'INV-SELF','billDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'evidenceReference':'样例原件','quantity':1,'unitPrice':'1.5','amount':'1.50','allocations':[{'receiptId':receipt,'quantity':1}],'note':'管理者登记也不能自行复核'}
    own=post(manager,base,{'purchaseId':purchase,'content':own_content});post(manager,base+'/'+own['id']+'/submit',{'version':0,'note':'本人登记提交独立复核'})
    assert raw_post(manager,base+'/'+own['id']+'/confirm',{'version':1,'evidenceVerified':True,'acceptDifferences':False,'varianceNote':None,'note':'本人不能确认'}).status==409
    checks.append('Manager who entered a bill cannot confirm it, including through direct API; independent review is required for matching terms')

    supervisor_context,supervisor=login(browser,'supervisor',mobile=True)
    supervisor.get_by_role('button',name='刷新数据',exact=True).click();supervisor.get_by_label('当前门店',exact=True).select_option(store)
    expect(supervisor.locator('nav').get_by_role('button',name='账单与匹配',exact=True)).to_have_count(0)
    assert supervisor.request.get(BASE+'/api'+base).status==403 and cleaner.request.get(BASE+'/api'+base+'/'+disputed['id']).status==403
    for e in get(supervisor,f'/properties/{store}/audit'):
        if e['action'].startswith('PURCHASE_BILL_'):assert e['details']['redacted']
    manager.get_by_role('button',name='刷新账单',exact=True).click();manager.get_by_role('button',name='待付款候选',exact=True).click();expect(card(manager,'INV-DIFFERENCE')).to_be_visible()
    manager.screenshot(path=str(OUT/'45-bill-payables-desktop.png'),full_page=True)
    checks.append('Ordinary staff and supervisor cannot access bill pages or APIs; financial audit is redacted and confirmed candidate list preserves difference evidence')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local manually evidenced single-order bill matching only; no tax verification, invoice files, accounting payable posting or payment'}
    (OUT/'bills-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
