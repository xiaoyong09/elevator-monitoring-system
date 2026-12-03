"""Local review photo evidence, observed manifests and frozen final decisions."""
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
SAMPLE='凭证照片验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-REVIEW-PHOTO-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':10,'note':'找回实物独立验收，仅新空白店'})['id']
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
    import io
    from PIL import Image,ImageDraw
    def photo_bytes(index):
        image=Image.new('RGB',(360,240),('#dce8df' if index==1 else '#e7dfce'))
        draw=ImageDraw.Draw(image)
        draw.rectangle((24,24,336,216),outline='#244f42',width=4)
        draw.text((44,82),'DEVELOPMENT PHOTO '+str(index),fill='#244f42')
        draw.text((44,122),'No real guest or hotel evidence',fill='#244f42')
        buffer=io.BytesIO();image.save(buffer,format='PNG');return buffer.getvalue()

    def upload_image(panel,index,note):
        panel.get_by_label('选择验收凭证照片',exact=True).set_input_files({'name':'private-original-'+str(index)+'.png','mimeType':'image/png','buffer':photo_bytes(index)})
        panel.get_by_label('凭证照片内容与来源说明',exact=True).fill(note)
        panel.get_by_role('button',name='保存凭证照片',exact=True).click()
        expect(panel.locator('[data-evidence-photo]').filter(has_text=note)).to_be_visible()

    enter(stock,store)
    stock.locator('article.linen-card').filter(has_text='FOUND-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    detail=stock.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    request_acceptance(detail,'FOUND-A','PHOTO-FOUND-RESTORE','RESTORE')
    acceptance=detail.locator('[data-found-acceptance]').filter(has_text='PHOTO-FOUND-RESTORE')
    acceptance.get_by_role('button',name='查看或补充凭证照片',exact=True).click()
    photos=stock.get_by_role('dialog',name='验收凭证照片',exact=True)
    expect(photos.get_by_label('选择验收凭证照片',exact=True)).to_be_visible()
    photos.get_by_label('选择验收凭证照片',exact=True).set_input_files({'name':'not-a-photo.png','mimeType':'image/png','buffer':b'<script>fake photo</script>'})
    photos.get_by_label('凭证照片内容与来源说明',exact=True).fill('伪图片不得保存')
    photos.get_by_role('button',name='保存凭证照片',exact=True).click()
    expect(photos.get_by_role('alert')).to_contain_text('真实JPEG或PNG')
    expect(photos.locator('[data-evidence-photo]')).to_have_count(0)
    upload_image(photos,1,'开发照片A：原件身份与现场质量依据')
    photos.locator('[data-evidence-photo]').get_by_role('button',name='查看凭证照片',exact=True).click()
    expect(photos.get_by_role('img')).to_be_visible()
    assert photos.get_by_role('img').evaluate('(img)=>img.complete&&img.naturalWidth===360')
    assert stock.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    photos.screenshot(path=str(OUT/'151-linen-review-photo-upload-mobile.png'))
    checks.append('Mobile rejects fake image content, saves a real photo derivative with source note and privately previews it without horizontal overflow')

    metadata=get(stock,linen+'/review-evidence/found-acceptances/'+next(x['id'] for x in get(stock,sb+'/'+batch)['foundAcceptances'] if x['reference']=='PHOTO-FOUND-RESTORE'))
    owner=next(x['id'] for x in get(stock,sb+'/'+batch)['foundAcceptances'] if x['reference']=='PHOTO-FOUND-RESTORE')
    image_id=metadata['records'][0]['id']
    response=stock.request.get(BASE+'/api'+linen+'/review-evidence/found-acceptances/'+owner+'/'+image_id)
    assert response.status==200 and response.headers['content-type'].startswith('image/jpeg') and 'no-store' in response.headers['cache-control']
    assert response.body()[:2]==b'\xff\xd8'
    assert 'storage_key' not in json.dumps(metadata) and 'private-original' not in json.dumps(metadata)
    photos.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Stored evidence is served as no-store JPEG; the original PNG filename and internal storage path are absent from the evidence response')

    enter(manager,store)
    manager.locator('article.linen-card').filter(has_text='FOUND-ORIGINAL').get_by_role('button',name='查看交接明细',exact=True).click()
    review=manager.get_by_role('dialog',name='布草送洗与收回明细',exact=True)
    review.locator('[data-found-acceptance]').filter(has_text='PHOTO-FOUND-RESTORE').get_by_role('button',name='独立确认找回实物结论',exact=True).click()
    observed=review.locator('[data-evidence-owner="'+owner+'"]')
    expect(observed.locator('[data-evidence-photo]')).to_have_count(1)
    expect(observed.get_by_label('选择验收凭证照片',exact=True)).to_have_count(0)
    review.get_by_label('找回实物验收说明',exact=True).fill('独立核对原件和照片清单后确认恢复')
    acceptance.get_by_role('button',name='查看或补充凭证照片',exact=True).click()
    photos=stock.get_by_role('dialog',name='验收凭证照片',exact=True)
    upload_image(photos,2,'开发照片B：补充实际验收凭单')
    photos.get_by_role('button',name='关闭',exact=True).click()
    review.get_by_role('button',name='确认独立找回验收结论',exact=True).click()
    expect(review.get_by_role('alert')).to_contain_text('凭证照片清单已变化')
    assert get(manager,linen+'/found-acceptances/'+owner)['status']=='REVIEW'
    observed.get_by_role('button',name='刷新凭证照片',exact=True).click()
    expect(observed.locator('[data-evidence-photo]')).to_have_count(2)
    observed.locator('[data-evidence-photo]').first.get_by_role('button',name='查看凭证照片',exact=True).click()
    expect(observed.get_by_role('img')).to_be_visible()
    review.screenshot(path=str(OUT/'152-linen-review-photo-approve-mobile.png'))
    review.get_by_role('button',name='确认独立找回验收结论',exact=True).click()
    expect(review.locator('[data-found-acceptance]').filter(has_text='PHOTO-FOUND-RESTORE')).to_contain_text('已独立批准')
    checks.append('Reviewer cannot upload; a photo added after observing the list blocks the stale decision, and refreshing/reviewing the updated list allows independent restoration')

    detail.get_by_role('button',name='刷新单件质量记录',exact=True).click()
    detail.locator('[data-found-acceptance]').filter(has_text='PHOTO-FOUND-RESTORE').get_by_role('button',name='查看或补充凭证照片',exact=True).click()
    photos=stock.get_by_role('dialog',name='验收凭证照片',exact=True)
    expect(photos).to_contain_text('第1次决定固定 2 张照片')
    expect(photos.get_by_label('选择验收凭证照片',exact=True)).to_have_count(0)
    expect(photos.locator('[data-evidence-photo]')).to_have_count(2)
    sealed=get(manager,linen+'/review-evidence/found-acceptances/'+owner)
    assert sealed['seals'][0]['manifest_sha256']==sealed['manifestSha256'] and sealed['seals'][0]['photo_count']==2
    photos.screenshot(path=str(OUT/'153-linen-review-photo-sealed-mobile.png'))
    photos.get_by_role('button',name='关闭',exact=True).click()
    assert get(manager,f'/properties/{store}/stock')==inventory
    assert next(a for a in get(manager,sb+'/'+batch)['assets'] if a['asset_id']==assets[0])['receipt_status']=='OUT'
    checks.append('Final acceptance fixes the two-photo manifest, hides all append controls and preserves original OUT/HELD washing facts and consumable stock')

    request_acceptance(detail,'FOUND-B','PHOTO-CANCELLED','ISOLATE')
    cancelled=detail.locator('[data-found-acceptance]').filter(has_text='PHOTO-CANCELLED')
    cancelled.get_by_role('button',name='查看或补充凭证照片',exact=True).click()
    photos=stock.get_by_role('dialog',name='验收凭证照片',exact=True)
    upload_image(photos,1,'开发照片C：撤回申请也保留原证据')
    photos.get_by_role('button',name='关闭',exact=True).click()
    cancelled.get_by_role('button',name='撤回找回验收申请',exact=True).click()
    detail.get_by_label('找回实物验收说明',exact=True).fill('重新补充现场核对后再申请，保留本次照片')
    detail.get_by_role('button',name='确认撤回找回验收',exact=True).click()
    cancelled.get_by_role('button',name='查看或补充凭证照片',exact=True).click()
    photos=stock.get_by_role('dialog',name='验收凭证照片',exact=True)
    expect(photos.locator('[data-evidence-photo]')).to_have_count(1)
    expect(photos).to_contain_text('第1次决定固定 1 张照片')
    expect(photos.get_by_label('选择验收凭证照片',exact=True)).to_have_count(0)
    photos.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Withdrawing a pending acceptance seals and retains the original photo rather than deleting or moving it to a later application')

    # Reuse the separately validated development-only legacy fixture constructor in a new store.
    import importlib.util
    helper_text=(ROOT/'scripts/Test-Linen-Identity-Review-Web.py').read_text(encoding='utf-8').split('with sync_playwright() as p:')[0]
    namespace={'__file__':str(ROOT/'scripts/Test-Linen-Identity-Review-Web.py')}
    exec(compile(helper_text,str(ROOT/'scripts/Test-Linen-Identity-Review-Web.py'),'exec'),namespace)
    source_lot=get(manager,linen+'/quality')['lots'][0]['id']
    allocation=str(uuid4())
    namespace['legacy_allocation'](get(manager,'/auth/me')['tenantId'],store,batch,source_lot,get(manager,'/auth/me')['id'],allocation)
    current=get(manager,linen+'/identity-reviews/sources/'+source_lot)
    identity=post(stock,linen+'/identity-reviews',{'lotId':source_lot,'sourceSha256':current['sourceSha256'],'outcome':'KEEP_ISOLATED','reference':'PHOTO-IDENTITY','physicalEvidence':'原件隔离与身份尚待核对','documentEvidence':'原数量申请占用了明确单件份额','followUp':'独立人员联系原记录人核对，保留阻断','note':'仅开发新样例店'})['id']
    detail.get_by_role('button',name='关闭',exact=True).click()
    stock.get_by_role('button',name='数量身份核对',exact=True).click()
    stock.locator('[data-identity-review="'+identity+'"]').get_by_role('button',name='查看或补充凭证照片',exact=True).click()
    photos=stock.get_by_role('dialog',name='验收凭证照片',exact=True)
    upload_image(photos,2,'开发照片D：数量身份原单据照片')
    photos.get_by_role('button',name='关闭',exact=True).click()
    people=get(manager,f'/properties/{original}/reference')['people']
    engineer_id=next(p['id'] for p in people if p['role_code']=='ENGINEER')
    post(manager,f'/properties/{store}/administration/members/{engineer_id}',{'version':None,'role':'MANAGER','enabled':True,'note':'仅本新样例店临时独立核对'})
    reviewer=login(browser,'engineer')
    enter(reviewer,store)
    reviewer.get_by_role('button',name='数量身份核对',exact=True).click()
    icard=reviewer.locator('[data-identity-review="'+identity+'"]')
    icard.get_by_role('button',name='独立确认跟进安排',exact=True).click()
    decision=reviewer.get_by_role('dialog',name='独立确认冲突跟进安排',exact=True)
    expect(decision.locator('[data-evidence-photo]')).to_have_count(1)
    decision.get_by_label('独立核对或撤回作废说明',exact=True).fill('核对现场及原单照片，仅确认跟进，不解除阻断')
    decision.get_by_role('button',name='确认独立确认冲突跟进安排',exact=True).click()
    expect(icard).to_contain_text('已确认跟进安排')
    icard.get_by_role('button',name='独立作废核对',exact=True).click()
    void=reviewer.get_by_role('dialog',name='独立作废冲突核对',exact=True)
    expect(void.locator('[data-evidence-photo]')).to_have_count(1)
    void.get_by_label('独立核对或撤回作废说明',exact=True).fill('重新跟进原凭证，本次独立作废仍保留照片')
    void.get_by_role('button',name='确认独立作废冲突核对',exact=True).click()
    icard.get_by_role('button',name='查看或补充凭证照片',exact=True).click()
    photos=reviewer.get_by_role('dialog',name='验收凭证照片',exact=True)
    expect(photos).to_contain_text('第2次决定固定 1 张照片')
    photos.locator('[data-evidence-photo]').get_by_role('button',name='查看凭证照片',exact=True).click()
    expect(photos.get_by_role('img')).to_be_visible()
    photos.screenshot(path=str(OUT/'154-linen-review-photo-identity-desktop.png'))
    manifest=get(reviewer,linen+'/review-evidence/identity-reviews/'+identity)
    assert manifest['seals'][0]['manifest_sha256']==manifest['seals'][1]['manifest_sha256']
    checks.append('Desktop identity-conflict review uses the same private attachment flow, and independent approval/void each bind the identical frozen photo set')

    supervisor=login(browser,'supervisor')
    get(supervisor,linen+'/review-evidence/found-acceptances/'+owner,403)
    r=supervisor.request.get(BASE+'/api'+linen+'/review-evidence/found-acceptances/'+owner+'/'+image_id)
    assert r.status==403
    get(manager,f'/properties/{original}/linen/review-evidence/found-acceptances/'+owner+'/'+image_id,404)
    events=[a for a in get(supervisor,f'/properties/{store}/audit') if a['action']=='LINEN_REVIEW_PHOTO_UPLOADED']
    assert events and all(a['details'].get('redacted') for a in events)
    post(manager,linen+'/quality/releases/'+allocation+'/cancel',{'version':0,'note':'原记录人按本开发样例核对后取消未生效数量申请'})
    post(manager,f'/properties/{store}/administration/members/{engineer_id}',{'version':0,'role':'MANAGER','enabled':False,'note':'仅撤销本新样例店临时独立岗位'})
    post(manager,f'/properties/{store}/administration/members/{stock_id}',{'version':0,'role':'STOREKEEPER','enabled':False,'note':'仅撤销本新样例店临时库管岗位'})
    get(stock,linen+'/review-evidence/found-acceptances/'+owner,403)
    assert not errors,errors
    checks.append('Supervisor, cross-store and revoked readers cannot access metadata or photos; photo audit details remain redacted and page errors are zero')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local private JPEG photo derivatives and observed/frozen review manifests; no PDF upload, original-file preservation, external verification or hardware NFC'}
    (OUT/'linen-review-photos-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
