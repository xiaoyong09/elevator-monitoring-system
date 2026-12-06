"""Synthetic return correction restoration acceptance; --pilot is labelled loopback HTTPS only."""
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

def enter(page,reload=False):
    if not reload:page.get_by_role('button',name='刷新数据',exact=True).click()
    if reload:page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('当前门店',exact=True).select_option(store)
    page.locator('nav').get_by_role('button',name='耗材与库存',exact=True).click()

def open_original(page):
    enter(page,True);page.get_by_role('button',name='原退库事实纠错（影子记录）',exact=True).click()
    d=page.get_by_role('dialog',name='退库纠错与漏记补录 · 影子记录',exact=True)
    original=d.locator('article.supply-receipt').filter(has_text=case_reason).get_by_role('region',name='原退库受控入账',exact=True)
    original.get_by_role('button',name='核对原退库纠正过量恢复',exact=True).click()
    body=original.get_by_role('region',name='原退库恢复申请',exact=True);expect(body.get_by_role('button',name='刷新原退库恢复',exact=True)).to_be_visible()
    return d,body

def queue(page,status='ALL',reload=True):
    enter(page,reload);page.get_by_role('button',name='退库纠正恢复记录',exact=True).click()
    d=page.get_by_role('dialog',name='退库纠正恢复记录',exact=True);d.get_by_label('退库恢复状态',exact=True).select_option(status)
    return d

def record(dialog,id):
    row=dialog.locator('article.supply-receipt').filter(has_text='恢复申请编号 '+id).first
    expect(row).to_be_visible();return row

def fill(body):
    f=body.locator('.return-restoration-form')
    f.get_by_label('本次恢复原真实退库数量',exact=True).fill('1')
    f.get_by_label('原退库纠正过量原因',exact=True).fill('合成原纠正过量，应恢复原真实退库')
    f.get_by_label('原真实退库及逐端核对证据',exact=True).fill('逐端核对原退库、原纠正和实际清点时间')
    f.get_by_label('退库恢复酒店主账凭单编号',exact=True).fill('LOCAL-RETURN-RESTORE-'+suffix)
    f.get_by_role('checkbox').check();return f

def command(page,button,method='POST',status=200):
    with page.expect_response(lambda r:r.request.method==method and '/return-reinstatements' in r.url) as response:button.click()
    assert response.value.status==status,response.value.text();page.wait_for_load_state('networkidle')

def close(page):page.get_by_role('dialog').last.get_by_role('button',name='关闭',exact=True).click()

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,config['administrator'] if pilot else 'manager',config['administratorPassword'] if pilot else config['developmentPassword'])
    me=get(manager,'/auth/me');assert me['development'] is not pilot;original=next(row['id'] for row in me['properties'] if row['code']==('PILOT-01' if pilot else 'DEMO-01'))
    store=original if pilot else post(manager,f'/properties/{original}/administration/stores',{'code':'00-RETURN-RESTORE-'+suffix,'name':'原退库纠正恢复合成验收 '+suffix,'roomCount':1,'note':'非真实酒店业务'})['id'];base=f'/properties/{store}';actors={};grants=[]
    try:
        for label,role in [('clerk','STOREKEEPER'),('verifier','MANAGER'),('corrector','MANAGER'),('restorer','MANAGER')]:
            username='returnrestore.'+label+'.'+suffix;temporary='Initial_'+uuid4().hex;password='Changed_'+uuid4().hex
            uid=post(manager,base+'/administration/users',{'username':username,'displayName':label+'合成退库恢复岗位 '+suffix,'temporaryPassword':temporary,'role':role,'note':'本轮合成验收后撤销岗位'})['id'];grants.append((uid,role));page=login(browser,username,temporary);post(page,'/auth/password',{'currentPassword':temporary,'newPassword':password});page.context.close();actors[label]=(login(browser,username,password),uid)
        clerk,clerk_id=actors['clerk'];verifier,verifier_id=actors['verifier'];corrector,corrector_id=actors['corrector'];restorer,restorer_id=actors['restorer']
        for page in [manager,clerk,verifier,corrector,restorer]:enter(page)
        receiving=post(manager,base+'/catalog/locations',{'name':'恢复原接收库 '+suffix,'kind':'STORE'})['id'];sending=post(manager,base+'/catalog/locations',{'name':'恢复原工作车 '+suffix,'kind':'STORE'})['id']
        item_name='退库恢复验收水 '+suffix;item=post(manager,base+'/catalog/items',{'code':'RETURNRESTORE-'+suffix,'name':item_name,'unit':'瓶','referencePrice':2,'minimumQuantity':0})['id']
        post(manager,base+'/stock-movements',{'itemId':item,'toLocationId':receiving,'kind':'RECEIPT','quantity':10,'note':'合成期初十瓶'})
        transfer=post(manager,base+'/stock-movements',{'itemId':item,'fromLocationId':receiving,'toLocationId':sending,'kind':'TRANSFER','quantity':5,'note':'合成原领物'})['id']
        returned=post(manager,base+'/stock-movements',{'itemId':item,'fromLocationId':sending,'toLocationId':receiving,'kind':'RETURN','quantity':3,'sourceMovementId':transfer,'note':'合成原退库三瓶'})['id']
        cases=base+'/material-correction-cases';postings=base+'/material-return-postings';restores=base+'/return-reinstatements'
        case_reason='合成原退库多记核对 '+suffix;snap=get(clerk,cases+'/source/RETURN_FACT/'+returned)
        case=post(clerk,cases,{'kind':'RETURN_FACT','sourceId':returned,'sourceSha256':snap['sourceSha256'],'quantity':2,'actualAt':datetime.now(timezone.utc).isoformat(),'reason':case_reason,'evidence':'合成原误判退库未真实发生，后续恢复另留痕','confirmedShadowOnly':True})['id']
        post(verifier,cases+f'/{case}/verify',{'version':0,'note':'原事实独立核对','mainLedgerReference':'LOCAL-FACT-'+suffix})
        snap=get(manager,postings+'/source/'+case)
        posting=post(manager,postings,{'caseId':case,'sourceSha256':snap['sourceSha256'],'reason':'合成原纠正两瓶','ledgerReference':'LOCAL-CORRECT-'+suffix,'confirmedInternalPosting':True},actor=me['id'])['id']
        post(corrector,postings+f'/{posting}/approve',{'version':0,'note':'原纠正独立批准，原记录保留','confirmedOriginalPath':True},actor=corrector_id)
        original_posting=get(manager,postings+'?caseId='+case)['records'][0]
        def balances():return [next(r['quantity'] for r in get(manager,base+'/stock')['balances'] if r['item_id']==item and r['location_id']==loc) for loc in [receiving,sending]]
        def body():
            snap=get(manager,restores+'/source/'+posting);b={'postingId':posting,'quantity':1,'sourceSha256':snap['sourceSha256'],'reason':'合成原纠正过量 '+suffix,'evidence':'原真实退库逐端核对','ledgerReference':'LOCAL-RESTORE-'+suffix,'confirmedOriginalReturn':True}
            for side in ['receiving','sending']:
                if snap['source'][side+'Count']:b[side+'CountId']=snap['source'][side+'Count']['id']
            return b
        assert balances()==[6,4]
        d,region=open_original(manager);region.get_by_role('button',name='预览原退库纠正恢复',exact=True).click();f=fill(region)
        expect(f).to_contain_text('原纠正尚余 2');expect(f).to_contain_text('原调拨可退余量 4');expect(f).to_contain_text('原参考单价 2')
        route=BASE+'/api'+restores;keys=[]
        def dropped(route):
            if route.request.method=='POST':keys.append(route.request.headers['idempotency-key']);route.abort('failed')
            else:route.continue_()
        manager.route(route,dropped)
        with manager.expect_event('requestfailed',predicate=lambda r:r.url==route and r.method=='POST'):f.get_by_role('button',name='申请原退库纠正恢复',exact=True).click()
        manager.unroute(route);d,region=open_original(manager);expect(region).to_contain_text(keys[0])
        command(manager,region.get_by_role('button',name='查询原退库恢复结果',exact=True),'GET');expect(region.get_by_role('alert')).to_contain_text('未查到')
        manager.evaluate("""()=>{for(const k of Object.keys(sessionStorage)){if(k.startsWith('hotel-return-restoration-v1:')){const p=JSON.parse(sessionStorage.getItem(k));p.created=Date.now()-90000000;sessionStorage.setItem(k,JSON.stringify(p));}}}""")
        d,region=open_original(manager);expect(region).to_contain_text('原正文已超过24小时');expect(region.get_by_role('button',name='按原编号重试退库恢复',exact=True)).to_be_disabled()
        command(manager,region.get_by_role('button',name='停止原退库恢复请求',exact=True));expect(region.get_by_label('退库恢复原请求',exact=True)).to_have_count(0)
        assert get(manager,restores+'?postingId='+posting)['total']==0 and balances()==[6,4];close(manager)
        checks.append('Original correction preview explains both endpoints and capacity; dropped request survives reload, expires its body and can be stopped without stock changes')
        d,region=open_original(manager);region.get_by_role('button',name='预览原退库纠正恢复',exact=True).click();f=fill(region);command(manager,f.get_by_role('button',name='申请原退库纠正恢复',exact=True));d,region=open_original(manager)
        expect(region).to_contain_text('待独立批准原退库恢复');expect(region.get_by_role('button',name='独立批准原退库恢复',exact=True)).to_have_count(0);close(manager)
        direct=get(manager,restores+'?postingId='+posting)['records'][0]['id'];assert balances()==[6,4]
        assert get(clerk,restores,403)['code']=='FORBIDDEN';post(corrector,restores+f'/{direct}/approve',{'version':0,'note':'原批准人不能自审','confirmedTreatment':True},409,corrector_id)
        q=queue(restorer,'REVIEW');row=record(q,direct);row.get_by_role('button',name='检查可用独立复核人',exact=True).click();expect(row).to_contain_text('当前没有可推荐的独立复核人')
        checks.append('Request leaves stock unchanged and original participants cannot approve; dedicated managers discover it from the store restoration list')
        approval=BASE+'/api'+restores+f'/{direct}/approve';approval_keys=[]
        def lost(route):
            if route.request.method=='POST':approval_keys.append(route.request.headers['idempotency-key']);route.fetch();route.abort('failed')
            else:route.continue_()
        restorer.route(approval,lost);restorer.once('dialog',lambda p:p.accept('独立确认真实退库，按原价增接收端并扣原工作车一瓶'))
        with restorer.expect_event('requestfailed',predicate=lambda r:r.url==approval and r.method=='POST'):row.get_by_role('button',name='独立批准原退库恢复',exact=True).click()
        restorer.unroute(approval);q=queue(restorer,'ALL');expect(q).to_contain_text(approval_keys[0]);command(restorer,q.get_by_role('button',name='查询原退库恢复结果',exact=True),'GET')
        q=queue(restorer,'APPROVED');expect(q).to_contain_text('原退库纠正已受控恢复');assert balances()==[7,3]
        direct_movement=next(r['movement_id'] for r in get(manager,restores+'?postingId='+posting)['records'] if r['id']==direct);close(restorer)
        checks.append('Lost approval response resolves through the same private receipt after reload; exactly one original-price two-endpoint restoration occurs')
        stale=post(manager,restores,body(),actor=me['id'])['id']
        def count(location,q):
            id=post(clerk,base+'/stock-counts',{'itemId':item,'locationId':location})['id'];post(clerk,base+f'/stock-counts/{id}/submit',{'version':0,'countedQuantity':q,'note':'逐端实际清点合成实物'});post(verifier,base+f'/stock-counts/{id}/approve',{'version':1,'note':'独立核对合成清点'});return id
        receiving_count=count(receiving,7);q=queue(restorer,'REVIEW');row=record(q,stale);expect(row).to_contain_text('来源已变化');expect(row.get_by_role('button',name='独立批准原退库恢复',exact=True)).to_be_disabled()
        restorer.once('dialog',lambda p:p.accept('新实盘出现，旧申请退回保留证据'));command(restorer,row.get_by_role('button',name='退回原退库恢复',exact=True));close(restorer)
        checks.append('A new zero-difference receiving count invalidates a pending restoration and the queue permits independent rejection')
        for _ in range(21):
            id=post(manager,restores,body(),actor=me['id'])['id'];post(manager,restores+f'/{id}/cancel',{'version':0,'note':'合成分页历史撤回','confirmedTreatment':True},actor=me['id'])
        q=queue(restorer,'CANCELLED');expect(q.get_by_role('region',name='原退库恢复申请',exact=True)).to_have_count(20);q.get_by_role('button',name='退库恢复下一页',exact=True).click();expect(q.get_by_role('region',name='原退库恢复申请',exact=True)).to_have_count(1);close(restorer)
        checks.append('Withdrawn histories paginate beyond twenty with complete distinct original requests')
        d,region=open_original(manager);region.get_by_role('button',name='预览原退库纠正恢复',exact=True).click();f=fill(region);expect(f).to_contain_text(receiving_count);expect(f).to_contain_text('本次不再调整该端库存和版本');command(manager,f.get_by_role('button',name='申请原退库纠正恢复',exact=True));d,region=open_original(manager);expect(region).to_contain_text('待独立批准原退库恢复');close(manager)
        linked=next(r['id'] for r in get(manager,restores+'?postingId='+posting)['records'] if r['status']=='REVIEW');before=next(r for r in get(manager,base+'/stock')['balances'] if r['item_id']==item and r['location_id']==receiving)
        q=queue(restorer,'REVIEW');row=record(q,linked);restorer.once('dialog',lambda p:p.accept('接收端已实盘不再增库，只扣回工作车恢复有效退库'));command(restorer,row.get_by_role('button',name='独立批准原退库恢复',exact=True));q=queue(restorer,'APPROVED');row=record(q,linked)
        assert balances()==[7,2] and next(r for r in get(manager,base+'/stock')['balances'] if r['item_id']==item and r['location_id']==receiving)==before
        restorer.set_viewport_size({'width':390,'height':844});row.screenshot(path=str(OUT/('228-pilot-return-restoration.png' if pilot else '227-return-restoration.png')));assert restorer.evaluate('document.documentElement.scrollWidth<=innerWidth+1');close(restorer)
        checks.append('Later receiving count is explicitly linked; only sending stock changes, receiving quantity/version remain fixed, and the 390px view fits')
        original_after=get(manager,postings+'?caseId='+case)['records'][0];assert original_after['source_sha256']==original_posting['source_sha256'] and original_after['movement_id']==original_posting['movement_id'] and original_after['status']=='POSTED'
        assert next(r for r in get(manager,base+'/stock-return-sources') if r['id']==transfer)['returned_quantity']==3
        assert len([r for r in get(manager,base+'/stock-movements') if r['item_id']==item and r['kind']=='RETURN'])==1
        assert not [r for r in get(manager,base+'/stock-movements') if r['item_id']==item and r['kind'] in ['CONSUME','COUNTED_CONSUME']]
        movements=[r for r in get(manager,base+'/stock-movements') if r['item_id']==item and r['kind']=='RETURN_REINSTATEMENT'];assert len(movements)==2
        checks.append('Original posting and physical return remain immutable; dedicated restoration history never becomes new consumption or a duplicate physical return')
        (ROOT/('.local/pilot/return-restoration-objects.json' if pilot else '.local/return-restoration-objects.json')).write_text(json.dumps({'store':store,'item':item,'receiving':receiving,'sending':sending,'transfer':transfer,'returned':returned,'case':case,'posting':posting,'postingSha256':original_posting['source_sha256'],'postingMovement':original_posting['movement_id'],'direct':direct,'directMovement':direct_movement,'linked':linked,'stale':stale,'receivingCount':receiving_count,'expectedBalances':[7,2]}),encoding='utf-8')
        assert not errors,errors;checks.append('No page errors; all temporary synthetic roles revoked in cleanup')
    finally:
        for uid,role in reversed(grants):
            member=next(row for row in get(manager,base+'/administration')['members'] if row['id']==uid)
            if member['enabled']:post(manager,base+f'/administration/members/{uid}',{'version':member['version'],'role':role,'enabled':False,'note':'原退库恢复合成验收结束撤销岗位'})
    (OUT/('pilot-return-restoration-result.json' if pilot else 'return-restoration-result.json')).write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'labelled loopback HTTPS' if pilot else 'synthetic development'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
