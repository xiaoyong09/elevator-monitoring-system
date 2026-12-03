"""Local DEVELOPMENT comparison scope and condition review acceptance.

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
SAMPLE='门店范围验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
        code='00-COMPARISON-SCOPE-'+uuid4().hex[:8];store=post(manager,f'/properties/{original}/administration/stores',{'code':code,'name':SAMPLE+' 店'+str(index+1),'roomCount':12,'note':'可比较范围独立核对新样例'})['id'];stores.append(store);store_codes.append(code)
        for uid,role in [(reviewer_id,'MANAGER'),(supervisor_id,'SUPERVISOR')]:post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅此验收新店岗位'})
        item=post(manager,f'/properties/{store}/catalog/items',{'code':'WATER','name':'同规格样例水','unit':'瓶','referencePrice':'2','minimumQuantity':'0'})['id'];items.append(item)
        loc=post(manager,f'/properties/{store}/catalog/locations',{'name':'样例总仓','kind':'STORE'})['id']
        post(manager,f'/properties/{store}/stock-movements',{'itemId':item,'fromLocationId':None,'toLocationId':loc,'kind':'RECEIPT','quantity':'10','note':SAMPLE+' 开发入库'})
        source=post(manager,f'/properties/{store}/stock-movements',{'itemId':item,'fromLocationId':loc,'toLocationId':None,'kind':'CONSUME','quantity':str(3+index),'note':SAMPLE+' 开发历史源'})['id'];sources.append(source)
        # Assign only this newly generated sample movement to yesterday, simulating
        # historical setup. There is no product backdate/import endpoint.
        sid=str(UUID(source));pid=str(UUID(store));day_iso=datetime.fromisoformat(day).date().isoformat()
        sql="UPDATE stock_movements m SET created_at=TIMESTAMPTZ '"+day_iso+" 12:00:00+08' FROM properties p WHERE m.id='"+sid+"'::uuid AND m.property_id='"+pid+"'::uuid AND p.id=m.property_id AND p.code LIKE '00-COMPARISON-SCOPE-%' AND m.kind='CONSUME'"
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
    checks.append('Scope preview rejects missing prerequisites and duplicate stores; two new stores first obtain independent denominator, source-list and explicit price approvals')
    enter(manager,stores[0]);manager.get_by_role('button',name='申请门店可比较范围',exact=True).click();dialog=manager.get_by_role('dialog',name='申请门店可比较范围及条件',exact=True)
    for label,value in [('门店范围编码','SCOPE-'+uuid4().hex[:8].upper()),('门店范围名称','同期间客房饮用水范围'),('范围开始日期',day),('范围结束日期',day),('共同适用范围与差异处理原则','仅同标准客房饮用水核对，不比较采购实际成本和全店总耗用'),('共同原凭证编号与来源',SAMPLE+' 两店房型/服务/营业原件'),('门店范围申请依据','逐店核对房型、服务、营业条件与排除项，非成本排名')]:dialog.get_by_label(label,exact=True).fill(value)
    for index in range(2):dialog.get_by_role('checkbox',name=store_codes[index]+' · '+SAMPLE+' 店'+str(index+1),exact=True).check()
    def profile(store):return {'propertyId':store,'roomTypeMix':'标准大床房及双床房，原清册逐项核对','serviceStandard':'每日清洁、同容量客房饮用水补给','operatingConditions':'正常营业，无装修、包租或会议特殊任务','exclusions':'排除餐饮、公区专项和工程耗材；差异单列','evidenceReference':SAMPLE+' 本店原房型/服务标准'}
    for index,store in enumerate(stores):
        name=SAMPLE+' 店'+str(index+1);m=profile(store)
        for suffix,key in [(' 房型结构','roomTypeMix'),(' 服务标准','serviceStandard'),(' 经营条件','operatingConditions'),(' 排除项及差异处理','exclusions'),(' 条件原凭证','evidenceReference')]:dialog.get_by_label(name+suffix,exact=True).fill(m[key])
    dialog.get_by_role('button',name='读取同期间已核对依据',exact=True).click();expect(dialog.locator('.scope-evidence')).to_be_visible();assert dialog.locator('.scope-evidence').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1');dialog.locator('.scope-evidence').screenshot(path=str(OUT/'94-comparison-scope-evidence-mobile.png'));dialog.get_by_role('button',name='提交门店范围独立审核',exact=True).click();expect(dialog).not_to_be_visible();expect(manager.locator('article.comparison-scope')).to_have_count(1)
    first=get(manager,base)['records'][0]['id'];saved=get(manager,base+'/'+first+'/evidence');assert len(saved['evidence']['properties'])==2 and saved['evidence']['properties'][0]['groupPriceItems']
    assert raw_post(manager,base+'/'+first+'/approve',{'version':0,'note':'申请人不能自审'}).status==409;assert manager.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    checks.append('Mobile admin explicitly records both store profiles and exclusions, freezes all supporting IDs/hash and cannot self-approve')
    enter(reviewer,stores[0]);card=reviewer.locator('article.comparison-scope[data-scope-id="'+first+'"]');card.get_by_role('button',name='查看保存的范围依据',exact=True).click();proof=reviewer.get_by_role('dialog',name='原门店范围保存的依据',exact=True);expect(proof).to_contain_text(SAMPLE+' 店1');expect(proof).to_contain_text(SAMPLE+' 店2');proof.get_by_role('button',name='关闭',exact=True).click()
    card.get_by_role('button',name='独立批准门店范围',exact=True).click();dialog=reviewer.get_by_role('dialog');dialog.get_by_label('门店范围处理依据',exact=True).fill('独立对照两店房型、服务、营业原件和排除项，并核对固定输入依据；不认定实际成本可排名')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    pattern='**/api'+base+'/'+first+'/approve';reviewer.route(pattern,lose_response);dialog.get_by_role('button',name='确认门店范围处理',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();reviewer.unroute(pattern)
    with reviewer.expect_request(lambda r:r.method=='POST' and r.url.endswith('/approve')) as retry:dialog.get_by_role('button',name='确认门店范围处理',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0];expect(card).to_contain_text('当前依据一致');reviewer.screenshot(path=str(OUT/'95-comparison-scope-approved-desktop.png'),full_page=True)
    checks.append('Another full-store manager reads fixed evidence and independently approves once despite a committed-but-lost response and retry')
    nav(reviewer,'多店比较');reviewer.get_by_label('耗用开始日期',exact=True).fill(day);reviewer.get_by_label('耗用结束日期',exact=True).fill(day);reviewer.get_by_role('button',name='应用日期',exact=True).click();row=reviewer.get_by_role('row').filter(has_text=SAMPLE+' 店1');row.get_by_role('button',name='SKU明细',exact=True).click();expect(reviewer.locator('.comparison-scope-status')).to_contain_text('定义范围内的输入证据已就绪');expect(row).to_contain_text('条件不足，不计算')
    with reviewer.expect_download() as event:reviewer.get_by_role('button',name='导出当前汇总',exact=True).click()
    event.value.save_as(OUT/'comparison-scope-report.csv');import csv
    rows=list(csv.reader((OUT/'comparison-scope-report.csv').read_text(encoding='utf-8-sig').splitlines()));exported=next(r for r in rows if r[0]==SAMPLE+' 店1');assert exported[24:28]==['APPROVED_CURRENT',first,saved['evidenceSha256'],'true']
    sc,supervisor=login(browser,'supervisor',mobile=True);supervisor.get_by_role('button',name='刷新数据',exact=True).click();supervisor.get_by_label('当前门店',exact=True).select_option(stores[0]);expect(supervisor.locator('nav').get_by_role('button',name='门店可比较范围',exact=True)).to_have_count(0);assert supervisor.request.get(BASE+'/api'+base+'/'+first+'/evidence').status==403
    report=get(supervisor,'/reports/comparison?start='+day+'&end='+day);local=next(x for x in report['properties'] if x['id']==stores[0]);assert local['comparisonScope']['state']=='RESTRICTED' and local['comparisonScope']['scopeId'] is None
    audit=get(supervisor,f'/properties/{stores[0]}/audit');assert all(e['details'].get('redacted') for e in audit if e['action'].startswith('COMPARISON_SCOPE_'))
    checks.append('Report/CSV identify exact scope and input readiness while leaving unit cost/ranking closed; supervisor cannot read cross-store evidence or restricted audit details')
    post(reviewer,f'/properties/{stores[1]}/operating-denominators/{denominators[1]}/void',{'version':1,'note':'样例原日报更正，原范围输入应失效'})
    manager.get_by_role('button',name='刷新门店范围',exact=True).click();expect(manager.locator('article.comparison-scope[data-scope-id="'+first+'"]')).to_contain_text('依据已变化');assert get(manager,base+'/'+first+'/evidence')==saved
    manager.screenshot(path=str(OUT/'96-comparison-scope-stale-mobile.png'),full_page=True)
    fresh=post(manager,f'/properties/{stores[1]}/operating-denominators',{'businessDate':day,'availableRooms':10,'occupiedRoomNights':7,'cleanedRooms':8,'sourceReference':SAMPLE+' 更正原日报','note':'原数字一致但新凭证和新独立核对'})['id'];post(reviewer,f'/properties/{stores[1]}/operating-denominators/{fresh}/approve',{'version':0,'note':'独立核对更正原日报'})
    assert get(manager,base)['records'][0]['inputState']=='STALE'
    checks.append('Voiding a bound denominator invalidates the scope immediately; reapproval under a new evidence ID does not silently refresh frozen scope bytes')
    nav(reviewer,'门店可比较范围');process(reviewer,first,'独立撤销门店范围','原分母依据改变，独立撤销后按新原件重新申请')
    history_code='SCOPE-HISTORY-'+uuid4().hex[:8].upper()
    def scope_body():return {'code':history_code,'name':'同期间客房水范围新依据','start':day,'end':day,'criteria':'相同房型/服务条件，仅所列客房水，不作成本排名','sourceReference':SAMPLE+' 原件核对','note':'新依据另提，旧资料保留','expectedEvidenceSha256':post(manager,base+'/preview',preview_body)['evidenceSha256'],'members':[profile(x) for x in stores]}
    pending=post(manager,base,scope_body())['id'];post(reviewer,price_base+'/'+price+'/retire',{'version':1,'note':'原管理价撤销后新价独立核对'})
    new_price=post(manager,price_base,price_body('2.0000'))['id'];post(reviewer,price_base+'/'+new_price+'/approve',{'version':0,'note':'独立核对更新原价表2元/瓶'})
    assert raw_post(reviewer,base+'/'+pending+'/approve',{'version':0,'note':'旧价格输入不能继续批准'}).status==409
    reviewer.get_by_role('button',name='刷新门店范围',exact=True).click();process(reviewer,pending,'记录门店范围未通过','保存后价格依据改变，不通过旧范围')
    current=post(manager,base,scope_body())['id'];post(reviewer,base+'/'+current+'/approve',{'version':0,'note':'独立核对新输入和原条件，保留旧未通过'})
    checks.append('Price replacement blocks approval of an old pending scope; rejection and a newly captured scope are required before current approval')
    post(reviewer,base+'/'+current+'/retire',{'version':1,'note':'演练重新确认原条件，旧批准保留'})
    cancelled=post(manager,base,scope_body())['id'];post(manager,base+'/'+cancelled+'/cancel',{'version':0,'note':'本人取消待审核范围，原申请保留'})
    current=post(manager,base,scope_body())['id'];post(reviewer,base+'/'+current+'/approve',{'version':0,'note':'独立核对最终声明与输入依据'})
    reviewer.get_by_role('button',name='刷新门店范围',exact=True).click();expect(reviewer.locator('article.comparison-scope')).to_have_count(5);reviewer.screenshot(path=str(OUT/'97-comparison-scope-history-desktop.png'),full_page=True)
    checks.append('Retired, rejected and creator-cancelled proposals remain separate; only a fresh independently approved scope is current for the exact member set and dates')
    post(manager,f'/properties/{stores[1]}/administration/members/{reviewer_id}',{'version':0,'role':'SUPERVISOR','enabled':True,'note':'仅第二样例店降岗，验证全成员店资格'})
    assert get(reviewer,base)['records']==[] and reviewer.request.get(BASE+'/api'+base+'/'+current+'/evidence').status==403
    assert raw_post(reviewer,base+'/'+current+'/retire',{'version':1,'note':'缺一店资格不得处理'}).status==403
    for index,store in enumerate(stores):assert next(x['quantity'] for x in get(manager,f'/properties/{store}/stock')['balances'] if x['item_id']==items[index])==7-index
    assert manager.evaluate('document.documentElement.scrollWidth<=innerWidth+1') and not errors,errors
    checks.append('Losing a role in one member store hides all cross-store records and blocks direct evidence/mutations, while original inventory and page stability remain intact')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Development exact-period manual comparison condition review bound to complete denominators/current consumption review/current explicit group prices; no actual cost computation, ranking or automatic real-hotel certification'}
    (OUT/'comparison-scope-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
