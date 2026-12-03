"""Actual local found physical acceptance, independent isolation/restoration and historical custody preservation."""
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
SAMPLE='找回验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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

def request_acceptance(detail,code,reference,outcome):
    detail.locator('[data-found-candidate="'+code+'"]').get_by_role('button',name='申请找回实物验收',exact=True).click()
    detail.get_by_label('找回实物建议结论',exact=True).select_option(outcome)
    detail.get_by_label('找回实物验收凭单编号',exact=True).fill(reference)
    detail.get_by_label('找回实物身份核对依据',exact=True).fill('按原资产、原UID及找回凭单逐件核对实际实物')
    detail.get_by_label('找回实物质量观察与依据',exact=True).fill('现场核对污渍、破损和清理情况，提出明确质量建议')
    detail.get_by_label('找回实物验收说明',exact=True).fill('原缺失及未收事实不改，等待独立店长现场复核')
    detail.get_by_role('button',name='提交找回实物待验收',exact=True).click()
    expect(detail.locator('[data-found-acceptance]').filter(has_text=reference)).to_contain_text('找回实物待独立验收')

def approve_acceptance(review,reference,note):
    review.locator('[data-found-acceptance]').filter(has_text=reference).get_by_role('button',name='独立确认找回实物结论',exact=True).click()
    review.get_by_label('找回实物验收说明',exact=True).fill(note)
    review.get_by_role('button',name='确认独立找回验收结论',exact=True).click()
    expect(review.locator('[data-found-acceptance]').filter(has_text=reference)).to_contain_text('已独立批准')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager',True)
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    stock_id=next(x['id'] for x in people if x['role_code']=='STOREKEEPER')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-FOUND-ACCEPT-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'找回实物独立验收，仅新空白店'})['id']
    for person,role in [(stock_id,'STOREKEEPER'),(supervisor_id,'SUPERVISOR')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本验收新店临时岗位'})
    linen=f'/properties/{store}/linen'
    ab=f'/properties/{store}/linen-assets'
    sb=linen+'/serial-batches'
    sh=linen+'/serial-shortages'
    fa=linen+'/found-acceptances'
    spec=post(manager,linen+'/specs',{'code':'FOUND-SHEET','name':'找回验收床单','description':'原缺失、找回、验收结论各自保留','note':'开发验收'})['id']
    assets=[]
    for code,uid in [('FOUND-A','04A1B2C3'),('FOUND-B','04D4E5F6')]:
        a=post(manager,ab,{'specId':spec,'assetCode':code,'note':'原单件'})['id']
        post(manager,ab+'/'+a+'/bind',{'version':0,'uid':uid,'note':'手工UID文本样例'})
        assets.append(a)
    stock=login(browser,'stock',True)
    rows=post(stock,ab+'/scan-preview',{'uids':['04A1B2C3','04D4E5F6']})['records']
    batch=post(stock,sb,{'specId':spec,'batchReference':'FOUND-ORIGINAL','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'送洗交接员','untaggedQuantity':0,'untaggedConfirmed':False,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'库管实际送出两件，管理者未参与交接','assets':[{'assetId':r['asset_id'],'version':r['asset_version'],'uid':r['uid'],'tagVersion':r['tag_version']} for r in rows]})['id']
    lot=post(stock,sb+'/'+batch+'/return',{'version':0,'returnReference':'FOUND-B-HELD','assets':[{'assetId':assets[1],'status':'HELD'}],'untaggedAccepted':0,'untaggedHeld':0,'untaggedConfirmed':False,'counterparty':'洗涤交回员','qualityNote':'只收到B待处理，A未收'})['returnId']
    rw=post(stock,linen+'/serial-rewashes',{'lotId':lot,'assets':[{'assetId':assets[1],'assetVersion':3}],'reference':'FOUND-B-REWASH','laundryName':'开发返洗方','contact':'线下联系','counterparty':'返洗交接员','feeArrangement':'原合同免费返洗','expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'B实际返洗后未收'})['id']
    shortages=[]
    for i,asset in enumerate(assets):
        q=post(stock,sh,{'batchId':batch,'assetId':asset,'rewashId':None if i==0 else rw,'assetVersion':2 if i==0 else 4,'sourceVersion':1 if i==0 else 0,'reference':'FOUND-MISSING-'+str(i),'counterpartyEvidence':'按原单与对方确认未交回','searchEvidence':'原UID及隔离区查找未找到','note':'原未收事实保留'})['id']
        post(manager,sh+'/'+q+'/approve',{'version':0,'assetVersion':2 if i==0 else 4,'sourceVersion':1 if i==0 else 0,'note':'独立核对缺失证据'})
        post(stock,sh+'/'+q+'/found',{'version':1,'assetVersion':3 if i==0 else 5,'sourceVersion':1 if i==0 else 0,'foundDate':datetime.now().strftime('%Y-%m-%d'),'reference':'FOUND-PHYSICAL-'+str(i),'counterparty':'现场交回保管人','evidence':'找到原实物，按UID核对并单独隔离','note':'不直接恢复，等待独立验收'})
        shortages.append(q)
    inventory=get(manager,f'/properties/{store}/stock')
    originals=get(manager,sb+'/'+batch)
    enter(stock,store)
    stock.locator('article.linen-card').filter(has_text='FOUND-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    detail=stock.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    request_acceptance(detail,'FOUND-A','ACCEPT-A-CANCEL','RESTORE')
    case=detail.locator('[data-found-acceptance]').filter(has_text='ACCEPT-A-CANCEL')
    expect(case.get_by_role('button',name='独立确认找回实物结论',exact=True)).to_have_count(0)
    expect(detail.locator('[data-found-candidate="FOUND-A"]')).to_have_count(0)
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['RETIRED']==1
    detail.screenshot(path=str(OUT/'132-linen-found-acceptance-request-mobile.png'))
    checks.append('Mobile inspection fixes found A identity, original UID and quality evidence; pending review keeps isolation, prevents duplicate request and hides applicant approval')

    case.get_by_role('button',name='撤回找回验收申请',exact=True).click()
    detail.get_by_label('找回实物验收说明',exact=True).fill('补充现场质量依据后重新提出')
    detail.get_by_role('button',name='确认撤回找回验收',exact=True).click()
    expect(detail.locator('[data-found-candidate="FOUND-A"]')).to_be_visible()
    request_acceptance(detail,'FOUND-A','ACCEPT-A-REJECT','RESTORE')
    enter(manager,store)
    manager.locator('article.linen-card').filter(has_text='FOUND-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    review=manager.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    review.locator('[data-found-acceptance]').filter(has_text='ACCEPT-A-REJECT').get_by_role('button',name='驳回找回验收申请',exact=True).click()
    review.get_by_label('找回实物验收说明',exact=True).fill('现场质量依据不足，独立驳回，继续隔离')
    review.get_by_role('button',name='确认驳回找回验收',exact=True).click()
    expect(review).to_contain_text('验收申请已驳回')
    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    request_acceptance(detail,'FOUND-A','ACCEPT-A-ISOLATE','ISOLATE')
    review.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    approve_acceptance(review,'ACCEPT-A-ISOLATE','独立检查原件仍有污渍，确认继续隔离，不恢复使用')
    expect(review.locator('[data-found-acceptance]').filter(has_text='ACCEPT-A-ISOLATE')).to_contain_text('确认继续隔离')
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['RETIRED']==1
    checks.append('Cancellation, independent rejection and approved continued isolation retain distinct inspection history; A remains retired and may be reinspected after corrective work')

    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    request_acceptance(detail,'FOUND-A','ACCEPT-A-RESTORE','RESTORE')
    a=next(f for f in get(stock,sb+'/'+batch)['foundAcceptances'] if f['reference']=='ACCEPT-A-RESTORE')
    post(stock,fa+'/'+a['id']+'/approve',{'version':0,'assetVersion':4,'shortageVersion':2,'note':'找回人不可自审'},403)
    post(manager,ab+'/'+assets[0]+'/state',{'version':4,'active':True,'note':'不能绕过独立验收'},409)
    review.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    review.locator('[data-found-acceptance]').filter(has_text='ACCEPT-A-RESTORE').get_by_role('button',name='独立确认找回实物结论',exact=True).click()
    review.get_by_label('找回实物验收说明',exact=True).fill('独立核对原实物和清理改善，确认质量合格恢复使用')
    review.screenshot(path=str(OUT/'133-linen-found-acceptance-approve-mobile.png'))
    review.get_by_role('button',name='确认独立找回验收结论',exact=True).click()
    expect(review.locator('[data-found-acceptance]').filter(has_text='ACCEPT-A-RESTORE')).to_contain_text('已独立批准')
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['MATCHED']==1
    assert get(manager,sh+'/'+shortages[0])['status']=='FOUND'
    summary=get(manager,linen+'/batches/'+batch)
    assert summary['found_restored_serial_quantity']==1 and summary['outstanding_quantity']==1 and summary['held_quantity']==1 and summary['quality_recovered_quantity']==0
    checks.append('Only independent restore approval clears missing isolation and refreshes the asset version; original missing/found case and dispatch receipt totals remain unchanged')

    row=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['records'][0]
    post(manager,ab+'/'+assets[0]+'/unbind',{'version':row['asset_version'],'active':False,'note':'独立恢复后显式换卡'})
    post(manager,ab+'/'+assets[0]+'/bind',{'version':row['asset_version']+1,'uid':'04F7E8D9','note':'新卡，原缺失及验收UID保留'})
    row=post(manager,ab+'/scan-preview',{'uids':['04F7E8D9']})['records'][0]
    post(stock,sb,{'specId':spec,'batchReference':'FOUND-NEXT-CYCLE','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'交接员','untaggedQuantity':0,'untaggedConfirmed':False,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'独立恢复后实际新一轮送出','assets':[{'assetId':assets[0],'version':row['asset_version'],'uid':row['uid'],'tagVersion':row['tag_version']}]})
    assert get(manager,fa+'/'+a['id'])['uid']=='04A1B2C3'
    assert next(piece for piece in get(manager,sb+'/'+batch)['assets'] if piece['asset_id']==assets[0])['receipt_status']=='OUT'
    checks.append('Restored A may explicitly change tag and start a fresh-version cycle; original shortage and inspection UID plus original OUT remain immutable')

    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    request_acceptance(detail,'FOUND-B','ACCEPT-B-RESTORE','RESTORE')
    review.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    approve_acceptance(review,'ACCEPT-B-RESTORE','按返洗找回原件与现场实际质量独立核对，确认可恢复')
    assert post(manager,ab+'/scan-preview',{'uids':['04D4E5F6']})['counts']['MATCHED']==1
    current=get(manager,sb+'/'+batch)
    assert next(piece for piece in current['assets'] if piece['asset_id']==assets[1])['receipt_status']=='HELD'
    assert get(manager,linen+'/serial-rewashes/'+rw)['assets'][0]['receipt_status']=='OUT'
    summary=get(manager,linen+'/batches/'+batch)
    assert summary['found_restored_serial_quantity']==2 and summary['in_rewash_quantity']==1 and summary['disposed_quantity']==0 and summary['quality_recovered_quantity']==0
    expect(review).to_contain_text('其中已独立验收恢复 2 件')
    review.screenshot(path=str(OUT/'134-linen-found-acceptance-rewash-mobile.png'))
    checks.append('Rewash-found B independently restores through the same physical process while original held/rewash OUT and original improvement/disposal statistics stay unchanged')

    review.get_by_role('button',name='关闭',exact=True).click()
    manager.get_by_role('button',name='NFC单件资产',exact=True).click()
    b_card=manager.locator('article.linen-card[data-asset-id="'+assets[1]+'"]')
    expect(b_card).to_contain_text('历史找回实物已独立验收恢复')
    expect(b_card).to_contain_text('使用中')
    expect(b_card.get_by_role('button',name='解绑NFC卡',exact=True)).to_be_visible()
    b_card.screenshot(path=str(OUT/'135-linen-found-acceptance-asset-mobile.png'))
    assert manager.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    checks.append('Asset page distinguishes independently restored history from current state and exposes ordinary tag controls only after isolation is cleared; mobile has no horizontal overflow')

    desktop=login(browser,'manager')
    enter(desktop,store)
    desktop.locator('article.linen-card').filter(has_text='FOUND-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    history=desktop.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    expect(history.locator('[data-found-acceptance]')).to_have_count(5)
    expect(history).to_contain_text('验收申请已撤回')
    expect(history).to_contain_text('验收申请已驳回')
    expect(history).to_contain_text('确认继续隔离')
    expect(history.locator('[data-serial-shortage]')).to_have_count(2)
    history.screenshot(path=str(OUT/'136-linen-found-acceptance-history-desktop.png'))
    assert len(current['foundAcceptances'])==5
    checks.append('Desktop preserves all five physical inspections, cancellation/rejection/isolation/restore decisions and both original missing/found histories with original receipts')

    b=next(f for f in current['foundAcceptances'] if f['reference']=='ACCEPT-B-RESTORE')
    get(manager,f'/properties/{original}/linen/found-acceptances/'+b['id'],404)
    supervisor=login(browser,'supervisor')
    get(supervisor,fa+'/'+a['id'],403)
    events=[e for e in get(supervisor,f'/properties/{store}/audit') if e['object_id'] in [f['id'] for f in current['foundAcceptances']]]
    assert events and all(e['details'].get('redacted') for e in events)
    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'仅撤销本验收新店临时岗位'})
    post(stock,fa,{'shortageId':shortages[0],'assetVersion':5,'shortageVersion':2,'outcome':'RESTORE','inspectionDate':datetime.now().strftime('%Y-%m-%d'),'reference':'REVOKED','identityEvidence':'原件','qualityEvidence':'质量','note':'撤权不可写'},403)
    assert get(manager,f'/properties/{store}/stock')==inventory
    assert not errors,errors
    checks.append('Supervisor, cross-store and revoked access cannot expose or write acceptance; audit identity stays redacted, consumable stock unchanged and page errors zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local independent found physical acceptance and restoration or continued isolation; no original receipt rewrite, financial reversal, hardware NFC or disinfection certification'}
    # Final distinct check: restored cases cannot be accepted again through the API.
    post(manager,fa,{'shortageId':shortages[1],'assetVersion':6,'shortageVersion':2,'outcome':'RESTORE','inspectionDate':datetime.now().strftime('%Y-%m-%d'),'reference':'DUPLICATE-RESTORE','identityEvidence':'原件','qualityEvidence':'质量','note':'已恢复不能重审'},409)
    checks.append('Already restored B cannot open another found inspection; no duplicate restoration or quantity improvement is created')
    result['passed']=len(checks)
    (OUT/'linen-found-acceptance-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
