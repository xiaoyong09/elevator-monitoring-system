"""Development-only legacy identity conflict review and frozen independent follow-up evidence."""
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
SAMPLE='身份冲突核对 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-IDENTITY-REVIEW-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'历史身份冲突核对，仅新增空白样例店'})['id']
    for person,role in [(stock_id,'STOREKEEPER'),(supervisor_id,'SUPERVISOR'),(engineer_id,'MANAGER')]:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本空白验收店临时岗位'})
    linen=f'/properties/{store}/linen'
    ab=f'/properties/{store}/linen-assets'
    sb=linen+'/serial-batches'
    base=linen+'/identity-reviews'
    spec=post(manager,linen+'/specs',{'code':'IDENTITY-SHEET','name':'身份冲突样例床单','description':'原数量分配与明确单件重叠','note':'仅开发样例'})['id']
    asset=post(manager,ab,{'specId':spec,'assetCode':'IDENTITY-A','note':'原明确单件'})['id']
    post(manager,ab+'/'+asset+'/bind',{'version':0,'uid':'04A1B2C3','note':'手工UID文本'})
    row=post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['records'][0]
    batch=post(manager,sb,{'specId':spec,'batchReference':'IDENTITY-ORIGINAL','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'实际交接员','untaggedQuantity':0,'untaggedConfirmed':False,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'原明确单件实际送出','assets':[{'assetId':asset,'version':row['asset_version'],'uid':row['uid'],'tagVersion':row['tag_version']}]})['id']
    stock=login(browser,'stock',True)
    lot=post(stock,sb+'/'+batch+'/return',{'version':0,'returnReference':'IDENTITY-HELD','assets':[{'assetId':asset,'status':'HELD'}],'untaggedAccepted':0,'untaggedHeld':0,'untaggedConfirmed':False,'counterparty':'洗涤交回员','qualityNote':'原件现场待处理，保持占用'})['returnId']
    allocation=str(uuid4())
    legacy_allocation(me['tenantId'],store,batch,lot,me['id'],allocation)
    inventory=get(manager,f'/properties/{store}/stock')
    original_batch=get(manager,sb+'/'+batch)
    enter(stock,store)
    stock.get_by_role('button',name='数量身份核对',exact=True).click()
    source=stock.locator('[data-identity-source="'+lot+'"]')
    expect(source).to_contain_text('数量份额余额 -1 件')
    source.get_by_role('button',name='查看冲突原依据',exact=True).click()
    origin=stock.get_by_role('dialog',name='数量身份冲突原依据',exact=True)
    expect(origin).to_contain_text('IDENTITY-A · 原UID 04A1B2C3')
    expect(origin).to_contain_text(allocation)
    origin.screenshot(path=str(OUT/'146-linen-identity-source-mobile.png'))
    checks.append('Mobile detects a negative historical quantity share and displays the exact original piece/UID and quantity allocation without assigning the allocation to that piece')

    def request_review(reference):
        if stock.get_by_role('dialog',name='数量身份冲突原依据',exact=True).count()==0:
            stock.locator('[data-identity-source="'+lot+'"]').get_by_role('button',name='查看冲突原依据',exact=True).click()
        dialog=stock.get_by_role('dialog',name='数量身份冲突原依据',exact=True)
        dialog.get_by_role('button',name='登记冲突核对申请',exact=True).click()
        for label,value in [('冲突核对凭单编号',reference),('实物身份与隔离核对依据','开发样例按原件与UID核对，单独隔离，不能确认原数量申请属于该件'),('原单据及数量核对依据','逐笔核对原数量申请与交接凭单，发现未标识份额不足'),('责任联系及后续跟进安排','库管联系原记录人补充原单据，独立店长确认安排；保持原占用'),('冲突核对申请说明','只确认核对证据与跟进，不改变原洗涤或库存数量')]:
            dialog.get_by_label(label,exact=True).fill(value)
        dialog.get_by_role('button',name='提交冲突待独立核对',exact=True).click()
        card=stock.locator('[data-identity-review]').filter(has_text=reference)
        expect(card).to_contain_text('待独立核对')
        return card

    def decide(page,reference,action,button,note):
        page.locator('[data-identity-review]').filter(has_text=reference).get_by_role('button',name=action,exact=True).click()
        page.get_by_role('dialog').get_by_label('独立核对或撤回作废说明',exact=True).fill(note)
        page.get_by_role('button',name=button,exact=True).click()

    cancelled=request_review('IDENTITY-CANCEL')
    expect(cancelled.get_by_role('button',name='独立确认跟进安排',exact=True)).to_have_count(0)
    decide(stock,'IDENTITY-CANCEL','撤回冲突核对','确认撤回冲突核对','补充现场凭单后重新申请')
    expect(cancelled).to_contain_text('申请已撤回')
    rejected=request_review('IDENTITY-REJECT')
    enter(manager,store)
    manager.get_by_role('button',name='数量身份核对',exact=True).click()
    expect(manager.locator('[data-identity-review]').filter(has_text='IDENTITY-REJECT').get_by_role('button',name='独立确认跟进安排',exact=True)).to_have_count(0)
    checks.append('Applicant cannot self-approve and original quantity recorder has no approval control; withdrawal retains its separate evidence and permits reapplication')

    reviewer=login(browser,'engineer',True)
    enter(reviewer,store)
    reviewer.get_by_role('button',name='数量身份核对',exact=True).click()
    decide(reviewer,'IDENTITY-REJECT','退回冲突核对','确认退回冲突核对','独立核对后要求补充现场证据，原件仍隔离')
    expect(reviewer.locator('[data-identity-review]').filter(has_text='IDENTITY-REJECT')).to_contain_text('核对已退回')
    stock.get_by_role('button',name='刷新身份核对',exact=True).click()
    approved=request_review('IDENTITY-APPROVE')
    reviewer.get_by_role('button',name='刷新身份核对',exact=True).click()
    decide(reviewer,'IDENTITY-APPROVE','独立确认跟进安排','确认独立确认冲突跟进安排','独立核对原件及原单据，确认联系原记录人跟进，保持全部阻断')
    card=reviewer.locator('[data-identity-review]').filter(has_text='IDENTITY-APPROVE')
    expect(card).to_contain_text('已确认跟进安排')
    expect(card).to_contain_text('当前冲突仍在，原阻断保留')
    card.screenshot(path=str(OUT/'147-linen-identity-approve-mobile.png'))
    post(manager,linen+'/serial-quality',{'batchId':batch,'assetId':asset,'assetVersion':3,'note':'批准冲突核对不能绕过占用'},409)
    assert get(manager,sb+'/'+batch)['assets']==original_batch['assets']
    assert get(manager,f'/properties/{store}/stock')==inventory
    checks.append('Independent reviewer can reject or confirm the arrangement; approval preserves the conflict, original piece custody/receipts and stock, and cannot unblock recovery')

    card.get_by_role('button',name='查看冻结核对依据',exact=True).click()
    frozen=reviewer.get_by_role('dialog',name='冻结身份核对依据',exact=True)
    expect(frozen).to_contain_text(allocation)
    expect(frozen).to_contain_text('来源状态：待复核')
    frozen.screenshot(path=str(OUT/'148-linen-identity-frozen-mobile.png'))
    assert reviewer.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    frozen.get_by_role('button',name='关闭',exact=True).click()
    decide(reviewer,'IDENTITY-APPROVE','独立作废核对','确认独立作废冲突核对','重新联系原记录人核对，作废本次跟进结论，冻结证据保留')
    expect(reviewer.locator('[data-identity-review]').filter(has_text='IDENTITY-APPROVE')).to_contain_text('核对已作废')
    checks.append('Frozen evidence preserves original source UID, quantities and records; independent void retains the approval history and mobile layout has no horizontal overflow')

    stock.get_by_role('button',name='刷新身份核对',exact=True).click()
    pending=request_review('IDENTITY-SOURCE-CHANGED')
    post(manager,linen+'/quality/releases/'+allocation+'/cancel',{'version':0,'note':'原记录人核对后取消尚未生效的历史数量申请'})
    reviewer.get_by_role('button',name='刷新身份核对',exact=True).click()
    stale=reviewer.locator('[data-identity-review]').filter(has_text='IDENTITY-SOURCE-CHANGED')
    expect(stale).to_contain_text('原来源已变化，旧核对不能沿用')
    expect(stale).to_contain_text('当前已无该份额冲突')
    expect(stale.get_by_role('button',name='独立确认跟进安排',exact=True)).to_be_disabled()
    record=next(r for r in get(reviewer,base)['records'] if r['reference']=='IDENTITY-SOURCE-CHANGED')
    post(reviewer,base+'/'+record['id']+'/approve',{'version':0,'note':'旧清单不得批准'},409)
    stale.get_by_role('button',name='查看冻结核对依据',exact=True).click()
    frozen=reviewer.get_by_role('dialog',name='冻结身份核对依据',exact=True)
    expect(frozen).to_contain_text('以下为当次保存的原依据')
    expect(frozen).to_contain_text('来源状态：待复核')
    frozen.get_by_role('button',name='关闭',exact=True).click()
    stale.screenshot(path=str(OUT/'149-linen-identity-stale-mobile.png'))
    checks.append('Original allocation cancellation makes pending evidence stale, removes the live conflict, disables approval and preserves the frozen pre-change source')

    desktop=login(browser,'engineer')
    enter(desktop,store)
    desktop.get_by_role('button',name='数量身份核对',exact=True).click()
    expect(desktop.locator('[data-identity-review]')).to_have_count(4)
    expect(desktop.get_by_text('当前未发现数量份额与单件重叠的来源。',exact=True)).to_be_visible()
    desktop.screenshot(path=str(OUT/'150-linen-identity-history-desktop.png'))
    decide(desktop,'IDENTITY-SOURCE-CHANGED','退回冲突核对','确认退回冲突核对','原来源已变化，退回旧核对并保留记录')
    checks.append('Desktop keeps cancellation, rejection, approved/void and changed-source histories distinct, while the live conflict list reflects the corrected original pending source')

    supervisor=login(browser,'supervisor')
    enter(supervisor,store)
    expect(supervisor.get_by_role('button',name='数量身份核对',exact=True)).to_have_count(0)
    get(supervisor,base,403)
    get(manager,f'/properties/{original}/linen/identity-reviews/'+record['id'],404)
    ids={r['id'] for r in get(manager,base)['records']}
    events=[a for a in get(supervisor,f'/properties/{store}/audit') if a['object_id'] in ids]
    assert events and all(a['details'].get('redacted') for a in events)
    assert get(manager,f'/properties/{store}/stock')==inventory
    checks.append('Supervisor sees no identity-review entry or restricted details; cross-store lookup is blocked and related audit evidence is redacted')

    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'只撤销本验收新店临时岗位'})
    with stock.expect_response(lambda r:'/identity-reviews' in r.url) as revoked:
        stock.get_by_role('button',name='刷新身份核对',exact=True).click()
    assert revoked.value.status==403
    expect(stock.get_by_label('当前门店',exact=True).locator('option[value="'+store+'"]')).to_have_count(0)
    post(manager,f'/properties/{store}/administration/members/{engineer_id}',{'version':0,'role':'MANAGER','enabled':False,'note':'只撤销本验收新店临时复核岗位'})
    assert not errors,errors
    checks.append('Revoked writer refresh returns 403 and removes inaccessible store data; temporary reviewer membership is removed and page errors stay zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Development-only legacy conflict fixture; independent evidence/follow-up review never releases custody or assigns quantity facts to an asset'}
    (OUT/'linen-identity-review-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()

