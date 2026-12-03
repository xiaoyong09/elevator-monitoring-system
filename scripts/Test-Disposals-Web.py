"""Local DEVELOPMENT linen physical write-off review and actual disposal.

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
SAMPLE='报损验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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


def enter(page,tab='报损与处置'):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store);nav(page,'布草与洗涤')
    page.get_by_role('button',name=tab,exact=True).click()


def record(page,rid):
    return page.locator('article.disposal-card[data-record-id="'+rid+'"]')


def request(page,qty):
    page.get_by_role('button',name='返洗与质量处置',exact=True).click()
    card=page.locator('article.linen-card').filter(has_text='来源编号：'+lot)
    card.get_by_role('button',name='申请实物报损',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('申请报损件数',exact=True).fill(str(qty));dialog.get_by_label('报损原因',exact=True).select_option('DAMAGED');dialog.get_by_label('拟实际处置方式',exact=True).select_option('RECYCLE')
    dialog.get_by_label('实物缺陷及报损依据',exact=True).fill('核对来源破损件，现场隔离，申请按整笔交回收方处理')
    dialog.get_by_role('button',name='提交报损待审批',exact=True).click();expect(dialog).not_to_be_visible()
    rid=get(page,base+'/disposals')['records'][0]['id'];page.get_by_role('button',name='报损与处置',exact=True).click();expect(record(page,rid)).to_be_visible();return rid


def decide(page,rid,kind):
    label={'approve':'独立批准报损','reject':'驳回报损申请','cancel':'撤回报损申请'}[kind]
    record(page,rid).get_by_role('button',name=label,exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('审核或撤回依据',exact=True).fill('独立核对现场实物、件数及处置方式；处理历史保留')
    dialog.get_by_role('button',name={'approve':'确认批准待处置','reject':'确认驳回报损','cancel':'确认撤回报损'}[kind],exact=True).click();expect(dialog).not_to_be_visible()


def raw_post(page,path,body):
    csrf=get(page,'/auth/csrf');return page.request.post(BASE+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':str(uuid4())})


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    source=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-DISPOSAL-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'现场报损、独立审核及实际处置本机验收'})['id'];base=f'/properties/{store}/linen'
    for role in ['SUPERVISOR','STOREKEEPER','STAFF']:
        uid=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'明确授予报损样例岗位'})
    spec=post(manager,base+'/specs',{'code':'DISPOSAL-SHEET','name':SAMPLE+' 床单','description':'质量缺陷实物，按整数件','note':'核对样例规格'})['id']
    supervisor_context,supervisor=login(browser,'supervisor',mobile=True)
    batch=post(supervisor,base+'/batches',{'specId':spec,'batchReference':'DISPOSAL-ORIGINAL','laundryName':LAUNDRY,'laundryContact':'样例联系','counterparty':'样例原交接员','quantity':12,'expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'原送洗12件，保留3件未收短缺'})['id']
    stock_context,stock=login(browser,'stock',mobile=True)
    post(stock,base+'/batches/'+batch+'/return',{'version':0,'returnReference':'BACK-9','acceptedQuantity':3,'heldQuantity':6,'counterparty':'洗涤交回员','qualityNote':'6件破损现场隔离、3件合格、3件仍未收回'})
    lot=get(stock,base+'/quality')['lots'][0]['id'];enter(stock,'返洗与质量处置');rid=request(stock,3)
    assert next(l for l in get(stock,base+'/quality')['lots'] if l['id']==lot)['available_quantity']==3
    expect(record(stock,rid)).to_contain_text('待独立审批');expect(record(stock,rid).get_by_role('button',name='独立批准报损',exact=True)).to_have_count(0)
    assert stock.evaluate('document.documentElement.scrollWidth<=innerWidth+1');stock.screenshot(path=str(OUT/'54-disposal-request-mobile.png'),full_page=True)
    checks.append('Mobile stock operator requests three physical damaged pieces from the original held source; pending request reserves quantity and exposes no self-approval')

    assert raw_post(stock,base+'/quality/releases',{'lotId':lot,'quantity':4,'note':'不能占用报损预留件数'}).status==409
    assert raw_post(stock,base+'/disposals/'+rid+'/dispose',{'version':0,'actualQuantity':3,'disposalDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'reference':'EARLY','witness':'样例见证员','evidence':'纸本','note':'未批不能执行'}).status==409
    checks.append('Pending write-off blocks competing quality allocation and cannot be recorded as actually disposed before approval')

    enter(manager);decide(manager,rid,'approve');expect(record(manager,rid)).to_contain_text('已批待实际处置');expect(record(manager,rid).get_by_role('button',name='登记实际处置',exact=True)).to_have_count(0)
    original=get(manager,base+'/batches/'+batch);assert original['pending_disposal_quantity']==3 and original['disposed_quantity']==0
    manager.screenshot(path=str(OUT/'55-disposal-independent-approval.png'),full_page=True)
    checks.append('Independent manager approval creates three pending disposal pieces and zero actual disposals; approver cannot also execute')

    stock.get_by_role('button',name='刷新报损处置',exact=True).click();record(stock,rid).get_by_role('button',name='登记实际处置',exact=True).click();dialog=stock.get_by_role('dialog')
    dialog.get_by_label('实际处置凭单编号',exact=True).fill('DISPOSAL-DOC-1');dialog.get_by_label('现场见证或接收人',exact=True).fill('样例回收接收员')
    dialog.get_by_label('凭证存放及核对依据',exact=True).fill('样例纸本交接凭单存放门店档案，核对对应实物与批准件数')
    dialog.get_by_label('实际处置情况说明',exact=True).fill('批准的3件已整笔交回收方，记录实物处理，不自动核销财务')
    dialog.screenshot(path=str(OUT/'56-disposal-evidence-mobile.png'))
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    stock.route('**/api/properties/*/linen/disposals/*/dispose',lose_response)
    dialog.get_by_role('button',name='确认已实际处置',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible()
    stock.unroute('**/api/properties/*/linen/disposals/*/dispose')
    with stock.expect_request(lambda r:r.method=='POST' and r.url.endswith('/dispose')) as retry:
        dialog.get_by_role('button',name='确认已实际处置',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0]
    expect(record(stock,rid)).to_contain_text('已登记实际处置');expect(record(stock,rid)).to_contain_text('DISPOSAL-DOC-1')
    facts=[d for d in get(stock,base+'/disposals')['records'] if d['id']==rid];assert len(facts)==1 and facts[0]['version']==2 and facts[0]['disposer_name']!=facts[0]['decider_name']
    checks.append('Actual disposal requires complete evidence; lost-response retry reuses its key and records one immutable disposal fact with distinct reviewer and executor')

    rejected=request(stock,2);manager.get_by_role('button',name='刷新报损处置',exact=True).click();decide(manager,rejected,'reject')
    assert next(l for l in get(stock,base+'/quality')['lots'] if l['id']==lot)['available_quantity']==3
    stock.get_by_role('button',name='刷新报损处置',exact=True).click();expect(record(stock,rejected)).to_contain_text('已驳回')
    withdrawn=request(stock,1);decide(stock,withdrawn,'cancel');assert next(l for l in get(stock,base+'/quality')['lots'] if l['id']==lot)['available_quantity']==3
    checks.append('Independent rejection and requester withdrawal each retain decision history and release only their own unapproved quantity')

    own=request(manager,1);expect(record(manager,own).get_by_role('button',name='独立批准报损',exact=True)).to_have_count(0)
    assert raw_post(manager,base+'/disposals/'+own+'/approve',{'version':0,'note':'申请人不能自审'}).status==409
    decide(manager,own,'cancel');assert raw_post(stock,base+'/disposals',{'lotId':lot,'quantity':0.5,'reason':'DAMAGED','method':'RECYCLE','note':'不能截断小数件数'}).status==400
    checks.append('Manager cannot approve own request; integer piece validation rejects fractional requests')

    original=get(stock,base+'/batches/'+batch);assert original['sent_quantity']==12 and original['accepted_quantity']==3 and original['held_quantity']==6 and original['outstanding_quantity']==3 and original['quality_recovered_quantity']==0 and original['disposed_quantity']==3 and original['pending_disposal_quantity']==0
    stock.get_by_role('button',name='洗涤批次',exact=True).click();stock.get_by_role('button',name='刷新布草',exact=True).click()
    expect(stock.get_by_text('实际处置 3 件 · 已批待处置 0 件；处置不计为质量改善。',exact=True)).to_be_visible()
    expect(stock.get_by_text('当前质量未解决 3 件（含返洗在途 0），请隔离并继续跟进。',exact=True)).to_be_visible()
    assert stock.evaluate('document.documentElement.scrollWidth<=innerWidth+1');stock.screenshot(path=str(OUT/'57-disposal-summary-mobile.png'),full_page=True)
    assert get(manager,f'/properties/{store}/stock')['balances']==[]
    checks.append('Batch preserves original 12/3/6 counts and three missing pieces; actual disposal is separate from recovery and creates no consumable stock movement')

    cleaner_context,cleaner=login(browser,'cleaner',mobile=True)
    assert cleaner.request.get(BASE+'/api'+base+'/disposals').status==403
    assert raw_post(cleaner,base+'/disposals/'+rid+'/dispose',{'version':2,'actualQuantity':3,'disposalDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'reference':'FORBIDDEN','witness':'样例','evidence':'样例','note':'普通员工无权限'}).status==403
    assert raw_post(manager,f'/properties/{source}/linen/disposals/'+rid+'/approve',{'version':0,'note':'跨门店不可审批'}).status==404
    checks.append('Ordinary employee cannot read or execute disposal records and a manager cannot approve a record through another property')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local physical held-linen write-off review and whole approved quantity disposal; no NFC, financial asset write-off, external proof signing or shortage disposal'}
    (OUT/'disposal-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
