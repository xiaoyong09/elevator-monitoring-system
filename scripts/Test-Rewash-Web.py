"""Local DEVELOPMENT linen rewash and independent quality release.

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
SAMPLE='返洗验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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


def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store);nav(page,'布草与洗涤')
    page.get_by_role('button',name='返洗与质量处置',exact=True).click()


def lot_card(page,lot):
    return page.locator('article.linen-card').filter(has_text='来源编号：'+lot)


def rewash_card(page,reference):
    return page.locator('article.rewash-card').filter(has=page.get_by_role('heading',name=reference,exact=True))


def send(page,lot,quantity,reference):
    lot_card(page,lot).get_by_role('button',name='登记实际返洗',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('本次处置件数',exact=True).fill(str(quantity));dialog.get_by_label('返洗交接编号',exact=True).fill(reference)
    dialog.get_by_label('返洗洗涤方',exact=True).fill(LAUNDRY);dialog.get_by_label('返洗联系安排',exact=True).fill('样例人工联系安排')
    dialog.get_by_label('返洗对方交接人',exact=True).fill('返洗接收员');dialog.get_by_label('返洗收费约定及核对依据',exact=True).fill('样例合同免费返洗，保留原收费依据，不生成账单')
    dialog.get_by_label('返洗缺陷与交接说明',exact=True).fill('污渍件隔离后实际送返洗，核对来源与件数')
    dialog.get_by_role('button',name='确认实际返洗',exact=True).click();expect(dialog).not_to_be_visible()
    return next(r for r in get(page,base+'/rewashes')['records'] if r['reference']==reference)


def release(page,lot,quantity):
    lot_card(page,lot).get_by_role('button',name='申请复核转合格',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('本次处置件数',exact=True).fill(str(quantity));dialog.get_by_label('现场质量改善与复核申请依据',exact=True).fill('现场针对原污渍处置后申请独立核对，不证明消毒达标')
    dialog.get_by_role('button',name='提交质量待复核',exact=True).click();expect(dialog).not_to_be_visible()
    return get(page,base+'/quality')['releases'][0]


def quality_record(page,rid):
    # Cards are rendered in the same pending-first sequence returned by the API.
    records=get(page,base+'/quality')['releases'];index=next(i for i,r in enumerate(records) if r['id']==rid)
    return page.locator('article.quality-release-card').nth(index)


def approval(page,rid):
    quality_record(page,rid).get_by_role('button',name='独立确认合格',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('独立现场核对与质量结论',exact=True).fill('独立核对来源、对应实物与质量改善，按现场标准确认；不等于专业消毒认证')
    dialog.get_by_role('button',name='确认独立复核合格',exact=True).click();expect(dialog).not_to_be_visible()


def raw_post(page,path,body):
    csrf=get(page,'/auth/csrf');return page.request.post(BASE+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':str(uuid4())})


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    source=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-REWASH-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'质量来源、返洗及独立放行本机验收'})['id'];base=f'/properties/{store}/linen'
    for role in ['SUPERVISOR','STOREKEEPER','STAFF']:
        uid=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'明确授予返洗样例岗位'})
    spec=post(manager,base+'/specs',{'code':'REWASH-SHEET','name':SAMPLE+' 床单','description':'现场样例床单，按整数件','note':'人工核对样例规格'})['id']
    supervisor_context,supervisor=login(browser,'supervisor',mobile=True)
    batch=post(supervisor,base+'/batches',{'specId':spec,'batchReference':'ORIGINAL-12','laundryName':LAUNDRY,'laundryContact':'样例联系','counterparty':'样例原送洗员','quantity':12,'expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'原送洗12件，后续质量问题另记'})['id']
    stock_context,stock=login(browser,'stock',mobile=True)
    post(stock,base+'/batches/'+batch+'/return',{'version':0,'returnReference':'ORIGINAL-BACK','acceptedQuantity':4,'heldQuantity':8,'counterparty':'原交回员','qualityNote':'8件污渍隔离待处理，4件合格'})
    lot=get(stock,base+'/quality')['lots'][0]['id'];enter(stock)
    expect(lot_card(stock,lot)).to_contain_text('当前可分配 8 件')
    rewash=send(stock,lot,5,'REWASH-1');pending=release(stock,lot,2)
    assert next(l for l in get(stock,base+'/quality')['lots'] if l['id']==lot)['available_quantity']==1
    assert stock.evaluate('document.documentElement.scrollWidth<=innerWidth+1');stock.screenshot(path=str(OUT/'50-rewash-sources-mobile.png'),full_page=True)
    checks.append('Mobile operator follows original held receipt into a traceable source; five actual rewash pieces and two pending release pieces leave only one available')

    response=raw_post(stock,base+'/quality/releases',{'lotId':lot,'quantity':2,'note':'已分配数量不能重复使用'})
    assert response.status==409
    rewash_card(stock,'REWASH-1').get_by_role('button',name='登记返洗收回',exact=True).click();dialog=stock.get_by_role('dialog')
    dialog.get_by_label('返洗收回交接编号',exact=True).fill('RW-BACK-1');dialog.get_by_label('返洗合格件数',exact=True).fill('3');dialog.get_by_label('再次质量待处理件数',exact=True).fill('2')
    dialog.get_by_label('返洗对方交回人',exact=True).fill('返洗交回员');dialog.get_by_label('返洗验收观察与隔离安排',exact=True).fill('实物5件已收回，3件质量合格，2件仍隔离，保持来源')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    stock.route('**/api/properties/*/linen/rewashes/*/return',lose_response)
    dialog.get_by_role('button',name='确认返洗本次实收',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible()
    stock.unroute('**/api/properties/*/linen/rewashes/*/return')
    with stock.expect_request(lambda r:r.method=='POST' and r.url.endswith('/return')) as retry:
        dialog.get_by_role('button',name='确认返洗本次实收',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0]
    returned=get(stock,base+'/rewashes/'+rewash['id']);assert len(returned['returns'])==1 and returned['accepted_quantity']==3 and returned['held_quantity']==2
    newlot=next(l for l in get(stock,base+'/quality')['lots'] if l['source_rewash_return_id'])['id']
    checks.append('Over-allocation is blocked; real lost-response retry creates one rewash receipt, three recovered pieces and a new two-piece held source')

    second=send(stock,newlot,1,'REWASH-2')
    post(stock,base+'/rewashes/'+second['id']+'/return',{'version':0,'reference':'RW-BACK-2','acceptedQuantity':1,'heldQuantity':0,'counterparty':'二次返洗交回员','note':'按新来源1件复洗后验收合格，不重复计原实收'})
    stock.get_by_role('button',name='刷新质量处置',exact=True).click();last=release(stock,newlot,1)
    enter(manager);approval(manager,last['id']);manager.get_by_role('button',name='刷新质量处置',exact=True).click();approval(manager,pending['id'])
    original=get(manager,base+'/batches/'+batch)
    assert original['sent_quantity']==12 and original['accepted_quantity']==4 and original['held_quantity']==8 and original['quality_recovered_quantity']==7 and original['outstanding_quantity']==0
    checks.append('Repeated rewash consumes the new held source, then independent manager approves remaining quality releases; seven supplemental recoveries leave original 12/4/8 counts unchanged')

    own=release(manager,lot,1);expect(quality_record(manager,own['id']).get_by_role('button',name='独立确认合格',exact=True)).to_have_count(0)
    assert raw_post(manager,base+'/quality/releases/'+own['id']+'/approve',{'version':0,'note':'申请人不可自审'}).status==409
    quality_record(manager,own['id']).get_by_role('button',name='取消复核申请',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('取消原因与后续安排',exact=True).fill('保留历史、释放1件来源继续现场跟进');dialog.get_by_role('button',name='确认取消申请',exact=True).click();expect(dialog).not_to_be_visible()
    assert next(l for l in get(stock,base+'/quality')['lots'] if l['id']==lot)['available_quantity']==1
    checks.append('Manager cannot approve own quality request; explicit cancellation retains history and releases its held piece for further handling')

    third=send(manager,lot,1,'REWASH-OUTSTANDING');original=get(manager,base+'/batches/'+batch);assert original['in_rewash_quantity']==1 and original['quality_recovered_quantity']==7
    manager.screenshot(path=str(OUT/'51-rewash-quality-desktop.png'),full_page=True)
    assert raw_post(stock,base+'/rewashes/'+third['id']+'/return',{'version':0,'reference':'OVER','acceptedQuantity':2,'heldQuantity':0,'counterparty':'样例','note':'超返洗量应拒绝'}).status==409
    checks.append('Unreturned rewash remains visible as one in-transit piece and cannot be over-received or silently marked recovered')

    stock.get_by_role('button',name='刷新质量处置',exact=True).click();rewash_card(stock,'REWASH-1').get_by_role('button',name='查看返洗明细',exact=True).click();dialog=stock.get_by_role('dialog')
    expect(dialog.get_by_text('RW-BACK-1',exact=True)).to_be_visible();dialog.screenshot(path=str(OUT/'52-rewash-history-mobile.png'));dialog.get_by_role('button',name='关闭',exact=True).click()
    assert get(manager,f'/properties/{store}/stock')['balances']==[]
    checks.append('Actual rewash handoffs and observed quality remain traceable without consumable stock movements or automatic cleaning charges')

    assert raw_post(stock,base+'/quality/releases',{'lotId':newlot,'quantity':0.5,'note':'件数不得静默截断'}).status==400
    assert raw_post(stock,base+'/rewashes/'+third['id']+'/return',{'version':0,'reference':'FRACTION','acceptedQuantity':0.5,'heldQuantity':0,'counterparty':'样例','note':'小数件数应拒绝'}).status==400
    checks.append('Fractional allocation and rewash return counts are rejected instead of truncated into integer facts')

    cleaner_context,cleaner=login(browser,'cleaner',mobile=True)
    assert cleaner.request.get(BASE+'/api'+base+'/quality').status==403 and cleaner.request.get(BASE+'/api'+base+'/rewashes/'+rewash['id']).status==403
    stock.get_by_role('button',name='洗涤批次',exact=True).click();stock.get_by_role('button',name='刷新布草',exact=True).click()
    expect(stock.get_by_text('后续质量改善 7 件；原验收记录不改写。',exact=True)).to_be_visible()
    expect(stock.get_by_text('当前质量未解决 1 件（含返洗在途 1），请隔离并继续跟进。',exact=True)).to_be_visible()
    stock.screenshot(path=str(OUT/'53-rewash-recovery-mobile.png'),full_page=True)
    checks.append('Ordinary employee cannot access quality sources or rewash detail; mobile batch shows supplemental recovery and remaining in-transit quality count separately')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local count-based traceable rewash and independent quality release; no NFC reading, disinfection certificate, asset write-off or financial settlement'}
    (OUT/'rewash-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
