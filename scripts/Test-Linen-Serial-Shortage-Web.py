"""Actual local serial dispatch/rewash shortages, independent closure and isolated found evidence."""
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
SAMPLE='逐件缺失验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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

def request_missing(detail,code,reference):
    detail.locator('[data-shortage-candidate="'+code+'"]').get_by_role('button',name='申请单件缺失结案',exact=True).click()
    detail.get_by_label('逐件缺失核对编号',exact=True).fill(reference)
    detail.get_by_label('对方交接核对依据',exact=True).fill('开发样例：与洗涤方按原单及原UID逐件核对，确认该件尚未交回')
    detail.get_by_label('查找与未收证据',exact=True).fill('开发样例：已核对交接清单、现场隔离区及在途记录仍未找到')
    detail.get_by_label('缺失核对或找回说明',exact=True).fill('原未收数量保留，申请独立核对缺失结案')
    detail.get_by_role('button',name='提交单件缺失申请',exact=True).click()
    expect(detail.locator('[data-serial-shortage]').filter(has_text=reference).filter(has_text='缺失待独立复核')).to_be_visible()

def found_form(detail,reference):
    detail.get_by_label('单件找回凭单编号',exact=True).fill(reference)
    detail.get_by_label('找回交回或保管人',exact=True).fill('现场实物保管人')
    detail.get_by_label('找回实物及隔离凭证',exact=True).fill('开发样例：按原UID找到对应实物，已单独隔离，尚未验收合格')
    detail.get_by_label('缺失核对或找回说明',exact=True).fill('只登记找回事实，保持隔离待独立验收，不改原未收')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager',True)
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    stock_id=next(x['id'] for x in people if x['role_code']=='STOREKEEPER')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-SERIAL-SHORTAGE-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'逐件未收结案及找回隔离，仅新空白店'})['id']
    for person,role in [(stock_id,'STOREKEEPER'),(supervisor_id,'SUPERVISOR')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本验收新店临时岗位'})
    linen=f'/properties/{store}/linen'
    ab=f'/properties/{store}/linen-assets'
    sb=linen+'/serial-batches'
    sh=linen+'/serial-shortages'
    spec=post(manager,linen+'/specs',{'code':'SHORTAGE-SHEET','name':'逐件缺失床单','description':'原未收及找回证据分开','note':'开发验收'})['id']
    assets=[]
    for code,uid in [('SHORTAGE-A','04A1B2C3'),('SHORTAGE-B','04D4E5F6')]:
        a=post(manager,ab,{'specId':spec,'assetCode':code,'note':'原单件'})['id']
        post(manager,ab+'/'+a+'/bind',{'version':0,'uid':uid,'note':'手工UID文本样例'})
        assets.append(a)
    stock=login(browser,'stock',True)
    rows=post(stock,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})['records']
    batch=post(stock,sb,{'specId':spec,'batchReference':'SHORTAGE-ORIGINAL','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'送洗交接员','untaggedQuantity':1,'untaggedConfirmed':True,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'库管实际送出两件单件与另行清点一件，管理者未参与交接','assets':[{'assetId':r['asset_id'],'version':r['asset_version'],'uid':r['uid'],'tagVersion':r['tag_version']} for r in rows]})['id']
    lot=post(stock,sb+'/'+batch+'/return',{'version':0,'returnReference':'SHORTAGE-B-HELD','assets':[{'assetId':assets[1],'status':'HELD'}],'untaggedAccepted':0,'untaggedHeld':0,'untaggedConfirmed':False,'counterparty':'洗涤交回员','qualityNote':'只收到B待处理，A及未标识1件未收'})['returnId']
    rw=post(stock,linen+'/serial-rewashes',{'lotId':lot,'assets':[{'assetId':assets[1],'assetVersion':3}],'reference':'SHORTAGE-B-REWASH','laundryName':'开发返洗方','contact':'线下联系','counterparty':'返洗交接员','feeArrangement':'原合同免费返洗','expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'B实际返洗，仍未收回'})['id']
    inventory=get(manager,f'/properties/{store}/stock')
    enter(stock,store)
    stock.locator('article.linen-card').filter(has_text='SHORTAGE-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    detail=stock.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    expect(detail.locator('[data-shortage-candidate="SHORTAGE-A"]')).to_contain_text('原送洗未收')
    expect(detail.locator('[data-shortage-candidate="SHORTAGE-B"]')).to_contain_text('SHORTAGE-B-REWASH · 返洗未收')
    request_missing(detail,'SHORTAGE-A','MISSING-A-CANCEL')
    case=detail.locator('[data-serial-shortage]').filter(has_text='MISSING-A-CANCEL')
    expect(case.get_by_role('button',name='独立批准单件缺失结案',exact=True)).to_have_count(0)
    a_case=next(s for s in get(stock,sb+'/'+batch)['shortages'] if s['reference']=='MISSING-A-CANCEL')
    post(stock,sb+'/'+batch+'/return',{'version':1,'returnReference':'BLOCKED-A','assets':[{'assetId':assets[0],'status':'ACCEPTED'}],'untaggedAccepted':0,'untaggedHeld':0,'untaggedConfirmed':False,'counterparty':'交回员','qualityNote':'申请中不得并发收回'},409)
    detail.screenshot(path=str(OUT/'127-linen-serial-shortage-request-mobile.png'))
    checks.append('Mobile original list separates original-dispatch A and rewash B shortages; A application fixes source and UID, hides applicant approval and blocks conflicting receipt')

    case.get_by_role('button',name='撤回单件缺失申请',exact=True).click()
    detail.get_by_label('缺失核对或找回说明',exact=True).fill('补充对方核对与查找资料，先撤回继续跟进')
    detail.get_by_role('button',name='确认撤回单件缺失',exact=True).click()
    expect(detail.locator('[data-shortage-candidate="SHORTAGE-A"]')).to_be_visible()
    request_missing(detail,'SHORTAGE-A','MISSING-A-REJECT')
    enter(manager,store)
    manager.locator('article.linen-card').filter(has_text='SHORTAGE-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    review=manager.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    review.locator('[data-serial-shortage]').filter(has_text='MISSING-A-REJECT').get_by_role('button',name='驳回单件缺失申请',exact=True).click()
    review.get_by_label('缺失核对或找回说明',exact=True).fill('缺少足够查找依据，独立驳回继续跟进')
    review.get_by_role('button',name='确认驳回单件缺失',exact=True).click()
    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    expect(detail).to_contain_text('缺失申请已驳回')
    request_missing(detail,'SHORTAGE-A','MISSING-A-FINAL')
    cases=get(stock,sb+'/'+batch)['shortages']
    a_case=next(s for s in cases if s['reference']=='MISSING-A-FINAL')
    post(stock,sh+'/'+a_case['id']+'/approve',{'version':0,'assetVersion':2,'sourceVersion':1,'note':'库管不可自审'},403)
    checks.append('Cancellation and independent rejection retain separate history and physical custody; A can be reapplied and involved stockkeeper cannot approve')

    review.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    review.locator('[data-serial-shortage="'+a_case['id']+'"]' ).get_by_role('button',name='独立批准单件缺失结案',exact=True).click()
    review.get_by_label('缺失核对或找回说明',exact=True).fill('店长未参与送洗和收货，独立核对原清单及查找证据，批准逐件缺失')
    review.screenshot(path=str(OUT/'128-linen-serial-shortage-approve-mobile.png'))
    review.get_by_role('button',name='确认独立缺失结案',exact=True).click()
    expect(review.locator('[data-serial-shortage="'+a_case['id']+'"]')).to_contain_text('缺失已结案')
    summary=get(manager,linen+'/batches/'+batch)
    assert summary['outstanding_quantity']==2 and summary['held_quantity']==1 and summary['accepted_quantity']==0 and summary['shortage_closed_serial_quantity']==1
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['RETIRED']==1
    assert next(a for a in get(manager,sb+'/'+batch)['assets'] if a['asset_id']==assets[0])['receipt_status']=='OUT'
    checks.append('Independent original-dispatch closure retains original outstanding and accepted/held counts while isolating only A; original per-piece status remains OUT')

    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    request_missing(detail,'SHORTAGE-B','MISSING-B-REWASH')
    b_case=next(s for s in get(stock,sb+'/'+batch)['shortages'] if s['reference']=='MISSING-B-REWASH')
    assert b_case['source_kind']=='REWASH' and b_case['rewash_id']==rw
    post(stock,linen+'/serial-rewashes/'+rw+'/return',{'version':0,'reference':'BLOCKED-B','assets':[{'assetId':assets[1],'assetVersion':4,'status':'ACCEPTED'}],'counterparty':'交回员','note':'缺失复核中不得收回'},409)
    detail.get_by_role('button',name='关闭',exact=True).click()
    stock.locator('article.linen-card').filter(has_text='SHORTAGE-ORIGINAL').get_by_role('button',name='登记分批收回',exact=True).click()
    receipt=stock.get_by_role('dialog',name='按原单件清单登记收回',exact=True)
    expect(receipt.get_by_label('本次实收 SHORTAGE-A',exact=True)).to_have_count(0)
    expect(receipt).to_contain_text('缺失待复核或已结案，原未收保留')
    receipt.get_by_role('button',name='关闭',exact=True).click()
    stock.locator('article.linen-card').filter(has_text='SHORTAGE-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    detail=stock.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    review.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    review.locator('[data-serial-shortage="'+b_case['id']+'"]' ).get_by_role('button',name='独立批准单件缺失结案',exact=True).click()
    review.get_by_label('缺失核对或找回说明',exact=True).fill('独立核对B本轮返洗原清单及未收证据，原返洗未收保留')
    review.get_by_role('button',name='确认独立缺失结案',exact=True).click()
    expect(review.locator('[data-serial-shortage="'+b_case['id']+'"]')).to_contain_text('缺失已结案')
    assert get(manager,linen+'/serial-rewashes/'+rw)['assets'][0]['receipt_status']=='OUT'
    summary=get(manager,linen+'/batches/'+batch)
    assert summary['rewash_shortage_closed_serial_quantity']==1 and summary['in_rewash_quantity']==1 and summary['quality_recovered_quantity']==0 and summary['disposed_quantity']==0
    checks.append('Rewash B has its own source-bound shortage approval; pending receipt is blocked, original receipt UI excludes A, and B remains original rewash OUT without false recovery')

    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    detail.locator('[data-serial-shortage="'+a_case['id']+'"]' ).get_by_role('button',name='登记单件找回证据',exact=True).click()
    found_form(detail,'FOUND-SERIAL-A')
    detail.screenshot(path=str(OUT/'129-linen-serial-shortage-found-mobile.png'))
    detail.get_by_role('button',name='确认找回登记并继续隔离',exact=True).click()
    expect(detail.locator('[data-serial-shortage="'+a_case['id']+'"]')).to_contain_text('找回已登记 · 仍隔离待验收')
    current=get(manager,sb+'/'+batch)
    assert next(a for a in current['assets'] if a['asset_id']==assets[0])['receipt_status']=='OUT'
    assert get(manager,linen+'/batches/'+batch)['shortage_found_serial_quantity']==1
    post(manager,ab+'/'+assets[0]+'/state',{'version':3,'active':True,'note':'找回不得直接恢复'},409)
    post(manager,ab+'/'+assets[0]+'/unbind',{'version':3,'active':False,'note':'缺失已隔离不能改绑'},409)
    assert get(manager,ab+'/'+assets[0]+'/history')['records'][0]['uid']=='04A1B2C3'
    checks.append('Found A is registered with physical evidence and custodian while original OUT remains; asset restoration and tag changes still fail and original UID history remains')

    detail.locator('[data-serial-shortage="'+b_case['id']+'"]' ).get_by_role('button',name='登记单件找回证据',exact=True).click()
    found_form(detail,'found-serial-a')
    detail.get_by_role('button',name='确认找回登记并继续隔离',exact=True).click()
    expect(detail.get_by_role('alert')).to_be_visible()
    assert get(manager,sh+'/'+b_case['id'])['status']=='APPROVED'
    detail.get_by_label('单件找回凭单编号',exact=True).fill('FOUND-SERIAL-B')
    detail.get_by_role('button',name='确认找回登记并继续隔离',exact=True).click()
    expect(detail.locator('[data-serial-shortage="'+b_case['id']+'"]')).to_contain_text('找回已登记')
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})['counts']['RETIRED']==2
    summary=get(manager,linen+'/batches/'+batch)
    assert summary['shortage_found_serial_quantity']==2 and summary['outstanding_quantity']==2 and summary['held_quantity']==1 and summary['in_rewash_quantity']==1
    checks.append('Duplicate canonical found receipt is rejected without changing B; distinct evidence records B once while both assets remain isolated and original shortage totals stay unchanged')

    review.get_by_role('button',name='关闭',exact=True).click()
    manager.get_by_role('button',name='NFC单件资产',exact=True).click()
    for asset in assets:
        card=manager.locator('article.linen-card[data-asset-id="'+asset+'"]')
        expect(card).to_contain_text('缺失结案，单件隔离停用')
        expect(card.get_by_role('button',name='恢复使用',exact=True)).to_have_count(0)
        expect(card.get_by_role('button',name='解绑NFC卡',exact=True)).to_have_count(0)
    manager.locator('article.linen-card[data-asset-id="'+assets[0]+'"]' ).screenshot(path=str(OUT/'130-linen-serial-shortage-isolated-mobile.png'))
    assert stock.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    checks.append('NFC asset page shows missing isolation after found evidence and provides no restore or rebind controls; mobile layout has no horizontal overflow')

    desktop=login(browser,'manager')
    enter(desktop,store)
    desktop.locator('article.linen-card').filter(has_text='SHORTAGE-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    history=desktop.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    expect(history.locator('[data-serial-shortage]')).to_have_count(4)
    expect(history).to_contain_text('缺失申请已撤回')
    expect(history).to_contain_text('缺失申请已驳回')
    expect(history).to_contain_text('找回登记 2 件（独立验收与处置状态见单件明细）')
    for record in history.locator('[data-serial-shortage]').all():
        if '找回登记：' in record.inner_text():
            expect(record).to_contain_text('仍隔离，可从下方申请找回实物独立验收')
    history.screenshot(path=str(OUT/'131-linen-serial-shortage-history-desktop.png'))
    checks.append('Desktop history retains four original requests, cancellation, rejection, separate dispatch/rewash closures, both found evidences and explicit isolated summary')

    supervisor=login(browser,'supervisor')
    get(supervisor,sh+'/'+a_case['id'],403)
    get(manager,f'/properties/{original}/linen/serial-shortages/'+a_case['id'],404)
    events=[e for e in get(supervisor,f'/properties/{store}/audit') if e['object_id'] in [s['id'] for s in get(manager,sb+'/'+batch)['shortages']]]
    assert events and all(e['details'].get('redacted') for e in events)
    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'仅撤销本验收新店临时岗位'})
    get(stock,sh+'/'+a_case['id'],403)
    assert get(manager,f'/properties/{store}/stock')==inventory
    assert not errors,errors
    checks.append('Supervisor, cross-store and revoked access cannot expose shortage records; audit details are redacted, inventory unchanged and all pages have zero runtime errors')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local original-dispatch and rewash per-piece missing closure plus found evidence; original unreceived facts unchanged and found assets remain isolated awaiting separate physical acceptance'}
    (OUT/'linen-serial-shortage-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
