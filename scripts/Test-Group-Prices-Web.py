"""Local DEVELOPMENT group reference price acceptance.

Creates a labelled empty store and local catalogue items and explicit cross-store price members. Real HTTP,
PostgreSQL, UI actions and permissions; a lost-response fault only affects transport.
"""
import json
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
BASE='http://127.0.0.1:5173'
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
SAMPLE='集团价格验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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


def raw_post(page,path,body,key=None):
    token=get(page,'/auth/csrf');return page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':key or str(uuid4())})


def enter(page,pid):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(pid);nav(page,'集团基准价格');expect(page.get_by_role('button',name='刷新集团价格',exact=True)).to_be_visible()


def process(page,rid,label,note):
    page.locator('article.group-price[data-price-id="'+rid+'"]').get_by_role('button',name=label,exact=True).click();dialog=page.get_by_role('dialog');dialog.get_by_label('集团价格处理依据',exact=True).fill(note);dialog.get_by_role('button',name='确认集团价格处理',exact=True).click();expect(dialog).not_to_be_visible()


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);mc,manager=login(browser,'manager',mobile=True)
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{original}/reference')['people']
    reviewer_id=next(x['id'] for x in people if x['role_code']=='ENGINEER');supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    stores=[];items=[];locations=[]
    for index in range(2):
        store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-GROUP-PRICE-'+uuid4().hex[:8],'name':SAMPLE+' 店'+str(index+1),'roomCount':12,'note':'集团价格验收空白样例店'})['id'];stores.append(store)
        post(manager,f'/properties/{store}/administration/members/{reviewer_id}',{'version':None,'role':'MANAGER','enabled':True,'note':'仅此验收新店授予独立价格核对岗位'})
        post(manager,f'/properties/{store}/administration/members/{supervisor_id}',{'version':None,'role':'SUPERVISOR','enabled':True,'note':'仅此验收新店主管，验证价格受限'})
        item=post(manager,f'/properties/{store}/catalog/items',{'code':'WATER','name':'同规格测试水','unit':'瓶','referencePrice':'2.0000','minimumQuantity':'0'})['id'];items.append(item)
        location=post(manager,f'/properties/{store}/catalog/locations',{'name':'样例库位','kind':'STORE'})['id'];locations.append(location)
        post(manager,f'/properties/{store}/stock-movements',{'itemId':item,'fromLocationId':None,'toLocationId':location,'kind':'RECEIPT','quantity':'10','note':'开发数量，非真实采购'})
        post(manager,f'/properties/{store}/stock-movements',{'itemId':item,'fromLocationId':location,'toLocationId':None,'kind':'CONSUME','quantity':'3','note':'开发耗用，原价2元'})
    base=f'/properties/{stores[0]}/group-reference-prices';members=[{'propertyId':store,'itemId':item} for store,item in zip(stores,items)]
    history_code='HISTORY-'+uuid4().hex[:8].upper()
    def request_body(code,price='1.2345'):
        return {'code':code,'name':'集团测试水价','definition':'500mL同材质同质量，逐项原标签已核对；每瓶1基本单位','unit':'瓶','unitPrice':price,'sourceReference':SAMPLE+' 原价目表','note':'人民币含税不含运费，只作当前参考重估','members':members}
    def valuation(page,store):
        report=get(page,'/reports/comparison');return next(x for x in report['properties'] if x['id']==store)['groupValuation']
    enter(manager,stores[0]);manager.get_by_role('button',name='申请集团基准价格',exact=True).click();dialog=manager.get_by_role('dialog',name='申请集团基准价格及适用物料',exact=True)
    for label,value in [('集团价格编码','TEST-WATER-'+uuid4().hex[:6].upper()),('集团价格名称','集团测试水价'),('共同基本单位','瓶'),('集团含税单价（元/基本单位）','1.2345'),('同规格判定及适用条件','500mL同材质同质量，原标签逐项核对'),('集团价格原凭证编号与来源',SAMPLE+' 原价目表'),('集团价格申请依据','人民币含税不含运费，独立核对两店明确物料')]:dialog.get_by_label(label,exact=True).fill(value)
    for index in range(2):dialog.get_by_role('checkbox',name=SAMPLE+' 店'+str(index+1)+' · WATER · 同规格测试水',exact=True).check()
    dialog.screenshot(path=str(OUT/'86-group-price-request-mobile.png'));dialog.get_by_role('button',name='提交集团价格独立审核',exact=True).click();expect(dialog).not_to_be_visible();expect(manager.locator('article.group-price')).to_have_count(1)
    first=get(manager,base)['records'][0]['id'];assert valuation(manager,stores[0])['amount'] is None
    assert raw_post(manager,base+'/'+first+'/approve',{'version':0,'note':'申请者自审禁止'}).status==409
    assert manager.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    checks.append('Mobile admin proposes exact decimal price and explicit two-store member set; pending does not value stock and proposer cannot self-approve')
    ec,reviewer=login(browser,'engineer');enter(reviewer,stores[0]);card=reviewer.locator('article.group-price[data-price-id="'+first+'"]');card.locator('summary').click();expect(card).to_contain_text(SAMPLE+' 店2')
    card.get_by_role('button',name='独立批准集团价格',exact=True).click();dialog=reviewer.get_by_role('dialog');dialog.get_by_label('集团价格处理依据',exact=True).fill('独立对照原价目表及两店标签、500mL规格和瓶基本单位')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    pattern='**/api'+base+'/'+first+'/approve';reviewer.route(pattern,lose_response);dialog.get_by_role('button',name='确认集团价格处理',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();reviewer.unroute(pattern)
    with reviewer.expect_request(lambda r:r.method=='POST' and r.url.endswith('/approve')) as retry:dialog.get_by_role('button',name='确认集团价格处理',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0];expect(card).to_contain_text('当前已批集团价格');reviewer.screenshot(path=str(OUT/'87-group-price-approved-desktop.png'),full_page=True)
    for store in stores:
        v=valuation(manager,store);assert v['amount']=='3.70' and v['pricedMovementCount']==1 and v['priceIds']==[first]
    checks.append('Independent all-store manager approves once after committed response loss; both stores use the same explicit price ID and exact decimal revaluation')
    nav(reviewer,'多店比较');row=reviewer.get_by_role('row').filter(has_text=SAMPLE+' 店1');expect(row).to_contain_text('3.70');row.get_by_role('button',name='SKU明细',exact=True).click();expect(reviewer.locator('.group-valuation')).to_contain_text(first);expect(row).to_contain_text('条件不足，不计算')
    with reviewer.expect_download() as event:reviewer.get_by_role('button',name='导出当前汇总',exact=True).click()
    event.value.save_as(OUT/'group-price-comparison.csv');import csv
    csv_rows=list(csv.reader((OUT/'group-price-comparison.csv').read_text(encoding='utf-8-sig').splitlines()));csv_row=next(r for r in csv_rows if r[0]==SAMPLE+' 店1');assert csv_row[1]=='6.0000000' or float(csv_row[1])==6
    assert csv_row[16]=='3.70' and csv_row[17:19]==['1','1'] and csv_row[20]=='group-reference-current-v2'
    assert get(manager,f'/properties/{stores[0]}/catalog')['items'][0]['reference_price']==2
    history=get(manager,f'/properties/{stores[0]}/stock-movements');assert next(x for x in history if x['kind']=='CONSUME')['reference_unit_price']==2
    checks.append('Comparison and CSV separate original 6-yuan reference amount from 3.70 group revaluation, retain price source IDs and never claim cost or ranking')
    other=post(manager,f'/properties/{stores[0]}/catalog/items',{'code':'OTHER','name':'未覆盖物料','unit':'个','referencePrice':'1','minimumQuantity':'0'})['id']
    for kind in ['RECEIPT','CONSUME']:post(manager,f'/properties/{stores[0]}/stock-movements',{'itemId':other,'fromLocationId':locations[0] if kind=='CONSUME' else None,'toLocationId':locations[0] if kind=='RECEIPT' else None,'kind':kind,'quantity':'1','note':'仅验证部分覆盖，不按其他物料强行套价'})
    v=valuation(manager,stores[0]);assert v['amount'] is None and v['pricedPartialAmount']=='3.70' and v['unpricedMovementCount']==1
    assert valuation(manager,stores[1])['amount']=='3.70'
    nav(manager,'多店比较');row=manager.get_by_role('row').filter(has_text=SAMPLE+' 店1');expect(row).to_contain_text('覆盖不足不计算');row.get_by_role('button',name='SKU明细',exact=True).click();expect(manager.locator('.group-valuation')).to_contain_text('仅有价部分金额：¥3.70');assert manager.evaluate('document.documentElement.scrollWidth<=innerWidth+1');manager.locator('.group-valuation').screenshot(path=str(OUT/'88-group-price-partial-mobile.png'))
    checks.append('Adding an explicitly unpriced item makes only that store incomplete; partial priced amount is labelled and is never substituted for full consumption')
    sc,supervisor=login(browser,'supervisor',mobile=True);supervisor.get_by_role('button',name='刷新数据',exact=True).click();supervisor.get_by_label('当前门店',exact=True).select_option(stores[0]);expect(supervisor.locator('nav').get_by_role('button',name='集团基准价格',exact=True)).to_have_count(0)
    assert supervisor.request.get(BASE+'/api'+base).status==403;v=valuation(supervisor,stores[0]);assert v['coverage']=='RESTRICTED' and 'amount' not in v and 'records' not in v
    audit=get(supervisor,f'/properties/{stores[0]}/audit');assert all(e['details'].get('redacted') for e in audit if e['action'].startswith('GROUP_REFERENCE_PRICE_'))
    exported=raw_post(supervisor,'/reports/comparison/export',{}).body();assert b'1.2345' not in exported and '当前岗位受限'.encode() in exported
    checks.append('Supervisor cannot open group prices and receives no new prices through API, CSV or audit details while ordinary report access remains usable')
    enter(reviewer,stores[0]);process(reviewer,first,'独立撤销集团价格','原价目表更新，独立撤销后重提；原批准与价格不覆盖');expect(reviewer.locator('article.group-price[data-price-id="'+first+'"]')).to_contain_text('已撤销保留历史')
    assert valuation(manager,stores[1])['amount'] is None
    bad=post(manager,base,request_body(history_code,'2'))['id'];post(reviewer,base+'/'+bad+'/reject',{'version':0,'note':'原件依据不足，拒绝不参与重估'})
    cancelled=post(manager,base,request_body(history_code,'2'))['id'];post(manager,base+'/'+cancelled+'/cancel',{'version':0,'note':'本人取消待审核，旧申请保留'})
    current=post(manager,base,request_body(history_code,'2'))['id'];post(reviewer,base+'/'+current+'/approve',{'version':0,'note':'独立核对新价2元和原固定成员'})
    assert valuation(manager,stores[1])['amount']=='6.00' and len(get(manager,base)['records'])==4
    reviewer.get_by_role('button',name='刷新集团价格',exact=True).click();expect(reviewer.locator('article.group-price')).to_have_count(4);reviewer.screenshot(path=str(OUT/'89-group-price-history-desktop.png'),full_page=True)
    checks.append('Retirement removes current valuation, new price changes only current report, and rejected/cancelled/prior approved member histories remain distinct')
    post(manager,f'/properties/{stores[1]}/administration/members/{reviewer_id}',{'version':0,'role':'SUPERVISOR','enabled':True,'note':'仅第二样例店降岗，缺一店权限不可继续决定跨店价格'})
    assert get(reviewer,base)['records']==[] and raw_post(reviewer,base+'/'+current+'/retire',{'version':1,'note':'无第二店资格不能继续决定'}).status==403
    assert valuation(reviewer,stores[1])['coverage']=='RESTRICTED' and valuation(reviewer,stores[0])['pricedPartialAmount']=='6.00'
    checks.append('Losing manager rights in one member store hides the cross-store price record and blocks its mutation, with new valuation visibility checked per store')
    for index,store in enumerate(stores):
        balances=get(manager,f'/properties/{store}/stock')['balances'];assert next(x['quantity'] for x in balances if x['item_id']==items[index])==7
        audit=get(manager,f'/properties/{store}/audit');assert any(e['action']=='GROUP_REFERENCE_PRICE_APPROVED' for e in audit)
    assert not errors,errors
    checks.append('Original stock quantities and prices remain unchanged, each selected store retains audit records, and all browser pages have zero script errors')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Development explicit same-unit cross-store group price proposal/independent decisions, current revaluation and partial coverage; no actual cost, supplier contract, original stock rewrite or ranking'}
    (OUT/'group-price-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
