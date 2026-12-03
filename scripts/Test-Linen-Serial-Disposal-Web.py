"""Actual local serial disposal, independent approval, actual evidence and permanent retirement."""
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
SAMPLE='逐件报损验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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

def request_disposal(detail,code,note):
    detail.locator('[data-disposal-eligible="'+code+'"]').get_by_role('button',name='申请单件报损',exact=True).click()
    detail.get_by_label('单件报损原因',exact=True).select_option('DAMAGED')
    detail.get_by_label('单件拟处置方式',exact=True).select_option('RECYCLE')
    detail.get_by_label('单件报损处置说明',exact=True).fill(note)
    detail.get_by_role('button',name='提交单件报损申请',exact=True).click()
    expect(detail.locator('[data-serial-disposal]').filter(has_text=code).filter(has_text='待独立审批')).to_be_visible()

def dispose_form(detail,reference):
    detail.get_by_label('单件实际处置凭单编号',exact=True).fill(reference)
    detail.get_by_label('单件现场见证或接收人',exact=True).fill('现场回收接收员')
    detail.get_by_label('单件处置凭证及核对依据',exact=True).fill('开发样例凭单文本，现场核对单件、原UID及实际交付')
    detail.get_by_label('单件报损处置说明',exact=True).fill('该件已按批准方式实际交回收方，原验收及身份保留')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager',True)
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    stock_id=next(x['id'] for x in people if x['role_code']=='STOREKEEPER')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-SERIAL-DISPOSAL-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'单件报损与实际处置，仅新空白店'})['id']
    for person,role in [(stock_id,'STOREKEEPER'),(supervisor_id,'SUPERVISOR')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本验收新店临时岗位'})
    linen=f'/properties/{store}/linen'
    ab=f'/properties/{store}/linen-assets'
    sb=linen+'/serial-batches'
    sd=linen+'/serial-disposals'
    spec=post(manager,linen+'/specs',{'code':'DISPOSAL-SHEET','name':'逐件报损床单','description':'单件处置和未标识份额独立','note':'开发验收'})['id']
    assets=[]
    for code,uid in [('DISPOSAL-A','04A1B2C3'),('DISPOSAL-B','04D4E5F6')]:
        a=post(manager,ab,{'specId':spec,'assetCode':code,'note':'原单件'})['id']
        post(manager,ab+'/'+a+'/bind',{'version':0,'uid':uid,'note':'手工UID文本样例'})
        assets.append(a)
    rows=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})['records']
    batch=post(manager,sb,{'specId':spec,'batchReference':'DISPOSAL-ORIGINAL','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'送洗交接员','untaggedQuantity':2,'untaggedConfirmed':True,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'两件单件及另外清点两件实际送出','assets':[{'assetId':r['asset_id'],'version':r['asset_version'],'uid':r['uid'],'tagVersion':r['tag_version']} for r in rows]})['id']
    stock=login(browser,'stock',True)
    lot=post(stock,sb+'/'+batch+'/return',{'version':0,'returnReference':'DISPOSAL-HELD','assets':[{'assetId':a,'status':'HELD'} for a in assets],'untaggedAccepted':0,'untaggedHeld':2,'untaggedConfirmed':True,'counterparty':'洗涤交回员','qualityNote':'原四件待处理，单件与未标识分别隔离'})['returnId']
    inventory=get(manager,f'/properties/{store}/stock')
    enter(stock,store)
    stock.locator('article.linen-card').filter(has_text='DISPOSAL-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    detail=stock.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    detail.locator('[data-disposal-eligible="DISPOSAL-A"]').get_by_role('button',name='申请单件报损',exact=True).click()
    expect(detail).to_contain_text('仅此单件1件，原UID 04A1B2C3')
    detail.get_by_label('单件报损原因',exact=True).select_option('DAMAGED')
    detail.get_by_label('单件拟处置方式',exact=True).select_option('RECYCLE')
    detail.get_by_label('单件报损处置说明',exact=True).fill('原A严重破损，申请现场实物报损')
    detail.screenshot(path=str(OUT/'121-linen-serial-disposal-request-mobile.png'))
    detail.get_by_role('button',name='提交单件报损申请',exact=True).click()
    pending=detail.locator('[data-serial-disposal]').filter(has_text='DISPOSAL-A').filter(has_text='待独立审批')
    expect(pending).to_be_visible()
    expect(pending.get_by_role('button',name='独立批准单件报损',exact=True)).to_have_count(0)
    expect(detail.locator('[data-serial-asset="DISPOSAL-A"]').get_by_role('button',name='申请单件恢复使用',exact=True)).to_have_count(0)
    assert get(stock,linen+'/quality')['lots'][0]['available_quantity']==2
    current=get(stock,sb+'/'+batch)
    first=current['disposals'][0]['id']
    post(stock,linen+'/serial-quality',{'batchId':batch,'assetId':assets[0],'assetVersion':3,'note':'不得同时恢复'},409)
    checks.append('Mobile request fixes exactly original A and UID, keeps manual shares available, hides self-approval and prevents simultaneous quality recovery')

    pending.get_by_role('button',name='撤回单件报损',exact=True).click()
    detail.get_by_label('单件报损处置说明',exact=True).fill('补充缺陷依据后重提，实物继续隔离')
    detail.get_by_role('button',name='确认撤回单件报损',exact=True).click()
    expect(detail.locator('[data-disposal-eligible="DISPOSAL-A"]')).to_be_visible()
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['IN_CUSTODY']==1
    request_disposal(detail,'DISPOSAL-A','补充原件损坏位置与处置方式，再次申请')
    enter(manager,store)
    manager.locator('article.linen-card').filter(has_text='DISPOSAL-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    review=manager.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    card=review.locator('[data-serial-disposal]').filter(has_text='DISPOSAL-A').filter(has_text='待独立审批')
    card.get_by_role('button',name='驳回单件报损',exact=True).click()
    review.get_by_label('单件报损处置说明',exact=True).fill('处置依据仍需补充，驳回后继续保持隔离')
    review.get_by_role('button',name='确认驳回单件报损',exact=True).click()
    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    expect(detail).to_contain_text('已驳回')
    request_disposal(detail,'DISPOSAL-A','已补齐原件破损、回收依据和现场处置安排')
    current=get(stock,sb+'/'+batch)
    active=next(d for d in current['disposals'] if d['status']=='REVIEW')
    post(manager,linen+'/disposals/'+active['id']+'/approve',{'version':0,'note':'数量接口禁止绕过'},409)
    checks.append('Cancellation and independent rejection preserve both histories and physical custody; A can be reapplied while the generic quantity decision endpoint is blocked')

    review.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    card=review.locator('[data-serial-disposal]').filter(has_text='DISPOSAL-A').filter(has_text='待独立审批')
    card.get_by_role('button',name='独立批准单件报损',exact=True).click()
    review.get_by_label('单件报损处置说明',exact=True).fill('店长独立核对原件、来源、破损及回收方式，批准待实际处置')
    review.screenshot(path=str(OUT/'122-linen-serial-disposal-approve-mobile.png'))
    review.get_by_role('button',name='确认单件批准待处置',exact=True).click()
    approved=review.locator('[data-serial-disposal="'+active['id']+'"]')
    expect(approved).to_contain_text('仍保持占用')
    expect(approved.get_by_role('button',name='登记单件实际处置',exact=True)).to_have_count(0)
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['IN_CUSTODY']==1
    post(manager,sd+'/'+active['id']+'/dispose',{'version':1,'assetVersion':3,'disposalDate':datetime.now().strftime('%Y-%m-%d'),'reference':'SELF','witness':'见证','evidence':'凭单','note':'审批人不可实际登记'},409)
    checks.append('Independent approval creates pending execution without releasing custody; the approver cannot record the actual disposal')

    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    detail.locator('[data-serial-disposal="'+active['id']+'"]' ).get_by_role('button',name='登记单件实际处置',exact=True).click()
    dispose_form(detail,'SERIAL-DISPOSAL-A')
    detail.screenshot(path=str(OUT/'123-linen-serial-disposal-actual-mobile.png'))
    detail.get_by_role('button',name='确认单件已实际处置',exact=True).click()
    expect(detail.locator('[data-serial-disposal="'+active['id']+'"]')).to_contain_text('已实际处置并永久停用')
    summary=get(manager,linen+'/batches/'+batch)
    assert summary['disposed_quantity']==1 and summary['held_quantity']==4 and summary['accepted_quantity']==0 and summary['quality_recovered_quantity']==0
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['RETIRED']==1
    assert get(manager,sd+'/'+active['id'])['reference']=='SERIAL-DISPOSAL-A'
    checks.append('A separate storekeeper records actual date, receipt, witness and evidence; exactly A is permanently retired while original held receipt and quality improvement stay unchanged')

    review.get_by_role('button',name='关闭',exact=True).click()
    manager.get_by_role('button',name='NFC单件资产',exact=True).click()
    a_card=manager.locator('article.linen-card[data-asset-id="'+assets[0]+'"]')
    expect(a_card).to_contain_text('已实际处置并永久停用')
    expect(a_card.get_by_role('button',name='恢复使用',exact=True)).to_have_count(0)
    expect(a_card.get_by_role('button',name='解绑NFC卡',exact=True)).to_have_count(0)
    a_card.screenshot(path=str(OUT/'124-linen-serial-disposal-terminal-mobile.png'))
    post(manager,ab+'/'+assets[0]+'/state',{'version':4,'active':True,'note':'不能恢复已处置实物'},409)
    post(manager,ab+'/'+assets[0]+'/unbind',{'version':4,'active':False,'note':'不能改绑已处置实物'},409)
    post(manager,ab+'/'+assets[0]+'/bind',{'version':4,'uid':'04F7E8D9','note':'不能更换已处置卡'},409)
    assert get(manager,ab+'/'+assets[0]+'/history')['records'][0]['uid']=='04A1B2C3'
    checks.append('NFC asset page makes actual disposal terminal, hides restore and rebind controls, rejects API attempts and retains original UID history')

    # B is actually rewashed and returned held; disposal must use the newest source.
    second=post(stock,linen+'/serial-rewashes',{'lotId':lot,'assets':[{'assetId':assets[1],'assetVersion':3}],'reference':'DISPOSAL-B-REWASH','laundryName':'开发返洗方','contact':'线下联系','counterparty':'返洗交接员','feeArrangement':'原合同免费返洗','expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'B实际返洗，不含已处置A或未标识实物'})['id']
    post(stock,sd,{'batchId':batch,'assetId':assets[1],'assetVersion':4,'reason':'DAMAGED','method':'RECYCLE','note':'在途不得报损'},409)
    latest=post(stock,linen+'/serial-rewashes/'+second+'/return',{'version':0,'reference':'DISPOSAL-B-REWASH-BACK','assets':[{'assetId':assets[1],'assetVersion':4,'status':'HELD'}],'counterparty':'返洗交回员','note':'B再次待处理，按新来源申请报损'})['returnId']
    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    expect(detail.locator('[data-disposal-eligible="DISPOSAL-B"]')).to_contain_text(latest)
    request_disposal(detail,'DISPOSAL-B','返洗后仍严重破损，按最新来源申请回收处置')
    current=get(stock,sb+'/'+batch)
    b_disposal=next(d for d in current['disposals'] if d['asset_id']==assets[1])
    assert b_disposal['lot_id']==latest and b_disposal['current_asset_version']==5
    post(stock,linen+'/disposals',{'lotId':latest,'quantity':1,'reason':'DAMAGED','method':'RECYCLE','note':'数量不得占再次来源单件'},409)
    checks.append('B cannot be disposed in transit; a held rewash receipt creates the newest source used by its serial disposal while quantity disposal cannot consume that share')

    manager.get_by_role('button',name='洗涤批次',exact=True).click()
    manager.locator('article.linen-card').filter(has_text='DISPOSAL-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    review=manager.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    review.locator('[data-serial-disposal="'+b_disposal['id']+'"]' ).get_by_role('button',name='独立批准单件报损',exact=True).click()
    review.get_by_label('单件报损处置说明',exact=True).fill('独立核对返洗再次来源B，批准待回收处置')
    review.get_by_role('button',name='确认单件批准待处置',exact=True).click()
    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    detail.locator('[data-serial-disposal="'+b_disposal['id']+'"]' ).get_by_role('button',name='登记单件实际处置',exact=True).click()
    dispose_form(detail,'serial-disposal-a')
    detail.get_by_role('button',name='确认单件已实际处置',exact=True).click()
    expect(detail.get_by_role('alert')).to_contain_text('凭单编号已登记')
    assert get(manager,sd+'/'+b_disposal['id'])['status']=='APPROVED'
    detail.get_by_label('单件实际处置凭单编号',exact=True).fill('SERIAL-DISPOSAL-B')
    detail.screenshot(path=str(OUT/'125-linen-serial-disposal-latest-mobile.png'))
    detail.get_by_role('button',name='确认单件已实际处置',exact=True).click()
    expect(detail.locator('[data-serial-disposal="'+b_disposal['id']+'"]')).to_contain_text('已实际处置并永久停用')
    summary=get(manager,linen+'/batches/'+batch)
    assert summary['disposed_quantity']==2 and summary['pending_disposal_quantity']==0 and summary['held_quantity']==4 and summary['quality_recovered_quantity']==0
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})['counts']['RETIRED']==2
    assert next(q for q in get(manager,linen+'/quality')['lots'] if q['id']==lot)['available_quantity']==2
    checks.append('Duplicate canonical actual-disposal receipt is rejected without retiring B; a distinct receipt completes B once, preserving two manual shares and exact disposal totals')

    desktop=login(browser,'manager')
    enter(desktop,store)
    desktop.locator('article.linen-card').filter(has_text='DISPOSAL-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    history=desktop.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    expect(history.locator('[data-serial-disposal]')).to_have_count(4)
    expect(history).to_contain_text('已撤回')
    expect(history).to_contain_text('已驳回')
    history.screenshot(path=str(OUT/'126-linen-serial-disposal-history-desktop.png'))
    review.get_by_role('button',name='关闭',exact=True).click()
    manager.get_by_role('button',name='报损与处置',exact=True).click()
    shared=manager.locator('article.disposal-card').filter(has_text='这是单件报损')
    expect(shared).to_have_count(4)
    expect(shared.get_by_role('button',name='登记实际处置',exact=True)).to_have_count(0)
    assert stock.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    checks.append('Desktop retains all four serial requests, cancellation, rejection, current-source decisions and actual evidence; the shared quantity page directs serial work to the original list')

    supervisor=login(browser,'supervisor')
    get(supervisor,sd+'/'+active['id'],403)
    assert all(not d['serialized'] for d in get(supervisor,linen+'/disposals')['records'])
    events=[e for e in get(supervisor,f'/properties/{store}/audit') if e['object_id'] in [d['id'] for d in get(manager,sb+'/'+batch)['disposals']]]
    assert events and all(e['details'].get('redacted') for e in events)
    get(manager,f'/properties/{original}/linen/serial-disposals/'+active['id'],404)
    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'仅撤销本验收新店临时岗位'})
    post(stock,sd,{'batchId':batch,'assetId':assets[1],'assetVersion':6,'reason':'DAMAGED','method':'RECYCLE','note':'撤权后不可写'},403)
    assert get(manager,f'/properties/{store}/stock')==inventory
    assert not errors,errors
    checks.append('Supervisor, cross-store and revoked access cannot expose or write serial disposal; audit details are redacted, inventory unchanged and page errors zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local one-piece actual disposal with independent approval, immutable original custody and permanent retirement; no shortage write-off, finance, hardware NFC or WeChat mini-program'}
    (OUT/'linen-serial-disposal-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
