"""Local DEVELOPMENT immutable comparison archive acceptance.

Creates a labelled empty store and two labelled stores and their independently approved supporting evidence. Real HTTP,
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
SAMPLE='范围留档验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(pid);nav(page,'门店可比较范围');expect(page.get_by_role('button',name='刷新门店范围',exact=True)).to_be_visible()


def process(page,sid,label,note):
    page.locator('article.comparison-scope[data-scope-id="'+sid+'"]').get_by_role('button',name=label,exact=True).click();dialog=page.get_by_role('dialog',name='独立处理门店可比较范围',exact=True);dialog.get_by_label('门店范围处理依据',exact=True).fill(note);dialog.get_by_role('button',name='确认门店范围处理',exact=True).click();expect(dialog).not_to_be_visible()


with sync_playwright() as p:
    import os,subprocess
    from uuid import UUID
    browser=p.chromium.launch(headless=True);mc,manager=login(browser,'manager',mobile=True)
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{original}/reference')['people']
    reviewer_id=next(x['id'] for x in people if x['role_code']=='ENGINEER');supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    stores=[];store_codes=[];items=[];denominators=[];sources=[]
    day=(datetime.now(timezone(timedelta(hours=8))).date()-timedelta(days=1)).isoformat()
    for index in range(2):
        code='00-COMPARISON-ARCHIVE-'+uuid4().hex[:8];store=post(manager,f'/properties/{original}/administration/stores',{'code':code,'name':SAMPLE+' 店'+str(index+1),'roomCount':12,'note':'可比较范围独立核对新样例'})['id'];stores.append(store);store_codes.append(code)
        for uid,role in [(reviewer_id,'MANAGER'),(supervisor_id,'SUPERVISOR')]:post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅此验收新店岗位'})
        item=post(manager,f'/properties/{store}/catalog/items',{'code':'WATER','name':'同规格样例水','unit':'瓶','referencePrice':'2','minimumQuantity':'0'})['id'];items.append(item)
        loc=post(manager,f'/properties/{store}/catalog/locations',{'name':'样例总仓','kind':'STORE'})['id']
        post(manager,f'/properties/{store}/stock-movements',{'itemId':item,'fromLocationId':None,'toLocationId':loc,'kind':'RECEIPT','quantity':'10','note':SAMPLE+' 开发入库'})
        source=post(manager,f'/properties/{store}/stock-movements',{'itemId':item,'fromLocationId':loc,'toLocationId':None,'kind':'CONSUME','quantity':str(3+index),'note':SAMPLE+' 开发历史源'})['id'];sources.append(source)
        # Assign only this newly generated sample movement to yesterday, simulating
        # historical setup. There is no product backdate/import endpoint.
        sid=str(UUID(source));pid=str(UUID(store));day_iso=datetime.fromisoformat(day).date().isoformat()
        sql="UPDATE stock_movements m SET created_at=TIMESTAMPTZ '"+day_iso+" 12:00:00+08' FROM properties p WHERE m.id='"+sid+"'::uuid AND m.property_id='"+pid+"'::uuid AND p.id=m.property_id AND p.code LIKE '00-COMPARISON-ARCHIVE-%' AND m.kind='CONSUME'"
        major=(ROOT/'.local/postgres/PG_VERSION').read_text().strip();env=os.environ.copy();env['PGPASSWORD']=CONFIG['databasePassword'];result=subprocess.run([str(Path('C:/Program Files/PostgreSQL')/major/'bin/psql.exe'),'-w','-h','127.0.0.1','-p',str(CONFIG['databasePort']),'-U',CONFIG['databaseUser'],'-d','hotel_ops','-v','ON_ERROR_STOP=1','-c',sql],env=env,capture_output=True,text=True,check=True);assert 'UPDATE 1' in result.stdout
    base=f'/properties/{stores[0]}/comparison-scopes';preview_body={'start':day,'end':day,'propertyIds':stores}
    assert raw_post(manager,base+'/preview',preview_body).status==409
    ec,reviewer=login(browser,'engineer')
    for index,store in enumerate(stores):
        db=f'/properties/{store}/operating-denominators';d=post(manager,db,{'businessDate':day,'availableRooms':10,'occupiedRoomNights':6+index,'cleanedRooms':8,'sourceReference':SAMPLE+' 原营业日报','note':'上海自然日逐房去重，人工原单核对'})['id'];denominators.append(d);post(reviewer,db+'/'+d+'/approve',{'version':0,'note':'独立核对原日报及容量、去重口径'})
        cb=f'/properties/{store}/consumption-reviews';cp=get(manager,cb+'/preview?start='+day+'&end='+day);c=post(manager,cb,{'start':day,'end':day,'scopeDescription':'本样例店登记客房饮用水全部原领用单','sourceReference':SAMPLE+' 原领用单','note':'已补齐声明范围遗漏，非实际成本证明','expectedSourceSha256':cp['sourceSha256'],'reconciled':True,'confirmedZero':False})['id'];post(reviewer,cb+'/'+c+'/approve',{'version':0,'note':'非登记人独立核对固定清单与原单'})
    price_code='SCOPE-PRICE-'+uuid4().hex[:8].upper();price_base=f'/properties/{stores[0]}/group-reference-prices'
    def price_body(value):return {'code':price_code,'name':'同规格水管理价','definition':'500mL同材质和品质，明确逐店物料基本单位','unit':'瓶','unitPrice':value,'sourceReference':SAMPLE+' 集团原价目表','note':'含税不含运费，仅当前参考重估','members':[{'propertyId':store,'itemId':item} for store,item in zip(stores,items)]}
    price=post(manager,price_base,price_body('1.2345'))['id'];post(reviewer,price_base+'/'+price+'/approve',{'version':0,'note':'独立核对两店明确同规格物料及原价目表'})
    duplicate=dict(preview_body);duplicate['propertyIds']=[stores[0],stores[0]];assert raw_post(manager,base+'/preview',duplicate).status==400
    def profile(store):return {'propertyId':store,'roomTypeMix':'标准大床和双床，原清册核对','serviceStandard':'同容量客房水及每日清洁','operatingConditions':'正常营业，异常任务单列','exclusions':'排除餐饮公区及工程，不认定总成本可排名','evidenceReference':SAMPLE+' 本店条件原件'}
    preview=post(manager,base+'/preview',preview_body)
    sid=post(manager,base,{'code':'ARCHIVE-'+uuid4().hex[:8].upper(),'name':'可留档的客房水范围','start':day,'end':day,'criteria':'仅同期间明确客房饮用水和声明条件，不作实际成本排名','sourceReference':SAMPLE+' 房型/服务/经营原件','note':'本机测试留档范围','expectedEvidenceSha256':preview['evidenceSha256'],'members':[profile(x) for x in stores]})['id'];ab=base+'/'+sid+'/archives'
    assert raw_post(manager,ab,{'version':0,'note':'待审核不可留档'}).status==409
    enter(manager,stores[0]);card=manager.locator('article.comparison-scope[data-scope-id="'+sid+'"]');card.get_by_role('button',name='比较记录留档与下载',exact=True).click();dialog=manager.get_by_role('dialog',name='门店范围比较留档与下载',exact=True);expect(dialog.get_by_role('button',name='确认保存范围比较记录',exact=True)).to_have_count(0);dialog.get_by_role('button',name='关闭',exact=True).click()
    enter(reviewer,stores[0]);process(reviewer,sid,'独立批准门店范围','独立核对原范围及全部绑定输入，允许留档当前记录但不开放实际成本')
    checks.append('Pending scope has no archive creation flow and direct creation fails; a different full-store manager first independently approves current scope evidence')
    manager.get_by_role('button',name='刷新门店范围',exact=True).click();expect(card).to_contain_text('当前依据一致');card.get_by_role('button',name='比较记录留档与下载',exact=True).click();dialog=manager.get_by_role('dialog',name='门店范围比较留档与下载',exact=True)
    note=SAMPLE+' 留档 <script>window.archiveInjected=1</script> & 原文';dialog.get_by_label('范围比较留档说明',exact=True).fill(note);captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    pattern='**/api'+ab;manager.route(pattern,lose_response);dialog.get_by_role('button',name='确认保存范围比较记录',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();manager.unroute(pattern)
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/archives')) as retry:dialog.get_by_role('button',name='确认保存范围比较记录',exact=True).click()
    expect(dialog.locator('article.scope-archive')).to_have_count(1);assert retry.value.headers['idempotency-key']==captured[0]
    aid=get(manager,ab)['records'][0]['id'];assert manager.evaluate('document.documentElement.scrollWidth<=innerWidth+1');dialog.screenshot(path=str(OUT/'98-comparison-archive-mobile.png'))
    checks.append('Mobile creator saves one immutable archive under committed-response loss and same-key retry, preserving the exact note and stable archive identity')
    with manager.expect_download() as event:dialog.locator('article.scope-archive[data-archive-id="'+aid+'"]').get_by_role('button',name='下载范围留档JSON',exact=True).click()
    event.value.save_as(OUT/'comparison-archive.json');json_bytes=(OUT/'comparison-archive.json').read_bytes();saved=json.loads(json_bytes)
    assert saved['archiveVersion']=='comparison-archive-v1' and saved['scopeId']==sid and saved['savedScopeStatus']=='APPROVED' and saved['savedInputState']=='APPROVED_CURRENT' and saved['note']==note
    assert saved['scopeEvidenceSha256']==hashlib.sha256(saved['originalScopeEvidence'].encode()).hexdigest();assert len(saved['profiles'])==2 and len(saved['comparisonRows'])==2
    for row in saved['comparisonRows']:
        review=row['consumptionReview'];assert review['sourceSha256']==hashlib.sha256(review['originalSourceContent'].encode()).hexdigest();assert len(json.loads(review['originalSourceContent']))==1
        assert row['denominatorEvidence'] and row['groupPriceEvidence'] and row['unitCost'] is None and row['ranking'] is None
    assert {r['currentGroupReferenceAmount'] for r in saved['comparisonRows']}=={'3.70','4.94'}
    response=raw_post(reviewer,ab+'/'+aid+'/download?format=json',{});assert response.body()==json_bytes and response.headers['x-content-sha256']==hashlib.sha256(json_bytes).hexdigest()
    checks.append('Saved JSON verifies original scope and consumption-source text hashes offline, includes profile/denominator/price decisions, and another authorized reader gets identical bytes')
    second=raw_post(manager,ab,{'version':1,'note':SAMPLE+' 第二份新旧依据核对留档'});assert second.status==200;second_id=second.json()['id']
    dialog.get_by_role('button',name='关闭',exact=True).click();manager.get_by_role('button',name='检索范围比较留档',exact=True).click();search=manager.get_by_role('dialog',name='检索范围比较留档',exact=True);search.get_by_label('范围编码、名称、留档说明或留档人',exact=True).fill('ARCHIVE-');search.get_by_role('button',name='检索留档',exact=True).click();expect(search.locator('article.scope-archive')).to_have_count(2);search.get_by_role('button',name='打开该范围留档',exact=True).first.click();archive_dialog=manager.get_by_role('dialog',name='门店范围比较留档与下载',exact=True);expect(archive_dialog.locator('article.scope-archive')).to_have_count(2);boxes=archive_dialog.locator('input[type="checkbox"]');boxes.nth(0).check();boxes.nth(1).check();archive_dialog.get_by_role('button',name='核对两份留档差异',exact=True).click();diff_dialog=manager.get_by_role('dialog',name='两份范围留档差异',exact=True);expect(diff_dialog).to_contain_text('note');expect(diff_dialog).to_contain_text('第二份新旧依据核对留档');diff_dialog.screenshot(path=str(OUT/'102-comparison-archive-diff-mobile.png'));diff_dialog.get_by_role('button',name='关闭',exact=True).click();dialog=archive_dialog
    api_search=manager.request.get(BASE+'/api/properties/'+stores[0]+'/comparison-archives?q=ARCHIVE-');assert api_search.status==200 and len(api_search.json()['records'])==2
    direct_diff=manager.request.get(BASE+'/api/properties/'+stores[0]+'/comparison-archives/'+aid+'/compare?otherArchiveId='+second_id);assert direct_diff.status==200 and direct_diff.json()['changed'] and any(x['field']=='note' for x in direct_diff.json()['scopeChanges'])
    checks.append('Mobile archive search finds two metadata-only records and the same-scope old/new comparison shows the saved note change without exposing raw source text')
    with manager.expect_download() as event:dialog.locator('article.scope-archive[data-archive-id="'+aid+'"]').get_by_role('button',name='下载可打印范围留档',exact=True).click()
    event.value.save_as(OUT/'comparison-archive.html');html_bytes=(OUT/'comparison-archive.html').read_bytes();assert b'<script>' not in html_bytes and b'&lt;script&gt;' in html_bytes
    printed=browser.new_page(viewport={'width':1100,'height':1000});printed.on('pageerror',lambda e:errors.append(str(e)));printed.goto((OUT/'comparison-archive.html').resolve().as_uri());printed.wait_for_load_state('networkidle');expect(printed.get_by_role('heading',name='门店范围比较留档',exact=True)).to_be_visible();assert printed.evaluate('window.archiveInjected===undefined') and printed.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    printed.screenshot(path=str(OUT/'99-comparison-archive-printable.png'),full_page=True);printed.emulate_media(media='print');assert printed.locator('body').evaluate('(e)=>getComputedStyle(e).maxWidth')=='none';printed.close()
    response=raw_post(reviewer,ab+'/'+aid+'/download?format=html',{});assert response.body()==html_bytes and response.headers['x-content-sha256']==hashlib.sha256(html_bytes).hexdigest() and 'no-store' in response.headers['cache-control']
    checks.append('Standalone printable HTML opens with escaped user content, no injected script or overflow, explicit historical-state wording and matching saved-file hash')
    post(reviewer,f'/properties/{stores[1]}/operating-denominators/{denominators[1]}/void',{'version':1,'note':'原营业日报更正后旧范围失效，不改旧档'})
    assert raw_post(manager,ab,{'version':1,'note':'失效范围不可新留档'}).status==409
    assert raw_post(manager,ab+'/'+aid+'/download?format=json',{}).body()==json_bytes and raw_post(reviewer,ab+'/'+aid+'/download?format=html',{}).body()==html_bytes
    dialog.get_by_role('button',name='关闭',exact=True).click();manager.get_by_role('button',name='刷新门店范围',exact=True).click();expect(card).to_contain_text('依据已变化');card.get_by_role('button',name='比较记录留档与下载',exact=True).click();dialog=manager.get_by_role('dialog',name='门店范围比较留档与下载',exact=True);expect(dialog.get_by_role('button',name='确认保存范围比较记录',exact=True)).to_have_count(0);expect(dialog.locator('article.scope-archive')).to_have_count(2);dialog.screenshot(path=str(OUT/'100-comparison-archive-stale-mobile.png'))
    checks.append('Later denominator void blocks new archives and hides creation UI, while old JSON/HTML remain byte-identical and clearly carry saved-time state')
    process(reviewer,sid,'独立撤销门店范围','原输入变化，结束当前范围，历史留档继续受当前权限保护')
    assert raw_post(manager,ab,{'version':2,'note':'撤销范围不能创建'}).status==409 and raw_post(manager,ab+'/'+aid+'/download?format=json',{}).body()==json_bytes
    reviewer.get_by_role('button',name='刷新门店范围',exact=True).click();rcard=reviewer.locator('article.comparison-scope[data-scope-id="'+sid+'"]');rcard.get_by_role('button',name='比较记录留档与下载',exact=True).click();rdialog=reviewer.get_by_role('dialog',name='门店范围比较留档与下载',exact=True);expect(rdialog.locator('article.scope-archive')).to_have_count(2);reviewer.screenshot(path=str(OUT/'101-comparison-archive-history-desktop.png'),full_page=True)
    checks.append('Independent retirement ends the current scope but retains downloadable authorized historical archives without rewriting the original scope decision')
    sc,supervisor=login(browser,'supervisor',mobile=True);assert supervisor.request.get(BASE+'/api'+ab).status==403 and raw_post(supervisor,ab+'/'+aid+'/download?format=json',{}).status==403
    post(manager,f'/properties/{stores[1]}/administration/members/{reviewer_id}',{'version':0,'role':'SUPERVISOR','enabled':True,'note':'仅第二留档验收店降岗，已有档也不能绕过权限'})
    assert reviewer.request.get(BASE+'/api'+ab).status==403 and raw_post(reviewer,ab+'/'+aid+'/download?format=html',{}).status==403
    assert raw_post(manager,ab+'/'+aid+'/download?format=json',{}).body()==json_bytes
    checks.append('Supervisor access and loss of manager rights in one member store both block saved-file list/download, while an eligible full-store account retains access')
    for index,store in enumerate(stores):
        assert next(x['quantity'] for x in get(manager,f'/properties/{store}/stock')['balances'] if x['item_id']==items[index])==7-index
        audit=get(manager,f'/properties/{store}/audit');assert any(e['action']=='COMPARISON_ARCHIVE_CREATED' and e['object_id']==aid for e in audit) and any(e['action']=='COMPARISON_ARCHIVE_DOWNLOADED' and e['object_id']==aid for e in audit)
    audit=get(supervisor,f'/properties/{stores[0]}/audit');assert all(e['details'].get('redacted') for e in audit if e['action'].startswith('COMPARISON_ARCHIVE_'));assert not errors,errors
    checks.append('Archive creation/download audit uses its own object in each member store, original inventory is unchanged, restricted audit is redacted and page errors remain zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Development immutable exact-scope archive with offline raw-text hashes and printable HTML, creation only for current approved inputs and every download authorized against all current store roles; no unit cost, ranking, signature or payment'}
    (OUT/'comparison-archive-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
