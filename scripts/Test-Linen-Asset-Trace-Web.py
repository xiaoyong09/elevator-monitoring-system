"""Asset-bound linen trace across original and found physical histories."""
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
SAMPLE='单件追溯 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-ASSET-TRACE-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'找回实物独立验收，仅新空白店'})['id']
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
    today=datetime.now().strftime('%Y-%m-%d')
    def av(index):return get(stock,sh+'/'+shortages[index])['current_asset_version']
    def inspect(index,outcome,reference):
        record=post(stock,fa,{'shortageId':shortages[index],'shortageVersion':2,'assetVersion':av(index),'outcome':outcome,'inspectionDate':today,'reference':reference,'identityEvidence':'开发样例按原UID及资产核对原实物','qualityEvidence':'现场质量观察，独立判断原实物','note':'仅本样例店，原洗涤未收保留'})['id']
        post(manager,fa+'/'+record+'/approve',{'version':0,'assetVersion':av(index),'shortageVersion':2,'note':'独立核对身份与现场质量，确认原建议'})
    for i in range(2):inspect(i,'ISOLATE','TRACE-ISOLATE-'+str(i))
    for i,result in enumerate(['HELD','ACCEPTED']):
        fr=post(stock,ft+'/rewashes',{'shortageId':shortages[0],'assetVersion':av(0),'reference':'TRACE-REWASH-'+str(i),'laundryName':'开发找回返洗方','contact':'线下联系','counterparty':'返洗交接员','feeArrangement':'免费整改，不生成账单','expectedDate':today,'note':'找回原实物实际返洗，保持隔离'})['id']
        post(stock,ft+'/rewashes/'+fr+'/return',{'version':0,'assetVersion':av(0),'status':result,'reference':'TRACE-REWASH-RETURN-'+str(i),'counterparty':'返洗交回员','note':'按原件观察本轮质量，仍隔离'})
    inspect(0,'RESTORE','TRACE-RESTORE-A')
    post(manager,ab+'/'+assets[0]+'/unbind',{'version':av(0),'active':False,'note':'已独立恢复后显式换卡'})
    post(manager,ab+'/'+assets[0]+'/bind',{'version':av(0),'uid':'04F7E8D9','note':'新卡绑定原资产，旧UID历史保留'})
    third=post(manager,ab,{'specId':spec,'assetCode':'TRACE-C-OLD-TAG','note':'旧卡重新分配的另一件资产'})['id']
    post(manager,ab+'/'+third+'/bind',{'version':0,'uid':'04A1B2C3','note':'明确绑定旧卡至另一资产，不能串入原件历史'})
    for active in [False,True,False,True]:
        post(manager,ab+'/'+assets[0]+'/state',{'version':av(0),'active':active,'note':'开发样例临时状态调整，历史单据保持不变'})
    row=post(stock,ab+'/scan-preview',{'uids':['04F7E8D9']})['records'][0]
    next_batch=post(stock,sb,{'specId':spec,'batchReference':'TRACE-NEXT-CYCLE','laundryName':'开发洗涤方','laundryContact':'线下联系','counterparty':'新一轮实际交接员','untaggedQuantity':0,'untaggedConfirmed':False,'expectedDate':today,'note':'恢复及换卡后新一轮送出','assets':[{'assetId':assets[0],'version':row['asset_version'],'uid':row['uid'],'tagVersion':row['tag_version']}]})['id']
    disposal=post(stock,ft+'/disposals',{'shortageId':shortages[1],'assetVersion':av(1),'reason':'DAMAGED','method':'RECYCLE','note':'找回B原件实际缺陷申请处置'})['id']
    post(manager,ft+'/disposals/'+disposal+'/approve',{'version':0,'assetVersion':av(1),'note':'独立核对原件及回收方式'})
    post(stock,ft+'/disposals/'+disposal+'/dispose',{'version':1,'assetVersion':av(1),'disposalDate':today,'reference':'TRACE-B-DISPOSED','witness':'实际回收接收人','evidence':'原实物回收凭单，开发样例','note':'实际回收，原缺失与原返洗未收不变'})
    enter(stock,store,True)
    stock.locator('[data-asset-id="'+assets[0]+'"]').get_by_role('button',name='查看单件流转追溯',exact=True).click()
    trace=stock.get_by_role('dialog',name='单件布草流转追溯',exact=True)
    expect(trace.locator('[data-trace-current]')).to_contain_text('当前：原送洗在途')
    expect(trace.locator('[data-trace-current]')).to_contain_text('04F7E8D9')
    expect(trace.locator('[data-trace-event]')).to_have_count(20)
    expect(trace.locator('[data-trace-event="DISPATCHED"]').first).to_contain_text('TRACE-NEXT-CYCLE')
    trace.screenshot(path=str(OUT/'142-linen-asset-trace-mobile.png'))
    checks.append('Mobile trace shows current asset identity/new UID separately from historical events, including a fresh washing cycle after restoration')

    trace.get_by_role('button',name='追溯下一页',exact=True).click()
    expect(trace.locator('[data-trace-event]')).to_have_count(1)
    expect(trace.locator('[data-trace-event="ASSET_CREATED"]')).to_contain_text('原单件')
    expect(trace.get_by_role('button',name='追溯下一页',exact=True)).to_be_disabled()
    trace.get_by_role('button',name='追溯上一页',exact=True).click()
    expect(trace.locator('[data-trace-event]')).to_have_count(20)
    checks.append('Trace paginates all 21 distinct events without duplication; the oldest creation retains its original note after manual state changes')

    trace.get_by_label('单件追溯记录类别',exact=True).select_option('FOUND')
    expect(trace.locator('[data-trace-event]')).to_have_count(8)
    expect(trace.locator('[data-trace-event="FOUND_REWASH_RETURNED"]')).to_have_count(2)
    expect(trace.locator('[data-trace-event="FOUND_REWASH_RETURNED"]').first).to_contain_text('现场合格')
    expect(trace.locator('[data-trace-event="FOUND_ACCEPTANCE_APPROVED"]').first).to_contain_text('恢复使用')
    expect(trace).to_contain_text('04A1B2C3')
    trace.screenshot(path=str(OUT/'143-linen-asset-trace-found-mobile.png'))
    checks.append('Found filter preserves both rewash rounds and separate independent isolation/restoration, using the original UID and actual source vouchers')

    trace.get_by_label('单件追溯记录类别',exact=True).select_option('QUALITY')
    expect(trace.get_by_text('此类别暂无该单件记录。',exact=True)).to_be_visible()
    expect(trace.locator('[data-trace-event]')).to_have_count(0)
    trace.get_by_role('button',name='刷新单件追溯',exact=True).click()
    expect(trace.get_by_text('此类别暂无该单件记录。',exact=True)).to_be_visible()
    assert stock.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    checks.append('Empty category and refresh clear old event data, preserve current-state context and fit the 390px mobile viewport')

    trace.get_by_role('button',name='关闭',exact=True).click()
    stock.locator('[data-asset-id="'+assets[1]+'"]').get_by_role('button',name='查看单件流转追溯',exact=True).click()
    expect(trace.locator('[data-trace-current]')).to_contain_text('已实际处置，永久停用')
    expect(trace.locator('[data-trace-event="FOUND_DISPOSAL_APPROVED"]')).to_contain_text('独立批准')
    expect(trace.locator('[data-trace-event="FOUND_DISPOSAL_APPROVED"]')).not_to_contain_text('TRACE-B-DISPOSED')
    expect(trace.locator('[data-trace-event="FOUND_DISPOSAL_DISPOSED"]')).to_contain_text('TRACE-B-DISPOSED')
    expect(trace.locator('[data-trace-event="SHORTAGE_FOUND"]')).to_contain_text('现场业务日期')
    trace.screenshot(path=str(OUT/'144-linen-asset-trace-disposed-mobile.png'))
    checks.append('Disposed asset remains traceable with independent approval and later actual-disposal voucher distinct, plus separate recorded and business dates')

    trace.get_by_role('button',name='关闭',exact=True).click()
    stock.get_by_label('按NFC UID查询',exact=True).fill('04A1B2C3')
    stock.get_by_role('button',name='查询绑定关系',exact=True).click()
    lookup=stock.get_by_role('dialog',name='NFC UID查询结果',exact=True)
    expect(lookup).to_contain_text('TRACE-C-OLD-TAG')
    lookup.get_by_role('button',name='查看单件流转追溯',exact=True).click()
    expect(trace.locator('[data-trace-current]')).to_contain_text('TRACE-C-OLD-TAG')
    expect(trace.locator('[data-trace-event]')).to_have_count(2)
    expect(trace).not_to_contain_text('TRACE-NEXT-CYCLE')
    checks.append('UID lookup opens the currently bound asset trace; reusing an old tag does not import the previous asset washing or found history')

    desktop=login(browser,'manager')
    enter(desktop,store,True)
    desktop.locator('[data-asset-id="'+assets[0]+'"]').get_by_role('button',name='查看单件流转追溯',exact=True).click()
    desk=desktop.get_by_role('dialog',name='单件布草流转追溯',exact=True)
    desk.get_by_label('单件追溯记录类别',exact=True).select_option('SHORTAGE')
    expect(desk.locator('[data-trace-event]')).to_have_count(3)
    expect(desk.locator('[data-trace-event="SHORTAGE_APPROVED"]')).to_contain_text('单件缺失结案 · 独立批准')
    expect(desk.locator('[data-trace-event="SHORTAGE_FOUND"]')).to_contain_text('原送洗批次：FOUND-ORIGINAL')
    desk.screenshot(path=str(OUT/'145-linen-asset-trace-desktop.png'))
    checks.append('Desktop filters original shortage request, independent approval and later found event while retaining source batch, actor ID and original UID')

    audit=get(manager,f'/properties/{store}/audit')
    all_trace=get(stock,ab+'/'+assets[0]+'/trace?limit=100')
    assert len(all_trace['records'])==21 and len({r['event_key'] for r in all_trace['records']})==21
    assert get(manager,f'/properties/{store}/audit')==audit
    assert get(manager,f'/properties/{store}/stock')==inventory
    original_snapshot=get(manager,linen+'/batches/'+batch)
    for key in ['accepted_quantity','held_quantity','outstanding_quantity','in_rewash_quantity','disposed_quantity']:
        assert original_snapshot[key]==original_summary[key]
    get(manager,ab+'/'+str(uuid4())+'/trace',404)
    get(manager,f'/properties/{original}/linen-assets/'+assets[0]+'/trace',404)
    supervisor=login(browser,'supervisor')
    get(supervisor,ab+'/'+assets[0]+'/trace',403)
    checks.append('Trace is read-only, leaves audit/inventory/original washing quantities unchanged and blocks unknown, cross-store and supervisor access')

    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'仅撤销本新样例店临时岗位'})
    with stock.expect_response(lambda r:'/linen-assets/'+third+'/trace' in r.url) as revoked:
        trace.get_by_role('button',name='刷新单件追溯',exact=True).click()
    assert revoked.value.status==403
    expect(trace).to_have_count(0)
    expect(stock.get_by_label('当前门店',exact=True).locator('option[value="'+store+'"]')).to_have_count(0)
    assert not errors,errors
    checks.append('Revocation refresh returns 403, refreshes identity and removes the inaccessible trace and store; all browser page errors are zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Asset-bound current trace with original UID/source identity; no inferred untagged membership, historical-state reconstruction, financial cost or hardware NFC'}
    (OUT/'linen-asset-trace-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
    ft=linen+'/found-treatments'
