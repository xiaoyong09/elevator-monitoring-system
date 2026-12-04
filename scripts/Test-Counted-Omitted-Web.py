"""Synthetic count-absorbed omitted placement acceptance; --pilot is labelled loopback HTTPS only."""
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
    page.locator('nav').get_by_role('button', name='耗材与库存', exact=True).click()
    page.get_by_role('button', name='原退库事实纠错（影子记录）', exact=True).click()
    dialog=page.get_by_role('dialog', name='退库纠错与漏记补录 · 影子记录', exact=True)
    section=dialog.locator('article.supply-receipt').filter(has_text=case_reason).get_by_role('region', name='漏记补物受控入账', exact=True)
    expect(section).to_be_visible()
    return dialog,section

def close(page):
    page.get_by_role('dialog').last.get_by_role('button',name='关闭',exact=True).click()

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,config['administrator'] if pilot else 'manager',config['administratorPassword'] if pilot else config['developmentPassword'])
    me=get(manager,'/auth/me');assert me['development'] is not pilot
    original=next(row['id'] for row in me['properties'] if row['code']==('PILOT-01' if pilot else 'DEMO-01'))
    store=original if pilot else post(manager,f'/properties/{original}/administration/stores',{'code':'00-COUNTOMIT-'+suffix,'name':'实盘吸收漏记验收 '+suffix,'roomCount':1,'note':'非真实酒店业务'})['id']
    base=f'/properties/{store}';actors={};grants=[]
    try:
        for label,role in [('worker','STAFF'),('verifier','MANAGER'),('approver','MANAGER'),('countowner','MANAGER'),('corrector','MANAGER')]:
            username='countomit.'+label+'.'+suffix;temporary='Initial_'+uuid4().hex;password='Changed_'+uuid4().hex
            uid=post(manager,base+'/administration/users',{'username':username,'displayName':label+'漏记合成岗位 '+suffix,'temporaryPassword':temporary,'role':role,'note':'本轮合成验收后撤销岗位'})['id'];grants.append((uid,role))
            page=login(browser,username,temporary);post(page,'/auth/password',{'currentPassword':temporary,'newPassword':password});page.context.close();actors[label]=(login(browser,username,password),uid)
        worker,worker_id=actors['worker'];verifier,verifier_id=actors['verifier'];approver,approver_id=actors['approver'];countowner,countowner_id=actors['countowner'];corrector,corrector_id=actors['corrector']
        for page in [manager,worker,verifier,approver,countowner,corrector]:
            page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store)
        cart=post(manager,base+'/catalog/locations',{'name':'漏记原工作车 '+suffix,'kind':'STORE'})['id']
        item=post(manager,base+'/catalog/items',{'code':'OMITTED-'+suffix,'name':'漏记验收水 '+suffix,'unit':'瓶','referencePrice':2,'minimumQuantity':0})['id']
        post(manager,base+'/stock-movements',{'itemId':item,'toLocationId':cart,'kind':'RECEIPT','quantity':10,'note':'本机合成期初，不代表真实酒店库存'})
        standard=post(manager,base+'/catalog/templates',{'title':'漏记合成标准 '+suffix,'kind':'QUALITY','items':[{'key':'surface','label':'可见表面','standard':'合成现场条件'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'合成标准，现场另验'})
        def version(task):return get(manager,base+f'/tasks/{task}')['version']
        def supply(task):return get(manager,base+f'/tasks/{task}/cleaning/supplies')
        def create(label,amount):
            room=post(manager,base+'/catalog/locations',{'name':label+'房 '+suffix,'kind':'ROOM'})['id'];title=label+'漏记补物 '+suffix
            task=post(manager,base+'/tasks',{'locationId':room,'title':title,'description':'本机合成实际漏记，不是酒店业务事实','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()})['id']
            post(manager,base+f'/tasks/{task}/cleaning',{'version':0,'cleaningType':'CHECKOUT','sourceReference':'合成人工前台凭单','selfTemplateId':standard,'spotTemplateId':standard})
            post(manager,base+f'/tasks/{task}/transitions',{'version':version(task),'action':'ASSIGN','assigneeId':worker_id,'note':'合成岗位派工'})
            post(manager,base+f'/tasks/{task}/cleaning/supplies/approve',{'version':version(task),'storeId':cart,'note':'合成原批准清单','items':[{'itemId':item,'suggestedQuantity':amount,'requiredForAcceptance':False}]})
            post(worker,base+f'/tasks/{task}/cleaning/start',{'version':version(task)})
            plan=supply(task)['items'][0]['id']
            post(worker,base+f'/tasks/{task}/cleaning/supplies/initial',{'version':version(task),'round':1,'note':'原首次报缺货，后核对实际漏记','lines':[{'planItemId':plan,'placedQuantity':0,'missingQuantity':amount,'note':'合成原记录，保留原文'}]})
            return task,plan,title
        def verified(plan,reason):
            endpoint=base+'/material-correction-cases';source=get(worker,endpoint+'/source/OMITTED_PLACEMENT/'+plan)
            case=post(worker,endpoint,{'kind':'OMITTED_PLACEMENT','sourceId':plan,'sourceSha256':source['sourceSha256'],'quantity':1,'actualAt':datetime.now(timezone.utc).isoformat(),'reason':reason,'evidence':'逐项核对已放入房间但遗漏记录，未重复扣账','confirmedShadowOnly':True})['id']
            post(verifier,endpoint+f'/{case}/verify',{'version':0,'note':'独立核对实际漏记事实，入账另行确认','mainLedgerReference':'LOCAL-FACT-'+suffix});return case
        def supplement(task,plan,quantity,status=200):
            return post(worker,base+f'/tasks/{task}/cleaning/supplies/supplement',{'version':version(task),'round':1,'note':'另一次真实补送合成记录','lines':[{'planItemId':plan,'placedQuantity':quantity,'missingQuantity':0,'note':'本次确有实物补送'}]},status)
        def balance():return next(row['quantity'] for row in get(manager,base+'/stock')['balances'] if row['item_id']==item and row['location_id']==cart)
        task,plan,title=create('实盘吸收房',3);case_reason='实盘吸收实际漏记 '+suffix;case=verified(plan,case_reason)
        def count():
            cid=post(manager,base+'/stock-counts',{'itemId':item,'locationId':cart})['id'];post(manager,base+f'/stock-counts/{cid}/submit',{'version':0,'countedQuantity':9,'note':'原漏记实际出库已由本次清点重定余额'});post(countowner,base+f'/stock-counts/{cid}/approve',{'version':1,'note':'独立核对原库位实际清点凭单'});return cid
        first_count=count();original_receipts=supply(task)['records'];assert balance()==9
        dialog,section=open_case(manager);section.get_by_role('button',name='预览漏记补物入账影响',exact=True).click();expect(section.get_by_role('alert')).to_contain_text('禁止直接重复扣库存');section.get_by_role('button',name='关联实盘确认漏记补放',exact=True).click();form=section.locator('.omitted-posting-form');expect(form).to_contain_text(first_count);expect(form).to_contain_text('本次不重复扣库存')
        def fill(form):
            form.get_by_label('漏记补物入账处理依据',exact=True).fill('核对原漏记实际已放入和最新实盘已吸收出库，本次只确认净补放，不重复扣库存')
            form.get_by_label('漏记酒店主账处理或待处理凭单编号',exact=True).fill('LOCAL-COUNTOMIT-'+suffix)
        fill(form);form.get_by_role('button',name='申请实盘吸收漏记确认',exact=True).click();assert not form.get_by_role('checkbox').evaluate('(el)=>el.checkValidity()');assert get(manager,base+'/material-omitted-postings?caseId='+case)['total']==0
        checks.append('Direct deduction is blocked after count and explicit linked-count confirmation is required')
        form.get_by_role('checkbox').check();form.get_by_role('button',name='申请实盘吸收漏记确认',exact=True).click();expect(section).to_contain_text('待独立批准漏记入账');stale=get(manager,base+'/material-omitted-postings?caseId='+case)['records'][0]['id'];assert balance()==9 and supply(task)['items'][0]['outstanding_quantity']==3
        post(countowner,base+f'/material-omitted-postings/{stale}/approve',{'version':0,'note':'实盘批准人不得自审原实盘吸收确认','confirmedOriginalShortage':True},409,countowner_id);close(manager)
        checks.append('Request changes no stock or shortage and count participants cannot approve absorption')
        latest_count=count();dialog,section=open_case(approver);approver.once('dialog',lambda d:d.accept('新实盘已产生，旧申请须退回核对'));section.get_by_role('button',name='独立批准漏记补物入账',exact=True).click();expect(section.get_by_role('alert')).to_contain_text('已变化');approver.once('dialog',lambda d:d.accept('保留旧实盘依据，退回重申'));section.get_by_role('button',name='退回漏记补物入账',exact=True).click();expect(section).to_contain_text('已退回漏记入账');close(approver)
        dialog,section=open_case(manager);section.get_by_role('button',name='预览漏记补物入账影响',exact=True).click();section.get_by_role('button',name='关联实盘确认漏记补放',exact=True).click();form=section.locator('.omitted-posting-form');expect(form).to_contain_text(latest_count);fill(form);form.get_by_role('checkbox').check();form.get_by_role('button',name='申请实盘吸收漏记确认',exact=True).click();expect(section).to_contain_text('待独立批准漏记入账');posting=next(row['id'] for row in get(manager,base+'/material-omitted-postings?caseId='+case)['records'] if row['status']=='REVIEW');close(manager)
        checks.append('Latest zero-difference count invalidates stale source; old count is preserved through rejection and resubmission')
        before=get(manager,base+'/stock')['balances'];dialog,section=open_case(approver);route=BASE+'/api'+base+f'/material-omitted-postings/{posting}/approve';keys=[]
        def lost(request):
            if request.request.method=='POST':keys.append(request.request.headers['idempotency-key']);request.fetch();request.abort('failed')
            else:request.continue_()
        approver.route(route,lost);approver.once('dialog',lambda d:d.accept('独立核对原漏记、实盘吸收及主账凭单，不重复扣库存'))
        with approver.expect_event('requestfailed',predicate=lambda r:r.url==route and r.method=='POST'):section.get_by_role('button',name='独立批准漏记补物入账',exact=True).click()
        expect(section.get_by_role('alert')).to_be_visible();approver.unroute(route);section.get_by_role('button',name='刷新原漏记入账记录',exact=True).click();expect(section).to_contain_text('已关联实盘确认净补放 · 未重复扣库存');assert get(manager,base+'/stock')['balances']==before
        current=supply(task);assert current['items'][0]['omitted_posted_quantity']==1 and current['items'][0]['outstanding_quantity']==2 and current['records']==original_receipts;close(approver)
        checks.append('Lost approval response reconciles to one absorbed placement with unchanged stock balance and version and reduced shortage')
        receipt=approver.request.get(BASE+'/api'+base+f'/material-omitted-postings/{posting}/commands/approve/{keys[0]}',headers={'X-Expected-Actor':approver_id});assert receipt.status==200 and 'no-store' in receipt.headers['cache-control'];movement=receipt.json()['result']['movementId']
        row=next(row for row in get(manager,base+'/stock-movements') if row['id']==movement);assert row['kind']=='COUNTED_CONSUME' and row['quantity']==1 and row['reference_unit_price']==2
        day=datetime.now().strftime('%Y-%m-%d');report=get(manager,base+f'/reports/consumption?start={day}&end={day}')['records'];assert len([row for row in report if row['id']==movement and row['source_kind']=='COUNTED_CONSUME'])==1
        checks.append('Original private command receipt and report retain one explicitly labelled no-deduction consumption fact')
        dialog,section=open_case(corrector);region=section.get_by_role('region',name='已入账漏记多记纠正',exact=True);region.get_by_role('button',name='预览已入账漏记纠正',exact=True).click();expect(region.get_by_role('alert')).to_contain_text('禁止重复恢复库存');region.get_by_role('button',name='关联最新实盘核对纠正',exact=True).click();form=region.locator('.omitted-reversal-form');form.get_by_label('本次漏记入账多记纠正数量',exact=True).fill('1');form.get_by_label('漏记入账多记纠正原因',exact=True).fill('实盘吸收确认本身发现多记，恢复待补而不增加库存');form.get_by_label('原入账误记核对证据',exact=True).fill('重新核对原补放记录，非实际退回');form.get_by_label('纠正酒店主账处理或待处理凭单编号',exact=True).fill('LOCAL-COUNTOMIT-REV-'+suffix);form.get_by_role('checkbox').check();form.get_by_role('button',name='申请已入账漏记多记纠正',exact=True).click();expect(region).to_contain_text('待独立核对漏记入账纠正');correction=get(manager,base+'/material-omitted-reversals?postingId='+posting)['records'][0]['id'];close(corrector)
        # The correction applicant is not its decider; original fact, posting and count actors are also excluded.
        new_username='countomit.reviewer.'+suffix;temporary='Initial_'+uuid4().hex;new_password='Changed_'+uuid4().hex
        correction_reviewer_id=post(manager,base+'/administration/users',{'username':new_username,'displayName':'纠正独立审核合成岗位 '+suffix,'temporaryPassword':temporary,'role':'MANAGER','note':'本轮合成验收后撤销'})['id'];grants.append((correction_reviewer_id,'MANAGER'));reviewer=login(browser,new_username,temporary);post(reviewer,'/auth/password',{'currentPassword':temporary,'newPassword':new_password});reviewer.context.close();reviewer=login(browser,new_username,new_password)
        before=get(manager,base+'/stock')['balances'];post(reviewer,base+f'/material-omitted-reversals/{correction}/approve',{'version':0,'note':'独立核对原实盘吸收边界，只恢复待补、不增加库存','confirmedTreatment':True},actor=correction_reviewer_id);assert get(manager,base+'/stock')['balances']==before;assert supply(task)['items'][0]['outstanding_quantity']==3
        checks.append('Correcting an absorbed fact must retain a count link and cannot invent a stock credit')
        dialog,section=open_case(manager);expect(section).to_contain_text('当前有效 0');manager.set_viewport_size({'width':390,'height':844});section.get_by_text('已关联实盘确认净补放 · 未重复扣库存',exact=True).scroll_into_view_if_needed();dialog.screenshot(path=str(OUT/('218-pilot-counted-omitted.png' if pilot else '217-counted-omitted.png')));assert manager.evaluate('document.documentElement.scrollWidth<=innerWidth+1');close(manager)
        supplement(task,plan,1);assert balance()==8 and supply(task)['items'][0]['outstanding_quantity']==2;assert supply(task)['items'][0]['omitted_posted_quantity']==0
        assert not [row for row in get(manager,base+'/stock-movements') if row['item_id']==item and row['kind']=='OMITTED_REVERSAL']
        checks.append('Subsequent real delivery stays separate from absorbed and corrected facts with no fake stock return')
        assert not errors,errors;checks.append('No page errors or mobile overflow; original receipts and all count history remain readable')
        posted=next(row for row in get(manager,base+'/material-omitted-postings?caseId='+case)['records'] if row['id']==posting)
        (ROOT/('.local/pilot/counted-omitted-objects.json' if pilot else '.local/counted-omitted-objects.json')).write_text(json.dumps({'store':store,'task':task,'plan':plan,'item':item,'cart':cart,'case':case,'posting':posting,'stalePosting':stale,'movement':movement,'count':latest_count,'oldCount':first_count,'correction':correction,'sourceSha256':posted['source_sha256'],'expectedBalance':8,'expectedRemaining':2}),encoding='utf-8')
    finally:
        for uid,role in reversed(grants):
            member=next(row for row in get(manager,base+'/administration')['members'] if row['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'实盘吸收漏记合成验收结束，撤销岗位'})
    (OUT/('pilot-counted-omitted-result.json' if pilot else 'counted-omitted-result.json')).write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'labelled loopback HTTPS' if pilot else 'synthetic development'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
