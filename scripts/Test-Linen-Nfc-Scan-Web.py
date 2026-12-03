"""Development sample: NFC asset search and transient UID review, no hardware reads."""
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
SAMPLE='NFC暂存验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    r=page.request.get(BASE+'/api'+path)
    assert r.status==status,(path,r.status)
    return r.json()

def post(page,path,body,status=200):
    csrf=get(page,'/auth/csrf')
    r=page.request.post(BASE+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':str(uuid4())})
    assert r.status==status,(path,r.status,r.text())
    return r.json()

def enter(page,pid):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(pid)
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
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-NFC-SCAN-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'本轮新空白店'})['id']
    for person,role in [(engineer_id,'MANAGER'),(stock_id,'STOREKEEPER')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅授予本新验收店'})
    base=f'/properties/{store}/linen-assets'
    spec=post(manager,f'/properties/{store}/linen/specs',{'code':'SCAN-SHEET','name':'暂存样例床单','description':'UID文本核对，非硬件读取','note':'开发样例'})['id']
    def asset(code):
        return post(manager,base,{'specId':spec,'assetCode':code,'note':SAMPLE})['id']
    active,unbound,retired=asset('SCAN-A'),asset('SCAN-U'),asset('SCAN-R')
    for aid,uid in [(active,'04A1B2C3'),(unbound,'04D4E5F6'),(retired,'04FFEE11')]:
        post(manager,base+'/'+aid+'/bind',{'version':0,'uid':uid,'note':'暂存核对样例卡'})
    post(manager,base+'/'+unbound+'/unbind',{'version':1,'active':False,'note':'旧卡已解绑'})
    post(manager,base+'/'+retired+'/state',{'version':1,'active':False,'note':'资产停用，扫描不得计作可识别有效件'})
    for n in range(25):
        asset('PAGE-'+str(n).zfill(2))
    before=get(manager,f'/properties/{store}/stock')
    enter(manager,store)
    section=manager.locator('section.linen-assets')
    section.get_by_label('检索资产编号、规格或当前UID',exact=True).fill('PAGE-')
    section.get_by_role('button',name='检索单件资产',exact=True).click()
    expect(section.locator('article[data-asset-id]')).to_have_count(20)
    section.get_by_role('button',name='资产下一页',exact=True).click()
    expect(section.locator('article[data-asset-id]')).to_have_count(5)
    expect(section).to_contain_text('PAGE-00')
    manager.screenshot(path=str(OUT/'107-nfc-asset-search-mobile.png'),full_page=True)
    checks.append('Mobile literal asset search paginates 25 assets as 20 plus 5 and finds the oldest item')

    section.get_by_label('检索资产编号、规格或当前UID',exact=True).fill('04-a1-b2-c3')
    section.get_by_label('资产状态筛选',exact=True).select_option('ACTIVE')
    section.get_by_label('绑定状态筛选',exact=True).select_option('BOUND')
    section.get_by_role('button',name='检索单件资产',exact=True).click()
    expect(section.locator('article[data-asset-id]')).to_have_count(1)
    expect(section.locator(f'article[data-asset-id="{active}"]')).to_be_visible()
    section.get_by_label('检索资产编号、规格或当前UID',exact=True).fill('%')
    section.get_by_role('button',name='检索单件资产',exact=True).click()
    expect(section.locator('article[data-asset-id]')).to_have_count(0)
    section.get_by_role('button',name='清空资产筛选',exact=True).click()
    expect(section.locator('article[data-asset-id]')).to_have_count(20)
    checks.append('Current UID format normalization combines with status and binding filters; wildcard characters are literal and clearing resets the page')

    section.get_by_role('button',name='UID暂存核对',exact=True).click()
    dialog=manager.get_by_role('dialog',name='UID暂存核对',exact=True)
    values='04:A1:B2:C3\n04a1b2c3\nUNKNOWN01\n04D4E5F6\n04FFEE11\n!\n<script>window.nfcScanInjected=1</script>'
    dialog.get_by_label('待核对UID清单（每行一个）',exact=True).fill(values)
    dialog.get_by_role('button',name='核对当前绑定关系',exact=True).click()
    results=dialog.get_by_role('region',name='UID核对结果',exact=True)
    expect(results.locator('article[data-scan-state="MATCHED"]')).to_have_count(1)
    expect(results.locator('article[data-scan-state="DUPLICATE"]')).to_have_count(1)
    expect(results.locator('article[data-scan-state="UNKNOWN"]')).to_have_count(1)
    expect(results.locator('article[data-scan-state="UNBOUND"]')).to_have_count(1)
    expect(results.locator('article[data-scan-state="RETIRED"]')).to_have_count(1)
    expect(results.locator('article[data-scan-state="INVALID"]')).to_have_count(2)
    assert manager.evaluate('window.nfcScanInjected===undefined')
    assert manager.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    dialog.screenshot(path=str(OUT/'108-nfc-scan-review-mobile.png'))
    checks.append('UID batch review classifies matched, duplicate, unknown, unbound, retired and invalid rows; exceptions are not counted as matched and text is escaped')

    post(manager,base+'/'+active+'/unbind',{'version':1,'active':False,'note':'核对后解绑，需要再次核对'})
    dialog.get_by_role('button',name='核对当前绑定关系',exact=True).click()
    expect(results.locator('article[data-scan-state="MATCHED"]')).to_have_count(0)
    expect(results.locator('article[data-scan-state="UNBOUND"]')).to_have_count(2)
    dialog.get_by_label('待核对UID清单（每行一个）',exact=True).fill('UNKNOWN01')
    expect(results).to_have_count(0)
    dialog.get_by_role('button',name='核对当前绑定关系',exact=True).click()
    expect(results.locator('article[data-scan-state="UNKNOWN"]')).to_have_count(1)
    checks.append('Recheck reflects a later unbind, and editing the candidate list immediately clears the previous result')

    dialog.get_by_role('button',name='清空暂存清单',exact=True).click()
    expect(dialog.get_by_label('待核对UID清单（每行一个）',exact=True)).to_have_value('')
    dialog.get_by_label('待核对UID清单（每行一个）',exact=True).fill('SECRET-DRAFT-UID')
    dialog.get_by_role('button',name='关闭',exact=True).click()
    section.get_by_role('button',name='UID暂存核对',exact=True).click()
    dialog=manager.get_by_role('dialog',name='UID暂存核对',exact=True)
    expect(dialog.get_by_label('待核对UID清单（每行一个）',exact=True)).to_have_value('')
    dialog.get_by_label('待核对UID清单（每行一个）',exact=True).fill('\n'.join(['UNKNOWN01']*101))
    dialog.get_by_role('button',name='核对当前绑定关系',exact=True).click()
    expect(dialog.get_by_role('alert')).to_contain_text('1至100行')
    dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Clearing or closing discards transient UID candidates, reopening is empty, and 101 lines are rejected before requesting review')

    stock=login(browser,'stock')
    enter(stock,store)
    stock.get_by_role('button',name='UID暂存核对',exact=True).click()
    stock_dialog=stock.get_by_role('dialog',name='UID暂存核对',exact=True)
    stock_dialog.get_by_label('待核对UID清单（每行一个）',exact=True).fill('04FFEE11')
    stock_dialog.get_by_role('button',name='核对当前绑定关系',exact=True).click()
    expect(stock_dialog.locator('article[data-scan-state="RETIRED"]')).to_have_count(1)
    stock.screenshot(path=str(OUT/'109-nfc-scan-stock-desktop.png'),full_page=True)
    assert stock.get_by_role('button',name='新增单件资产',exact=True).count()==0
    checks.append('Storekeeper may review UID candidates without asset management controls')

    reviewer=login(browser,'engineer')
    post(reviewer,base+'/scan-preview',{'uids':['04FFEE11']})
    post(manager,f'/properties/{store}/administration/members/{engineer_id}',{'version':0,'role':'MANAGER','enabled':False,'note':'仅撤销本新样例店权限'})
    post(reviewer,base+'/scan-preview',{'uids':['04FFEE11']},403)
    get(reviewer,base+'?q=SCAN',403)
    other=post(manager,f'/properties/{original}/linen-assets/scan-preview',{'uids':['04FFEE11']})
    assert other['records'][0]['state']=='UNKNOWN' and 'asset_id' not in other['records'][0]
    checks.append('Revocation blocks refreshed search and review, while another store treats this UID as unknown without disclosing the asset')

    audit=get(manager,f'/properties/{store}/audit')
    post(manager,base+'/scan-preview',{'uids':['04FFEE11','04FFEE11']})
    assert get(manager,f'/properties/{store}/audit')==audit
    assert get(manager,f'/properties/{store}/stock')==before
    assert not errors,errors
    checks.append('Review creates no audit, inventory or laundry event and all browser page errors remain zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Paged local asset lookup and transient UID identification review only; no hardware reads or inventory/laundry posting'}
    (OUT/'linen-nfc-scan-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
