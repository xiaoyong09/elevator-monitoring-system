"""Synthetic development-only supply recovery, guest service exceptions and material corrections."""
import json
from pathlib import Path
from uuid import uuid4
from datetime import datetime,timedelta,timezone
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'output/playwright';OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173';SAMPLE='补物与服务例外 '+uuid4().hex[:8];checks=[];errors=[];captured=[]
def get(page,path,status=200):
    r=page.request.get(BASE+'/api'+path);assert r.status==status,f'{path}: {r.status} {r.text()[:150]}';return r.json()
def post(page,path,body,status=200,key=None):
    token=get(page,'/auth/csrf');r=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':key or str(uuid4())});assert r.status==status,f'{path}: {r.status} {r.text()[:150]}';return r.json()
def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000});page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name);page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword']);page.get_by_role('button',name='登录工作台',exact=True).click();expect(page.get_by_label('当前门店',exact=True)).to_be_visible();assert get(page,'/auth/me')['development'];return page
def enter(page):page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store)
def nav(page,label):page.locator('nav').get_by_role('button',name=label,exact=True).click();expect(page.get_by_role('heading',name=label,exact=True)).to_be_visible()
def open_task(page,title):
    nav(page,'任务与客需');page.get_by_role('button',name='全部',exact=True).click();page.get_by_label('搜索任务',exact=True).fill(title);page.get_by_role('button',name=title,exact=True).click();d=page.get_by_role('dialog');expect(d.locator('.cleaning-task')).to_be_visible();return d
def close(page):page.get_by_role('dialog').last.get_by_role('button',name='关闭',exact=True).click()
def version(task):return get(manager,base+f'/tasks/{task}')['version']
def create(title,amount=3):
    room=post(manager,base+'/catalog/locations',{'name':title[-35:],'kind':'ROOM'})['id'];task=post(manager,base+'/tasks',{'locationId':room,'title':title,'description':'合成现场样例，不代表真实酒店事实','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=3)).isoformat()})['id']
    post(manager,base+f'/tasks/{task}/cleaning',{'version':0,'cleaningType':'CHECKOUT','sourceReference':'前台合成人工交接','selfTemplateId':standard,'spotTemplateId':standard});post(manager,base+f'/tasks/{task}/transitions',{'version':version(task),'action':'ASSIGN','assigneeId':worker_id,'note':'临时合成任务派工'})
    if amount:post(manager,base+f'/tasks/{task}/cleaning/supplies/approve',{'version':version(task),'storeId':cart,'note':'合成免费客用品标准','items':[{'itemId':item,'suggestedQuantity':amount,'requiredForAcceptance':False}]})
    post(worker,base+f'/tasks/{task}/cleaning/start',{'version':version(task)});return task
def supply(task):return get(manager,base+f'/tasks/{task}/cleaning/supplies')
def balance():return next(x['quantity'] for x in get(manager,base+'/stock')['balances'] if x['item_id']==item and x['location_id']==cart)
def supply_form(d,initial=True,placed=1,missing=0):
    d.get_by_role('button',name='核对本次实际补物' if initial else '登记原缺货实际补送',exact=True).click();f=d.locator('.supply-confirm-form');f.get_by_label('饮用水实际补放数量',exact=True).fill(str(placed))
    if initial:f.get_by_label('饮用水缺货待补数量',exact=True).fill(str(missing));f.get_by_label('饮用水缺货或补物说明',exact=True).fill('合成现场差异，原缺货由责任人跟进')
    f.get_by_role('checkbox',name='我已核对实际补放和缺货数量，建议值不是已使用数量',exact=True).check();return f
def panel(page):return page.get_by_role('region',name='补物操作结果待核对',exact=True).last
def lose(page,path,button,commit=True):
    target=BASE+'/api'+path
    def handler(route):
        if route.request.method=='POST':
            captured.append({'key':route.request.header_value('idempotency-key'),'body':route.request.post_data_json})
            if commit:route.fetch()
            route.abort('failed')
        else:route.continue_()
    page.route(target,handler)
    with page.expect_event('requestfailed',predicate=lambda r:r.url==target and r.method=='POST'):button.click()
    expect(panel(page)).to_be_visible();page.unroute(target)
def reload(page):page.reload();page.wait_for_load_state('networkidle');enter(page);expect(panel(page)).to_be_visible()
def recover(page,name='查询原补物操作结果'):
    panel(page).get_by_role('button',name=name,exact=True).click();expect(panel(page)).to_have_count(0)
def report_ui(page,title,kind):
    d=open_task(page,title);d.get_by_role('button',name='登记勿扰或拒绝服务',exact=True).click();f=d.locator('.service-exception-form');f.get_by_label('服务例外类型',exact=True).select_option(kind);f.get_by_label('无法服务原因',exact=True).fill('住客当前要求暂不服务，先联系前台，不伪记已清洁');f.get_by_label('住客要求或前台来源',exact=True).fill('本机前台合成联系单')
    f.get_by_label('下次人工跟进时间',exact=True).fill((datetime.now()+timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'));f.get_by_label('升级联系时间',exact=True).fill((datetime.now()+timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M'));f.get_by_label('跟进责任人',exact=True).select_option(supervisor_id);f.get_by_label('升级责任人',exact=True).select_option(engineer_id);f.get_by_role('button',name='记录例外并暂停清洁',exact=True).click();expect(f).not_to_be_visible();return d
def case_submit(page,kind,source):
    d=page.get_by_role('dialog',name='退库纠错与漏记补录 · 影子记录',exact=True);d.get_by_label('物资事实单类型',exact=True).select_option(kind);d.get_by_label('选择原物资来源',exact=True).select_option(source);f=d.locator('.material-case-form');f.get_by_label('本次需核对的物资数量',exact=True).fill('1');f.get_by_label('实际发生时间',exact=True).fill((datetime.now()-timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'));f.get_by_label('物资误记或漏记原因',exact=True).fill('合成原凭单差异，须保留原文');f.get_by_label('物资原凭证与现场核对依据',exact=True).fill('合成主账原凭证及现场数量');f.get_by_role('checkbox').check();f.get_by_role('button',name='提交物资事实单待核对',exact=True).click();expect(f).not_to_be_visible();return d
def verify_case(page,d):
    answers=iter(['独立核对事实，酒店主账继续另行处理','酒店主账待核对凭单-LOCAL-01'])
    def answer(dialog):dialog.accept(next(answers))
    page.on('dialog',answer);d.get_by_role('button',name='独立核对事实（不自动过账）',exact=True).click();expect(d).to_contain_text('事实已核对 · 未自动过账');page.remove_listener('dialog',answer)

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager=login(browser,'manager');me=get(manager,'/auth/me');original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{original}/reference')['people'];worker_id=next(x['id'] for x in people if x['role_code']=='STAFF');supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR');engineer_id=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-SERVICE-MAT-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':5,'note':'仅本机补物恢复、服务例外及纠错验收'})['id'];base=f'/properties/{store}';grants=[]
    try:
        for uid,role in [(worker_id,'STAFF'),(supervisor_id,'MANAGER'),(engineer_id,'MANAGER')]:post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'本次临时合成岗位'});grants.append((uid,role))
        cart=post(manager,base+'/catalog/locations',{'name':'合成客用品库位','kind':'STORE'})['id'];other=post(manager,base+'/catalog/locations',{'name':'原退库来源','kind':'STORE'})['id'];item=post(manager,base+'/catalog/items',{'code':'WATER','name':'饮用水','unit':'瓶','referencePrice':2,'minimumQuantity':0})['id'];post(manager,base+'/stock-movements',{'itemId':item,'toLocationId':cart,'kind':'RECEIPT','quantity':30,'note':'本机验收期初'})
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 标准','kind':'QUALITY','items':[{'key':'surface','label':'表面观察','standard':'合成现场可见条件'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','MANAGER'],'modes':['SELF','SPOT']}})['id'];post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'仅合成标准，酒店正式规则另验'})
        worker=login(browser,'cleaner',True);supervisor=login(browser,'supervisor');engineer=login(browser,'engineer');enter(manager);enter(worker);enter(supervisor);enter(engineer)
        title=SAMPLE+' 原补物恢复';task=create(title);before=balance();d=open_task(worker,title);f=supply_form(d,True,1,2);lose(worker,base+f'/tasks/{task}/cleaning/supplies/initial',f.get_by_role('button',name='确认实际补物并扣账',exact=True));reload(worker);recover(worker);assert balance()==before-1 and len(supply(task)['records'])==1
        checks.append('Lost initial supply response recovers after refresh with one receipt and one deduction')
        d=open_task(worker,title);f=supply_form(d,False,1);lose(worker,base+f'/tasks/{task}/cleaning/supplies/supplement',f.get_by_role('button',name='确认原缺货补送并扣账',exact=True));reload(worker);recover(worker);assert balance()==before-2 and len(supply(task)['records'])==2 and supply(task)['items'][0]['outstanding_quantity']==1
        checks.append('Lost supplement response preserves the original shortage and deducts only the one physical delivery')
        d=open_task(worker,title);f=supply_form(d,False,1);lose(worker,base+f'/tasks/{task}/cleaning/supplies/supplement',f.get_by_role('button',name='确认原缺货补送并扣账',exact=True),False);unsent=captured[-1];reload(worker);recover(worker,'以原编号重试补物操作');assert balance()==before-3 and len(supply(task)['records'])==3
        checks.append('Never-delivered supplement replays the immutable original body and number after refresh')
        title2=SAMPLE+' 停止原补物';task2=create(title2);d=open_task(worker,title2);f=supply_form(d,True,1,2);lose(worker,base+f'/tasks/{task2}/cleaning/supplies/initial',f.get_by_role('button',name='确认实际补物并扣账',exact=True),False);unsent=captured[-1];reload(worker);recover(worker,'停止原补物请求并核对结果');assert post(worker,base+f'/tasks/{task2}/cleaning/supplies/initial',unsent['body'],409,key=unsent['key'])['code']=='COMMAND_CANCELLED';assert not supply(task2)['hasInitial']
        checks.append('Server-side stop prevents a delayed supply command and leaves stock untouched')
        d=open_task(worker,title2);f=supply_form(d,True,1,2);worker.evaluate("""() => {const old=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if(k.startsWith('hotel-supply-pending-v1:'))throw new DOMException('Blocked','QuotaExceededError');return old.call(this,k,v)}}""");f.get_by_role('button',name='确认实际补物并扣账',exact=True).click();expect(f.get_by_role('alert')).to_contain_text('无法保存');assert not supply(task2)['hasInitial'];close(worker);worker.reload();worker.wait_for_load_state('networkidle');enter(worker)
        checks.append('Unavailable storage prevents sending an unrecoverable stock deduction')

        dnd_title=SAMPLE+' 勿扰';dnd=create(dnd_title,0);d=report_ui(worker,dnd_title,'DO_NOT_DISTURB');expect(d.locator('.detail-title')).to_contain_text('等待条件');assert get(manager,base+f'/tasks/{dnd}')['status']=='WAITING';post(worker,base+f'/tasks/{dnd}/transitions',{'version':version(dnd),'action':'RESUME','note':'到期不能自行恢复'},409);d.screenshot(path=str(OUT/'203-service-exception-mobile.png'));close(worker)
        checks.append('Mobile do-not-disturb records source, contact and escalation owners while pausing and blocking work')
        d=open_task(manager,dnd_title);manager.once('dialog',lambda dialog:dialog.accept('已按酒店规则联系住客，当前允许重新联系服务；必须新轮实际检查'));d.get_by_role('button',name='核对当前许可并解除例外',exact=True).click();expect(d).to_contain_text('已核对解除');close(manager);d=open_task(worker,dnd_title);d.get_by_label('操作说明 / 验收结果',exact=True).fill('依据管理者核对当前许可恢复');d.get_by_role('button',name='恢复处理',exact=True).click();d.get_by_role('button',name='登记实际开工',exact=True).click();assert get(manager,base+f'/tasks/{dnd}/cleaning')['job']['round_number']==2;close(worker)
        checks.append('Resolving a service exception leaves a fresh cleaning round requiring new start and inspections')
        declined_title=SAMPLE+' 拒绝服务';declined=create(declined_title,0);d=report_ui(worker,declined_title,'SERVICE_DECLINED');close(worker);nav(manager,'待办与通知');q=manager.locator('details').filter(has_text='勿扰／拒绝服务待跟进').first;q.locator('summary').click();expect(q).to_contain_text('拒绝服务');assert get(manager,base+'/cleaning-service-exceptions')['total']==1
        checks.append('Service refusal remains in the paginated follow-up queue and never counts as completed cleaning')

        correction_title=SAMPLE+' 实盘关联';correction=create(correction_title);state=supply(correction);line=state['items'][0]['id'];post(worker,base+f'/tasks/{correction}/cleaning/supplies/initial',{'version':version(correction),'round':1,'note':'合成原补物多记','lines':[{'planItemId':line,'placedQuantity':3,'missingQuantity':0,'note':''}]});book=balance();count=post(supervisor,base+'/stock-counts',{'itemId':item,'locationId':cart})['id'];post(supervisor,base+f'/stock-counts/{count}/submit',{'version':0,'countedQuantity':book+1,'note':'合成实盘余量，账面按当前物理数重定'});post(manager,base+f'/stock-counts/{count}/approve',{'version':1,'note':'独立核对该实盘'});counted=balance()
        d=open_task(worker,correction_title);d.get_by_role('button',name='核对实际补物误记冲正',exact=True).click();section=d.get_by_role('region',name='实际补物误记冲正',exact=True);receipt_line=supply(correction)['records'][0]['lines'][0]['id'];section.get_by_label('选择原实际补物凭单行',exact=True).select_option(receipt_line);f=section.locator('.placement-reversal-form');expect(f).to_contain_text('禁止再次恢复库存');f.get_by_label('本次未实际发出的多记数量',exact=True).fill('1');f.get_by_label('实际补物多记原因',exact=True).fill('合成多记，未真实发出');f.get_by_label('未实际发出实物的核对依据',exact=True).fill('已核对原记录、实物及最新已批准实盘');[check.check() for check in f.get_by_role('checkbox').all()];f.get_by_role('button',name='提交补物冲正待核实',exact=True).click();expect(f).not_to_be_visible();close(worker)
        d=open_task(engineer,correction_title);d.get_by_role('button',name='核对实际补物误记冲正',exact=True).click();engineer.once('dialog',lambda dialog:dialog.accept('独立核对原凭单和原实盘，库存不再重复恢复'));d.get_by_role('button',name='独立核实并冲正补物',exact=True).click();expect(d).to_contain_text('已核实冲正');assert balance()==counted and supply(correction)['items'][0]['placed_quantity']==2;d.screenshot(path=str(OUT/'204-count-linked-correction.png'));close(engineer)
        checks.append('A count-linked correction changes effective placement but credits zero stock after independent approval')

        d=open_task(worker,correction_title);d.get_by_role('button',name='退库事实纠错与漏记补录',exact=True).click();c=case_submit(worker,'OMITTED_PLACEMENT',line);expect(c).to_contain_text('待独立核对');close(worker);close(worker);d=open_task(manager,correction_title);d.get_by_role('button',name='退库事实纠错与漏记补录',exact=True).click();c=manager.get_by_role('dialog',name='退库纠错与漏记补录 · 影子记录',exact=True);verify_case(manager,c);assert balance()==counted and supply(correction)['items'][0]['placed_quantity']==2;close(manager);close(manager)
        checks.append('Omitted physical placement gets an independent shadow fact and main-ledger reference without automatic posting')
        transfer=post(manager,base+'/stock-movements',{'itemId':item,'fromLocationId':cart,'toLocationId':other,'kind':'TRANSFER','quantity':3,'note':'原退库纠错合成来源'})['id'];returned=post(manager,base+'/stock-movements',{'itemId':item,'fromLocationId':other,'toLocationId':cart,'kind':'RETURN','sourceMovementId':transfer,'quantity':2,'note':'合成原退库凭单'})['id'];before=balance();nav(supervisor,'耗材与库存');supervisor.get_by_role('button',name='原退库事实纠错（影子记录）',exact=True).click();case_submit(supervisor,'RETURN_FACT',returned);close(supervisor);nav(engineer,'耗材与库存');engineer.get_by_role('button',name='原退库事实纠错（影子记录）',exact=True).click();c=engineer.get_by_role('dialog',name='退库纠错与漏记补录 · 影子记录',exact=True);verify_case(engineer,c);assert balance()==before;c.screenshot(path=str(OUT/'205-return-shadow-fact.png'));close(engineer)
        checks.append('Original return correction preserves the original ledger and records a verified shadow fact under a separate reviewer')
        d=open_task(worker,title2);f=supply_form(d,True,1,2);lose(worker,base+f'/tasks/{task2}/cleaning/supplies/initial',f.get_by_role('button',name='确认实际补物并扣账',exact=True),False);close(worker);worker.locator('.mobile-logout').click();expect(worker.get_by_label('账号',exact=True)).to_be_visible();assert not worker.evaluate("Object.keys(sessionStorage).some(k=>k.startsWith('hotel-supply-pending-v1:'))");checks.append('Logout scrubs pending supply bodies and prevents account inheritance')
        assert not errors,errors
    finally:
        for uid,role in grants:post(manager,base+f'/administration/members/{uid}',{'version':0,'role':role,'enabled':False,'note':'本轮合成验收完成，撤销岗位'})
    (OUT/'service-material-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'synthetic development-only supply recovery, guest exceptions and controlled corrections'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False));browser.close()
