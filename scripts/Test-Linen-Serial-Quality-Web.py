"""Actual local serial quality applications, independent approval and preserved custody history."""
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
SAMPLE='单件质量验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-SERIAL-QUALITY-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'单件现场质量复核，仅新空白店'})['id']
    for person,role in [(stock_id,'STOREKEEPER'),(supervisor_id,'SUPERVISOR')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本验收新店临时岗位'})
    linen=f'/properties/{store}/linen'
    ab=f'/properties/{store}/linen-assets'
    sb=linen+'/serial-batches'
    sq=linen+'/serial-quality'
    spec=post(manager,linen+'/specs',{'code':'QUALITY-SHEET','name':'质量单件床单','description':'单件及未标识分配独立','note':'开发验收'})['id']
    asset=post(manager,ab,{'specId':spec,'assetCode':'QUALITY-A','note':'原单件'})['id']
    post(manager,ab+'/'+asset+'/bind',{'version':0,'uid':'04A1B2C3','note':'手工UID文本样例'})
    row=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['records'][0]
    batch=post(manager,sb,{'specId':spec,'batchReference':'QUALITY-ORIGINAL','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'送洗交接员','untaggedQuantity':2,'untaggedConfirmed':True,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'已实际送出一件及另行清点两件','assets':[{'assetId':asset,'version':row['asset_version'],'uid':row['uid'],'tagVersion':row['tag_version']}]})['id']
    stock=login(browser,'stock',True)
    returned=post(stock,sb+'/'+batch+'/return',{'version':0,'returnReference':'QUALITY-HELD','assets':[{'assetId':asset,'status':'HELD'}],'untaggedAccepted':0,'untaggedHeld':2,'untaggedConfirmed':True,'counterparty':'洗涤交回员','qualityNote':'原三件污渍待处理隔离'})
    lot=returned['returnId']
    inventory=get(manager,f'/properties/{store}/stock')
    source=get(manager,linen+'/quality')['lots'][0]
    assert source['quantity']==3 and source['serial_quantity']==1 and source['available_quantity']==2
    post(stock,linen+'/quality/releases',{'lotId':lot,'quantity':2,'note':'仅另外两件未标识实物，待独立复核'})
    post(stock,linen+'/quality/releases',{'lotId':lot,'quantity':1,'note':'不可占用单件份额'},409)
    assert get(manager,linen+'/quality')['lots'][0]['available_quantity']==0
    checks.append('Original held receipt contains one tracked and two untagged pieces; quantity applications reserve only untagged shares and cannot consume the serial piece')

    enter(stock,store)
    card=stock.locator('article.linen-card').filter(has_text='QUALITY-ORIGINAL')
    card.get_by_role('button',name='查看交接明细',exact=True).click()
    detail=stock.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    piece=detail.locator('[data-serial-asset="QUALITY-A"]')
    piece.get_by_role('button',name='申请单件恢复使用',exact=True).click()
    detail.get_by_label('单件现场质量依据与后续安排',exact=True).fill('原单件污渍已清理，请独立核对原UID与实物')
    detail.get_by_role('button',name='提交单件恢复申请',exact=True).click()
    expect(piece).to_contain_text('待独立复核')
    expect(piece.get_by_role('button',name='独立复核并解除占用',exact=True)).to_have_count(0)
    expect(piece.get_by_role('button',name='申请单件恢复使用',exact=True)).to_have_count(0)
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['IN_CUSTODY']==1
    detail.screenshot(path=str(OUT/'113-linen-serial-quality-request-mobile.png'))
    checks.append('Mobile original-list application fixes the exact held piece, keeps custody and prevents duplicate or applicant self-approval')

    detail.get_by_role('button',name='关闭',exact=True).click()
    stock.get_by_role('button',name='返洗与质量处置',exact=True).click()
    release=stock.locator('article.quality-release-card').filter(has_text='单件：QUALITY-A')
    expect(release).to_contain_text('待独立复核')
    release.get_by_role('button',name='取消复核申请',exact=True).click()
    cancel=stock.get_by_role('dialog',name='取消质量复核申请',exact=True)
    cancel.get_by_label('取消原因与后续安排',exact=True).fill('补充现场依据后重新申请，继续隔离')
    cancel.get_by_role('button',name='确认取消申请',exact=True).click()
    expect(cancel).not_to_be_visible()
    assert get(stock,sb+'/'+batch)['qualityReleases'][0]['status']=='CANCELLED'
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['IN_CUSTODY']==1
    checks.append('Cancellation through the shared quality page uses the serial workflow, preserves history and keeps the piece blocked')

    stock.get_by_role('button',name='洗涤批次',exact=True).click()
    card=stock.locator('article.linen-card').filter(has_text='QUALITY-ORIGINAL')
    card.get_by_role('button',name='查看交接明细',exact=True).click()
    detail=stock.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    detail.locator('[data-serial-asset="QUALITY-A"]').get_by_role('button',name='申请单件恢复使用',exact=True).click()
    detail.get_by_label('单件现场质量依据与后续安排',exact=True).fill('已补充原实物、原UID、污渍改善观察')
    detail.get_by_role('button',name='提交单件恢复申请',exact=True).click()
    expect(detail).to_contain_text('待独立复核')
    releases=get(stock,sb+'/'+batch)['qualityReleases']
    pending=next(r for r in releases if r['status']=='REVIEW')
    post(manager,linen+'/quality/releases/'+pending['id']+'/approve',{'version':0,'note':'禁止绕过单件版本'},409)
    post(stock,sq+'/'+pending['id']+'/approve',{'version':0,'assetVersion':3,'note':'不可自审'},403)
    checks.append('Cancelled serial piece can be reapplied with full history; direct generic approval and storekeeper approval are rejected')

    enter(manager,store)
    manager.get_by_role('button',name='返洗与质量处置',exact=True).click()
    release=manager.locator('article.quality-release-card').filter(has_text='单件：QUALITY-A').filter(has_text='待独立复核')
    release.get_by_role('button',name='独立确认合格',exact=True).click()
    approve=manager.get_by_role('dialog',name='独立确认质量合格',exact=True)
    expect(approve).to_contain_text('单件 QUALITY-A')
    approve.get_by_label('独立现场核对与质量结论',exact=True).fill('另由店长逐件现场核对，原实物污渍已清理，确认可恢复使用')
    approve.screenshot(path=str(OUT/'114-linen-serial-quality-approve-mobile.png'))
    approve.get_by_role('button',name='确认独立复核合格',exact=True).click()
    expect(approve).not_to_be_visible()
    state=get(manager,sb+'/'+batch)
    assert state['assets'][0]['receipt_status']=='HELD' and state['assets'][0]['quality_release_id']==pending['id']
    assert state['held_quantity']==3 and state['accepted_quantity']==0
    assert get(manager,linen+'/batches/'+batch)['quality_recovered_quantity']==1
    assert get(manager,linen+'/quality')['lots'][0]['available_quantity']==0
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['MATCHED']==1
    checks.append('Independent manager approval from the quality page releases exactly one custody, retains original held totals and counts quality improvement once')

    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    expect(detail).to_contain_text('已独立复核合格并解除本次占用，原待处理验收保留')
    expect(detail).to_contain_text('已取消申请')
    assert stock.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    row=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['records'][0]
    new_batch=post(manager,sb,{'specId':spec,'batchReference':'QUALITY-NEXT-CYCLE','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'送洗交接员','untaggedQuantity':0,'untaggedConfirmed':False,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'恢复合格后新一轮实际送洗','assets':[{'assetId':asset,'version':row['asset_version'],'uid':row['uid'],'tagVersion':row['tag_version']}]})['id']
    assert get(manager,sb+'/'+new_batch)['assets'][0]['receipt_status']=='OUT'
    assert get(manager,sb+'/'+batch)['assets'][0]['quality_release_id']==pending['id']
    checks.append('Refreshing the mobile history shows cancellation and independent release; a fresh-version next cycle succeeds while original UID and held receipt remain unchanged')

    desktop=login(browser,'manager')
    enter(desktop,store)
    desktop.locator('article.linen-card').filter(has_text='QUALITY-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    old=desktop.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    expect(old).to_contain_text('复核合格 · 已解除占用')
    old.screenshot(path=str(OUT/'115-linen-serial-quality-history-desktop.png'))
    old.get_by_role('button',name='关闭',exact=True).click()
    post(stock,sb+'/'+new_batch+'/return',{'version':0,'returnReference':'QUALITY-SECOND-HELD','assets':[{'assetId':asset,'status':'HELD'}],'untaggedAccepted':0,'untaggedHeld':0,'untaggedConfirmed':False,'counterparty':'洗涤交回员','qualityNote':'新一轮单件仍需独立核对，不能沿用旧批准'})
    current=get(stock,sb+'/'+new_batch)
    post(stock,sq,{'batchId':new_batch,'assetId':asset,'assetVersion':current['assets'][0]['current_asset_version'],'note':'新一轮现场改善，重新申请独立复核'})
    desktop.get_by_role('button',name='刷新布草',exact=True).click()
    desktop.locator('article.linen-card').filter(has_text='QUALITY-NEXT-CYCLE').get_by_role('button',name='查看交接明细',exact=True).click()
    cycle=desktop.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    expect(cycle.get_by_text('后续质量改善 1 件；原验收记录不改写。',exact=True)).to_have_count(0)
    cycle.get_by_role('button',name='独立复核并解除占用',exact=True).click()
    cycle.get_by_label('单件现场质量依据与后续安排',exact=True).fill('另行核对新一轮原实物和改善依据，确认该轮合格')
    cycle.get_by_role('button',name='确认单件合格并解除占用',exact=True).click()
    expect(cycle).to_contain_text('复核合格 · 已解除占用')
    expect(cycle).to_contain_text('后续质量改善 1 件；原验收记录不改写。')
    assert get(manager,sb+'/'+batch)['assets'][0]['quality_release_id']==pending['id']
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['MATCHED']==1
    cycle.screenshot(path=str(OUT/'116-linen-serial-quality-inline-desktop.png'))
    checks.append('Next-cycle held item requires a new independent application; inline original-list approval releases that cycle and immediately refreshes the batch quality summary without changing the first decision')

    supervisor=login(browser,'supervisor')
    get(supervisor,sb+'/'+batch,403)
    assert all(not r.get('asset_id') for r in get(supervisor,linen+'/quality')['releases'])
    restricted=[e for e in get(supervisor,f'/properties/{store}/audit') if e['object_id']==pending['id']]
    assert restricted and all(e['details'].get('redacted') for e in restricted)
    get(manager,f'/properties/{original}/linen/serial-batches/'+batch,404)
    checks.append('Desktop preserves complete serial quality history; supervisor cannot access the serial list or identity through shared quality and audit views, and cross-store reads fail')

    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'仅撤销本验收新店临时岗位'})
    post(stock,sq,{'batchId':batch,'assetId':asset,'assetVersion':4,'note':'已撤权不可写'},403)
    assert get(manager,f'/properties/{store}/stock')==inventory
    assert not errors,errors
    checks.append('Revoked storekeeper cannot write; inventory stays unchanged and all browser pages have zero runtime errors')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local independent on-site serial quality recovery; original held receipt preserved, no hardware NFC, serial rewash, disposal or missing-piece release'}
    (OUT/'linen-serial-quality-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()

