"""Development-only approved quantity quality reversal with independent source review."""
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
SAMPLE='数量质量冲回 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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

# Development-only fixture: recreate a pre-guard quantity allocation in a new labelled store.
# PostgreSQL DDL is transactional; the guard is enabled again before commit.
def legacy_allocation(tenant,store,batch,lot,actor,allocation):
    import os
    import subprocess
    cfg=CFG
    env=dict(os.environ,PGPASSWORD=cfg['databasePassword'],PGCLIENTENCODING='UTF8')
    ids=[str(uuid4()) for _ in range(2)]
    sql=f"""BEGIN;
ALTER TABLE linen_quality_releases DISABLE TRIGGER linen_quality_release_pool;
INSERT INTO linen_quality_releases(id,tenant_id,property_id,batch_id,lot_id,quantity,note,requested_by)
VALUES('{allocation}','{tenant}','{store}','{batch}','{lot}',1,'Legacy quantity identity fixture - new labelled development store only','{actor}');
INSERT INTO audit_events(id,tenant_id,property_id,actor_id,object_id,action,details)
VALUES('{ids[0]}','{tenant}','{store}','{actor}','{allocation}','LINEN_QUALITY_RELEASE_REQUESTED',jsonb_build_object('batchId','{batch}','lotId','{lot}','quantity',1,'note','Legacy quantity identity fixture'));
INSERT INTO outbox(id,tenant_id,property_id,object_id,event_type,payload)
VALUES('{ids[1]}','{tenant}','{store}','{allocation}','LINEN_QUALITY_RELEASE_REQUESTED',jsonb_build_object('batchId','{batch}','lotId','{lot}','quantity',1,'note','Legacy quantity identity fixture'));
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE linen_quality_releases ENABLE TRIGGER linen_quality_release_pool;
COMMIT;
"""
    # All interpolated values above are server-issued UUIDs or fresh UUIDs, never user text.
    result=subprocess.run(['C:/Program Files/PostgreSQL/18/bin/psql.exe','-w','-h','127.0.0.1','-p',str(cfg['databasePort']),'-U',cfg['databaseUser'],'-d','hotel_ops','-v','ON_ERROR_STOP=1'],input=sql,text=True,capture_output=True,encoding='utf-8',env=env)
    assert result.returncode==0,result.stderr

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager',True)
    me=get(manager,'/auth/me')
    original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    stock_id=next(x['id'] for x in people if x['role_code']=='STOREKEEPER')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    engineer_id=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-QUALITY-REVERSAL-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'历史数量质量整笔冲回，仅新空白开发店'})['id']
    for person,role in [(stock_id,'STOREKEEPER'),(supervisor_id,'MANAGER'),(engineer_id,'MANAGER'),(cleaner_id,'SUPERVISOR')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本空白样例店临时岗位'})
    linen=f'/properties/{store}/linen'
    ab=f'/properties/{store}/linen-assets'
    sb=linen+'/serial-batches'
    base=linen+'/quality-reversals'
    spec=post(manager,linen+'/specs',{'code':'REVERSAL-SHEET','name':'受控冲回样例床单','description':'数量原批准与后续冲回各自保留','note':'仅开发样例'})['id']
    asset=post(manager,ab,{'specId':spec,'assetCode':'REVERSAL-A','note':'原明确单件'})['id']
    post(manager,ab+'/'+asset+'/bind',{'version':0,'uid':'04A1B2C3','note':'手工UID文本样例'})
    row=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['records'][0]
    batch=post(manager,sb,{'specId':spec,'batchReference':'REVERSAL-ORIGINAL','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'实际交接员','untaggedQuantity':0,'untaggedConfirmed':False,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'原单件实际送出，原验收保留','assets':[{'assetId':asset,'version':row['asset_version'],'uid':row['uid'],'tagVersion':row['tag_version']}]})['id']
    stock=login(browser,'stock',True)
    lot=post(stock,sb+'/'+batch+'/return',{'version':0,'returnReference':'REVERSAL-HELD','assets':[{'assetId':asset,'status':'HELD'}],'untaggedAccepted':0,'untaggedHeld':0,'untaggedConfirmed':False,'counterparty':'洗涤交回员','qualityNote':'原件质量待处理，仍隔离'})['returnId']
    allocation=str(uuid4())
    legacy_allocation(me['tenantId'],store,batch,lot,me['id'],allocation)
    approver=login(browser,'engineer')
    post(approver,linen+'/quality/releases/'+allocation+'/approve',{'version':0,'note':'历史数量原独立批准，原件身份后来核对发现份额冲突'})
    reviewer=login(browser,'supervisor',True)
    source=get(stock,linen+'/identity-reviews/sources/'+lot)
    identity=post(stock,linen+'/identity-reviews',{'lotId':lot,'sourceSha256':source['sourceSha256'],'outcome':'SOURCE_CORRECTION_REQUIRED','reference':'REVERSAL-IDENTITY','physicalEvidence':'原件仍待处理，按UID独立隔离','documentEvidence':'原数量批准重复占用了明确单件份额','followUp':'先整笔冲回错误数量记录，再按现场实物另行独立核对','note':'仅开发原单据纠错安排'})['id']
    post(reviewer,linen+'/identity-reviews/'+identity+'/approve',{'version':0,'note':'独立确认原单据需纠错，不能据此恢复单件'})
    inventory=get(manager,f'/properties/{store}/stock')
    original_piece=get(manager,sb+'/'+batch)['assets']
    today=datetime.now().strftime('%Y-%m-%d')
    snap=post(manager,'/reports/linen/snapshots',{'anchorPropertyId':store,'propertyId':store,'start':today,'end':today,'note':SAMPLE+' 冲回前原快照'})['id']
    before_bytes=post(manager,'/reports/linen/snapshots/'+snap+'/download?format=json',{})
    assert before_bytes['batches'][0]['quality_recovered_quantity']==1
    enter(stock,store)
    stock.get_by_role('button',name='数量质量冲回',exact=True).click()
    candidate=stock.locator('[data-reversal-candidate="'+allocation+'"]')
    expect(candidate).to_contain_text('原批准 1 件')
    expect(candidate).to_contain_text('REVERSAL-IDENTITY')
    candidate.get_by_role('button',name='查看原纠错核对',exact=True).click()
    evidence=stock.get_by_role('dialog',name='原独立纠错核对',exact=True)
    expect(evidence).to_contain_text('原数量批准重复占用了明确单件份额')
    evidence.get_by_role('button',name='关闭',exact=True).click()
    stock.screenshot(path=str(OUT/'155-linen-quality-reversal-candidate-mobile.png'))
    checks.append('Mobile reversal candidates show only original approved quantity records with a current independently approved correction arrangement and exact original identity reference')

    def request_reversal(reference):
        stock.locator('[data-reversal-candidate="'+allocation+'"]').get_by_role('button',name='申请整笔冲回',exact=True).click()
        dialog=stock.get_by_role('dialog',name='申请数量质量整笔冲回',exact=True)
        for label,value in [('整笔冲回凭单编号',reference),('原质量记录错误与整笔冲回原因','原数量质量批准误占明确单件份额，经核对申请整笔冲回'),('整笔冲回原凭单核对依据','对照原批准与独立身份纠错记录，原件现场仍待处理'),('冲回后隔离及重新办理安排','保留原单件占用，另外申请现场质量复核，不自动恢复')]:
            dialog.get_by_label(label,exact=True).fill(value)
        dialog.get_by_role('button',name='提交整笔冲回待审批',exact=True).click()
        card=stock.locator('[data-quality-reversal]').filter(has_text=reference)
        expect(card).to_contain_text('冲回待独立审批')
        return card

    def decide(page,reference,action,title,button):
        page.locator('[data-quality-reversal]').filter(has_text=reference).get_by_role('button',name=action,exact=True).click()
        modal=page.get_by_role('dialog',name=title,exact=True)
        modal.get_by_label('整笔冲回独立决定或撤回说明',exact=True).fill('独立核对原审批及纠错凭单，按原申请决定；原件仍须单独核对')
        modal.get_by_role('button',name=button,exact=True).click()

    cancelled=request_reversal('REVERSAL-CANCEL')
    expect(cancelled.get_by_role('button',name='独立批准整笔冲回',exact=True)).to_have_count(0)
    assert get(manager,linen+'/batches/'+batch)['quality_recovered_quantity']==1
    decide(stock,'REVERSAL-CANCEL','撤回整笔冲回','撤回数量质量整笔冲回','确认撤回数量质量整笔冲回')
    expect(cancelled).to_contain_text('冲回已撤回')
    rejected=request_reversal('REVERSAL-REJECT')
    enter(reviewer,store)
    reviewer.get_by_role('button',name='数量质量冲回',exact=True).click()
    decide(reviewer,'REVERSAL-REJECT','驳回整笔冲回','驳回数量质量整笔冲回','确认驳回数量质量整笔冲回')
    expect(reviewer.locator('[data-quality-reversal]').filter(has_text='REVERSAL-REJECT')).to_contain_text('冲回已驳回')
    stock.get_by_role('button',name='刷新受控冲回',exact=True).click()
    checks.append('Pending reversal leaves the original amount effective; applicant cannot approve, and cancellation/rejection retain separate history and permit corrected reapplication')

    pending=request_reversal('REVERSAL-FINAL')
    enter(manager,store)
    manager.get_by_role('button',name='数量质量冲回',exact=True).click()
    expect(manager.locator('[data-quality-reversal]').filter(has_text='REVERSAL-FINAL').get_by_role('button',name='独立批准整笔冲回',exact=True)).to_have_count(0)
    enter(approver,store)
    approver.get_by_role('button',name='数量质量冲回',exact=True).click()
    expect(approver.locator('[data-quality-reversal]').filter(has_text='REVERSAL-FINAL').get_by_role('button',name='独立批准整笔冲回',exact=True)).to_have_count(0)
    reviewer.get_by_role('button',name='刷新受控冲回',exact=True).click()
    final=reviewer.locator('[data-quality-reversal]').filter(has_text='REVERSAL-FINAL')
    final.get_by_role('button',name='独立批准整笔冲回',exact=True).click()
    dialog=reviewer.get_by_role('dialog',name='独立批准数量质量整笔冲回',exact=True)
    dialog.get_by_label('整笔冲回独立决定或撤回说明',exact=True).fill('独立复核原记录和整笔纠错证据，确认停止其有效量；原审批与实物占用保留')
    dialog.screenshot(path=str(OUT/'156-linen-quality-reversal-decision-mobile.png'))
    dialog.get_by_role('button',name='确认独立批准数量质量整笔冲回',exact=True).click()
    expect(final).to_contain_text('已独立批准整笔冲回')
    expect(final.get_by_role('button',name='撤回整笔冲回',exact=True)).to_have_count(0)
    original_quality=get(manager,linen+'/quality')
    record=next(r for r in original_quality['releases'] if r['id']==allocation)
    assert record['status']=='REVERSED' and record['quantity']==1 and record['effective_quantity']==0 and record['decided_by']==get(approver,'/auth/me')['id']
    assert get(manager,linen+'/identity-reviews/'+identity)['source_current'] is False
    assert get(manager,linen+'/identity-reviews/sources')['records']==[]
    assert get(manager,sb+'/'+batch)['assets']==original_piece
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['IN_CUSTODY']==1
    checks.append('Original requester/approver cannot approve; independent approval atomically marks only the original quantity record reversed, frees its share and leaves the exact asset held')

    reports=get(manager,'/reports/linen?propertyId='+store+'&start='+today+'&end='+today)
    assert reports['totals']['quality_recovered_quantity']==0 and reports['totals']['unresolved_quality_quantity']==1
    assert get(manager,linen+'/batches/'+batch)['quality_recovered_quantity']==0
    after_old=post(manager,'/reports/linen/snapshots/'+snap+'/download?format=json',{})
    assert after_old==before_bytes
    new_snap=post(manager,'/reports/linen/snapshots',{'anchorPropertyId':store,'propertyId':store,'start':today,'end':today,'note':SAMPLE+' 冲回后新快照'})['id']
    new_payload=post(manager,'/reports/linen/snapshots/'+new_snap+'/download?format=json',{})
    assert new_payload['batches'][0]['quality_recovered_quantity']==0
    assert new_payload['sources'][batch]['qualityReleases'][0]['status']=='REVERSED'
    assert new_payload['sources'][batch]['qualityReleases'][0]['reversed_by_correction_id']==record['reversed_by_correction_id']
    checks.append('Current batch/report and new snapshot exclude the reversed improvement; old saved snapshot bytes and original receipt totals remain unchanged')

    final.get_by_role('button',name='查看冲回原依据',exact=True).click()
    history=reviewer.get_by_role('dialog',name='整笔冲回原依据',exact=True)
    expect(history).to_contain_text('原批准件数：1')
    expect(history).to_contain_text('原批准账号：'+get(approver,'/auth/me')['id'])
    history.screenshot(path=str(OUT/'157-linen-quality-reversal-original-mobile.png'))
    assert reviewer.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    history.get_by_role('button',name='关闭',exact=True).click()
    stock.get_by_role('button',name='刷新受控冲回',exact=True).click()
    expect(stock.locator('[data-reversal-candidate]')).to_have_count(0)
    corrections=get(manager,base)['records']
    approved=next(r for r in corrections if r['status']=='APPROVED')
    post(stock,base,{'releaseId':allocation,'identityReviewId':identity,'sourceSha256':source['sourceSha256'],'reference':'DOUBLE-REVERSAL','reason':'重复冲回','documentEvidence':'原件','followUp':'不可重复'},409)
    post(stock,base+'/'+approved['id']+'/cancel',{'version':1,'note':'已批准不能撤回'},409)
    checks.append('Frozen original approval, quantity and actor stay readable; executed correction cannot be cancelled or repeated, and mobile history fits the viewport')

    serial_request=post(stock,linen+'/serial-quality',{'batchId':batch,'assetId':asset,'assetVersion':3,'note':'冲回后另行现场核对原单件质量，申请独立复核'})['id']
    post(reviewer,linen+'/serial-quality/'+serial_request+'/approve',{'version':0,'assetVersion':3,'note':'独立核对实际原件和现场改善，另行解除单件占用'})
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['MATCHED']==1
    assert get(manager,linen+'/batches/'+batch)['quality_recovered_quantity']==1
    assert next(r for r in get(manager,linen+'/quality')['releases'] if r['id']==allocation)['status']=='REVERSED'
    assert get(manager,f'/properties/{store}/stock')==inventory
    checks.append('Asset restoration occurs only through a new independent serial-quality review; it creates its own improvement without reviving the reversed original or changing stock')

    desktop=login(browser,'supervisor')
    enter(desktop,store)
    desktop.get_by_role('button',name='数量质量冲回',exact=True).click()
    expect(desktop.locator('[data-quality-reversal]')).to_have_count(3)
    desktop.screenshot(path=str(OUT/'158-linen-quality-reversal-history-desktop.png'))
    desktop.get_by_role('button',name='返洗与质量处置',exact=True).click()
    expect(desktop.locator('article.quality-release-card').filter(has_text='原批准保留')).to_have_count(1)
    checks.append('Desktop keeps cancelled, rejected and approved correction histories and distinguishes the reversed original from a subsequent real serial recovery')

    restricted=login(browser,'cleaner')
    enter(restricted,store)
    expect(restricted.get_by_role('button',name='数量质量冲回',exact=True)).to_have_count(0)
    get(restricted,base,403)
    get(manager,f'/properties/{original}/linen/quality-reversals/'+approved['id'],404)
    events=[a for a in get(restricted,f'/properties/{store}/audit') if a['action'].startswith('LINEN_QUALITY_REVERSAL_') or a['action']=='LINEN_QUALITY_RELEASE_REVERSED']
    assert events and all(a['details'].get('redacted') for a in events)
    for person,role in [(stock_id,'STOREKEEPER'),(supervisor_id,'MANAGER'),(engineer_id,'MANAGER'),(cleaner_id,'SUPERVISOR')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':0,'role':role,'enabled':False,'note':'仅撤销本新样例店临时岗位'})
    get(stock,base,403)
    assert not errors,errors
    checks.append('Supervisor, cross-store and revoked access are blocked; correction and original-reversal audit details are redacted and all page errors are zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Only whole approved quantity-quality reversals linked to current correction reviews; no original receipt rewrite, automatic identity claim, physical disposal reversal or financial posting'}
    (OUT/'linen-quality-reversal-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()

