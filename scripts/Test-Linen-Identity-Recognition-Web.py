"""Development-only historical accepted-untagged identity recognition acceptance."""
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
SAMPLE='历史身份补认 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
checks,errors=[],[]

def login(browser,name,mobile=False):
    page=browser.new_page(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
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

def enter(page,pid):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(pid)
    page.locator('nav').get_by_role('button',name='布草与洗涤',exact=True).click()
    expect(page.get_by_role('heading',name='布草与洗涤',exact=True)).to_be_visible()

def decision(page,record,button,title):
    page.locator('[data-identity-recognition="'+record+'"]').get_by_role('button',name=button,exact=True).click()
    dialog=page.get_by_role('dialog',name=title,exact=True)
    dialog.get_by_label('历史补认独立决定或撤回作废说明').fill('独立核对原凭单、实物标号和当时UID历史，仅记录该次历史身份')
    dialog.get_by_role('button',name='确认'+title,exact=True).click()
    expect(dialog).to_have_count(0)

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager',True)
    me=get(manager,'/auth/me')
    original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    stock_id=next(x['id'] for x in people if x['role_code']=='STOREKEEPER')
    engineer_id=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-IDENTITY-RECOGNITION-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'仅新空白开发店历史身份补认验收'})['id']
    grants=[(stock_id,'STOREKEEPER'),(engineer_id,'MANAGER'),(supervisor_id,'SUPERVISOR')]
    for person,role in grants:
        post(manager,f'/properties/{store}/administration/members/{person}',{'version':None,'role':role,'enabled':True,'note':'仅本新空白样例店临时岗位'})
    try:
        linen=f'/properties/{store}/linen'
        ab=f'/properties/{store}/linen-assets'
        base=linen+'/identity-recognitions'
        spec=post(manager,linen+'/specs',{'code':'RECOGNITION-SHEET','name':'历史补认样例床单','description':'原合格未标识份额保留，补认独立记录','note':'仅开发样例'})['id']
        asset=post(manager,ab,{'specId':spec,'assetCode':'RECOGNITION-A','note':'原收货前已经建档'})['id']
        second=post(manager,ab,{'specId':spec,'assetCode':'RECOGNITION-B','note':'另一原件不得借用份额'})['id']
        post(manager,ab+'/'+asset+'/bind',{'version':0,'uid':'04A1B2C3','note':'原收货前手工UID文本样例'})
        post(manager,ab+'/'+second+'/bind',{'version':0,'uid':'04D4E5F6','note':'另一原件的原UID'})
        batch=post(manager,linen+'/batches',{'specId':spec,'batchReference':'RECOGNITION-ORIGINAL','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'原送洗交接员','quantity':2,'expectedDate':datetime.now().strftime('%Y-%m-%d'),'note':'原数量交接保持未标识份额'})['id']
        stock=login(browser,'stock',True)
        post(stock,linen+'/batches/'+batch+'/return',{'version':0,'returnReference':'RECOGNITION-RECEIPT','acceptedQuantity':1,'heldQuantity':1,'counterparty':'原洗涤交回员','qualityNote':'一件合格未标识，一件质量待处理；原记录不改'})
        receipt=get(stock,base+'/receipts')['records'][0]['id']
        original_receipt=get(manager,linen+'/batches/'+batch)
        inventory=get(manager,f'/properties/{store}/stock')
        report=get(manager,'/reports/linen?propertyId='+store)['totals']
        post(manager,ab+'/'+asset+'/unbind',{'version':1,'active':False,'note':'收货后换卡，原历史保留'})
        post(manager,ab+'/'+asset+'/bind',{'version':2,'uid':'NEW-CARD-A','note':'收货后的当前UID'})
        preview=post(stock,base+'/preview',{'receiptId':receipt,'assetId':asset,'uid':'04A1B2C3'})
        def body():
            return {'receiptId':receipt,'assetId':asset,'uid':'04A1B2C3','assetVersion':preview['assetVersion'],'sourceSha256':preview['sourceSha256'],'reference':'RECOGNITION-'+uuid4().hex[:8],'documentEvidence':'原凭单合格未标识份额一件，与历史交接记录核对','identityEvidence':'核对原实物编号与原UID明确绑定历史','note':'仅历史身份关联，不改变原数量或当前状态'}
        enter(stock,store)
        stock.get_by_role('button',name='历史身份补认',exact=True).click()
        stock.wait_for_load_state('networkidle')
        expect(stock.get_by_role('heading',name='历史合格份额身份补认',exact=True)).to_be_visible()
        # Inspect the rendered page before acting; do not infer selectors from a loading DOM.
        assert '核对并申请历史补认' in stock.locator('button').all_text_contents()
        stock.get_by_role('button',name='核对并申请历史补认',exact=True).click()
        dialog=stock.get_by_role('dialog',name='核对原实收身份并申请补认',exact=True)
        dialog.get_by_label('检索补认资产编号',exact=True).fill('RECOGNITION-A')
        dialog.get_by_role('button',name='查询补认资产',exact=True).click()
        expect(dialog.get_by_label('选择实际核对的原件').locator('option')).to_have_count(2)
        dialog.get_by_label('选择实际核对的原件').select_option(asset)
        expect(dialog.get_by_label('选择实际核对的原件')).to_contain_text('NEWCARDA')
        dialog.get_by_label('原收货时的UID',exact=True).fill('04:A1:B2:C3')
        dialog.get_by_role('button',name='核对原收货与绑定历史',exact=True).click()
        expect(dialog.get_by_text('原件：RECOGNITION-A · 当时UID 04A1B2C3',exact=False)).to_be_visible()
        dialog.screenshot(path=str(OUT/'159-linen-identity-recognition-preview-mobile.png'))
        assert stock.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
        checks.append('Mobile asset search previews original receipt-time UID despite a later card change, with no horizontal overflow')
        dialog.get_by_label('历史补认凭单编号',exact=True).fill('RECOGNITION-WEB-FIRST')
        dialog.get_by_label('原实收凭单与未标识份额核对依据',exact=True).fill('原凭单合格未标识一件，逐一核对纸本记录')
        dialog.get_by_label('原实物及历史UID身份核对依据',exact=True).fill('原实物编号与收货前绑定历史核对，保留原UID')
        dialog.get_by_label('历史身份补认说明',exact=True).fill('历史身份待独立核对，不表示当前可用')
        dialog.get_by_role('button',name='提交历史身份待独立补认',exact=True).click()
        expect(dialog).to_have_count(0)
        first=get(stock,base)['records'][0]['id']
        expect(stock.locator('[data-identity-recognition="'+first+'"]').get_by_role('button',name='撤回历史补认',exact=True)).to_be_visible()
        post(stock,base,body(),409)
        post(stock,base+'/preview',{'receiptId':receipt,'assetId':second,'uid':'04D4E5F6'},409)
        assert get(stock,base+'/receipts')['records'][0]['available_quantity']==0
        checks.append('Request freezes source and written evidence; pending request reserves one original share and blocks duplicate or excess claims')
        decision(stock,first,'撤回历史补认','撤回历史身份补认')
        rejected=post(stock,base,body())['id']
        reviewer=login(browser,'engineer',True)
        enter(reviewer,store)
        reviewer.get_by_role('button',name='历史身份补认',exact=True).click()
        decision(reviewer,rejected,'驳回历史补认','驳回历史身份补认')
        approved=post(stock,base,body())['id']
        enter(manager,store)
        manager.get_by_role('button',name='历史身份补认',exact=True).click()
        card=manager.locator('[data-identity-recognition="'+approved+'"]')
        expect(card.get_by_role('button',name='独立批准历史补认',exact=True)).to_have_count(0)
        post(manager,base+'/'+approved+'/approve',{'version':0,'note':'原建档和绑定人不能自批'},409)
        checks.append('Cancellation and rejection release capacity with history retained; source creator and binder cannot approve')
        reviewer.get_by_role('button',name='刷新历史补认',exact=True).click()
        decision(reviewer,approved,'独立批准历史补认','独立批准历史身份补认')
        record=get(manager,base+'/'+approved)
        original_decision={k:record[k] for k in ['decided_by','decided_at','decision_note']}
        trace=get(manager,ab+'/'+asset+'/trace?category=RECOGNITION')
        assert trace['records'][0]['event_type']=='RECOGNITION_APPROVED'
        assert trace['records'][0]['uid']=='04A1B2C3'
        assert trace['asset']['current_uid']=='NEWCARDA'
        assert get(manager,linen+'/batches/'+batch)==original_receipt
        checks.append('Independent approval adds a historical trace event with original UID and leaves original batch and receipt intact')
        approved_card=reviewer.locator('[data-identity-recognition="'+approved+'"]')
        approved_card.get_by_role('button',name='查看补认原依据',exact=True).click()
        evidence=reviewer.get_by_role('dialog',name='历史补认原依据',exact=True)
        expect(evidence).to_contain_text('当时UID 04A1B2C3')
        evidence.screenshot(path=str(OUT/'160-linen-identity-recognition-evidence-mobile.png'))
        evidence.get_by_role('button',name='关闭',exact=True).click()
        decision(reviewer,approved,'独立作废历史补认','独立作废历史身份补认')
        voided=get(manager,base+'/'+approved)
        assert voided['status']=='VOID' and {k:voided[k] for k in original_decision}==original_decision
        assert get(stock,base+'/receipts')['records'][0]['available_quantity']==1
        trace=get(manager,ab+'/'+asset+'/trace?category=RECOGNITION')
        assert next(r for r in trace['records'] if r['event_type']=='RECOGNITION_APPROVED')['status']=='VOID_RECOGNITION'
        checks.append('Independent void keeps original approval and evidence, adds a separate void event and releases only the historical recognition share')
        stale=post(stock,base,body())['id']
        post(manager,ab+'/'+asset+'/state',{'version':3,'active':False,'note':'当前实物停用，不得由历史补认恢复'})
        reviewer.get_by_role('button',name='刷新历史补认',exact=True).click()
        expect(reviewer.locator('[data-identity-recognition="'+stale+'"]').get_by_role('button',name='独立批准历史补认',exact=True)).to_be_disabled()
        post(reviewer,base+'/'+stale+'/approve',{'version':0,'note':'版本变化必须阻断'},409)
        post(stock,base+'/'+stale+'/cancel',{'version':0,'note':'撤回后重新核对停用版本'})
        preview=post(stock,base+'/preview',{'receiptId':receipt,'assetId':asset,'uid':'04A1B2C3'})
        final=post(stock,base,body())['id']
        post(reviewer,base+'/'+final+'/approve',{'version':0,'note':'核对当前停用状态，仅补认历史身份'})
        assert get(manager,ab+'/'+asset+'/trace')['asset']['current_state']=='RETIRED'
        assert get(manager,f'/properties/{store}/stock')==inventory
        assert get(manager,'/reports/linen?propertyId='+store)['totals']==report
        checks.append('Changed asset version disables and rejects pending approval; fresh historical approval never restores a retired asset or changes stock and quality totals')
        desktop=login(browser,'engineer')
        enter(desktop,store)
        desktop.get_by_role('button',name='历史身份补认',exact=True).click()
        expect(desktop.locator('[data-identity-recognition]')).to_have_count(5)
        desktop.screenshot(path=str(OUT/'161-linen-identity-recognition-history-desktop.png'))
        enter(desktop,store)
        desktop.get_by_role('button',name='NFC单件资产',exact=True).click()
        row=desktop.locator('article').filter(has_text='RECOGNITION-A').first
        row.get_by_role('button',name='查看单件流转追溯',exact=True).click()
        trace_dialog=desktop.get_by_role('dialog',name='单件布草流转追溯',exact=True)
        trace_dialog.get_by_label('单件追溯记录类别',exact=True).select_option('RECOGNITION')
        expect(trace_dialog).to_contain_text('历史合格份额身份补认')
        expect(trace_dialog).to_contain_text('该次历史补认后来已作废')
        checks.append('Desktop retains five independent histories and asset trace filters historical recognition including later-void approvals')
        restricted=login(browser,'supervisor')
        enter(restricted,store)
        expect(restricted.get_by_role('button',name='历史身份补认',exact=True)).to_have_count(0)
        get(restricted,base,403)
        get(manager,f'/properties/{original}/linen/identity-recognitions/'+final,404)
        events=[r for r in get(restricted,f'/properties/{store}/audit') if r['action'].startswith('LINEN_RECOGNITION_')]
        assert events and all(r['details'].get('redacted') for r in events)
        assert not errors,errors
        checks.append('Supervisor and cross-store access are blocked, restricted audit details are redacted and browser page errors remain zero')
    finally:
        for person,role in grants:
            post(manager,f'/properties/{store}/administration/members/{person}',{'version':0,'role':role,'enabled':False,'note':'撤销本新样例店临时岗位'})
    get(stock,base,403)
    checks.append('Temporary roles are revoked only in the new labelled test store; revoked user can no longer read recognition history')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Original accepted untagged shares only; original receipt, current custody and quality counts unchanged; no hardware or document authenticity claim'}
    (OUT/'linen-identity-recognition-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
