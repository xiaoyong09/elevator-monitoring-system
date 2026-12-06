"""Local DEVELOPMENT purchase requests, independent approvals and split receiving.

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
SAMPLE='采购验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
checks,errors=[],[]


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
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store);nav(page,'采购与收货')


def card(page,purpose):
    return page.locator('article.purchase-card').filter(has_text=purpose)


def request(page,quantity,purpose):
    page.get_by_role('button',name='新建采购申请',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('申请物料',exact=True).select_option(item);dialog.get_by_label('预定收货库位',exact=True).select_option(warehouse)
    dialog.get_by_label('申请数量（基本单位）',exact=True).fill(str(quantity));dialog.get_by_label('申请用途与需求依据',exact=True).fill(purpose)
    dialog.get_by_role('button',name='保存采购草稿',exact=True).click();expect(dialog).not_to_be_visible()


def simple(page,purpose,button,confirm):
    card(page,purpose).get_by_role('button',name=button,exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('操作说明与原因',exact=True).fill('本机样例单据与实物核对，保留过程；非实际采购承诺')
    dialog.get_by_role('button',name=confirm,exact=True).click();expect(dialog).not_to_be_visible()


def approval(page,purpose,quantity):
    card(page,purpose).get_by_role('button',name='审核采购',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('批准数量（基本单位）',exact=True).fill(str(quantity));dialog.get_by_label('供应商名称（人工核对）',exact=True).fill('验收样例供应商')
    dialog.get_by_label('人工采购订单编号',exact=True).fill('SAMPLE-PO-'+uuid4().hex[:6]);dialog.get_by_label('预算核对依据',exact=True).fill('店长人工核对样例预算上限，不代表自动扣预算')
    dialog.get_by_label('约定基本单位单价（含税、不含运费）',exact=True).fill('1.5');dialog.get_by_label('采购审核依据',exact=True).fill('独立核对需求、数量、含税不含运费约定价及人工预算依据')
    dialog.get_by_role('button',name='批准并锁定采购',exact=True).click();expect(dialog).not_to_be_visible()


def receiving(page,purpose,quantity,reference):
    card(page,purpose).get_by_role('button',name='分批验收收货',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('本批验收数量（基本单位）',exact=True).fill(str(quantity));dialog.get_by_label('到货验收编号（本单唯一）',exact=True).fill(reference)
    dialog.get_by_label('本批验收结果与凭证说明',exact=True).fill('本批样例实物已验收合格，核对单号后入总仓')
    return dialog


def record(page,purpose):
    return next(p for p in get(page,base)['records'] if p['purpose']==purpose)


def balance():
    return sum(b['quantity'] for b in get(manager,f'/properties/{store}/stock')['balances'] if b['item_id']==item)


def raw_post(page,path,body):
    token=get(page,'/auth/csrf')
    return page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');source=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-PURCHASE-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'采购申请、独立批准和分批收货专用样例'})['id'];base=f'/properties/{store}/purchases'
    for role in ['STAFF','STOREKEEPER','SUPERVISOR','ENGINEER']:
        user=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'明确授予本采购验收样例店岗位'})
    warehouse=post(manager,f'/properties/{store}/catalog/locations',{'name':'采购验收总仓','kind':'STORE'})['id']
    item=post(manager,f'/properties/{store}/catalog/items',{'code':'WATER-PURCHASE','name':SAMPLE+' 饮用水','unit':'瓶','referencePrice':2,'minimumQuantity':5})['id']
    purpose=SAMPLE+' 客房补货';cleaner_context,cleaner=login(browser,'cleaner',mobile=True);enter(cleaner)
    request(cleaner,10,purpose);simple(cleaner,purpose,'提交采购审批','确认提交审批');assert balance()==0
    cleaner.screenshot(path=str(OUT/'38-purchase-request-mobile.png'),full_page=True)
    checks.append('Mobile employee drafts and submits a sourced quantity request without seeing prices or creating stock')

    enter(manager);simple(manager,purpose,'退回申请','确认退回申请')
    cleaner.get_by_role('button',name='刷新采购',exact=True).click();card(cleaner,purpose).get_by_role('button',name='编辑申请',exact=True).click();dialog=cleaner.get_by_role('dialog')
    dialog.get_by_label('申请数量（基本单位）',exact=True).fill('12');dialog.get_by_label('修改依据',exact=True).fill('按退回意见核对需求，申请12瓶待独立核定')
    expect(dialog.get_by_label('预定收货库位',exact=True)).to_have_value(warehouse)
    invalid=dialog.locator('input,select,textarea').evaluate_all('(els)=>els.filter(e=>!e.checkValidity()).map(e=>({name:e.name,value:e.value,error:e.validationMessage}))');assert not invalid,invalid
    dialog.get_by_role('button',name='保存采购草稿',exact=True).click();expect(dialog).not_to_be_visible();simple(cleaner,purpose,'提交采购审批','确认提交审批')
    manager.get_by_role('button',name='刷新采购',exact=True).click();approval(manager,purpose,10);order=record(manager,purpose);assert order['approved_quantity']==10 and order['requested_quantity']==12 and balance()==0
    cleaner.get_by_role('button',name='刷新采购',exact=True).click();own=get(cleaner,base+'/'+order['id']);assert 'agreed_unit_price' not in own and 'supplier_name' not in own and 'approval_note' not in own
    checks.append('Independent manager returns for revision then locks a smaller approved quantity, supplier and agreed price; approval adds no stock and employee price fields stay absent')

    stock_context,stock=login(browser,'stock',mobile=True);enter(stock);dialog=receiving(stock,purpose,4,'DELIVERY-1')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    stock.route('**/api/properties/*/purchases/*/receive',lose_response)
    dialog.get_by_role('button',name='确认本批验收入库',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();assert balance()==4
    stock.unroute('**/api/properties/*/purchases/*/receive')
    stock.reload();stock.wait_for_load_state('networkidle');enter(stock)
    recovery=stock.locator('section[aria-label="采购原请求恢复"]')
    expect(recovery).to_be_visible()
    with stock.expect_request(lambda r:r.method=='POST' and r.url.endswith('/receive')) as retry:
        recovery.get_by_role('button',name='按原编号重试采购',exact=True).click()
    expect(recovery).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0];assert balance()==4
    detail=get(stock,base+'/'+order['id']);assert len(detail['receipts'])==1 and float(detail['receipts'][0]['agreed_unit_price'])==1.5
    assert stock.evaluate('document.documentElement.scrollWidth<=innerWidth+1');stock.screenshot(path=str(OUT/'39-purchase-receipt-mobile.png'),full_page=True)
    checks.append('Stockkeeper confirms four real units; a lost-response retry keeps the original key, one receipt and one four-unit inventory addition')

    dialog=receiving(stock,purpose,1,'DELIVERY-1');dialog.get_by_role('button',name='确认本批验收入库',exact=True).click();expect(dialog.get_by_role('alert')).to_contain_text('已登记');dialog.screenshot(path=str(OUT/'40-purchase-duplicate.png'));dialog.get_by_role('button',name='返回',exact=True).click()
    stock.get_by_role('button',name='停止采购原请求',exact=True).click();expect(stock.locator('section[aria-label="采购原请求恢复"]')).not_to_be_visible()
    current=record(stock,purpose);response=raw_post(stock,base+'/'+order['id']+'/receive',{'version':current['version'],'quantity':7,'deliveryReference':'DELIVERY-OVER','note':'核对超收应被拒绝'})
    assert response.status==409 and balance()==4
    checks.append('A reused delivery acceptance reference and cumulative over-receipt are rejected without changing stock or approved quantities')

    dialog=receiving(stock,purpose,6,'DELIVERY-2');dialog.get_by_role('button',name='确认本批验收入库',exact=True).click();expect(dialog).not_to_be_visible();assert balance()==10 and record(stock,purpose)['status']=='RECEIVED'
    receipts=get(stock,base+'/'+order['id'])['receipts'];assert len(receipts)==2 and sum(r['quantity'] for r in receipts)==10
    post(manager,f'/properties/{store}/stock-movements',{'itemId':item,'fromLocationId':warehouse,'kind':'CONSUME','quantity':3,'note':'仅登记本机样例实际耗用'})
    day=datetime.now(timezone(timedelta(hours=8))).date().isoformat();report=get(manager,f'/properties/{store}/reports/consumption?start={day}&end={day}')
    assert report['records'][0]['quantity']==3 and report['records'][0]['reference_amount']==6
    ledger=get(manager,f'/properties/{store}/stock-movements');assert len([m for m in ledger if m.get('purchase_id')==order['id']])==2
    assert all(m['reference_unit_price']==2 for m in ledger if m.get('purchase_id')==order['id'])
    checks.append('Second six-unit batch completes exactly ten approved units; agreed order value stays separate from reference-price consumption reporting')

    second_purpose=SAMPLE+' 备用补货';request(cleaner,8,second_purpose);simple(cleaner,second_purpose,'提交采购审批','确认提交审批')
    manager.get_by_role('button',name='刷新采购',exact=True).click();approval(manager,second_purpose,8)
    stock.get_by_role('button',name='刷新采购',exact=True).click();dialog=receiving(stock,second_purpose,3,'SECOND-1');dialog.get_by_role('button',name='确认本批验收入库',exact=True).click();expect(dialog).not_to_be_visible()
    manager.get_by_role('button',name='刷新采购',exact=True).click();simple(manager,second_purpose,'关闭未到余量','确认结束采购')
    second=record(manager,second_purpose);assert second['received_quantity']==3 and second['approved_quantity']==8 and second['status']=='CLOSED' and balance()==10
    assert raw_post(stock,base+'/'+second['id']+'/receive',{'version':second['version'],'quantity':5,'deliveryReference':'SECOND-LATE','note':'关闭后不应继续收货'}).status==409
    checks.append('Owner closes the remaining five units after a three-unit partial receipt, preserving approved quantity, receipt facts and real stock while blocking late receipts')

    supervisor_context,supervisor=login(browser,'supervisor',mobile=True);enter(supervisor);assert get(supervisor,base)['records']==[]
    assert supervisor.request.get(BASE+'/api'+base+'/'+order['id']).status==404
    for event in get(supervisor,f'/properties/{store}/audit'):
        if event['action'].startswith('PURCHASE_'):assert event['details']['redacted']
    employee=get(cleaner,base+'/'+order['id']);assert all('agreed_unit_price' not in r and 'agreed_value' not in r for r in employee['receipts'])
    checks.append('Unrelated supervisor cannot read requests or receipt prices, purchase audit details are redacted and requester sees quantity history without price fields')

    manager.get_by_role('button',name='刷新采购',exact=True).click();request(manager,2,SAMPLE+' 本人申请');simple(manager,SAMPLE+' 本人申请','提交采购审批','确认提交审批');own=record(manager,SAMPLE+' 本人申请')
    expect(card(manager,SAMPLE+' 本人申请').get_by_role('button',name='审核采购',exact=True)).to_have_count(0)
    assert raw_post(manager,base+'/'+own['id']+'/approve',{'version':own['version'],'quantity':2,'supplierName':'样例','orderReference':'SELF','budgetReference':'样例','unitPrice':1,'note':'本人不可批准'}).status==409
    cancelled=post(manager,base+'/'+own['id']+'/end',{'version':own['version'],'note':'验收结束取消本人样例申请，不形成采购承诺'})
    assert cancelled['status']=='CANCELLED'
    manager.get_by_role('button',name='刷新采购',exact=True).click();expect(manager.locator('article.purchase-card')).to_have_count(3)
    manager.screenshot(path=str(OUT/'41-purchase-history-desktop.png'),full_page=True)
    checks.append('Requester cannot approve own request through UI or direct API, and cancellation retains the request without inventory effects')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local single-item requests, independently approved agreed terms and split receipts only; no external ordering, invoices, payments or actual inventory valuation'}
    (OUT/'purchases-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
