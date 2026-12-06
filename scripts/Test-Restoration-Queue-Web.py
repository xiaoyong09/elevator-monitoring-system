"""Synthetic cross-task original restoration queue acceptance; --pilot is labelled loopback HTTPS only."""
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

def get(page, path, status=200):
    response = page.request.get(BASE + '/api' + path)
    assert response.status == status, f'{path}: HTTP {response.status}'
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

def open_queue(page,reload=False):
    if reload:page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('当前门店',exact=True).select_option(store)
    page.locator('nav').get_by_role('button',name='待办与通知',exact=True).click()
    page.get_by_role('button',name='补物纠错待办',exact=True).click()
    q=page.get_by_role('dialog',name='补物纠错待办',exact=True)
    expect(q.locator('.correction-queue-summary')).not_to_contain_text('—')
    return q

def filter_queue(q,status='REVIEW'):
    q.get_by_label('纠错状态',exact=True).select_option(status)
    q.get_by_label('纠错类型',exact=True).select_option('RESTORATION')
    q.get_by_label('搜索房间、任务或物品',exact=True).fill(suffix)
    q.get_by_role('button',name='筛选纠错记录',exact=True).click()

def open_detail(q,id):
    row=q.locator('.correction-queue-row').filter(has_text='原补物冲正过量恢复')
    expect(row).to_have_count(1);row.get_by_role('button',name='查看原申请与核对',exact=True).click()
    d=q.get_by_role('region',name='原补物恢复申请详情',exact=True)
    expect(d).to_contain_text(id)
    return d

def close(page):page.get_by_role('dialog').get_by_role('button',name='关闭',exact=True).click()

def command(page,button,method='POST',status=200):
    with page.expect_response(lambda r:r.request.method==method and '/supply-reinstatements' in r.url) as result:button.click()
    assert result.value.status==status,result.value.text();page.wait_for_load_state('networkidle')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,config['administrator'] if pilot else 'manager',config['administratorPassword'] if pilot else config['developmentPassword'])
    me=get(manager,'/auth/me');assert me['development'] is not pilot;original=next(row['id'] for row in me['properties'] if row['code']==('PILOT-01' if pilot else 'DEMO-01'))
    store=original if pilot else post(manager,f'/properties/{original}/administration/stores',{'code':'00-RESTOREQUEUE-'+suffix,'name':'恢复待办合成验收 '+suffix,'roomCount':1,'note':'非真实酒店业务'})['id'];base=f'/properties/{store}';actors={};grants=[]
    try:
        for label,role in [('worker','STAFF'),('verifier','MANAGER'),('restorer','MANAGER'),('supervisor','SUPERVISOR')]:
            username='restorequeue.'+label+'.'+suffix;temporary='Initial_'+uuid4().hex;password='Changed_'+uuid4().hex
            uid=post(manager,base+'/administration/users',{'username':username,'displayName':label+'纠正合成岗位 '+suffix,'temporaryPassword':temporary,'role':role,'note':'本轮合成验收后撤销岗位'})['id'];grants.append((uid,role));page=login(browser,username,temporary);post(page,'/auth/password',{'currentPassword':temporary,'newPassword':password});page.context.close();actors[label]=(login(browser,username,password),uid)
        worker,worker_id=actors['worker'];verifier,verifier_id=actors['verifier'];restorer,restorer_id=actors['restorer']
        supervisor,supervisor_id=actors['supervisor']
        for page in [manager,worker,verifier,restorer,supervisor]:page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store)
        cart=post(manager,base+'/catalog/locations',{'name':'纠正原工作车 '+suffix,'kind':'STORE'})['id'];item=post(manager,base+'/catalog/items',{'code':'RESTOREQUEUE-'+suffix,'name':'补物冲正恢复验收水 '+suffix,'unit':'瓶','referencePrice':2,'minimumQuantity':0})['id'];post(manager,base+'/stock-movements',{'itemId':item,'toLocationId':cart,'kind':'RECEIPT','quantity':10,'note':'本机合成期初'})
        standard=post(manager,base+'/catalog/templates',{'title':'纠正合成标准 '+suffix,'kind':'QUALITY','items':[{'key':'surface','label':'表面','standard':'合成现场条件'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','MANAGER'],'modes':['SELF','SPOT']}})['id'];post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'合成标准，现场另验'})
        room=post(manager,base+'/catalog/locations',{'name':'纠正合成客房 '+suffix,'kind':'ROOM'})['id'];task=post(manager,base+'/tasks',{'locationId':room,'title':'原补物冲正恢复 '+suffix,'description':'合成事实，非真实酒店记录','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()})['id']
        def version():return get(manager,base+f'/tasks/{task}')['version']
        def supply():return get(manager,base+f'/tasks/{task}/cleaning/supplies')
        def balance():return next(row['quantity'] for row in get(manager,base+'/stock')['balances'] if row['item_id']==item and row['location_id']==cart)
        post(manager,base+f'/tasks/{task}/cleaning',{'version':0,'cleaningType':'CHECKOUT','sourceReference':'合成人工前台凭单','selfTemplateId':standard,'spotTemplateId':standard});post(manager,base+f'/tasks/{task}/transitions',{'version':version(),'action':'ASSIGN','assigneeId':worker_id,'note':'合成派工'})
        post(manager,base+f'/tasks/{task}/cleaning/supplies/approve',{'version':version(),'storeId':cart,'note':'合成原批准清单','items':[{'itemId':item,'suggestedQuantity':4,'requiredForAcceptance':False}]});post(worker,base+f'/tasks/{task}/cleaning/start',{'version':version()});plan=supply()['items'][0]['id']
        title='原补物冲正恢复 '+suffix
        post(worker,base+f'/tasks/{task}/cleaning/supplies/initial',{'version':version(),'round':1,'note':'原首次登记全部补放','lines':[{'planItemId':plan,'placedQuantity':4,'missingQuantity':0,'note':'原记录保留'}]})
        original_receipts=supply()['records']
        line=original_receipts[0]['lines'][0]['id'];reversals=base+f'/tasks/{task}/cleaning/supply-placement-reversals';restores=base+'/supply-reinstatements'
        snap=get(worker,reversals+'/source/'+line);case_reason='合成原补物误冲正三瓶 '+suffix
        reversal=post(worker,reversals,{'receiptLineId':line,'quantity':3,'restoreMissing':2,'sourceSha256':snap['sourceSha256'],'reason':case_reason,'evidence':'合成原误判未放入，后续恢复另留痕','confirmedNotIssued':True})['id']
        post(manager,reversals+f'/{reversal}/approve',{'version':0,'note':'合成原冲正批准'})
        original_reversal=next(r for r in get(manager,reversals)['records'] if r['id']==reversal)
        assert balance()==9 and supply()['items'][0]['outstanding_quantity']==2
        queue=base+'/supply-corrections'
        def restore():
            snap=get(manager,restores+'/source/'+reversal)
            return post(manager,restores,{'reversalId':reversal,'quantity':1,'shortageQuantity':0,'sourceSha256':snap['sourceSha256'],'reason':'合成恢复待办 '+suffix,'evidence':'核对原真实放入与原冲正，独立恢复','ledgerReference':'LOCAL-QUEUE-'+suffix,'confirmedOriginalPlacement':True},actor=me['id'])['id']
        first=restore();original_source=get(manager,queue+'/RESTORATION/'+first)['sourceSha256']
        q=open_queue(manager);filter_queue(q);d=open_detail(q,first)
        expect(d.get_by_role('button',name='独立批准原补物冲正恢复',exact=True)).to_have_count(0)
        expect(d).to_contain_text('原冲正编号 '+reversal);expect(d).to_contain_text('原参考单价 2')
        q.get_by_label('纠错处理范围',exact=True).select_option('TO_REVIEW');expect(q.locator('.correction-queue-row')).to_have_count(0);close(manager)
        checks.append('Restoration is discoverable across tasks, retains original reversal/price/evidence, and excludes its original approver consistently')
        q=open_queue(supervisor);expect(q.get_by_label('纠错类型',exact=True).locator('option[value="RESTORATION"]')).to_have_count(0);close(supervisor)
        for page in [supervisor,worker]:
            assert get(page,queue+'?kind=RESTORATION')['total']==0
            get(page,queue+'/RESTORATION/'+first,404)
        checks.append('Supervisor and original worker receive no restoration rows or private detail, including direct known-ID requests')
        q=open_queue(restorer);filter_queue(q);d=open_detail(q,first);route=BASE+'/api'+restores+f'/{first}/approve';keys=[]
        def dropped(route):
            if route.request.method=='POST':keys.append(route.request.headers['idempotency-key']);route.abort('failed')
            else:route.continue_()
        restorer.route(route,dropped);restorer.once('dialog',lambda p:p.accept('独立核对原恢复，合成断网未送达'))
        with restorer.expect_event('requestfailed',predicate=lambda r:r.url==route and r.method=='POST'):d.get_by_role('button',name='独立批准原补物冲正恢复',exact=True).click()
        expect(d.get_by_label('补物冲正恢复原请求',exact=True)).to_be_visible();restorer.unroute(route)
        q=open_queue(restorer,True);d=q.get_by_role('region',name='原补物恢复申请详情',exact=True);expect(d).to_contain_text(keys[0])
        assert balance()==9
        def lost(route):
            if route.request.method=='POST':keys.append(route.request.headers['idempotency-key']);route.fetch();route.abort('failed')
            else:route.continue_()
        restorer.route(route,lost)
        with restorer.expect_event('requestfailed',predicate=lambda r:r.url==route and r.method=='POST'):d.get_by_role('button',name='按原编号重试补物恢复',exact=True).click()
        restorer.unroute(route);assert len(set(keys))==1
        q=open_queue(restorer,True);d=q.get_by_role('region',name='原补物恢复申请详情',exact=True);expect(d).to_contain_text(first);expect(d).to_contain_text(keys[0]);expect(d).to_contain_text('已核实生效')
        assert balance()==8
        checks.append('Dropped approval and lost retry response recover the same selected original after reload, even when committed rows leave the pending list')
        # The task entry reads the exact recovery slot created by the queue.
        d.get_by_role('button',name='打开原清洁任务',exact=True).click()
        task_dialog=restorer.get_by_role('dialog');task_dialog.get_by_role('button',name='核对实际补物误记冲正',exact=True).click()
        panel=task_dialog.locator('article.placement-reversal').filter(has_text=case_reason)
        panel.get_by_role('button',name='核对原补物冲正过量恢复',exact=True).click()
        expect(panel).to_contain_text(keys[0]);command(restorer,panel.get_by_role('button',name='查询原补物恢复结果',exact=True),'GET')
        expect(panel.get_by_label('补物冲正恢复原请求',exact=True)).to_have_count(0);close(restorer)
        assert get(manager,queue+'/RESTORATION/'+first)['sourceSha256']==original_source
        assert len([r for r in get(manager,base+'/stock-movements') if r['item_id']==item and r['kind']=='SUPPLY_REINSTATEMENT'])==1
        checks.append('Queue and original-task entries share private original receipt; confirmation produces one debit and leaves saved evidence immutable')
        # The first non-shortage share is fully restored; remaining requests must reduce shortage.
        def shortage_restore():
            snap=get(manager,restores+'/source/'+reversal)
            return post(manager,restores,{'reversalId':reversal,'quantity':1,'shortageQuantity':1,'sourceSha256':snap['sourceSha256'],'reason':'合成待补份额恢复 '+suffix,'evidence':'核对原待补与真实放入','ledgerReference':'LOCAL-QUEUE-SHORT-'+suffix,'confirmedOriginalPlacement':True},actor=me['id'])['id']
        stale=shortage_restore();post(manager,base+'/stock-movements',{'itemId':item,'toLocationId':cart,'kind':'RECEIPT','quantity':1,'note':'合成来源变化，旧恢复不可批准'})
        q=open_queue(restorer);filter_queue(q);d=open_detail(q,stale);expect(d).to_contain_text('来源已变化');expect(d.get_by_role('button',name='独立批准原补物冲正恢复',exact=True)).to_be_disabled()
        d.get_by_role('button',name='检查可用独立复核人',exact=True).click();expect(d).to_contain_text('可联系：')
        restorer.once('dialog',lambda p:p.accept('旧来源失效，独立退回保留原证据'));command(restorer,d.get_by_role('button',name='退回原补物冲正恢复',exact=True));expect(q.get_by_role('region',name='原补物恢复申请详情',exact=True)).to_contain_text('已退回');close(restorer)
        checks.append('Source changes disable queue approval while original request remains independently rejectable with reviewer preflight')
        for _ in range(21):
            history=shortage_restore();post(manager,restores+f'/{history}/cancel',{'version':0,'note':'合成分页历史，仅撤回本申请','confirmedTreatment':True},actor=me['id'])
        q=open_queue(manager);filter_queue(q,'CANCELLED');expect(q.locator('.correction-queue-row')).to_have_count(20)
        q.get_by_role('button',name='纠错下一页',exact=True).click();expect(q.locator('.correction-queue-row')).to_have_count(1)
        q.get_by_label('搜索房间、任务或物品',exact=True).fill('%');q.get_by_role('button',name='筛选纠错记录',exact=True).click();expect(q.locator('.correction-queue-row')).to_have_count(0);close(manager)
        checks.append('Restoration history paginates beyond twenty records; literal wildcard search returns none without leaking another task')
        pending=shortage_restore();q=open_queue(restorer);filter_queue(q);d=open_detail(q,pending)
        restorer.set_viewport_size({'width':390,'height':844});d.scroll_into_view_if_needed();d.screenshot(path=str(OUT/('226-pilot-restoration-queue.png' if pilot else '225-restoration-queue.png')));assert restorer.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        # Refresh current identity after a management downgrade clears private pending bodies and selected IDs.
        member=next(m for m in get(manager,base+'/administration')['members'] if m['id']==restorer_id)
        post(manager,base+f'/administration/members/{restorer_id}',{'version':member['version'],'role':'SUPERVISOR','enabled':True,'note':'合成岗位降权即时验证'})
        get(restorer,queue+'/RESTORATION/'+pending,404)
        restorer.evaluate("window.dispatchEvent(new Event('ops-permissions-changed'))")
        expect(restorer.get_by_role('region',name='原补物恢复申请详情',exact=True)).to_have_count(0)
        assert restorer.evaluate("Object.keys(sessionStorage).every(k=>!k.startsWith('hotel-placement-restoration-v1:'))")
        close(restorer);post(manager,restores+f'/{pending}/cancel',{'version':0,'note':'合成降权验证结束撤回原申请','confirmedTreatment':True},actor=me['id'])
        checks.append('390px view fits; manager downgrade clears saved recovery/selection and removes restoration detail in the existing session')
        assert not errors,errors
        (ROOT/('.local/pilot/restoration-queue-objects.json' if pilot else '.local/restoration-queue-objects.json')).write_text(json.dumps({'store':store,'task':task,'item':item,'itemName':'补物冲正恢复验收水 '+suffix,'cart':cart,'reversal':reversal,'first':first,'stale':stale,'cancelled':pending,'expectedBalance':9,'sourceSha256':original_source}),encoding='utf-8')
    finally:
        for uid,role in reversed(grants):
            member=next(row for row in get(manager,base+'/administration')['members'] if row['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'跨任务恢复待办合成验收结束，撤销专用岗位'})
    (OUT/('pilot-restoration-queue-result.json' if pilot else 'restoration-queue-result.json')).write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'labelled loopback HTTPS' if pilot else 'synthetic development'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
