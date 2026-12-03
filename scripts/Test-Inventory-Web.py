"""Local DEVELOPMENT inventory units, linked unused returns and reviewed counts.

Creates a labelled store, two store locations and one sample item. Real HTTP,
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
SAMPLE='库存验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store);nav(page,'耗材与库存')


def move(page,kind,quantity,source=None,target=None,packaging=None):
    page.get_by_role('button',name='登记库存流转',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('动作',exact=True).select_option(kind);dialog.get_by_label('物料',exact=True).select_option(item)
    if source:dialog.get_by_label('来源库位',exact=True).select_option(source)
    if target:dialog.get_by_label('目标库位',exact=True).select_option(target)
    if packaging:dialog.get_by_label('录入单位',exact=True).select_option(packaging)
    dialog.get_by_label('数量（箱24瓶）' if packaging else '数量（基本单位）',exact=True).fill(str(quantity))
    dialog.get_by_label('用途 / 来源与验收说明',exact=True).fill(SAMPLE+' 仅本机数量核对，不是真实采购或耗用')
    return dialog


def balance(page,location):
    return next(b['quantity'] for b in get(page,base+'/stock')['balances'] if b['item_id']==item and b['location_id']==location)


def count_row(page,location):
    return page.locator('section.panel').filter(has=page.get_by_role('heading',name='盘点与差异审核',exact=True)).get_by_role('row').filter(has_text=location).filter(has_text='待审核')


def count_start(page,location,quantity):
    page.get_by_role('button',name='发起单项盘点',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('盘点物料',exact=True).select_option(item);dialog.get_by_label('盘点库位',exact=True).select_option(location)
    dialog.get_by_role('button',name='保存盘点快照',exact=True).click();expect(dialog).not_to_be_visible()
    page.get_by_role('button',name='记录实盘',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('实盘数量（基本单位）',exact=True).fill(str(quantity));dialog.get_by_label('盘点观察与差异说明',exact=True).fill('现场样例实盘，与账面分开记录，待不同管理者审核')
    dialog.get_by_role('button',name='提交实盘待审核',exact=True).click();expect(dialog).not_to_be_visible()


def approve_count(page,row):
    row.get_by_role('button',name='审核差异',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('差异审核依据',exact=True).fill('独立核对样例实盘、差异及库存版本后批准')
    dialog.get_by_role('button',name='确认差异并过账',exact=True).click()
    return dialog


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');source=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
    users=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-STOCK-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'库存换算、退库、盘点专用开发样例'})['id'];base=f'/properties/{store}'
    for role in ['STOREKEEPER','STAFF']:
        user=next(u['id'] for u in users if u['role_code']==role);post(manager,base+f'/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'明确授予本验收样例店岗位'})
    warehouse=post(manager,base+'/catalog/locations',{'name':'总仓','kind':'STORE'})['id'];floor=post(manager,base+'/catalog/locations',{'name':'楼层库','kind':'STORE'})['id']
    item=post(manager,base+'/catalog/items',{'code':'WATER-TEST','name':SAMPLE+' 饮用水','unit':'瓶','referencePrice':2,'minimumQuantity':5})['id']
    enter(manager);manager.get_by_role('button',name='新增包装换算',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('换算物料',exact=True).select_option(item);dialog.get_by_label('包装单位名称',exact=True).fill('箱24瓶');dialog.get_by_label('每包装含基本单位数量',exact=True).fill('24');dialog.get_by_label('换算批准依据',exact=True).fill('核对一箱含24瓶的样例包装规格')
    dialog.get_by_role('button',name='批准包装换算',exact=True).click();expect(dialog).not_to_be_visible()
    unit=get(manager,base+'/stock')['units'][0]['id']
    checks.append('Owner explicitly approves an immutable per-item packaging conversion visible beside base stock')

    dialog=move(manager,'RECEIPT',2,target=warehouse,packaging=unit)
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    manager.route('**/api/properties/*/stock-movements',lose_response)
    dialog.get_by_role('button',name='确认登记',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();assert balance(manager,warehouse)==48
    manager.unroute('**/api/properties/*/stock-movements')
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/stock-movements')) as retry:
        dialog.get_by_role('button',name='确认登记',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0];assert balance(manager,warehouse)==48
    ledger=get(manager,base+'/stock-movements');assert len(ledger)==1 and ledger[0]['entered_quantity']==2 and ledger[0]['quantity']==48 and ledger[0]['conversion_factor']==24
    manager.get_by_role('button',name='读取流水',exact=True).click();expect(manager.get_by_text('录入 2 箱24瓶 · 比例 24',exact=True)).to_be_visible()
    checks.append('Two packages become exactly 48 base units and a real lost-response retry keeps one movement with original unit snapshot')

    dialog=move(manager,'TRANSFER',24,source=warehouse,target=floor);dialog.get_by_role('button',name='确认登记',exact=True).click();expect(dialog).not_to_be_visible()
    transfer=next(m for m in get(manager,base+'/stock-movements') if m['kind']=='TRANSFER')
    dialog=move(manager,'CONSUME',3,source=floor);dialog.get_by_role('button',name='确认登记',exact=True).click();expect(dialog).not_to_be_visible()
    manager.get_by_role('button',name='登记未用退库',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('原调拨流水',exact=True).select_option(transfer['id']);dialog.get_by_label('退库数量（基本单位）',exact=True).fill('5');dialog.get_by_label('退库验收说明',exact=True).fill('核对未用物料，沿原调拨反向退回总仓')
    dialog.get_by_role('button',name='确认未用退库',exact=True).click();expect(dialog).not_to_be_visible();assert balance(manager,warehouse)==29 and balance(manager,floor)==16
    returned=next(m for m in get(manager,base+'/stock-movements') if m['kind']=='RETURN');assert returned['source_movement_id']==transfer['id']
    checks.append('Unused return links the original transfer, reverses its exact route and preserves actual consumption separately')

    stock_context,stock=login(browser,'stock',mobile=True);enter(stock)
    expect(stock.get_by_role('button',name='新增包装换算',exact=True)).to_have_count(0)
    count_start(stock,floor,14);assert balance(stock,floor)==16
    expect(stock.get_by_role('button',name='审核差异',exact=True)).to_have_count(0)
    assert stock.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    stock.screenshot(path=str(OUT/'28-stock-count-mobile.png'),full_page=True)
    manager.get_by_role('button',name='刷新数据',exact=True).click();dialog=approve_count(manager,count_row(manager,'楼层库'));expect(dialog).not_to_be_visible();assert balance(manager,floor)==14
    assert next(m for m in get(manager,base+'/stock-movements') if m['kind']=='COUNT_LOSS')['quantity']==2
    manager.screenshot(path=str(OUT/'27-inventory-desktop.png'),full_page=True)
    checks.append('Mobile stockkeeper submits real count without posting stock; a different owner approves only the loss difference')

    stock.get_by_role('button',name='刷新数据',exact=True).click();count_start(stock,warehouse,28)
    dialog=move(manager,'RECEIPT',1,target=warehouse);dialog.get_by_role('button',name='确认登记',exact=True).click();expect(dialog).not_to_be_visible();assert balance(manager,warehouse)==30
    dialog=approve_count(manager,count_row(manager,'总仓'));expect(dialog.get_by_role('alert')).to_contain_text('盘点期间库存已变化')
    assert balance(manager,warehouse)==30;dialog.screenshot(path=str(OUT/'29-count-conflict.png'));dialog.get_by_role('button',name='取消',exact=True).click()
    row=count_row(manager,'总仓');row.get_by_role('button',name='撤销盘点',exact=True).click();dialog=manager.get_by_role('dialog');dialog.get_by_label('撤销原因',exact=True).fill('期间收货，保留原实盘记录，协调后重新盘点');dialog.get_by_role('button',name='确认撤销盘点',exact=True).click();expect(dialog).not_to_be_visible()
    checks.append('Stock changed during counting blocks stale approval without overwriting receipt; cancellation preserves failed count history')

    stock.get_by_role('button',name='刷新数据',exact=True).click();count_start(stock,warehouse,30)
    before=len(get(manager,base+'/stock-movements'));manager.get_by_role('button',name='刷新数据',exact=True).click();dialog=approve_count(manager,count_row(manager,'总仓'));expect(dialog).not_to_be_visible()
    assert len(get(manager,base+'/stock-movements'))==before
    checks.append('Fresh zero-difference recount approves without inventing a stock movement')

    cleaner_context,cleaner=login(browser,'cleaner',mobile=True);enter(cleaner)
    for name in ['登记库存流转','登记未用退库','发起单项盘点','新增包装换算']:
        expect(cleaner.get_by_role('button',name=name,exact=True)).to_have_count(0)
    response=cleaner.request.get(BASE+'/api'+base+'/stock-counts');assert response.status==403
    checks.append('Ordinary employee can read base balances but cannot enter conversion, return, count or approval workflows')

    day=datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    report=get(manager,base+f'/reports/consumption?start={day}&end={day}')
    assert len(report['records'])==1 and report['records'][0]['quantity']==3
    ledger=get(manager,base+'/stock-movements');assert sum(m['quantity'] for m in ledger if m['kind']=='CONSUME')==3
    checks.append('Consumption drilldown includes only three actually consumed base units and excludes return and count adjustments')
    assert not errors,errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local sample conversions, unused transfer returns and reviewed single-item counts; no purchasing actual costs or consumption reversals'}
    (OUT/'inventory-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False,indent=2))
    for context in [manager_context,stock_context,cleaner_context]:context.close()
    browser.close()
