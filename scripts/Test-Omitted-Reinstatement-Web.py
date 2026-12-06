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

def open_case(page, reversal_id):
    page.locator('nav').get_by_role('button',name='耗材与库存',exact=True).click()
    page.get_by_role('button',name='原退库事实纠错（影子记录）',exact=True).click()
    dialog=page.get_by_role('dialog',name='退库纠错与漏记补录 · 影子记录',exact=True)
    original=dialog.locator('article.supply-receipt').filter(has_text=case_reason).get_by_role('region',name='漏记补物受控入账',exact=True)
    parent=original.get_by_role('region',name='已入账漏记多记纠正',exact=True)
    region=parent.locator('[data-reversal-id="'+reversal_id+'"]').get_by_role('region',name='已批准纠正的误纠正恢复',exact=True)
    expect(region).to_be_visible()
    return dialog,region

def close(page):page.get_by_role('dialog').last.get_by_role('button',name='关闭',exact=True).click()

def fill(form):
    form.get_by_label('本次恢复原补放数量',exact=True).fill('1')
    form.get_by_label('误纠正恢复原因',exact=True).fill('原批准纠正多冲回，恢复原真实补放，不是新补送')
    form.get_by_label('原纠正多冲回核对证据',exact=True).fill('逐项核对原房间实际补放、原纠正凭单和库位实盘')
    form.get_by_label('恢复酒店主账处理或待处理凭单编号',exact=True).fill('LOCAL-RESTORE-'+suffix)

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,config['administrator'] if pilot else 'manager',config['administratorPassword'] if pilot else config['developmentPassword'])
    me=get(manager,'/auth/me');assert me['development'] is not pilot;original=next(row['id'] for row in me['properties'] if row['code']==('PILOT-01' if pilot else 'DEMO-01'))
    store=original if pilot else post(manager,f'/properties/{original}/administration/stores',{'code':'00-OMITRESTORE-'+suffix,'name':'误纠正恢复合成验收 '+suffix,'roomCount':1,'note':'非真实酒店业务'})['id'];base=f'/properties/{store}';actors={};grants=[]
    try:
        for label,role in [('worker','STAFF'),('verifier','MANAGER'),('approver','MANAGER'),('corrector','MANAGER'),('restorer','MANAGER')]:
            username='omitrestore.'+label+'.'+suffix;temporary='Initial_'+uuid4().hex;password='Changed_'+uuid4().hex
            uid=post(manager,base+'/administration/users',{'username':username,'displayName':label+'纠正合成岗位 '+suffix,'temporaryPassword':temporary,'role':role,'note':'本轮合成验收后撤销岗位'})['id'];grants.append((uid,role));page=login(browser,username,temporary);post(page,'/auth/password',{'currentPassword':temporary,'newPassword':password});page.context.close();actors[label]=(login(browser,username,password),uid)
        worker,worker_id=actors['worker'];verifier,verifier_id=actors['verifier'];approver,approver_id=actors['approver'];corrector,corrector_id=actors['corrector'];restorer,restorer_id=actors['restorer']
        for page in [manager,worker,verifier,approver,corrector,restorer]:page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store)
        cart=post(manager,base+'/catalog/locations',{'name':'纠正原工作车 '+suffix,'kind':'STORE'})['id'];item=post(manager,base+'/catalog/items',{'code':'OMITRESTORE-'+suffix,'name':'误纠正恢复验收水 '+suffix,'unit':'瓶','referencePrice':2,'minimumQuantity':0})['id'];post(manager,base+'/stock-movements',{'itemId':item,'toLocationId':cart,'kind':'RECEIPT','quantity':10,'note':'本机合成期初'})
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
        original_receipts=supply()['records']
        reversals=base+'/material-omitted-reversals'
        restores=base+'/material-omitted-reinstatements'
        snap=get(manager,reversals+'/source/'+posting)
        reversal=post(manager,reversals,{'postingId':posting,'quantity':2,'sourceSha256':snap['sourceSha256'],'reason':'合成原批准纠正两瓶','evidence':'原核对误判两瓶未放入，后续恢复另留痕','ledgerReference':'LOCAL-REVERSE-'+suffix,'confirmedNotPhysicalReturn':True},actor=me['id'])['id']
        post(corrector,reversals+f'/{reversal}/approve',{'version':0,'note':'原纠正独立批准，原记录保留','confirmedTreatment':True},actor=corrector_id)
        assert balance()==9 and supply()['items'][0]['outstanding_quantity']==3
        original_reversal=next(row for row in get(manager,reversals+'?postingId='+posting)['records'] if row['id']==reversal)
        dialog,region=open_case(manager,reversal)
        region.get_by_role('button',name='预览误纠正恢复',exact=True).click()
        form=region.locator('.omitted-reinstatement-form')
        expect(form).to_contain_text(reversal)
        expect(form).to_contain_text('原参考单价 2')
        fill(form)
        form.get_by_role('button',name='申请误纠正恢复',exact=True).click()
        assert not form.get_by_role('checkbox').evaluate('(el)=>el.checkValidity()')
        assert get(manager,restores+'?reversalId='+reversal)['total']==0
        checks.append('Restoration preview retains original approved correction, evidence, price and explicit original-placement acknowledgement')
        form.get_by_role('checkbox').check()
        form.get_by_role('button',name='申请误纠正恢复',exact=True).click()
        expect(region).to_contain_text('待独立批准误纠正恢复')
        direct=get(manager,restores+'?reversalId='+reversal)['records'][0]['id']
        assert balance()==9
        assert region.get_by_role('button',name='独立批准误纠正恢复',exact=True).count()==0
        region.get_by_role('button',name='检查可用独立复核人',exact=True).click()
        expect(region).to_contain_text('可联系：')
        assert any(x['id']==restorer_id for x in get(manager,base+'/correction-reviewers/reinstatement/'+direct)['records'])
        post(corrector,restores+f'/{direct}/approve',{'version':0,'note':'原纠正批准人不能自审恢复','confirmedTreatment':True},409,corrector_id)
        close(manager)
        checks.append('Request changes no stock or shortage and excludes original correction approver from restoration')
        dialog,region=open_case(restorer,reversal)
        route=BASE+'/api'+restores+f'/{direct}/approve';keys=[]
        def lost(request):
            if request.request.method=='POST':keys.append(request.request.headers['idempotency-key']);request.fetch();request.abort('failed')
            else:request.continue_()
        restorer.route(route,lost)
        restorer.once('dialog',lambda d:d.accept('独立核对原误纠正，按原价扣回一瓶，恢复净补放减少待补'))
        with restorer.expect_event('requestfailed',predicate=lambda req:req.url==route and req.method=='POST'):
            region.get_by_role('button',name='独立批准误纠正恢复',exact=True).click()
        expect(region.get_by_role('alert')).to_be_visible()
        restorer.unroute(route)
        region.get_by_role('button',name='刷新原误纠正恢复记录',exact=True).click()
        expect(region).to_contain_text('已恢复误纠正的原补放')
        close(restorer)
        restorer.reload();restorer.wait_for_load_state('networkidle')
        dialog,region=open_case(restorer,reversal)
        expect(region).to_contain_text('原纠正尚未恢复量 1')
        assert balance()==8 and supply()['items'][0]['outstanding_quantity']==2
        receipt=restorer.request.get(BASE+'/api'+restores+f'/{direct}/commands/approve/{keys[0]}',headers={'X-Expected-Actor':restorer_id})
        assert receipt.status==200 and 'no-store' in receipt.headers['cache-control']
        direct_movement=receipt.json()['result']['movementId']
        close(restorer)
        checks.append('Lost approval response and full-page reload reconcile one original-price debit and one restoration through private original receipt')
        def count():
            cid=post(manager,base+'/stock-counts',{'itemId':item,'locationId':cart})['id']
            post(manager,base+f'/stock-counts/{cid}/submit',{'version':0,'countedQuantity':8,'note':'合成零差异实盘重定余额'})
            post(verifier,base+f'/stock-counts/{cid}/approve',{'version':1,'note':'独立核对最新实盘'})
            return cid
        first_count=count()
        dialog,region=open_case(manager,reversal)
        region.get_by_role('button',name='预览误纠正恢复',exact=True).click()
        expect(region.get_by_role('alert')).to_contain_text('禁止重复扣库存')
        region.get_by_role('button',name='关联最新实盘核对恢复',exact=True).click()
        form=region.locator('.omitted-reinstatement-form')
        expect(form).to_contain_text(first_count);fill(form);form.get_by_role('checkbox').check()
        form.get_by_role('button',name='申请误纠正恢复',exact=True).click()
        expect(region).to_contain_text('待独立批准误纠正恢复')
        stale=next(row['id'] for row in get(manager,restores+'?reversalId='+reversal)['records'] if row['status']=='REVIEW')
        close(manager)
        latest_count=count()
        dialog,region=open_case(restorer,reversal)
        restorer.once('dialog',lambda d:d.accept('新实盘已变化，不沿用旧来源'))
        region.get_by_role('button',name='独立批准误纠正恢复',exact=True).click()
        expect(region.get_by_role('alert')).to_contain_text('已变化')
        restorer.once('dialog',lambda d:d.accept('退回旧来源，保留原实盘证据'))
        region.get_by_role('button',name='退回误纠正恢复',exact=True).click()
        expect(region).to_contain_text('已退回误纠正恢复');close(restorer)
        checks.append('Zero-difference count blocks direct deduction and newer count invalidates pending restoration while preserving rejected evidence')
        dialog,region=open_case(manager,reversal)
        region.get_by_role('button',name='预览误纠正恢复',exact=True).click()
        region.get_by_role('button',name='关联最新实盘核对恢复',exact=True).click()
        form=region.locator('.omitted-reinstatement-form');expect(form).to_contain_text(latest_count)
        fill(form);form.get_by_role('checkbox').check();form.get_by_role('button',name='申请误纠正恢复',exact=True).click()
        expect(region).to_contain_text('待独立批准误纠正恢复')
        linked=next(row['id'] for row in get(manager,restores+'?reversalId='+reversal)['records'] if row['status']=='REVIEW')
        close(manager)
        before=get(manager,base+'/stock')['balances']
        dialog,region=open_case(restorer,reversal)
        restorer.once('dialog',lambda d:d.accept('实盘已重定库存，仅恢复原补放减少待补，不再扣库存'))
        region.get_by_role('button',name='独立批准误纠正恢复',exact=True).click()
        expect(region).to_contain_text('原纠正尚未恢复量 0')
        assert get(manager,base+'/stock')['balances']==before
        assert supply()['items'][0]['outstanding_quantity']==1 and supply()['items'][0]['omitted_posted_quantity']==3
        close(restorer)
        checks.append('Count-linked restoration leaves stock quantity and version unchanged while net placement rises and shortage falls once')
        original_after=next(row for row in get(manager,reversals+'?postingId='+posting)['records'] if row['id']==reversal)
        assert original_after['source_sha256']==original_reversal['source_sha256'] and original_after['quantity']==2 and original_after['status']=='APPROVED' and original_after['movement_id']==original_reversal['movement_id'] and original_after['effective_quantity']==0
        # A correction already absorbed by the same older count never created stock credit.
        snap=get(manager,reversals+'/source/'+posting+'?linkCount=true')
        second=post(manager,reversals,{'postingId':posting,'quantity':1,'sourceSha256':snap['sourceSha256'],'reason':'合成实盘吸收纠正，后续恢复验证','evidence':'原补放一瓶被误纠正','ledgerReference':'LOCAL-COUNTED-REVERSE-'+suffix,'confirmedNotPhysicalReturn':True,'absorbedCountId':latest_count},actor=me['id'])['id']
        post(corrector,reversals+f'/{second}/approve',{'version':0,'note':'实盘吸收纠正不增加库存','confirmedTreatment':True},actor=corrector_id)
        snap=get(manager,restores+'/source/'+second+'?linkCount=true')
        assert snap['source']['countBoundary']['id']==latest_count
        counted=post(manager,restores,{'reversalId':second,'quantity':1,'sourceSha256':snap['sourceSha256'],'reason':'恢复原实盘吸收纠正，仍不扣账','evidence':'核对原放入及实盘已经吸收','ledgerReference':'LOCAL-COUNTED-RESTORE-'+suffix,'confirmedOriginalPlacement':True,'absorbedCountId':latest_count},actor=me['id'])['id']
        post(restorer,restores+f'/{counted}/approve',{'version':0,'note':'核对原实盘早于纠正批准仍有效，本次不新增扣账','confirmedTreatment':True},actor=restorer_id)
        assert get(manager,base+'/stock')['balances']==before
        assert supply()['items'][0]['omitted_posted_quantity']==3 and supply()['items'][0]['outstanding_quantity']==1
        assert supply()['records']==original_receipts
        checks.append('Original approved correction remains immutable and its effective remainder is separate; restoring count-absorbed correction uses original physical boundary without debit')
        history=get(manager,restores+'?reversalId='+reversal)
        linked_record=next(row for row in history['records'] if row['id']==linked)
        assert linked_record['movement_id'] is None
        assert next(row for row in history['records'] if row['id']==stale)['source']['countBoundary']['id']==first_count
        dialog,region=open_case(restorer,reversal)
        restorer.set_viewport_size({'width':390,'height':844})
        region.scroll_into_view_if_needed()
        dialog.screenshot(path=str(OUT/('222-pilot-reinstatement.png' if pilot else '221-reinstatement.png')))
        assert restorer.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        close(restorer)
        post(worker,base+f'/tasks/{task}/cleaning/supplies/supplement',{'version':version(),'round':1,'note':'恢复后剩余真实缺货另行补送','lines':[{'planItemId':plan,'placedQuantity':1,'missingQuantity':0,'note':'独立真实放入一瓶'}]})
        assert balance()==7 and supply()['items'][0]['outstanding_quantity']==0
        movements=get(manager,base+'/stock-movements')
        debits=[row for row in movements if row['item_id']==item and row['kind']=='OMITTED_REINSTATEMENT']
        assert len(debits)==1 and debits[0]['id']==direct_movement
        checks.append('Original receipts and distinct restoration histories survive, real supplement stays separate, and 390px view fits')
        assert not errors,errors
        checks.append('No page errors and dedicated acceptance memberships are revoked afterwards')
        (ROOT/('.local/pilot/reinstatement-objects.json' if pilot else '.local/reinstatement-objects.json')).write_text(json.dumps({'store':store,'task':task,'plan':plan,'item':item,'cart':cart,'case':case,'posting':posting,'reversal':reversal,'originalReversalMovement':original_reversal['movement_id'],'direct':direct,'directMovement':direct_movement,'linked':linked,'stale':stale,'oldCount':first_count,'count':latest_count,'countedReversal':second,'countedRestore':counted,'expectedBalance':7,'expectedRemaining':0,'expectedEffective':3,'linkedSha256':linked_record['source_sha256']}),encoding='utf-8')
    finally:
        for uid,role in reversed(grants):
            member=next(row for row in get(manager,base+'/administration')['members'] if row['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'误纠正恢复合成验收结束，撤销专用岗位'})
    (OUT/('pilot-reinstatement-result.json' if pilot else 'reinstatement-result.json')).write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'labelled loopback HTTPS' if pilot else 'synthetic development'},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False))
    browser.close()
