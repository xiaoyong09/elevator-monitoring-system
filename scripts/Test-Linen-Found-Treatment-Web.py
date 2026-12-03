"""Found isolated linen treatment, independent restoration and permanent disposal through mobile UI."""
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
SAMPLE='找回处理 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-FOUND-TREAT-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'找回实物独立验收，仅新空白店'})['id']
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
    original_summary=get(manager,linen+'/batches/'+batch)
    ft=linen+'/found-treatments'
    enter(stock,store)
    stock.locator('article.linen-card').filter(has_text='FOUND-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    detail=stock.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    # Inspect the rendered treatment section before exercising the new controls.
    expect(detail.get_by_role('heading',name='找回不合格实物返洗与报损',exact=True)).to_be_visible()
    expect(detail.locator('[data-found-treatment-source]')).to_have_count(0)
    request_acceptance(detail,'FOUND-A','TREAT-A-ISOLATE','ISOLATE')
    request_acceptance(detail,'FOUND-B','TREAT-B-ISOLATE','ISOLATE')
    enter(manager,store)
    manager.locator('article.linen-card').filter(has_text='FOUND-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    review=manager.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    for code in ['A','B']:
        approve_acceptance(review,'TREAT-'+code+'-ISOLATE','独立确认原件质量不合格，继续隔离跟进')
    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    expect(detail.locator('[data-found-treatment-source]')).to_have_count(2)
    checks.append('Mobile treatment controls require independent approved continued isolation for original-dispatch and rewash-found assets')

    def send_rewash(code,reference):
        detail.locator('[data-found-treatment-source="'+code+'"]').get_by_role('button',name='登记找回单件实际返洗',exact=True).click()
        for label,value in [('找回返洗交接编号',reference),('找回返洗洗涤方','找回原件返洗方'),('找回返洗联系安排','线下联系'),('找回返洗对方交接人','实际返洗交接员'),('找回返洗收费约定','原件整改免费，文本不生成账单'),('找回实物处理说明','按原UID核对后实际交出1件，原未收保留')]:
            detail.get_by_label(label,exact=True).fill(value)
        detail.get_by_role('button',name='确认找回单件已实际返洗',exact=True).click()
        card=detail.locator('[data-found-rewash]').filter(has_text=reference)
        expect(card).to_contain_text('找回返洗在途')
        return card

    def return_rewash(card,status,reference):
        card.get_by_role('button',name='登记找回返洗实收',exact=True).click()
        detail.get_by_label('找回返洗本轮质量结果',exact=True).select_option(status)
        detail.get_by_label('找回返洗收回凭单编号',exact=True).fill(reference)
        detail.get_by_label('找回返洗实际交回人',exact=True).fill('洗涤方交回员')
        detail.get_by_label('找回实物处理说明',exact=True).fill('实际收回并按原件观察质量，仍隔离待独立验收')
        detail.get_by_role('button',name='确认找回返洗实收并隔离',exact=True).click()
        expect(card).to_contain_text('找回返洗已收回')

    first=send_rewash('FOUND-A','FOUND-TREAT-A-RW-1')
    expect(detail.locator('[data-found-candidate="FOUND-A"]')).to_have_count(0)
    expect(detail.locator('[data-found-treatment-source="FOUND-A"]')).to_have_count(0)
    summary=get(stock,linen+'/batches/'+batch)
    assert summary['found_rewash_outstanding_quantity']==1 and summary['in_rewash_quantity']==1
    detail.screenshot(path=str(OUT/'137-linen-found-treatment-rewash-mobile.png'))
    checks.append('Actual found rewash fixes original UID, counterparty and fee text; outstanding physical treatment blocks restoration and disposal allocation')

    return_rewash(first,'HELD','FOUND-TREAT-A-RETURN-1')
    expect(first).to_contain_text('仍质量待处理')
    assert post(stock,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['RETIRED']==1
    expect(detail.locator('[data-found-treatment-source="FOUND-A"]')).to_be_visible()
    second=send_rewash('FOUND-A','FOUND-TREAT-A-RW-2')
    return_rewash(second,'ACCEPTED','FOUND-TREAT-A-RETURN-2')
    expect(second).to_contain_text('现场合格')
    assert post(stock,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['RETIRED']==1
    detail.screenshot(path=str(OUT/'138-linen-found-treatment-return-mobile.png'))
    checks.append('Held receipt permits another physical rewash; accepted second receipt still leaves the asset isolated with both original round histories intact')

    request_acceptance(detail,'FOUND-A','TREAT-A-RESTORE','RESTORE')
    expect(detail.locator('[data-found-treatment-source="FOUND-A"]')).to_have_count(0)
    review.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    approve_acceptance(review,'TREAT-A-RESTORE','独立检查原件与最新返洗实收证据，确认恢复')
    assert post(manager,ab+'/scan-preview',{'uids':['04A1B2C3']})['counts']['MATCHED']==1
    checks.append('Accepted rewash requires a separate independent found acceptance before restoration; pending acceptance excludes further physical allocation')

    def request_disposal(note):
        detail.locator('[data-found-treatment-source="FOUND-B"]').get_by_role('button',name='申请找回单件报损',exact=True).click()
        detail.get_by_label('找回报损原因',exact=True).select_option('PERSISTENT_DEFECT')
        detail.get_by_label('找回报损拟处置方式',exact=True).select_option('RECYCLE')
        detail.get_by_label('找回实物处理说明',exact=True).fill(note)
        detail.get_by_role('button',name='提交找回报损待审批',exact=True).click()
        card=detail.locator('[data-found-disposal]').filter(has_text=note)
        expect(card).to_be_visible()
        return card

    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    cancelled=request_disposal('找回B报损撤回样例')
    expect(cancelled.get_by_role('button',name='独立批准找回报损',exact=True)).to_have_count(0)
    expect(detail.locator('[data-found-candidate="FOUND-B"]')).to_have_count(0)
    cancelled.get_by_role('button',name='撤回找回报损',exact=True).click()
    detail.get_by_label('找回实物处理说明',exact=True).fill('补充实物凭证后再申请')
    detail.get_by_role('button',name='确认撤回找回报损',exact=True).click()
    expect(cancelled).to_contain_text('已撤回')
    rejected=request_disposal('找回B报损驳回样例')
    review.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    review.locator('[data-found-disposal]').filter(has_text='找回B报损驳回样例').get_by_role('button',name='驳回找回报损',exact=True).click()
    review.get_by_label('找回实物处理说明',exact=True).fill('独立检查凭据不足，继续隔离补充说明')
    review.get_by_role('button',name='确认驳回找回报损',exact=True).click()
    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    expect(rejected).to_contain_text('已驳回')
    checks.append('Mobile disposal applicant cannot self-approve; cancellation and independent rejection retain distinct history and keep the asset isolated for reapplication')

    final=request_disposal('找回B实物永久处置样例')
    review.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    approved=review.locator('[data-found-disposal]').filter(has_text='找回B实物永久处置样例')
    approved.get_by_role('button',name='独立批准找回报损',exact=True).click()
    review.get_by_label('找回实物处理说明',exact=True).fill('独立核对原件持续缺陷，同意回收，等待实际处置凭证')
    review.get_by_role('button',name='确认找回报损批准待处置',exact=True).click()
    expect(approved).to_contain_text('已批待实际处置')
    expect(approved.get_by_role('button',name='登记找回实物实际处置',exact=True)).to_have_count(0)
    assert get(manager,linen+'/batches/'+batch)['found_disposed_quantity']==0
    assert post(manager,ab+'/scan-preview',{'uids':['04D4E5F6']})['counts']['RETIRED']==1
    checks.append('Independent approval records pending disposal without counting physical disposal; approver has no execution control and isolation continues')

    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    final.get_by_role('button',name='登记找回实物实际处置',exact=True).click()
    for label,value in [('找回实物处置凭单编号','FOUND-TREAT-B-DISPOSE'),('找回实物现场见证或接收人','实物回收接收员'),('找回实物处置凭证依据','本次回收凭单及现场见证记录，仅开发样例'),('找回实物处理说明','实际交付回收，原UID永久停用，不改原洗涤事实')]:
        detail.get_by_label(label,exact=True).fill(value)
    detail.screenshot(path=str(OUT/'139-linen-found-treatment-dispose-mobile.png'))
    detail.get_by_role('button',name='确认找回实物已实际处置',exact=True).click()
    expect(final).to_contain_text('找回实物已实际处置并永久停用')
    expect(detail.locator('[data-found-candidate="FOUND-B"]')).to_have_count(0)
    expect(detail.locator('[data-found-treatment-source="FOUND-B"]')).to_have_count(0)
    current=get(manager,sb+'/'+batch)
    disposed=next(d for d in current['foundDisposals'] if d['status']=='DISPOSED')
    current_asset=next(a for a in get(manager,ab)['records'] if a['id']==assets[1])
    post(manager,ab+'/'+assets[1]+'/state',{'version':current_asset['version'],'active':True,'note':'终态不能恢复'},409)
    post(manager,ab+'/'+assets[1]+'/unbind',{'version':current_asset['version'],'active':False,'note':'终态不能改绑'},409)
    checks.append('Another authorized person records actual date, unique voucher, witness and evidence; permanent disposal removes restoration/allocation controls and rejects direct asset bypass')

    summary=get(manager,linen+'/batches/'+batch)
    assert summary['found_disposed_quantity']==1 and summary['found_restored_serial_quantity']==1 and summary['found_rewash_outstanding_quantity']==0
    for key in ['sent_quantity','accepted_quantity','held_quantity','outstanding_quantity','in_rewash_quantity','quality_recovered_quantity','disposed_quantity']:
        assert summary[key]==original_summary[key],(key,summary[key],original_summary[key])
    assert [a['receipt_status'] for a in current['assets']]==[a['receipt_status'] for a in originals['assets']]
    assert get(manager,linen+'/serial-rewashes/'+rw)['assets'][0]['receipt_status']=='OUT'
    assert all(q['status']=='FOUND' for q in current['shortages'])
    assert get(manager,f'/properties/{store}/stock')==inventory
    checks.append('Found disposal/restoration totals remain separate; original dispatch OUT, held receipt, original rewash OUT, missing/found cases and consumable stock are unchanged')

    detail.get_by_role('button',name='关闭',exact=True).click()
    stock.get_by_role('button',name='NFC单件资产',exact=True).click()
    card=stock.locator('article.linen-card[data-asset-id="'+assets[1]+'"]')
    expect(card).to_contain_text('已实际处置')
    expect(card).to_contain_text('永久停用')
    expect(card.get_by_role('button',name='恢复使用',exact=True)).to_have_count(0)
    expect(card.get_by_role('button',name='解绑NFC卡',exact=True)).to_have_count(0)
    card.screenshot(path=str(OUT/'140-linen-found-treatment-asset-mobile.png'))
    assert stock.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    checks.append('Mobile asset ledger clearly shows actual permanent disposal, hides restore/tag changes and fits a 390px viewport')

    desktop=login(browser,'manager')
    enter(desktop,store)
    desktop.locator('article.linen-card').filter(has_text='FOUND-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    history=desktop.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    expect(history.locator('[data-found-rewash]')).to_have_count(2)
    expect(history.locator('[data-found-disposal]')).to_have_count(3)
    expect(history.locator('[data-found-acceptance]')).to_have_count(3)
    expect(history).to_contain_text('已实际处置 1 件')
    history.screenshot(path=str(OUT/'141-linen-found-treatment-history-desktop.png'))
    checks.append('Desktop preserves both physical rewash rounds, three disposal requests, independent acceptance history and separate found-treatment summary')

    get(manager,f'/properties/{original}/linen/found-treatments/disposals/'+disposed['id'],404)
    supervisor=login(browser,'supervisor')
    get(supervisor,ft+'/disposals/'+disposed['id'],403)
    events=[e for e in get(supervisor,f'/properties/{store}/audit') if e['object_id']==disposed['id']]
    assert events and all(e['details'].get('redacted') for e in events)
    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'仅撤销本验收新店临时岗位'})
    get(stock,ft+'/disposals/'+disposed['id'],403)
    assert not errors,errors
    checks.append('Cross-store, supervisor and revoked access remain blocked; sensitive audit details are redacted and browser page errors are zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local isolated found physical rewash and independent disposal; no original washing quantity rewrite, financial disposal, hardware NFC or disinfection certification'}
    (OUT/'linen-found-treatment-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
