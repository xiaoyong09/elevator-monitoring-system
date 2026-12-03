"""Development-only NFC history acceptance; labelled new store, no reader simulation."""
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173'
SAMPLE='NFC换卡历史验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
checks,errors=[],[]

def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page()
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name)
    page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click()
    expect(page.get_by_text('开发样例环境',exact=True)).to_be_visible()
    return page

def get(page,path,status=200):
    response=page.request.get(BASE+'/api'+path)
    assert response.status==status,(path,response.status)
    return response.json()

def post(page,path,body,status=200,key=None):
    csrf=get(page,'/auth/csrf')
    response=page.request.post(BASE+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':key or str(uuid4())})
    assert response.status==status,(path,response.status,response.text())
    return response.json()

def enter(page,property_id):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(property_id)
    page.locator('nav').get_by_role('button',name='布草与洗涤',exact=True).click()
    expect(page.get_by_role('heading',name='布草与洗涤',exact=True)).to_be_visible()
    page.get_by_role('button',name='NFC单件资产',exact=True).click()
    expect(page.get_by_role('heading',name='NFC单件资产',exact=True)).to_be_visible()

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager',True)
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    engineer_id=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    stock_id=next(x['id'] for x in people if x['role_code']=='STOREKEEPER')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-NFC-HISTORY-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'仅新增空白验收店'})['id']
    for person,role in [(engineer_id,'MANAGER'),(stock_id,'STOREKEEPER'),(supervisor_id,'SUPERVISOR')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本新样例店岗位'})
    base=f'/properties/{store}/linen-assets'
    spec=post(manager,f'/properties/{store}/linen/specs',{'code':'NFC-HISTORY','name':'换卡样例床单','description':'按原单件编号追溯换卡','note':'开发样例'})['id']
    def asset(code):
        return post(manager,base,{'specId':spec,'assetCode':code,'note':SAMPLE+' 单件建档'})['id']
    a,b,paged=asset('HISTORY-A'),asset('HISTORY-B'),asset('HISTORY-PAGES')
    before=get(manager,f'/properties/{store}/stock')
    enter(manager,store)
    card=manager.locator(f'article[data-asset-id="{a}"]')
    card.get_by_role('button',name='查看换卡历史',exact=True).click()
    history=manager.get_by_role('dialog',name='NFC绑定与换卡历史',exact=True)
    expect(history).to_contain_text('此资产尚无绑定或解绑记录')
    history.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Known empty asset history opens on mobile without inventing bind records')

    card.get_by_role('button',name='绑定NFC卡',exact=True).click()
    dialog=manager.get_by_role('dialog',name='绑定NFC卡',exact=True)
    dialog.get_by_label('NFC UID（手工录入或读卡器传值）',exact=True).fill('04:A1:B2:C3')
    dialog.get_by_label('操作依据',exact=True).fill(SAMPLE+' 旧卡核对')
    captured=[]
    def lost_response(route):
        captured.append(route.request.headers['idempotency-key'])
        response=route.fetch()
        assert response.ok
        route.abort('failed')
    pattern='**/api'+base+'/'+a+'/bind'
    manager.route(pattern,lost_response)
    dialog.get_by_role('button',name='确认绑定NFC卡',exact=True).click()
    expect(dialog.get_by_role('alert')).to_be_visible()
    manager.unroute(pattern)
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/bind')) as retry:
        dialog.get_by_role('button',name='确认绑定NFC卡',exact=True).click()
    expect(dialog).not_to_be_visible()
    assert retry.value.headers['idempotency-key']==captured[0]
    assert len(get(manager,base+'/'+a+'/history')['records'])==1
    refused=post(manager,base+'/'+a+'/bind',{'version':1,'uid':'04D4E5F6','note':'不能静默覆盖旧卡'},409)
    assert '请先解绑旧卡' in refused['message']
    checks.append('Committed response loss retries once with the original key; replacing a bound card demands explicit unbind')

    card.get_by_role('button',name='解绑NFC卡',exact=True).click()
    dialog=manager.get_by_role('dialog',name='解绑NFC卡',exact=True)
    dialog.get_by_label('操作依据',exact=True).fill('换卡前解绑旧卡，保存旧UID依据')
    dialog.get_by_role('button',name='确认解绑NFC卡',exact=True).click()
    expect(dialog).not_to_be_visible()
    card.get_by_role('button',name='绑定NFC卡',exact=True).click()
    dialog=manager.get_by_role('dialog',name='绑定NFC卡',exact=True)
    dialog.get_by_label('NFC UID（手工录入或读卡器传值）',exact=True).fill('04D4E5F6')
    dialog.get_by_label('操作依据',exact=True).fill('更换新卡 <script>window.nfcHistoryInjected=1</script>')
    dialog.get_by_role('button',name='确认绑定NFC卡',exact=True).click()
    expect(dialog).not_to_be_visible()
    post(manager,base+'/'+b+'/bind',{'version':0,'uid':'04A1B2C3','note':'旧卡核对后分配给B'})
    card.get_by_role('button',name='查看换卡历史',exact=True).click()
    history=manager.get_by_role('dialog',name='NFC绑定与换卡历史',exact=True)
    expect(history.locator('article.nfc-history')).to_have_count(3)
    expect(history).to_contain_text('04D4E5F6')
    expect(history).not_to_contain_text('HISTORY-B')
    assert manager.evaluate('window.nfcHistoryInjected===undefined')
    assert manager.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    history.screenshot(path=str(OUT/'104-nfc-asset-history-mobile.png'))
    history.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Mobile asset history retains old bind/unbind and new bind with actors and notes, escapes script text and excludes another asset')

    manager.get_by_label('按NFC UID查询',exact=True).fill('04-a1-b2-c3')
    manager.get_by_role('button',name='查询绑定关系',exact=True).click()
    lookup=manager.get_by_role('dialog',name='NFC UID查询结果',exact=True)
    expect(lookup).to_contain_text('HISTORY-B')
    lookup.get_by_role('button',name='查看此UID绑定历史',exact=True).click()
    history=manager.get_by_role('dialog',name='NFC绑定与换卡历史',exact=True)
    expect(history.locator('article.nfc-history')).to_have_count(3)
    expect(history).to_contain_text('HISTORY-A')
    expect(history).to_contain_text('HISTORY-B')
    expect(history).not_to_contain_text('04D4E5F6')
    history.screenshot(path=str(OUT/'105-nfc-uid-history-mobile.png'))
    history.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Normalized UID history follows old and new assets while current lookup points to the latest binding')

    for version in range(21):
        if version%2==0:
            post(manager,base+'/'+paged+'/bind',{'version':version,'uid':'04FFFF01','note':'分页验证绑定 '+str(version)})
        else:
            post(manager,base+'/'+paged+'/unbind',{'version':version,'active':False,'note':'分页验证解绑 '+str(version)})
    manager.locator(f'article[data-asset-id="{paged}"]').get_by_role('button',name='查看换卡历史',exact=True).click()
    history=manager.get_by_role('dialog',name='NFC绑定与换卡历史',exact=True)
    expect(history.locator('article.nfc-history')).to_have_count(20)
    history.get_by_role('button',name='历史下一页',exact=True).click()
    expect(history.locator('article.nfc-history')).to_have_count(1)
    expect(history).to_contain_text('分页验证绑定 0')
    history.get_by_role('button',name='关闭',exact=True).click()
    post(manager,base+'/'+a+'/state',{'version':3,'active':False,'note':'停用资产仍可追溯旧卡'})
    assert len(get(manager,base+'/'+a+'/history')['records'])==3
    checks.append('History paginates 21 saved events and remains readable after the asset is disabled')

    stock=login(browser,'stock')
    enter(stock,store)
    expect(stock.get_by_role('button',name='新增单件资产',exact=True)).to_have_count(0)
    stock.locator(f'article[data-asset-id="{a}"]').get_by_role('button',name='查看换卡历史',exact=True).click()
    expect(stock.get_by_role('dialog',name='NFC绑定与换卡历史',exact=True).locator('article.nfc-history')).to_have_count(3)
    stock.screenshot(path=str(OUT/'106-nfc-history-stock-desktop.png'),full_page=True)
    supervisor=login(browser,'supervisor')
    supervisor.get_by_role('button',name='刷新数据',exact=True).click()
    supervisor.get_by_label('当前门店',exact=True).select_option(store)
    supervisor.locator('nav').get_by_role('button',name='布草与洗涤',exact=True).click()
    expect(supervisor.get_by_role('heading',name='布草与洗涤',exact=True)).to_be_visible()
    expect(supervisor.get_by_role('button',name='NFC单件资产',exact=True)).to_have_count(0)
    get(supervisor,base+'/'+a+'/history',403)
    get(supervisor,base+'/tag-history?uid=04A1B2C3',403)
    checks.append('Storekeeper can read history without management controls; supervisor sees no NFC tab and history APIs deny access')

    reviewer=login(browser,'engineer')
    get(reviewer,base+'/'+a+'/history')
    post(manager,f'/properties/{store}/administration/members/{engineer_id}',{'version':0,'role':'MANAGER','enabled':False,'note':'仅撤销新验收店权限'})
    get(reviewer,base+'/'+a+'/history',403)
    get(reviewer,base+'/tag-history?uid=04A1B2C3',403)
    get(manager,f'/properties/{original}/linen-assets/{a}/history',404)
    get(manager,base+'/'+a+'/history?limit=101',400)
    checks.append('Revoked manager, non-member route and invalid pagination cannot bypass history access checks')

    assert get(manager,f'/properties/{store}/stock')==before
    assert not errors,errors
    checks.append('All history reads and card operations preserve quantity inventory and browser page errors remain zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Saved per-asset and per-UID history with current store access, explicit unbind and version validation; no NFC hardware or laundry tracking claim'}
    (OUT/'linen-nfc-history-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
