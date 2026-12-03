"""Development actual HTTP/UI serial and mixed linen custody, no hardware reading."""
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
CFG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173'
SAMPLE='单件交接验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
checks,errors=[],[]

def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page()
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name)
    page.get_by_label('密码',exact=True).fill(CFG['developmentPassword'])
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

def enter(page,pid,nfc=False):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(pid)
    page.locator('nav').get_by_role('button',name='布草与洗涤',exact=True).click()
    expect(page.get_by_role('heading',name='布草与洗涤',exact=True)).to_be_visible()
    if nfc:page.get_by_role('button',name='NFC单件资产',exact=True).click()

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager',True)
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    stock_id=next(x['id'] for x in people if x['role_code']=='STOREKEEPER')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-LINEN-SERIAL-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'仅本轮新空白店'})['id']
    for person,role in [(stock_id,'STOREKEEPER'),(supervisor_id,'SUPERVISOR')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本验收新店岗位'})
    ab=f'/properties/{store}/linen-assets'
    linen=f'/properties/{store}/linen'
    sb=linen+'/serial-batches'
    spec=post(manager,linen+'/specs',{'code':'SERIAL-SHEET','name':'单件样例床单','description':'单件和无标识份额分别核对','note':'开发验收'})['id']
    assets=[]
    for code,uid in [('SERIAL-A','04A1B2C3'),('SERIAL-B','04D4E5F6')]:
        a=post(manager,ab,{'specId':spec,'assetCode':code,'note':SAMPLE+' 原单件建档'})['id']
        post(manager,ab+'/'+a+'/bind',{'version':0,'uid':uid,'note':'手工UID测试文本'})
        assets.append(a)
    inventory=get(manager,f'/properties/{store}/stock')
    enter(manager,store,True)
    manager.get_by_role('button',name='UID暂存核对',exact=True).click()
    review=manager.get_by_role('dialog',name='UID暂存核对',exact=True)
    review.get_by_label('待核对UID清单（每行一个）',exact=True).fill('04A1B2C3\n04a1b2c3')
    review.get_by_role('button',name='核对当前绑定关系',exact=True).click()
    expect(review.locator('article[data-scan-state="DUPLICATE"]')).to_have_count(1)
    expect(review.get_by_role('button',name='按此清单登记实际送洗',exact=True)).to_have_count(0)
    review.get_by_label('待核对UID清单（每行一个）',exact=True).fill('04A1B2C3\n04D4E5F6')
    review.get_by_role('button',name='核对当前绑定关系',exact=True).click()
    expect(review.locator('article[data-scan-state="MATCHED"]')).to_have_count(2)
    checks.append('Duplicate UID prevents submission; two distinct same-spec active assets enable an explicit dispatch confirmation')

    review.get_by_role('button',name='按此清单登记实际送洗',exact=True).click()
    dispatch=manager.get_by_role('dialog',name='确认单件与混合送洗',exact=True)
    dispatch.get_by_label('另外清点的未标识件数',exact=True).fill('3')
    expect(dispatch).to_contain_text('合计送洗：5 件')
    dispatch.get_by_role('checkbox').check()
    reference=SAMPLE+' MIXED'
    dispatch.get_by_label('单件送洗交接编号',exact=True).fill(reference)
    dispatch.get_by_label('单件送洗洗涤方',exact=True).fill('开发洗涤厂')
    dispatch.get_by_label('单件送洗联系安排',exact=True).fill('开发验收联系原交接人')
    dispatch.get_by_label('单件送洗对方交接人',exact=True).fill('洗涤厂交接员')
    dispatch.get_by_label('单件送洗原单与去重依据',exact=True).fill('两件有标识和三件无标识实物分开清点，未重复计数')
    dispatch.screenshot(path=str(OUT/'110-linen-serial-dispatch-mobile.png'))
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key'])
        response=route.fetch()
        assert response.ok
        route.abort('failed')
    pattern='**/api'+sb
    manager.route(pattern,lose_response)
    dispatch.get_by_role('button',name='确认清单并登记实际送洗',exact=True).click()
    expect(dispatch.get_by_role('alert')).to_be_visible()
    manager.unroute(pattern)
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/serial-batches')) as retry:
        dispatch.get_by_role('button',name='确认清单并登记实际送洗',exact=True).click()
    expect(dispatch).not_to_be_visible()
    assert retry.value.headers['idempotency-key']==captured[0]
    expect(review.get_by_role('status')).to_contain_text('单件送洗已登记')
    review.get_by_role('button',name='关闭',exact=True).click()
    batches=get(manager,linen+'/batches')['records']
    assert len(batches)==1
    batch=batches[0]['id']
    assert batches[0]['sent_quantity']==5 and batches[0]['tracked_quantity']==2 and batches[0]['untagged_quantity']==3
    assert get(manager,sb+'/'+batch)['identification_mode']=='MIXED'
    checks.append('Mobile dispatch stores exactly two serial pieces plus three untagged pieces, with committed-response retry returning one batch')

    scan=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})
    assert scan['counts']['IN_CUSTODY']==2 and scan['counts']['MATCHED']==0
    post(manager,ab+'/'+assets[0]+'/unbind',{'version':2,'active':False,'note':'在洗不能改绑'},409)
    legacy={'version':0,'returnReference':'BYPASS','acceptedQuantity':5,'heldQuantity':0,'counterparty':'测试','qualityNote':'不能用数量代替单件'}
    post(manager,linen+'/batches/'+batch+'/return',legacy,409)
    invalid={'version':0,'returnReference':'OVER-UNTAGGED','assets':[],'untaggedAccepted':4,'untaggedHeld':0,'untaggedConfirmed':True,'counterparty':'测试','qualityNote':'未标识不得占用单件份额'}
    post(manager,sb+'/'+batch+'/return',invalid,409)
    assert get(manager,sb+'/'+batch)['version']==0
    checks.append('In-custody assets cannot be rebound or counted as available; legacy count return and excess untagged return cannot bypass the original list')

    stock=login(browser,'stock',True)
    enter(stock,store)
    card=stock.locator('article.linen-card').filter(has_text=reference)
    card.get_by_role('button',name='登记分批收回',exact=True).click()
    receipt=stock.get_by_role('dialog',name='按原单件清单登记收回',exact=True)
    receipt.get_by_label('本次实收 SERIAL-A',exact=True).select_option('ACCEPTED')
    receipt.get_by_label('本次实收 SERIAL-B',exact=True).select_option('HELD')
    receipt.get_by_label('本次未标识合格件数',exact=True).fill('1')
    receipt.get_by_label('本次未标识待处理件数',exact=True).fill('1')
    receipt.get_by_role('checkbox').check()
    receipt.get_by_label('单件收回交接编号',exact=True).fill('SERIAL-PART-1')
    receipt.get_by_label('单件实际交回人',exact=True).fill('洗涤交回员')
    receipt.get_by_label('单件验收及去重依据',exact=True).fill('A合格、B污渍隔离，未标识合格1及待处理1，余1未到')
    receipt.screenshot(path=str(OUT/'111-linen-serial-receipt-mobile.png'))
    receipt.get_by_role('button',name='确认逐件实收',exact=True).click()
    expect(receipt).not_to_be_visible()
    current=get(stock,sb+'/'+batch)
    assert current['accepted_quantity']==2 and current['held_quantity']==2 and current['untagged_remaining']==1
    assert {a['asset_code']:a['receipt_status'] for a in current['assets']}=={'SERIAL-A':'ACCEPTED','SERIAL-B':'HELD'}
    checks.append('Storekeeper records split receipt by original assets and untagged shares, creating exact accepted/held totals and keeping one untagged piece outstanding')

    card.get_by_role('button',name='登记分批收回',exact=True).click()
    receipt=stock.get_by_role('dialog',name='按原单件清单登记收回',exact=True)
    expect(receipt.get_by_label('本次实收 SERIAL-A',exact=True)).to_have_count(0)
    expect(receipt).to_contain_text('原记录：合格实收')
    receipt.get_by_label('本次未标识合格件数',exact=True).fill('1')
    receipt.get_by_role('checkbox').check()
    receipt.get_by_label('单件收回交接编号',exact=True).fill('SERIAL-PART-2')
    receipt.get_by_label('单件实际交回人',exact=True).fill('洗涤交回员')
    receipt.get_by_label('单件验收及去重依据',exact=True).fill('最后一件未标识合格实收，不重复计原单件')
    receipt.get_by_role('button',name='确认逐件实收',exact=True).click()
    expect(receipt).not_to_be_visible()
    assert get(stock,sb+'/'+batch)['status']=='RETURNED'
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})['counts']['IN_CUSTODY']==1
    checks.append('Second receipt cannot select already received assets; final untagged receipt completes the batch while quality-held serial asset stays blocked')

    row=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['records'][0]
    def body_from_row(row,ref):
        return {'specId':spec,'batchReference':ref,'laundryName':'开发洗涤厂','laundryContact':'线下联系','counterparty':'对方交接员','untaggedQuantity':0,'untaggedConfirmed':True,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'新一轮已实际送洗','assets':[{'assetId':row['asset_id'],'version':row['asset_version'],'uid':row['uid'],'tagVersion':row['tag_version']}]}
    next_batch=post(manager,sb,body_from_row(row,'SERIAL-SECOND-CYCLE'))['id']
    held=post(manager,ab+'/scan-preview',{'uids':['04D4E5F6']})['records'][0]
    post(manager,sb,body_from_row(held,'HELD-CANNOT-DISPATCH'),409)
    assert get(manager,sb+'/'+next_batch)['identification_mode']=='SERIALIZED'
    assert len(get(manager,sb+'/'+batch)['assets'])==2
    checks.append('Accepted asset can start a new serialized cycle with fresh version, while held asset cannot be dispatched and old batch facts remain intact')

    supervisor=login(browser,'supervisor')
    get(supervisor,sb+'/'+batch,403)
    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'仅撤销本验收新店临时岗位'})
    get(stock,sb+'/'+batch,403)
    get(manager,f'/properties/{original}/linen/serial-batches/'+batch,404)
    desktop=login(browser,'manager')
    enter(desktop,store)
    old_card=desktop.locator('article.linen-card').filter(has_text=reference)
    old_card.get_by_role('button',name='查看交接明细',exact=True).click()
    detail=desktop.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    expect(detail).to_contain_text('原单件送出及当前实收记录')
    expect(detail).to_contain_text('SERIAL-A')
    expect(detail).to_contain_text('SERIAL-B')
    detail.screenshot(path=str(OUT/'112-linen-serial-history-desktop.png'))
    assert get(manager,f'/properties/{store}/stock')==inventory
    assert not errors,errors
    checks.append('Supervisor and revoked storekeeper cannot read the serial list, cross-store route is hidden, inventory is unchanged and page errors stay zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Actual local serial/mixed custody transactions with explicit manual untagged exclusion, no NFC hardware or automatic laundry quality certification'}
    (OUT/'linen-serial-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
