"""Local DEVELOPMENT linen laundry dispatch, split returns and independently reviewed shortage.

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
SAMPLE='布草验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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


def card(page,reference):
    return page.locator('article.linen-card').filter(has=page.get_by_role('heading',name=reference,exact=True))


def dispatch(page,reference,quantity):
    page.get_by_role('button',name='登记实际送洗',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('布草规格',exact=True).select_option(spec);dialog.get_by_label('送洗批次交接编号',exact=True).fill(reference)
    dialog.get_by_label('洗涤方名称',exact=True).fill(LAUNDRY);dialog.get_by_label('洗涤方联系安排',exact=True).fill('样例线下联系安排，由酒店实际核对')
    dialog.get_by_label('对方实际交接人',exact=True).fill('样例送洗接收员');dialog.get_by_label('实际送洗件数',exact=True).fill(str(quantity))
    dialog.get_by_label('送洗实物与单据核对说明',exact=True).fill('样例现场双方核对整数件，记录实际交接；不代表布草资产期初')
    dialog.get_by_role('button',name='确认实际送洗',exact=True).click();expect(dialog).not_to_be_visible()
    return next(b for b in get(page,base+'/batches')['records'] if b['batch_reference']==reference)


def returning(page,reference,accepted,held,ref):
    card(page,reference).get_by_role('button',name='登记分批收回',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('收回交接编号（本批次唯一）',exact=True).fill(ref)
    dialog.get_by_label('本次合格件数',exact=True).fill(str(accepted));dialog.get_by_label('本次质量待处理件数',exact=True).fill(str(held))
    dialog.get_by_label('对方实际交回人',exact=True).fill('样例洗涤交回员');dialog.get_by_label('验收观察、质量问题与隔离安排',exact=True).fill('逐件核对样例；污渍件隔离为质量待处理，未计合格，按线下安排继续跟进')
    return dialog


def simple(page,reference,button,label,confirm):
    card(page,reference).get_by_role('button',name=button,exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label(label,exact=True).fill('核对原交接、分批实收与洗涤方说明，保留缺失及质量待处理，安排人工继续跟进')
    dialog.get_by_role('button',name=confirm,exact=True).click();expect(dialog).not_to_be_visible()


def raw_post(page,path,body):
    csrf=get(page,'/auth/csrf');return page.request.post(BASE+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':str(uuid4())})


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');source=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-LINEN-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'布草送洗、分批收回与短缺独立复核专用样例'})['id'];base=f'/properties/{store}/linen'
    for role in ['SUPERVISOR','STOREKEEPER','STAFF']:
        user=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'明确授予布草验收样例岗位'})
    enter(manager);manager.get_by_role('button',name='新增布草规格',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('规格编码',exact=True).fill('SHEET-TEST');dialog.get_by_label('布草名称',exact=True).fill(SAMPLE+' 白床单')
    dialog.get_by_label('规格与识别说明',exact=True).fill('单人白床单，尺寸以现场样例核对，按整数件追踪');dialog.get_by_label('目录核对依据',exact=True).fill('人工核对规格后登记，不是实际资产期初')
    dialog.get_by_role('button',name='批准新增规格',exact=True).click();expect(dialog).not_to_be_visible();spec=get(manager,base+'/specs')['records'][0]['id']
    supervisor_context,supervisor=login(browser,'supervisor',mobile=True);enter(supervisor)
    first=dispatch(supervisor,'LAUNDRY-1',10);expect(supervisor.get_by_role('button',name='新增布草规格',exact=True)).to_have_count(0)
    assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1');supervisor.screenshot(path=str(OUT/'46-linen-dispatch-mobile.png'),full_page=True)
    checks.append('Manager approves a distinct linen specification and mobile supervisor records actual ten-piece dispatch with both sides and a fixed specification snapshot')

    stock_context,stock=login(browser,'stock',mobile=True);enter(stock);dialog=returning(stock,'LAUNDRY-1',4,1,'BACK-1')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    stock.route('**/api/properties/*/linen/batches/*/return',lose_response)
    dialog.get_by_role('button',name='确认本次实收',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible()
    stock.unroute('**/api/properties/*/linen/batches/*/return')
    with stock.expect_request(lambda r:r.method=='POST' and r.url.endswith('/return')) as retry:
        dialog.get_by_role('button',name='确认本次实收',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0]
    detail=get(stock,base+'/batches/'+first['id']);assert detail['accepted_quantity']==4 and detail['held_quantity']==1 and detail['outstanding_quantity']==5 and len(detail['returns'])==1
    stock.screenshot(path=str(OUT/'47-linen-return-mobile.png'),full_page=True)
    checks.append('Mobile receiver records four accepted and one quality-held pieces; real lost-response retry keeps one return and five outstanding pieces')

    dialog=returning(stock,'LAUNDRY-1',1,0,'BACK-1');dialog.get_by_role('button',name='确认本次实收',exact=True).click();expect(dialog.get_by_role('alert')).to_contain_text('已登记');dialog.get_by_role('button',name='返回',exact=True).click()
    assert raw_post(stock,base+'/batches/'+first['id']+'/return',{'version':1,'returnReference':'OVER','acceptedQuantity':6,'heldQuantity':0,'counterparty':'样例交回人','qualityNote':'超收应拒绝'}).status==409
    assert get(stock,base+'/batches/'+first['id'])['sent_quantity']==10
    checks.append('Duplicate return reference and over-return are rejected without overwriting original dispatch or cumulative accepted and held quantities')

    simple(stock,'LAUNDRY-1','申请短缺结案','短缺说明、联系证据与后续安排','提交短缺待复核')
    assert raw_post(stock,base+'/batches/'+first['id']+'/return',{'version':2,'returnReference':'LATE','acceptedQuantity':1,'heldQuantity':0,'counterparty':'样例交回人','qualityNote':'复核期间不能继续改变实收'}).status==409
    manager.get_by_role('button',name='刷新布草',exact=True).click();simple(manager,'LAUNDRY-1','退回继续跟进','退回原因与继续收回安排','确认退回跟进')
    stock.get_by_role('button',name='刷新布草',exact=True).click();dialog=returning(stock,'LAUNDRY-1',3,0,'BACK-2');dialog.get_by_role('button',name='确认本次实收',exact=True).click();expect(dialog).not_to_be_visible()
    simple(stock,'LAUNDRY-1','申请短缺结案','短缺说明、联系证据与后续安排','提交短缺待复核')
    manager.get_by_role('button',name='刷新布草',exact=True).click();simple(manager,'LAUNDRY-1','独立复核短缺','独立核对短缺依据与后续责任','确认保留短缺结案')
    detail=get(manager,base+'/batches/'+first['id']);assert detail['status']=='SHORTAGE_CLOSED' and detail['sent_quantity']==10 and detail['accepted_quantity']==7 and detail['held_quantity']==1 and detail['outstanding_quantity']==2
    checks.append('Shortage review blocks late returns until explicit resume; after another three-piece return, independent manager closes two-piece shortage while retaining one quality-held piece')

    manager.get_by_role('button',name='刷新布草',exact=True).click();second=dispatch(manager,'LAUNDRY-SELF',5)
    simple(manager,'LAUNDRY-SELF','申请短缺结案','短缺说明、联系证据与后续安排','提交短缺待复核')
    expect(card(manager,'LAUNDRY-SELF').get_by_role('button',name='独立复核短缺',exact=True)).to_have_count(0)
    assert raw_post(manager,base+'/batches/'+second['id']+'/approve-close',{'version':1,'note':'本人送洗不可自行结案'}).status==409
    simple(manager,'LAUNDRY-SELF','退回继续跟进','退回原因与继续收回安排','确认退回跟进')
    checks.append('Manager who sent or requested the shortage cannot approve own closure through UI or API; review can return to active follow-up')

    manager.get_by_role('button',name='布草规格',exact=True).click();manager.get_by_role('button',name='停用规格',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('启停依据',exact=True).fill('停用旧规格，既有实物继续按原快照收回');dialog.get_by_role('button',name='确认启停规格',exact=True).click();expect(dialog).not_to_be_visible()
    stock.get_by_role('button',name='刷新布草',exact=True).click();dialog=returning(stock,'LAUNDRY-SELF',3,2,'SELF-RETURN');dialog.get_by_role('button',name='确认本次实收',exact=True).click();expect(dialog).not_to_be_visible()
    complete=get(stock,base+'/batches/'+second['id']);assert complete['status']=='RETURNED' and complete['held_quantity']==2 and complete['accepted_quantity']==3
    assert raw_post(stock,base+'/batches',{'specId':spec,'batchReference':'DISABLED','laundryName':LAUNDRY,'laundryContact':'样例联系','counterparty':'样例交接','quantity':2,'expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'停用不能新送洗'}).status==409
    checks.append('Retiring a specification blocks new dispatch but existing snapshot remains returnable; all physical pieces returned still leaves quality-held pieces visibly separate')

    stock.get_by_role('button',name='刷新布草',exact=True).click();card(stock,'LAUNDRY-1').get_by_role('button',name='查看交接明细',exact=True).click();dialog=stock.get_by_role('dialog')
    expect(dialog.get_by_text('BACK-1 · 实收 5 件',exact=True)).to_be_visible();expect(dialog.get_by_text('BACK-2 · 实收 3 件',exact=True)).to_be_visible()
    dialog.screenshot(path=str(OUT/'48-linen-batch-history.png'));dialog.get_by_role('button',name='关闭',exact=True).click()
    assert get(manager,f'/properties/{store}/stock')['balances']==[] and get(manager,f'/properties/{store}/stock-movements')==[]
    checks.append('Original and split return facts remain readable while dispatch, returns and shortage closure create no consumable movements or invented asset balances')

    cleaner_context,cleaner=login(browser,'cleaner',mobile=True);cleaner.get_by_role('button',name='刷新数据',exact=True).click();cleaner.get_by_label('当前门店',exact=True).select_option(store)
    expect(cleaner.locator('nav').get_by_role('button',name='布草与洗涤',exact=True)).to_have_count(0)
    assert cleaner.request.get(BASE+'/api'+base+'/batches').status==403 and cleaner.request.get(BASE+'/api'+base+'/batches/'+first['id']).status==403
    manager.get_by_role('button',name='洗涤批次',exact=True).click();manager.get_by_role('button',name='刷新布草',exact=True).click();expect(manager.locator('article.linen-card')).to_have_count(2)
    manager.screenshot(path=str(OUT/'49-linen-differences-desktop.png'),full_page=True)
    checks.append('Ordinary employee cannot read linen operations or batch detail; authorized mobile and desktop users see persistent held-quality and shortage evidence')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local integer-piece laundry custody batches only; no asset opening balance, rewash execution, financial loss, disinfection certification or WeChat mini-program'}
    (OUT/'linen-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
