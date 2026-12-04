"""Synthetic posted omission correction acceptance; --pilot is labelled loopback HTTPS only."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

parser = argparse.ArgumentParser()
parser.add_argument('--pilot', action='store_true')
pilot = parser.parse_args().pilot
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/playwright'
OUT.mkdir(parents=True, exist_ok=True)
config = json.loads((ROOT / ('.local/pilot/configuration.json' if pilot else '.local/development-accounts.json')).read_text(encoding='utf-8-sig'))
if pilot:
    assert config['tenantName'] == '首店试点组织（待实施核对）' and config['storeName'] == '首店试点门店（空白）'
BASE = f"https://localhost:{config['httpsPort']}" if pilot else 'http://127.0.0.1:5173'
suffix = uuid4().hex[:8]
checks, errors = [], []

def get(page, path):
    response = page.request.get(BASE + '/api' + path)
    assert response.status == 200, f'{path}: HTTP {response.status}'
    return response.json()

def post(page, path, body, status=200, actor=None):
    csrf = get(page, '/auth/csrf')
    response = page.request.post(BASE + '/api' + path, data=body, headers={
        csrf['header']: csrf['token'], 'Idempotency-Key': str(uuid4()),
        **({'X-Expected-Actor': actor} if actor else {})})
    assert response.status == status, f'{path}: HTTP {response.status} {response.text()[:150]}'
    return response.json()

def login(browser, username, password):
    context = browser.new_context(ignore_https_errors=pilot, viewport={'width': 1440, 'height': 1000})
    page = context.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    csrf = get(page, '/auth/csrf')
    response = page.request.post(BASE + '/api/auth/login', form={'username': username, 'password': password}, headers={csrf['header']: csrf['token']})
    assert response.status == 200, f'Login HTTP {response.status}'
    page.goto(BASE)
    page.wait_for_load_state('networkidle')
    return page

def open_case(page):
    page.locator('nav').get_by_role('button',name='耗材与库存',exact=True).click();page.get_by_role('button',name='原退库事实纠错（影子记录）',exact=True).click()
    dialog=page.get_by_role('dialog',name='退库纠错与漏记补录 · 影子记录',exact=True)
    original=dialog.locator('article.supply-receipt').filter(has_text=case_reason).get_by_role('region',name='漏记补物受控入账',exact=True)
    region=original.get_by_role('region',name='已入账漏记多记纠正',exact=True);expect(region).to_be_visible();return dialog,region

def close(page):page.get_by_role('dialog').last.get_by_role('button',name='关闭',exact=True).click()

def fill(form):
    form.get_by_label('本次漏记入账多记纠正数量',exact=True).fill('1');form.get_by_label('漏记入账多记纠正原因',exact=True).fill('逐项核对原漏记入账多记，不是实物退回；恢复同量待补')
    form.get_by_label('原入账误记核对证据',exact=True).fill('核对原入账、房间放入凭证及原库位账实差异')
    form.get_by_label('纠正酒店主账处理或待处理凭单编号',exact=True).fill('LOCAL-CORRECT-'+suffix)

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,config['administrator'] if pilot else 'manager',config['administratorPassword'] if pilot else config['developmentPassword'])
    me=get(manager,'/auth/me');assert me['development'] is not pilot;original=next(row['id'] for row in me['properties'] if row['code']==('PILOT-01' if pilot else 'DEMO-01'))
    store=original if pilot else post(manager,f'/properties/{original}/administration/stores',{'code':'00-OMITREV-'+suffix,'name':'已入账漏记纠正合成验收 '+suffix,'roomCount':1,'note':'非真实酒店业务'})['id'];base=f'/properties/{store}';actors={};grants=[]
    try:
        for label,role in [('worker','STAFF'),('verifier','MANAGER'),('approver','MANAGER'),('corrector','MANAGER')]:
            username='omitrev.'+label+'.'+suffix;temporary='Initial_'+uuid4().hex;password='Changed_'+uuid4().hex
            uid=post(manager,base+'/administration/users',{'username':username,'displayName':label+'纠正合成岗位 '+suffix,'temporaryPassword':temporary,'role':role,'note':'本轮合成验收后撤销岗位'})['id'];grants.append((uid,role));page=login(browser,username,temporary);post(page,'/auth/password',{'currentPassword':temporary,'newPassword':password});page.context.close();actors[label]=(login(browser,username,password),uid)
        worker,worker_id=actors['worker'];verifier,verifier_id=actors['verifier'];approver,approver_id=actors['approver'];corrector,corrector_id=actors['corrector']
        for page in [manager,worker,verifier,approver,corrector]:page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store)
        cart=post(manager,base+'/catalog/locations',{'name':'纠正原工作车 '+suffix,'kind':'STORE'})['id'];item=post(manager,base+'/catalog/items',{'code':'OMITREV-'+suffix,'name':'漏记纠正验收水 '+suffix,'unit':'瓶','referencePrice':2,'minimumQuantity':0})['id'];post(manager,base+'/stock-movements',{'itemId':item,'toLocationId':cart,'kind':'RECEIPT','quantity':10,'note':'本机合成期初'})
        standard=post(manager,base+'/catalog/templates',{'title':'纠正合成标准 '+suffix,'kind':'QUALITY','items':[{'key':'surface','label':'表面','standard':'合成现场条件'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','MANAGER'],'modes':['SELF','SPOT']}})['id'];post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'合成标准，现场另验'})
        room=post(manager,base+'/catalog/locations',{'name':'纠正合成客房 '+suffix,'kind':'ROOM'})['id'];task=post(manager,base+'/tasks',{'locationId':room,'title':'已入账漏记多记纠正 '+suffix,'description':'合成事实，非真实酒店记录','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()})['id']
        def version():return get(manager,base+f'/tasks/{task}')['version']
        def supply():return get(manager,base+f'/tasks/{task}/cleaning/supplies')
        def balance():return next(row['quantity'] for row in get(manager,base+'/stock')['balances'] if row['item_id']==item and row['location_id']==cart)
        post(manager,base+f'/tasks/{task}/cleaning',{'version':0,'cleaningType':'CHECKOUT','sourceReference':'合成人工前台凭单','selfTemplateId':standard,'spotTemplateId':standard});post(manager,base+f'/tasks/{task}/transitions',{'version':version(),'action':'ASSIGN','assigneeId':worker_id,'note':'合成派工'})
        post(manager,base+f'/tasks/{task}/cleaning/supplies/approve',{'version':version(),'storeId':cart,'note':'合成原批准清单','items':[{'itemId':item,'suggestedQuantity':4,'requiredForAcceptance':False}]});post(worker,base+f'/tasks/{task}/cleaning/start',{'version':version()});plan=supply()['items'][0]['id']
        post(worker,base+f'/tasks/{task}/cleaning/supplies/initial',{'version':version(),'round':1,'note':'原首次全部报缺货','lines':[{'planItemId':plan,'placedQuantity':0,'missingQuantity':4,'note':'原记录保留'}]})
        case_reason='已入账漏记纠正原事实 '+suffix;endpoint=base+'/material-correction-cases';snapshot=get(worker,endpoint+'/source/OMITTED_PLACEMENT/'+plan)
        case=post(worker,endpoint,{'kind':'OMITTED_PLACEMENT','sourceId':plan,'sourceSha256':snapshot['sourceSha256'],'quantity':3,'actualAt':datetime.now(timezone.utc).isoformat(),'reason':case_reason,'evidence':'合成原漏记事实核对','confirmedShadowOnly':True})['id'];post(verifier,endpoint+f'/{case}/verify',{'version':0,'note':'原事实独立核对，后续错误另留痕','mainLedgerReference':'LOCAL-FACT-'+suffix})
        snapshot=get(manager,base+'/material-omitted-postings/source/'+case);posting=post(manager,base+'/material-omitted-postings',{'caseId':case,'sourceSha256':snapshot['sourceSha256'],'reason':'原漏记独立入账合成记录','ledgerReference':'LOCAL-POST-'+suffix,'confirmedNotPreviouslyPosted':True},actor=me['id'])['id'];post(approver,base+f'/material-omitted-postings/{posting}/approve',{'version':0,'note':'原入账独立批准','confirmedOriginalShortage':True},actor=approver_id)
        original_receipts=supply()['records'];assert balance()==7 and supply()['items'][0]['outstanding_quantity']==1
        dialog,region=open_case(manager);region.get_by_role('button',name='预览已入账漏记纠正',exact=True).click();form=region.locator('.omitted-reversal-form');expect(form).to_contain_text('原入账参考单价 2');fill(form);form.get_by_role('button',name='申请已入账漏记多记纠正',exact=True).click();assert not form.get_by_role('checkbox').evaluate('(el)=>el.checkValidity()');assert get(manager,base+'/material-omitted-reversals?postingId='+posting)['total']==0
        checks.append('Correction preview explains original price, stock restoration and same-quantity shortage with explicit non-physical-return confirmation')
        form.get_by_role('checkbox').check();form.get_by_role('button',name='申请已入账漏记多记纠正',exact=True).click();expect(region).to_contain_text('待独立核对漏记入账纠正');direct=get(manager,base+'/material-omitted-reversals?postingId='+posting)['records'][0]['id'];assert balance()==7
        assert region.get_by_role('button',name='独立批准已入账漏记纠正',exact=True).count()==0
        post(approver,base+f'/material-omitted-reversals/{direct}/approve',{'version':0,'note':'原入账批准人不能自审纠正','confirmedTreatment':True},409,approver_id);close(manager)
        checks.append('Request leaves stock unchanged and excludes the original posting approver from correction decisions')
        dialog,region=open_case(corrector);route=BASE+'/api'+base+f'/material-omitted-reversals/{direct}/approve';keys=[]
        def lost(request):
            if request.request.method=='POST':keys.append(request.request.headers['idempotency-key']);request.fetch();request.abort('failed')
            else:request.continue_()
        corrector.route(route,lost);corrector.once('dialog',lambda d:d.accept('独立核对原多记、原价格、恢复原库位及同量待补'))
        with corrector.expect_event('requestfailed',predicate=lambda r:r.url==route and r.method=='POST'):region.get_by_role('button',name='独立批准已入账漏记纠正',exact=True).click()
        expect(region.get_by_role('alert')).to_be_visible();corrector.unroute(route);region.get_by_role('button',name='刷新原漏记纠正记录',exact=True).click();expect(region).to_contain_text('漏记入账多记已纠正');expect(region).to_contain_text('原入账当前有效量 2');assert balance()==8 and supply()['items'][0]['outstanding_quantity']==2
        receipt=corrector.request.get(BASE+'/api'+base+f'/material-omitted-reversals/{direct}/commands/approve/{keys[0]}',headers={'X-Expected-Actor':corrector_id});assert receipt.status==200 and 'no-store' in receipt.headers['cache-control'];direct_movement=receipt.json()['result']['movementId'];close(corrector)
        checks.append('Lost approval response reconciles one original-price stock credit and one shortage restoration through the original private receipt')
        def count():
            cid=post(manager,base+'/stock-counts',{'itemId':item,'locationId':cart})['id'];post(manager,base+f'/stock-counts/{cid}/submit',{'version':0,'countedQuantity':8,'note':'原入账后零差异实盘重定余额'});post(verifier,base+f'/stock-counts/{cid}/approve',{'version':1,'note':'独立核对该端最新实盘'});return cid
        first_count=count();dialog,region=open_case(manager);region.get_by_role('button',name='预览已入账漏记纠正',exact=True).click();expect(region.get_by_role('alert')).to_contain_text('禁止重复恢复库存');region.get_by_role('button',name='关联最新实盘核对纠正',exact=True).click();form=region.locator('.omitted-reversal-form');expect(form).to_contain_text(first_count);expect(form).to_contain_text('本次不增加库存');fill(form);form.get_by_role('checkbox').check();form.get_by_role('button',name='申请已入账漏记多记纠正',exact=True).click();expect(region).to_contain_text('待独立核对漏记入账纠正');stale=next(row['id'] for row in get(manager,base+'/material-omitted-reversals?postingId='+posting)['records'] if row['status']=='REVIEW');close(manager)
        checks.append('Subsequent zero-difference count blocks stock restoration and requires explicit latest count linkage')
        latest_count=count();dialog,region=open_case(corrector);corrector.once('dialog',lambda d:d.accept('新实盘已产生，原快照不能沿用'));region.get_by_role('button',name='独立批准已入账漏记纠正',exact=True).click();expect(region.get_by_role('alert')).to_contain_text('已变化');corrector.once('dialog',lambda d:d.accept('保留旧实盘依据，退回重申'));region.get_by_role('button',name='退回已入账漏记纠正',exact=True).click();expect(region).to_contain_text('已退回纠正');close(corrector)
        dialog,region=open_case(manager);region.get_by_role('button',name='预览已入账漏记纠正',exact=True).click();region.get_by_role('button',name='关联最新实盘核对纠正',exact=True).click();form=region.locator('.omitted-reversal-form');expect(form).to_contain_text(latest_count);fill(form);form.get_by_role('checkbox').check();form.get_by_role('button',name='申请已入账漏记多记纠正',exact=True).click();expect(region).to_contain_text('待独立核对漏记入账纠正');linked=next(row['id'] for row in get(manager,base+'/material-omitted-reversals?postingId='+posting)['records'] if row['status']=='REVIEW');close(manager)
        checks.append('New count invalidates old linkage; rejected source history remains readable before resubmission')
        before=get(manager,base+'/stock')['balances'];dialog,region=open_case(corrector);corrector.once('dialog',lambda d:d.accept('独立核对最新实盘，不重复增加库存，恢复同量待补'));region.get_by_role('button',name='独立批准已入账漏记纠正',exact=True).click();expect(region).to_contain_text('原入账当前有效量 1');assert get(manager,base+'/stock')['balances']==before
        assert supply()['items'][0]['outstanding_quantity']==3 and supply()['items'][0]['omitted_posted_quantity']==1 and supply()['records']==original_receipts
        history=get(manager,base+'/material-omitted-reversals?postingId='+posting);linked_record=next(row for row in history['records'] if row['id']==linked);assert linked_record['movement_id'] is None
        corrector.set_viewport_size({'width':390,'height':844});region.get_by_text('原入账当前有效量 1',exact=True).scroll_into_view_if_needed();dialog.screenshot(path=str(OUT/('216-pilot-omitted-reversal.png' if pilot else '215-omitted-reversal.png')));assert corrector.evaluate('document.documentElement.scrollWidth<=innerWidth+1');close(corrector)
        checks.append('Linked correction restores shortage and net placement without any stock balance or version change or rewritten original receipt')
        post(worker,base+f'/tasks/{task}/cleaning/supplies/supplement',{'version':version(),'round':1,'note':'纠正恢复待补后的真实补送','lines':[{'planItemId':plan,'placedQuantity':1,'missingQuantity':0,'note':'另一次真实物品放入'}]});assert balance()==7 and supply()['items'][0]['outstanding_quantity']==2
        movements=get(manager,base+'/stock-movements');credits=[row for row in movements if row['item_id']==item and row['kind']=='OMITTED_REVERSAL'];assert len(credits)==1 and credits[0]['id']==direct_movement and credits[0]['quantity']==1
        original_post=next(row for row in get(manager,base+'/material-omitted-postings?caseId='+case)['records'] if row['id']==posting);assert original_post['status']=='POSTED' and original_post['quantity']==3 and original_post['effective_quantity']==1
        checks.append('Real delivery after restored shortage remains separate; original posting stays immutable with an effective corrected quantity')
        assert not errors,errors;checks.append('No page errors or mobile overflow and all synthetic acceptance memberships are revoked afterwards')
        (ROOT/('.local/pilot/omitted-reversal-objects.json' if pilot else '.local/omitted-reversal-objects.json')).write_text(json.dumps({'store':store,'task':task,'plan':plan,'item':item,'cart':cart,'case':case,'posting':posting,'originalMovement':original_post['movement_id'],'direct':direct,'stale':stale,'linked':linked,'directMovement':direct_movement,'oldCount':first_count,'count':latest_count,'expectedBalance':7,'expectedRemaining':2,'expectedEffective':1,'linkedSha256':linked_record['source_sha256']}),encoding='utf-8')
    finally:
        for uid,role in reversed(grants):
            member=next(row for row in get(manager,base+'/administration')['members'] if row['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'已入账漏记纠正合成验收结束，撤销岗位'})
    (OUT/('pilot-omitted-reversal-result.json' if pilot else 'omitted-reversal-result.json')).write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'labelled loopback HTTPS' if pilot else 'synthetic development'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
