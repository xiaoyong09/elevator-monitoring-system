"""Local DEVELOPMENT laundry charge terms and independently matched original accepted receipts.

Creates a labelled store, linen specification, batch and held source. Real HTTP,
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
SAMPLE='洗涤账单验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
checks,errors=[],[]
LAUNDRY=SAMPLE+' 洗涤方'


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


def enter(page,terms=False):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store);nav(page,'布草与洗涤')
    page.get_by_role('button',name='洗涤账单',exact=True).click()
    if terms:page.get_by_role('button',name='洗涤计费依据',exact=True).click()


def term_card(page,tid):
    return page.locator('article.charge-term-card[data-record-id="'+tid+'"]')


def bill_card(page,number):
    return page.locator('article.bill-card').filter(has=page.get_by_role('heading',name=number,exact=True))


def raw_post(page,path,body):
    csrf=get(page,'/auth/csrf');return page.request.post(BASE+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':str(uuid4())})


def request_terms(page):
    page.get_by_role('button',name='登记洗涤计费依据',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('原送洗批次',exact=True).select_option(batch);dialog.get_by_label('约定每件合格单价',exact=True).fill('1.2345')
    dialog.get_by_label('计费合同或原凭证引用',exact=True).fill('样例原验收合格件计费合同第2页，原件存放门店')
    dialog.get_by_label('计费口径及原件核对说明',exact=True).fill('人民币含税不含运费，仅原验收合格件计费；返洗及待处理不计')
    dialog.get_by_role('button',name='提交计费依据待批准',exact=True).click();expect(dialog).not_to_be_visible()
    return get(page,linen+'/charge-terms')['records'][0]['id']


def draft(page,number,qty,price,amount):
    page.get_by_role('button',name='登记洗涤账单',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('已批准计费且有原合格验收的批次',exact=True).select_option(batch)
    dialog.get_by_label('账单洗涤方原名',exact=True).fill(LAUNDRY);dialog.get_by_label('洗涤账单原编号',exact=True).fill(number)
    dialog.get_by_label('原凭证引用与保管位置',exact=True).fill('本机洗涤账单样例第1页，非真实有效发票')
    dialog.get_by_label('账单合格计费件数',exact=True).fill(str(qty));dialog.get_by_label('账单每件单价',exact=True).fill(price)
    dialog.get_by_label('账单总金额（人民币元）',exact=True).fill(amount)
    dialog.get_by_role('checkbox',name='ORIGINAL-ACCEPTED',exact=False).check();dialog.get_by_label('匹配合格件数 ORIGINAL-ACCEPTED',exact=True).fill(str(qty))
    dialog.get_by_label('原件核对与登记说明',exact=True).fill('核对原件、原合格验收与批准依据，保留价格差异')
    dialog.get_by_role('button',name='保存洗涤账单草稿',exact=True).click();expect(dialog).not_to_be_visible()
    return next(b for b in get(page,base)['records'] if b['bill_number']==number)['id']


def submit(page,number):
    bill_card(page,number).get_by_role('button',name='提交三方核对',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('提交核对说明',exact=True).fill('核对原合格验收与账单原件，提交独立复核')
    dialog.get_by_role('button',name='确认提交核对',exact=True).click();return dialog


def void(page,number):
    bill_card(page,number).get_by_role('button',name='作废账单',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('作废原因与后续核对安排',exact=True).fill('保留原文与审核历史，停止该候选，释放原合格件；不表示退款')
    dialog.get_by_role('button',name='确认作废账单',exact=True).click();expect(dialog).not_to_be_visible()


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    source=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-LAUNDRY-BILL-'+uuid4().hex[:10],'name':SAMPLE+' 空白店','roomCount':2,'note':'原合格件计费依据、独立账单核对本机验收'})['id'];linen=f'/properties/{store}/linen';base=linen+'/bills'
    for role in ['SUPERVISOR','STOREKEEPER','STAFF']:
        uid=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'明确授予样例岗位'})
    spec=post(manager,linen+'/specs',{'code':'LAUNDRY-BILL-SHEET','name':SAMPLE+' 床单','description':'原验收合格件计费，整数件','note':'核对样例规格'})['id']
    supervisor_context,supervisor=login(browser,'supervisor',mobile=True)
    batch=post(supervisor,linen+'/batches',{'specId':spec,'batchReference':'LAUNDRY-ORIGINAL','laundryName':LAUNDRY,'laundryContact':'样例联系','counterparty':'样例原交接员','quantity':12,'expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'12件送洗，保留待处理和未收'})['id']
    stock_context,stock=login(browser,'stock',mobile=True)
    post(stock,linen+'/batches/'+batch+'/return',{'version':0,'returnReference':'ORIGINAL-ACCEPTED','acceptedQuantity':5,'heldQuantity':4,'counterparty':'洗涤交回员','qualityNote':'原合格5件、待处理4件、未收3件'})
    receipt=get(stock,linen+'/batches/'+batch)['returns'][0]['id'];enter(manager,terms=True);own=request_terms(manager)
    expect(term_card(manager,own).get_by_role('button',name='独立批准计费依据',exact=True)).to_have_count(0)
    assert raw_post(manager,linen+'/charge-terms/'+own+'/approve',{'version':0,'note':'不能自审'}).status==409
    term_card(manager,own).get_by_role('button',name='取消待批计费依据',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('计费依据审核或取消说明',exact=True).fill('由库管依据原件重新登记，保留本申请');dialog.get_by_role('button',name='确认取消计费依据',exact=True).click();expect(dialog).not_to_be_visible()
    enter(stock,terms=True);terms=request_terms(stock);expect(term_card(stock,terms)).to_contain_text('计费依据待独立批准')
    assert stock.evaluate('document.documentElement.scrollWidth<=innerWidth+1');stock.screenshot(path=str(OUT/'58-laundry-terms-mobile.png'),full_page=True)
    checks.append('Manager cannot approve own charge basis; cancellation preserves it, and mobile stock operator submits original-accepted-only terms at exact 1.2345 per piece')

    content={'supplierName':LAUNDRY,'billNumber':'EARLY','billDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'evidenceReference':'纸本原件','quantity':3,'unitPrice':'1.2345','amount':'3.70','allocations':[{'receiptId':receipt,'quantity':3}],'note':'核对原件'}
    assert raw_post(stock,base,{'batchId':batch,'content':content}).status==409
    manager.get_by_role('button',name='刷新计费依据',exact=True).click();term_card(manager,terms).get_by_role('button',name='独立批准计费依据',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('计费依据审核或取消说明',exact=True).fill('独立核对纸本合同：仅原验收合格件，含税不含运费，每件1.2345元')
    dialog.get_by_role('button',name='确认批准计费依据',exact=True).click();expect(dialog).not_to_be_visible()
    assert raw_post(manager,linen+'/charge-terms/'+terms+'/cancel',{'version':1,'note':'批准后不可改写'}).status==409
    checks.append('Bill creation waits for independently approved terms; approved pricing remains immutable and cannot be cancelled after approval')

    stock.get_by_role('button',name='账单与差异',exact=True).click();primary=draft(stock,'LAUNDRY-DIFF',3,'1.5000','4.50');overlap=draft(stock,'LAUNDRY-OVERLAP',3,'1.2345','3.70')
    dialog=submit(stock,'LAUNDRY-DIFF');expect(dialog).not_to_be_visible();expect(bill_card(stock,'LAUNDRY-DIFF')).to_contain_text('差异待复核')
    dialog=submit(stock,'LAUNDRY-OVERLAP');expect(dialog.get_by_role('alert')).to_be_visible();dialog.get_by_role('button',name='返回',exact=True).click()
    assert get(stock,base+'/receipts?batchId='+batch)['records'][0]['reserved_quantity']==3
    checks.append('Two non-reserving drafts can overlap; submitting the first reserves three original accepted pieces and blocks the second from double billing')

    enter(manager);bill_card(manager,'LAUNDRY-DIFF').get_by_role('button',name='独立复核账单',exact=True).click();dialog=manager.get_by_role('dialog')
    expect(dialog.get_by_text('账单金额差额：¥0.80',exact=False)).to_be_visible()
    dialog.get_by_role('checkbox',name='已人工核对原凭证有效性、洗涤条款及实际验收',exact=True).check()
    expect(dialog.get_by_role('button',name='确认复核列为候选',exact=True)).to_be_disabled()
    assert raw_post(manager,base+'/'+primary+'/confirm',{'version':1,'evidenceVerified':True,'acceptDifferences':False,'varianceNote':None,'note':'未明确接受差异'}).status==409
    dialog.get_by_role('checkbox',name='明确接受所列供应商或价格差异，保留原条款',exact=True).check();dialog.get_by_label('差异复核与接受依据',exact=True).fill('样例账单多计0.80元，独立核对原凭证后明确接受，保留原每件1.2345元依据')
    dialog.get_by_label('独立复核依据',exact=True).fill('核对原合格件与账单，登记人/收货人之外独立确认；仅为财务候选')
    dialog.screenshot(path=str(OUT/'59-laundry-difference-review.png'))
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    manager.route('**/api/properties/*/linen/bills/*/confirm',lose_response)
    dialog.get_by_role('button',name='确认复核列为候选',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();manager.unroute('**/api/properties/*/linen/bills/*/confirm')
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/confirm')) as retry:
        dialog.get_by_role('button',name='确认复核列为候选',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0]
    confirmed=get(manager,base+'/'+primary);assert confirmed['version']==2 and confirmed['amount']=='4.50' and confirmed['order_unit_price']=='1.2345'
    checks.append('Independent reviewer explicitly accepts the exact 0.80 price variance; real lost-response retry confirms once and preserves approved terms and original invoice')

    manager.get_by_role('button',name='待付款候选',exact=True).click();expect(bill_card(manager,'LAUNDRY-DIFF')).to_be_visible();assert get(manager,base+'/payables')['paymentIntegrated'] is False
    manager.screenshot(path=str(OUT/'60-laundry-candidates-desktop.png'),full_page=True);void(manager,'LAUNDRY-DIFF');expect(bill_card(manager,'LAUNDRY-DIFF')).to_have_count(0)
    stock.get_by_role('button',name='刷新账单',exact=True).click();dialog=submit(stock,'LAUNDRY-OVERLAP');expect(dialog).not_to_be_visible()
    assert get(stock,base+'/'+overlap)['status']=='SUBMITTED' and get(stock,base+'/receipts?batchId='+batch)['records'][0]['reserved_quantity']==3
    checks.append('Confirmed invoice enters only a payment candidate list; manager void keeps history, removes the candidate and releases quantity for the previously blocked invoice')

    stock.get_by_role('button',name='刷新账单',exact=True).click();bill_card(stock,'LAUNDRY-OVERLAP').get_by_role('button',name='查看三方依据',exact=True).click();dialog=stock.get_by_role('dialog')
    expect(dialog.get_by_text('ORIGINAL-ACCEPTED · 匹配 3 / 原合格 5 件',exact=True)).to_be_visible();dialog.screenshot(path=str(OUT/'61-laundry-evidence-mobile.png'));dialog.get_by_role('button',name='关闭',exact=True).click()
    original=get(stock,linen+'/batches/'+batch);assert original['sent_quantity']==12 and original['accepted_quantity']==5 and original['held_quantity']==4 and original['outstanding_quantity']==3
    assert get(manager,f'/properties/{store}/stock')['balances']==[]
    checks.append('Invoice evidence traces original return, approved pricing and paper references while preserving original 12/5/4 quantities and three missing pieces without consumable stock changes')

    content['billNumber']='HELD-OVER';content['quantity']=6;content['unitPrice']='1';content['amount']='6.00';content['allocations']=[{'receiptId':receipt,'quantity':6}]
    assert raw_post(stock,base,{'batchId':batch,'content':content}).status==400
    content['quantity']=0.5;content['allocations']=[{'receiptId':receipt,'quantity':0.5}]
    assert raw_post(stock,base,{'batchId':batch,'content':content}).status==400
    checks.append('Original held or unreceived pieces cannot be billed as accepted; fractional invoice and allocation counts are rejected')

    supervisor.get_by_role('button',name='刷新数据',exact=True).click();supervisor.get_by_label('当前门店',exact=True).select_option(store);nav(supervisor,'布草与洗涤');expect(supervisor.get_by_role('button',name='洗涤账单',exact=True)).to_have_count(0)
    for path in [base,linen+'/charge-terms',base+'/'+primary]:assert supervisor.request.get(BASE+'/api'+path).status==403
    for event in get(supervisor,f'/properties/{store}/audit'):
        if event['action'].startswith(('LINEN_BILL_','LINEN_CHARGE_')):assert event['details']['redacted'] is True
    assert raw_post(manager,f'/properties/{source}/linen/bills/'+primary+'/confirm',{'version':1,'evidenceVerified':True,'acceptDifferences':True,'varianceNote':'样例','note':'跨门店不可复核'}).status==404
    checks.append('Supervisor sees physical linen operations but no financial page or pricing API; financial audit details are redacted and cross-property invoice actions are denied')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local CNY tax-included original-accepted-piece laundry terms and invoice matching; no payment, rewash billing, financial asset write-off or NFC'}
    (OUT/'laundry-bills-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
