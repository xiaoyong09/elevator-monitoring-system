"""Local DEVELOPMENT consumption completeness review acceptance.

Creates a labelled empty store and local sample movements and closed-period review evidence. Real HTTP,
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
SAMPLE='耗用核对验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(pid);nav(page,'耗用完整性核对');expect(page.locator('.consumption-review-summary')).to_be_visible()


def filter_period(page,start,end):
    page.get_by_label('完整性核对开始日期',exact=True).fill(start);page.get_by_label('完整性核对结束日期',exact=True).fill(end);page.get_by_role('button',name='查询期间核对',exact=True).click();expect(page.locator('.consumption-review-summary')).to_contain_text(start+' 至 '+end)


def process(page,rid,label,note):
    page.locator('article.consumption-review[data-review-id="'+rid+'"]').get_by_role('button',name=label,exact=True).click();dialog=page.get_by_role('dialog',name='处理期间耗用核对',exact=True);dialog.get_by_label('期间耗用处理依据',exact=True).fill(note);dialog.get_by_role('button',name='确认期间耗用处理',exact=True).click();expect(dialog).not_to_be_visible()


def submit(page,zero=False):
    page.get_by_role('button',name='提交期间耗用核对',exact=True).click();dialog=page.get_by_role('dialog',name='提交期间耗用完整性核对',exact=True);dialog.get_by_role('button',name='读取当前耗用预览',exact=True).click();expect(dialog.locator('.consumption-preview')).to_be_visible()
    dialog.get_by_label('本次耗用核对范围',exact=True).fill('本样例店测试饮用水的领用/退回原单，全部已登记耗材，不含洗涤或财务成本')
    dialog.get_by_label('耗用核对原凭证编号与来源',exact=True).fill(SAMPLE+' 原领用日报与退回清单')
    dialog.get_by_label('耗用完整性申请说明',exact=True).fill('已逐项核对原件并补齐声明范围遗漏；无真实酒店或个人信息')
    dialog.get_by_role('checkbox',name='已逐项核对声明范围内原单，遗漏已补录，不把未登记当零',exact=True).check()
    if zero:dialog.get_by_role('checkbox',name='已据原凭证明确确认本期间声明范围内零耗用',exact=True).check()
    dialog.get_by_role('button',name='确认保存并申请独立核对',exact=True).click();expect(dialog).not_to_be_visible();expect(page.locator('article.consumption-review').filter(has_text='待独立核对')).to_have_count(1)


with sync_playwright() as p:
    import os,subprocess
    from uuid import UUID
    browser=p.chromium.launch(headless=True);mc,manager=login(browser,'manager')
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{original}/reference')['people']
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'ZZ-CONSUMPTION-REVIEW-'+uuid4().hex[:8],'name':SAMPLE+' 空白店','roomCount':12,'note':'期间完整性独立核对样例'})['id']
    assigned={role:next(x['id'] for x in people if x['role_code']==role) for role in ['STOREKEEPER','ENGINEER','SUPERVISOR']}
    for role,uid in assigned.items():post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':'MANAGER' if role=='ENGINEER' else role,'enabled':True,'note':'仅新样例店岗位，独立审核人不是源耗用登记人'})
    item=post(manager,f'/properties/{store}/catalog/items',{'code':'WATER','name':'核对样例水','unit':'瓶','referencePrice':'2','minimumQuantity':'0'})['id'];location=post(manager,f'/properties/{store}/catalog/locations',{'name':'样例总仓','kind':'STORE'})['id']
    post(manager,f'/properties/{store}/stock-movements',{'itemId':item,'fromLocationId':None,'toLocationId':location,'kind':'RECEIPT','quantity':'10','note':SAMPLE+' 样例入库，非真实采购'})
    day=(datetime.now(timezone(timedelta(hours=8))).date()-timedelta(days=1)).isoformat();prior=(datetime.fromisoformat(day).date()-timedelta(days=1)).isoformat();base=f'/properties/{store}/consumption-reviews'
    def historical_consume(quantity):
        # ONLY this script's newly created, labelled sample movement is assigned a
        # historical timestamp, simulating a late correction/import. Product has no backdate API.
        source=post(manager,f'/properties/{store}/stock-movements',{'itemId':item,'fromLocationId':location,'toLocationId':None,'kind':'CONSUME','quantity':str(quantity),'note':SAMPLE+' historical sample source'})['id']
        sid=str(UUID(source));pid=str(UUID(store));day_iso=datetime.fromisoformat(day).date().isoformat()
        sql="UPDATE stock_movements m SET created_at=TIMESTAMPTZ '"+day_iso+" 12:00:00+08' FROM properties p WHERE m.id='"+sid+"'::uuid AND m.property_id='"+pid+"'::uuid AND p.id=m.property_id AND p.code LIKE 'ZZ-CONSUMPTION-REVIEW-%' AND m.kind='CONSUME'"
        major=(ROOT/'.local/postgres/PG_VERSION').read_text().strip();psql=Path('C:/Program Files/PostgreSQL')/major/'bin/psql.exe';env=os.environ.copy();env['PGPASSWORD']=CONFIG['databasePassword']
        result=subprocess.run([str(psql),'-w','-h','127.0.0.1','-p',str(CONFIG['databasePort']),'-U',CONFIG['databaseUser'],'-d','hotel_ops','-v','ON_ERROR_STOP=1','-c',sql],env=env,capture_output=True,text=True,check=True)
        assert 'UPDATE 1' in result.stdout,'Only the new sample movement must be backdated'
        return source
    first_source=historical_consume(3)
    kc,clerk=login(browser,'stock',mobile=True);enter(clerk,store);filter_period(clerk,day,day);submit(clerk)
    def records(page=manager,start=day,end=day):return get(page,base+'?start='+start+'&end='+end)['records']
    first=records()[0]['id'];saved=get(manager,base+'/'+first+'/sources');assert saved['sourceCount']==1 and saved['records'][0]['id']==first_source
    assert clerk.evaluate('document.documentElement.scrollWidth<=innerWidth+1');clerk.screenshot(path=str(OUT/'90-consumption-review-request-mobile.png'),full_page=True)
    checks.append('Mobile storekeeper previews, explicitly reconciles scope/source documents and freezes an ended-period consumption list and hash')
    enter(manager,store);filter_period(manager,day,day);card=manager.locator('article.consumption-review[data-review-id="'+first+'"]');expect(card.get_by_role('button',name='独立通过期间核对',exact=True)).to_have_count(0)
    assert raw_post(manager,base+'/'+first+'/approve',{'version':0,'note':'源登记人不能自审'}).status==409
    assert raw_post(clerk,base+'/'+first+'/approve',{'version':0,'note':'库管不能批准'}).status==403
    ec,reviewer=login(browser,'engineer');enter(reviewer,store);filter_period(reviewer,day,day);reviewer.locator('article.consumption-review[data-review-id="'+first+'"]').get_by_role('button',name='查看保存耗用清单',exact=True).click();dialog=reviewer.get_by_role('dialog',name='原核对保存的耗用清单',exact=True);expect(dialog).to_contain_text(first_source);expect(dialog).to_contain_text('基本数量：3.000');dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Both the requestor and original consumption recorder are excluded from approval; another current manager reads the immutable saved evidence')
    card=reviewer.locator('article.consumption-review[data-review-id="'+first+'"]');card.get_by_role('button',name='独立通过期间核对',exact=True).click();dialog=reviewer.get_by_role('dialog');dialog.get_by_label('期间耗用处理依据',exact=True).fill('独立对照声明范围原领用/退回单及保存清单，仅确认本份原记录依据')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    pattern='**/api'+base+'/'+first+'/approve';reviewer.route(pattern,lose_response);dialog.get_by_role('button',name='确认期间耗用处理',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();reviewer.unroute(pattern)
    with reviewer.expect_request(lambda r:r.method=='POST' and r.url.endswith('/approve')) as retry:dialog.get_by_role('button',name='确认期间耗用处理',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0];expect(reviewer.locator('.consumption-review-summary')).to_contain_text('同期间已独立核对，当前源一致');reviewer.screenshot(path=str(OUT/'91-consumption-review-approved-desktop.png'),full_page=True)
    checks.append('Independent approval survives committed-response loss with the same idempotency key and yields a currently matching exact-period conclusion')
    nav(reviewer,'多店比较');reviewer.get_by_label('耗用开始日期',exact=True).fill(day);reviewer.get_by_label('耗用结束日期',exact=True).fill(day);reviewer.get_by_role('button',name='应用日期',exact=True).click();row=reviewer.get_by_role('row').filter(has_text=SAMPLE+' 空白店');row.get_by_role('button',name='SKU明细',exact=True).click();expect(reviewer.locator('.comparison-consumption-review')).to_contain_text('同期间已独立核对，当前源一致');expect(row).to_contain_text('条件不足，不计算')
    with reviewer.expect_download() as event:reviewer.get_by_role('button',name='导出当前汇总',exact=True).click()
    event.value.save_as(OUT/'consumption-review-comparison.csv');import csv
    rows=list(csv.reader((OUT/'consumption-review-comparison.csv').read_text(encoding='utf-8-sig').splitlines()));exported=next(r for r in rows if r[0]==SAMPLE+' 空白店');assert exported[21:24]==['APPROVED_CURRENT',first,saved['sourceSha256']]
    sc,supervisor=login(browser,'supervisor',mobile=True);supervisor.get_by_role('button',name='刷新数据',exact=True).click();supervisor.get_by_label('当前门店',exact=True).select_option(store);expect(supervisor.locator('nav').get_by_role('button',name='耗用完整性核对',exact=True)).to_have_count(0);assert supervisor.request.get(BASE+'/api'+base+'/'+first+'/sources').status==403
    audit=get(supervisor,f'/properties/{store}/audit');assert all(e['details'].get('redacted') for e in audit if e['action'].startswith('CONSUMPTION_REVIEW_'))
    checks.append('Report and CSV bind the exact review/hash while cost and property-condition gates remain closed; supervisor cannot read source evidence or restricted audit details')
    second_source=historical_consume(1);summary=get(manager,base+'?start='+day+'&end='+day)['summary'];assert summary['state']=='STALE' and summary['savedSourceCount']==1 and summary['currentSourceCount']==2
    assert get(manager,base+'/'+first+'/sources')==saved
    clerk.get_by_role('button',name='刷新期间核对',exact=True).click();expect(clerk.locator('.consumption-review-summary')).to_contain_text('源耗用已变化，原核对已失效');clerk.screenshot(path=str(OUT/'92-consumption-review-stale-mobile.png'),full_page=True)
    nav(reviewer,'耗用完整性核对');filter_period(reviewer,day,day);process(reviewer,first,'独立作废期间核对','模拟历史补录后原清单失效，独立作废但原批准和来源保留')
    clerk.get_by_role('button',name='刷新期间核对',exact=True).click();expect(clerk.locator('.consumption-review-summary')).to_contain_text('未取得同期间独立核对');submit(clerk);pending=next(r['id'] for r in records() if r['status']=='REVIEW');assert get(manager,base+'/'+pending+'/sources')['sourceCount']==2
    checks.append('Late sample source addition invalidates the earlier conclusion immediately; saved bytes stay fixed and independent void permits a fresh complete capture')
    historical_consume(1);assert raw_post(reviewer,base+'/'+pending+'/approve',{'version':0,'note':'旧清单不能批准'}).status==409
    reviewer.get_by_role('button',name='刷新期间核对',exact=True).click();process(reviewer,pending,'记录期间核对未通过','保存后再次模拟历史补录，旧清单拒绝通过')
    clerk.get_by_role('button',name='刷新期间核对',exact=True).click();expect(clerk.locator('.consumption-review-summary')).to_contain_text('未取得同期间独立核对');submit(clerk);current=next(r['id'] for r in records() if r['status']=='REVIEW')
    reviewer.get_by_role('button',name='刷新期间核对',exact=True).click();process(reviewer,current,'独立通过期间核对','逐项核对三笔当前源及原件，旧清单和未通过保留')
    assert get(manager,base+'?start='+day+'&end='+day)['summary']['state']=='APPROVED_CURRENT';assert len(records())==3
    reviewer.screenshot(path=str(OUT/'93-consumption-review-history-desktop.png'),full_page=True)
    checks.append('Source changes before approval reject an old list, preserve rejected history and require a new three-source capture and independent decision')
    filter_period(clerk,prior,prior);submit(clerk,zero=True);zero=next(r['id'] for r in records(start=prior,end=prior) if r['status']=='REVIEW');process(clerk,zero,'取消本人期间核对','取消本次零耗用核对，不能自动沿用其他期间结论')
    assert get(manager,base+'?start='+prior+'&end='+day)['summary']['state']=='UNREVIEWED';assert get(manager,base+'?start='+prior+'&end='+prior)['summary']['state']=='UNREVIEWED'
    assert raw_post(manager,base+'/preview',{}).status==405
    checks.append('Zero-record periods require an explicit source-based zero assertion, cancellation stays in history and adjacent or broader ranges never inherit another period approval')
    post(manager,f"/properties/{store}/administration/members/{assigned['STOREKEEPER']}",{'version':0,'role':'STAFF','enabled':True,'note':'仅此新样例店降岗以验证即时权限'})
    assert clerk.request.get(BASE+'/api'+base).status==403 and clerk.request.get(BASE+'/api'+base+'/'+first+'/sources').status==403
    assert next(x['quantity'] for x in get(manager,f'/properties/{store}/stock')['balances'] if x['item_id']==item)==5
    audit=get(manager,f'/properties/{store}/audit');assert any(e['action']=='CONSUMPTION_REVIEW_VOID' for e in audit) and any(e['action']=='CONSUMPTION_REVIEW_APPROVED' for e in audit);assert not errors,errors
    checks.append('Current role downgrade blocks an existing session, original stock stays at five bottles, and review/void history is audited without inventory or payment effects')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Development closed-period declared-scope reconciliation with fixed source fingerprint, independent review, live source-change invalidation and exact-range report evidence; no automatic physical proof, original price change, unit cost or ranking'}
    (OUT/'consumption-review-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
