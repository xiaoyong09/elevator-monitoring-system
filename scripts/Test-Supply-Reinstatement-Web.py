"""Synthetic original placement restoration acceptance; --pilot is labelled loopback HTTPS only."""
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
    page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('当前门店',exact=True).select_option(store)
    page.locator('nav').get_by_role('button',name='任务与客需',exact=True).click()
    page.get_by_role('button',name=title,exact=True).click()
    dialog=page.get_by_role('dialog')
    dialog.get_by_role('button',name='核对实际补物误记冲正',exact=True).click()
    parent=dialog.locator('article.placement-reversal').filter(has_text=case_reason)
    parent.get_by_role('button',name='核对原补物冲正过量恢复',exact=True).click()
    region=parent.get_by_role('region',name='原补物冲正过量恢复',exact=True)
    expect(region).to_contain_text('原冲正尚未恢复量')
    return dialog,region

def fill(region,q=1,missing=0):
    form=region.locator('.supply-reinstatement-form')
    form.get_by_label('恢复原真实补放数量',exact=True).fill(str(q))
    form.get_by_label('其中减少原冲正恢复的待补数量',exact=True).fill(str(missing))
    form.get_by_label('原补物冲正过量原因',exact=True).fill('合成误冲正过量，恢复原真实补放')
    form.get_by_label('原真实补放及误冲正核对证据',exact=True).fill('逐项核对原客房凭单、原冲正和实盘')
    form.get_by_label('酒店主账处理或待处理凭单编号',exact=True).fill('LOCAL-PLACERESTORE-'+suffix)
    form.get_by_role('checkbox',name='已核对原冲正过量和原真实补放；本次不是新增补送',exact=True).check()
    return form

def click_server(page,button,method='POST',status=200):
    with page.expect_response(lambda r:r.request.method==method and '/api/properties/' in r.url and '/supply-reinstatements' in r.url) as result:
        button.click()
    assert result.value.status==status,result.value.text()
    page.wait_for_load_state('networkidle')

def close(page):page.get_by_role('dialog').get_by_role('button',name='关闭',exact=True).click()

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,config['administrator'] if pilot else 'manager',config['administratorPassword'] if pilot else config['developmentPassword'])
    me=get(manager,'/auth/me');assert me['development'] is not pilot;original=next(row['id'] for row in me['properties'] if row['code']==('PILOT-01' if pilot else 'DEMO-01'))
    store=original if pilot else post(manager,f'/properties/{original}/administration/stores',{'code':'00-PLACERESTORE-'+suffix,'name':'补物冲正恢复合成验收 '+suffix,'roomCount':1,'note':'非真实酒店业务'})['id'];base=f'/properties/{store}';actors={};grants=[]
    try:
        for label,role in [('worker','STAFF'),('verifier','MANAGER'),('restorer','MANAGER')]:
            username='placerestore.'+label+'.'+suffix;temporary='Initial_'+uuid4().hex;password='Changed_'+uuid4().hex
            uid=post(manager,base+'/administration/users',{'username':username,'displayName':label+'纠正合成岗位 '+suffix,'temporaryPassword':temporary,'role':role,'note':'本轮合成验收后撤销岗位'})['id'];grants.append((uid,role));page=login(browser,username,temporary);post(page,'/auth/password',{'currentPassword':temporary,'newPassword':password});page.context.close();actors[label]=(login(browser,username,password),uid)
        worker,worker_id=actors['worker'];verifier,verifier_id=actors['verifier'];restorer,restorer_id=actors['restorer']
        for page in [manager,worker,verifier,restorer]:page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store)
        cart=post(manager,base+'/catalog/locations',{'name':'纠正原工作车 '+suffix,'kind':'STORE'})['id'];item=post(manager,base+'/catalog/items',{'code':'PLACERESTORE-'+suffix,'name':'补物冲正恢复验收水 '+suffix,'unit':'瓶','referencePrice':2,'minimumQuantity':0})['id'];post(manager,base+'/stock-movements',{'itemId':item,'toLocationId':cart,'kind':'RECEIPT','quantity':10,'note':'本机合成期初'})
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
        dialog,region=open_case(manager)
        region.get_by_role('button',name='预览原补物冲正恢复',exact=True).click();form=fill(region)
        # A request that never reaches the server retains its original number across reload.
        route=BASE+'/api'+restores;keys=[]
        def dropped(route):
            if route.request.method=='POST':keys.append(route.request.headers['idempotency-key']);route.abort('failed')
            else:route.continue_()
        manager.route(route,dropped)
        with manager.expect_event('requestfailed',predicate=lambda r:r.url==route and r.method=='POST'):
            form.get_by_role('button',name='申请原补物冲正恢复',exact=True).click()
        expect(region.get_by_label('补物冲正恢复原请求',exact=True)).to_be_visible();manager.unroute(route)
        dialog,region=open_case(manager)
        expect(region).to_contain_text(keys[0]);click_server(manager,region.get_by_role('button',name='查询原补物恢复结果',exact=True),'GET')
        expect(region.get_by_role('alert')).to_contain_text('未查到')
        # Expired bodies are scrubbed, while the receipt and controlled stop remain available.
        manager.evaluate("""()=>{for(const k of Object.keys(sessionStorage)){if(k.startsWith('hotel-placement-restoration-v1:')){const p=JSON.parse(sessionStorage.getItem(k));p.created=Date.now()-90000000;sessionStorage.setItem(k,JSON.stringify(p));}}}""")
        dialog,region=open_case(manager)
        expect(region).to_contain_text('原正文已超过24小时保留期')
        expect(region.get_by_role('button',name='按原编号重试补物恢复',exact=True)).to_be_disabled()
        click_server(manager,region.get_by_role('button',name='停止原补物恢复请求',exact=True))
        expect(region.get_by_label('补物冲正恢复原请求',exact=True)).to_have_count(0)
        receipt=manager.request.get(BASE+'/api'+restores+'/commands/request/'+keys[0],headers={'X-Expected-Actor':me['id']})
        assert receipt.json()['state']=='CANCELLED'
        assert get(manager,restores+'?reversalId='+reversal)['total']==0
        checks.append('Dropped request survives reload; expired body is scrubbed; server stop fences delayed submission')
        dialog,region=open_case(manager);region.get_by_role('button',name='预览原补物冲正恢复',exact=True).click();form=fill(region)
        manager.route(route,dropped)
        with manager.expect_event('requestfailed',predicate=lambda r:r.url==route and r.method=='POST'):
            form.get_by_role('button',name='申请原补物冲正恢复',exact=True).click()
        expect(region.get_by_label('补物冲正恢复原请求',exact=True)).to_be_visible();manager.unroute(route)
        original_key=keys[-1];dialog,region=open_case(manager)
        click_server(manager,region.get_by_role('button',name='按原编号重试补物恢复',exact=True))
        dialog,region=open_case(manager);expect(region).to_contain_text('待独立批准补物冲正恢复')
        direct=next(r['id'] for r in get(manager,restores+'?reversalId='+reversal)['records'] if r['status']=='REVIEW')
        assert balance()==9
        assert region.get_by_role('button',name='独立批准原补物冲正恢复',exact=True).count()==0
        region.get_by_role('button',name='检查可用独立复核人',exact=True).click();expect(region).to_contain_text('可联系：')
        assert any(r['id']==restorer_id for r in get(manager,base+'/correction-reviewers/placement-restoration/'+direct)['records'])
        checks.append('Same-key retry creates one request without stock changes and original reversal approver cannot self-review')
        dialog,region=open_case(restorer);route=BASE+'/api'+restores+f'/{direct}/approve';approval_keys=[]
        def lost(route):
            if route.request.method=='POST':approval_keys.append(route.request.headers['idempotency-key']);route.fetch();route.abort('failed')
            else:route.continue_()
        restorer.route(route,lost);restorer.once('dialog',lambda d:d.accept('独立核对原真实放入，原价扣回一瓶'))
        with restorer.expect_event('requestfailed',predicate=lambda r:r.url==route and r.method=='POST'):
            region.get_by_role('button',name='独立批准原补物冲正恢复',exact=True).click()
        expect(region.get_by_label('补物冲正恢复原请求',exact=True)).to_be_visible();restorer.unroute(route)
        dialog,region=open_case(restorer);expect(region).to_contain_text(approval_keys[0]);click_server(restorer,region.get_by_role('button',name='查询原补物恢复结果',exact=True),'GET')
        dialog,region=open_case(restorer);expect(region).to_contain_text('原冲正尚未恢复量 2')
        assert balance()==8 and supply()['items'][0]['placed_quantity']==2 and supply()['items'][0]['outstanding_quantity']==2
        receipt=restorer.request.get(BASE+'/api'+restores+f'/{direct}/commands/approve/'+approval_keys[0],headers={'X-Expected-Actor':restorer_id})
        assert 'no-store' in receipt.headers['cache-control'];assert receipt.json()['state']=='COMMITTED'
        direct_movement=receipt.json()['result']['movementId'];close(restorer)
        checks.append('Lost approval response reconciles through private receipt after full reload with exactly one debit')
        def count():
            cid=post(manager,base+'/stock-counts',{'itemId':item,'locationId':cart})['id'];post(manager,base+f'/stock-counts/{cid}/submit',{'version':0,'countedQuantity':8,'note':'合成实盘重定'})
            post(verifier,base+f'/stock-counts/{cid}/approve',{'version':1,'note':'独立核对实盘'});return cid
        old_count=count();dialog,region=open_case(manager);region.get_by_role('button',name='预览原补物冲正恢复',exact=True).click();expect(region.get_by_role('alert')).to_contain_text('禁止重复扣库存')
        region.get_by_role('button',name='关联最新实盘恢复原补物',exact=True).click();form=fill(region,1,1);form.get_by_role('checkbox',name='已核对实际清点覆盖原库存影响',exact=True).check();click_server(manager,form.get_by_role('button',name='申请原补物冲正恢复',exact=True))
        dialog,region=open_case(manager);expect(region).to_contain_text('待独立批准补物冲正恢复');close(manager)
        stale=next(r['id'] for r in get(manager,restores+'?reversalId='+reversal)['records'] if r['status']=='REVIEW');latest_count=count()
        dialog,region=open_case(restorer);restorer.once('dialog',lambda d:d.accept('新实盘变化不能沿用旧来源'));click_server(restorer,region.get_by_role('button',name='独立批准原补物冲正恢复',exact=True),status=409);expect(region.get_by_role('alert')).to_contain_text('已变化')
        click_server(restorer,region.get_by_role('button',name='停止原补物恢复请求',exact=True));dialog,region=open_case(restorer)
        restorer.once('dialog',lambda d:d.accept('退回旧实盘来源保留证据'));click_server(restorer,region.get_by_role('button',name='退回原补物冲正恢复',exact=True));dialog,region=open_case(restorer);expect(region).to_contain_text('补物冲正恢复已退回');close(restorer)
        checks.append('New count invalidates pending approval; stopped original command permits independent rejection without deleting evidence')
        dialog,region=open_case(manager);region.get_by_role('button',name='预览原补物冲正恢复',exact=True).click();region.get_by_role('button',name='关联最新实盘恢复原补物',exact=True).click();form=fill(region,1,1);form.get_by_role('checkbox',name='已核对实际清点覆盖原库存影响',exact=True).check();click_server(manager,form.get_by_role('button',name='申请原补物冲正恢复',exact=True))
        dialog,region=open_case(manager);expect(region).to_contain_text('待独立批准补物冲正恢复');close(manager)
        linked=next(r['id'] for r in get(manager,restores+'?reversalId='+reversal)['records'] if r['status']=='REVIEW');before=get(manager,base+'/stock')['balances']
        dialog,region=open_case(restorer);restorer.once('dialog',lambda d:d.accept('实盘已吸收不再扣库，只恢复补放减少原待补'));click_server(restorer,region.get_by_role('button',name='独立批准原补物冲正恢复',exact=True))
        dialog,region=open_case(restorer);expect(region).to_contain_text('原冲正尚未恢复量 1')
        assert get(manager,base+'/stock')['balances']==before and supply()['items'][0]['placed_quantity']==3 and supply()['items'][0]['outstanding_quantity']==1
        checks.append('Latest-count-linked restoration changes net placement and shortage once while stock quantity and version stay unchanged')
        restorer.set_viewport_size({'width':390,'height':844});region.scroll_into_view_if_needed();dialog.screenshot(path=str(OUT/('224-pilot-placement-restoration.png' if pilot else '223-placement-restoration.png')));assert restorer.evaluate('document.documentElement.scrollWidth<=innerWidth+1');close(restorer)
        post(worker,base+f'/tasks/{task}/cleaning/supplies/supplement',{'version':version(),'round':1,'note':'剩余真实缺货另行补送','lines':[{'planItemId':plan,'placedQuantity':1,'missingQuantity':0,'note':'合成真实补送一瓶'}]})
        assert balance()==7 and supply()['items'][0]['outstanding_quantity']==0
        after=next(r for r in get(manager,reversals)['records'] if r['id']==reversal)
        assert after['source_sha256']==original_reversal['source_sha256'] and after['stock_movement_id']==original_reversal['stock_movement_id'] and after['quantity']==3 and after['effective_quantity']==1
        assert supply()['records'][-1]['id']==original_receipts[0]['id']
        movements=[r for r in get(manager,base+'/stock-movements') if r['item_id']==item and r['kind']=='SUPPLY_REINSTATEMENT'];assert len(movements)==1 and movements[0]['id']==direct_movement
        checks.append('Original reversal and receipt stay immutable; real supplement remains separate; mobile view fits')
        assert not errors,errors;checks.append('No browser page errors; dedicated synthetic roles revoked in cleanup')
        (ROOT/('.local/pilot/placement-restoration-objects.json' if pilot else '.local/placement-restoration-objects.json')).write_text(json.dumps({'store':store,'task':task,'plan':plan,'item':item,'cart':cart,'line':line,'reversal':reversal,'direct':direct,'directMovement':direct_movement,'linked':linked,'stale':stale,'count':latest_count,'oldCount':old_count,'expectedBalance':7,'expectedRemaining':0,'expectedPlaced':4}),encoding='utf-8')
    finally:
        for uid,role in reversed(grants):
            member=next(row for row in get(manager,base+'/administration')['members'] if row['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'补物冲正恢复合成验收结束撤销专用岗位'})
    (OUT/('pilot-placement-restoration-result.json' if pilot else 'placement-restoration-result.json')).write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'labelled loopback HTTPS' if pilot else 'synthetic development'},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
