"""Actual local serial rewash, split receipts, repeated held sources and independent recovery."""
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
SAMPLE='逐件返洗验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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

def send_form(detail,reference):
    detail.get_by_label('逐件返洗交接编号',exact=True).fill(reference)
    detail.get_by_label('逐件返洗洗涤方',exact=True).fill('开发返洗方')
    detail.get_by_label('逐件返洗联系安排',exact=True).fill('线下原联系')
    detail.get_by_label('逐件返洗对方交接人',exact=True).fill('实际交接员')
    detail.get_by_label('逐件返洗收费约定',exact=True).fill('原合同免费返洗，仅文本依据')
    detail.get_by_label('逐件返洗缺陷与交接依据',exact=True).fill('按原件和当前来源交出，不包含另外未标识实物')

def receipt_form(detail,reference):
    detail.get_by_label('逐件返洗收回编号',exact=True).fill(reference)
    detail.get_by_label('逐件返洗实际交回人',exact=True).fill('实际交回员')
    detail.get_by_label('逐件返洗验收与隔离安排',exact=True).fill('原清单逐件核对，未收保持在途，待处理继续隔离')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager',True)
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    stock_id=next(x['id'] for x in people if x['role_code']=='STOREKEEPER')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-SERIAL-REWASH-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'逐件返洗验收，仅新空白店'})['id']
    for person,role in [(stock_id,'STOREKEEPER'),(supervisor_id,'SUPERVISOR')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本验收新店临时岗位'})
    linen=f'/properties/{store}/linen'
    ab=f'/properties/{store}/linen-assets'
    sb=linen+'/serial-batches'
    rw=linen+'/serial-rewashes'
    spec=post(manager,linen+'/specs',{'code':'REWASH-SHEET','name':'逐件返洗床单','description':'原单件与未标识份额独立','note':'开发验收'})['id']
    assets=[]
    for code,uid in [('REWASH-A','04A1B2C3'),('REWASH-B','04D4E5F6')]:
        a=post(manager,ab,{'specId':spec,'assetCode':code,'note':'原单件'})['id']
        post(manager,ab+'/'+a+'/bind',{'version':0,'uid':uid,'note':'手工UID文本样例'})
        assets.append(a)
    rows=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})['records']
    batch=post(manager,sb,{'specId':spec,'batchReference':'REWASH-ORIGINAL','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'送洗交接员','untaggedQuantity':1,'untaggedConfirmed':True,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'已实际送出两件及另行清点一件','assets':[{'assetId':r['asset_id'],'version':r['asset_version'],'uid':r['uid'],'tagVersion':r['tag_version']} for r in rows]})['id']
    stock=login(browser,'stock',True)
    lot=post(stock,sb+'/'+batch+'/return',{'version':0,'returnReference':'REWASH-HELD','assets':[{'assetId':a,'status':'HELD'} for a in assets],'untaggedAccepted':0,'untaggedHeld':1,'untaggedConfirmed':True,'counterparty':'洗涤交回员','qualityNote':'原三件待处理，识别与未标识分开'})['returnId']
    inventory=get(manager,f'/properties/{store}/stock')
    enter(stock,store)
    card=stock.locator('article.linen-card').filter(has_text='REWASH-ORIGINAL')
    card.get_by_role('button',name='查看交接明细',exact=True).click()
    detail=stock.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    source=detail.locator('[data-serial-source="'+lot+'"]')
    expect(source).to_contain_text('REWASH-A、REWASH-B')
    source.get_by_role('button',name='按此来源登记单件返洗',exact=True).click()
    send_form(detail,'SERIAL-REWASH-1')
    expect(detail).to_contain_text('本次返洗：2 件')
    assert stock.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    detail.screenshot(path=str(OUT/'117-linen-serial-rewash-send-mobile.png'))
    detail.get_by_role('button',name='确认单件实际返洗',exact=True).click()
    expect(detail.locator('[data-serial-rewash="SERIAL-REWASH-1"]')).to_contain_text('返洗在途')
    current=get(stock,sb+'/'+batch)
    first=current['rewashes'][0]['id']
    assert len(current['rewashes'][0]['assets'])==2
    assert get(manager,linen+'/quality')['lots'][0]['available_quantity']==1
    checks.append('Mobile dispatch selects two fixed same-source original assets; serial quantity is calculated from the list and leaves the one untagged quality share available')

    post(stock,linen+'/rewashes/'+first+'/return',{'version':0,'reference':'NO-QUANTITY','acceptedQuantity':2,'heldQuantity':0,'counterparty':'对方','note':'禁止数量绕过'},409)
    post(stock,linen+'/serial-quality',{'batchId':batch,'assetId':assets[0],'assetVersion':4,'note':'在途不得复核恢复'},409)
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})['counts']['IN_CUSTODY']==2
    expect(detail.get_by_role('button',name='申请单件恢复使用',exact=True)).to_have_count(0)
    checks.append('In-transit pieces remain occupied; generic quantity return, quality recovery and simultaneous onsite quality actions cannot bypass the serial rewash')

    first_card=detail.locator('[data-serial-rewash="SERIAL-REWASH-1"]')
    first_card.get_by_role('button',name='登记逐件返洗收回',exact=True).click()
    detail.get_by_label('本次返洗实收 REWASH-A',exact=True).select_option('ACCEPTED')
    receipt_form(detail,'SERIAL-REWASH-BACK-1A')
    detail.screenshot(path=str(OUT/'118-linen-serial-rewash-receipt-mobile.png'))
    detail.get_by_role('button',name='确认逐件返洗实收',exact=True).click()
    expect(first_card).to_contain_text('部分收回')
    expect(first_card).to_contain_text('未收 1 件')
    expect(detail).to_contain_text('后续质量改善 1 件；原验收记录不改写。')
    scan=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})
    assert scan['counts']['MATCHED']==1 and scan['counts']['IN_CUSTODY']==1
    checks.append('Partial serial receipt releases accepted A only, keeps B outstanding and immediately refreshes the original batch recovery summary')

    first_card.get_by_role('button',name='登记逐件返洗收回',exact=True).click()
    expect(detail.get_by_label('本次返洗实收 REWASH-A',exact=True)).to_have_count(0)
    detail.get_by_label('本次返洗实收 REWASH-B',exact=True).select_option('HELD')
    receipt_form(detail,'SERIAL-REWASH-BACK-1B')
    detail.get_by_role('button',name='确认逐件返洗实收',exact=True).click()
    expect(first_card).to_contain_text('返洗实物收齐')
    current=get(stock,sb+'/'+batch)
    b=next(a for a in current['assets'] if a['asset_id']==assets[1])
    second_lot=b['current_quality_lot_id']
    assert second_lot!=lot and current['held_quantity']==3 and current['accepted_quantity']==0
    q=next(q for q in get(manager,linen+'/quality')['lots'] if q['id']==second_lot)
    assert q['serial_quantity']==1 and q['available_quantity']==0
    post(stock,linen+'/quality/releases',{'lotId':second_lot,'quantity':1,'note':'不能数量占单件'},409)
    checks.append('B repeated-held receipt creates an exact new serial quality source; original held counts stay unchanged and quantity allocation cannot consume the new source')

    detail.locator('[data-serial-source="'+second_lot+'"]').get_by_role('button',name='按此来源登记单件返洗',exact=True).click()
    send_form(detail,'SERIAL-REWASH-2')
    expect(detail).to_contain_text('本次返洗：1 件')
    detail.get_by_role('button',name='确认单件实际返洗',exact=True).click()
    second_card=detail.locator('[data-serial-rewash="SERIAL-REWASH-2"]')
    second_card.get_by_role('button',name='登记逐件返洗收回',exact=True).click()
    detail.get_by_label('本次返洗实收 REWASH-B',exact=True).select_option('HELD')
    receipt_form(detail,'SERIAL-REWASH-BACK-2')
    detail.get_by_role('button',name='确认逐件返洗实收',exact=True).click()
    expect(second_card).to_contain_text('返洗实物收齐')
    current=get(stock,sb+'/'+batch)
    assert len(current['rewashes'])==2
    assert next(a for a in current['assets'] if a['asset_id']==assets[1])['current_quality_lot_id']!=second_lot
    assert get(manager,linen+'/batches/'+batch)['quality_recovered_quantity']==1
    checks.append('Only the repeated-held B enters a second rewash from its latest source; another held result preserves both rounds without adding recovery')

    b_card=detail.locator('[data-serial-asset="REWASH-B"]')
    b_card.get_by_role('button',name='申请单件恢复使用',exact=True).click()
    detail.get_by_label('单件现场质量依据与后续安排',exact=True).fill('第二轮返洗后现场改善，请按最新来源独立复核')
    detail.get_by_role('button',name='提交单件恢复申请',exact=True).click()
    expect(b_card).to_contain_text('待独立复核')
    enter(manager,store)
    manager.locator('article.linen-card').filter(has_text='REWASH-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    review=manager.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    review.get_by_role('button',name='独立复核并解除占用',exact=True).click()
    review.get_by_label('单件现场质量依据与后续安排',exact=True).fill('店长逐件核对最新来源和实际改善，确认该件可恢复')
    review.screenshot(path=str(OUT/'119-linen-serial-rewash-quality-mobile.png'))
    review.get_by_role('button',name='确认单件合格并解除占用',exact=True).click()
    expect(review).to_contain_text('后续质量改善 2 件；原验收记录不改写。')
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})['counts']['MATCHED']==2
    checks.append('Latest repeated-held source supports independent onsite quality approval; B is released and total improvement counts A rewash and B approval once each')

    # A is available after its accepted rewash receipt; old rewash evidence keeps its original UID.
    row=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['records'][0]
    post(manager,ab+'/'+assets[0]+'/unbind',{'version':row['asset_version'],'active':False,'note':'返洗合格后显式换卡'})
    post(manager,ab+'/'+assets[0]+'/bind',{'version':row['asset_version']+1,'uid':'04F7E8D9','note':'新卡仍保留原返洗证据'})
    row=post(manager,ab+'/scan-preview',{'uids':['04F7E8D9']})['records'][0]
    post(manager,sb,{'specId':spec,'batchReference':'REWASH-NEXT-CYCLE','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'送洗交接员','untaggedQuantity':0,'untaggedConfirmed':False,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'返洗合格后新一轮实际送洗','assets':[{'assetId':assets[0],'version':row['asset_version'],'uid':row['uid'],'tagVersion':row['tag_version']}]})
    old=get(manager,rw+'/'+first)
    assert next(a for a in old['assets'] if a['asset_id']==assets[0])['uid']=='04A1B2C3'
    checks.append('Accepted rewash asset can explicitly change tag and enter a new cycle with fresh versions; old rewash list and UID remain unchanged')

    review.get_by_role('button',name='关闭',exact=True).click()
    manager.get_by_role('button',name='返洗与质量处置',exact=True).click()
    generic=manager.locator('article.rewash-card').filter(has_text='SERIAL-REWASH-1')
    expect(generic).to_contain_text('这是单件返洗')
    expect(generic.get_by_role('button',name='登记返洗收回',exact=True)).to_have_count(0)
    desktop=login(browser,'manager')
    enter(desktop,store)
    desktop.locator('article.linen-card').filter(has_text='REWASH-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    history=desktop.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    expect(history.locator('[data-serial-rewash]')).to_have_count(2)
    expect(history).to_contain_text('已返洗合格实收并解除本次占用，原待处理验收保留')
    history.screenshot(path=str(OUT/'120-linen-serial-rewash-history-desktop.png'))
    checks.append('Shared quality page identifies serial rewashes and directs per-piece receipt to the original batch; desktop preserves all rounds, original held receipt and recovery history')

    supervisor=login(browser,'supervisor')
    get(supervisor,rw+'/'+first,403)
    get(manager,f'/properties/{original}/linen/serial-rewashes/'+first,404)
    events=[e for e in get(supervisor,f'/properties/{store}/audit') if e['object_id'] in [r['id'] for r in current['rewashes']]]
    assert events and all(e['details'].get('redacted') for e in events)
    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'仅撤销本验收新店临时岗位'})
    get(stock,rw+'/'+first,403)
    assert get(manager,f'/properties/{store}/stock')==inventory
    assert not errors,errors
    checks.append('Supervisor, cross-store and revoked access cannot expose or alter serial rewashes; audit identity is redacted, inventory unchanged and page errors zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local serial actual rewash, split receipts and repeated quality sources; no hardware NFC, per-piece disposal, missing-piece release, disinfection certification or payment'}
    (OUT/'linen-serial-rewash-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
