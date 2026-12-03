"""Development-only cross-task correction queue; creates a fresh store and revokes its grants."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173'
SAMPLE='纠错待办验收 '+uuid4().hex[:10]
checks,errors=[],[]

def get(page,path,status=200):
    response=page.request.get(BASE+'/api'+path)
    assert response.status==status,(path,response.status,response.text())
    return response.json()

def post(page,path,body,status=200):
    token=get(page,'/auth/csrf')
    response=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})
    assert response.status==status,(path,response.status,response.text())
    return response.json()

def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page()
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name)
    page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click()
    expect(page.get_by_label('当前门店',exact=True)).to_be_visible()
    return page

def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(store)

def open_queue(page,via_tasks=False):
    page.locator('nav').get_by_role('button',name='任务与客需' if via_tasks else '待办与通知',exact=True).click()
    page.get_by_role('button',name='补物纠错待办',exact=True).click()
    dialog=page.get_by_role('dialog',name='补物纠错待办',exact=True)
    expect(dialog.locator('.correction-queue-summary')).not_to_contain_text('—')
    return dialog

def close(page):
    page.get_by_role('dialog').get_by_role('button',name='关闭',exact=True).click()

def row_for(dialog,room,kind):
    return dialog.locator('.correction-queue-row').filter(has_text=room).filter(has_text=kind)

def detail(dialog,row):
    row.get_by_role('button',name='查看原申请与核对',exact=True).click()
    result=dialog.get_by_role('region',name='纠错原申请详情',exact=True)
    expect(result).to_contain_text('申请原因')
    return result

def decide(dialog,panel,action):
    panel.get_by_role('button',name={'approve':'核对并批准本申请','reject':'退回本申请','cancel':'撤回本申请'}[action],exact=True).click()
    form=panel.locator('form.correction-queue-decision')
    form.get_by_label('本次纠错处理依据',exact=True).fill('开发独立样例：核对原申请、原凭单与现场未发出实物，逐笔作出本次决定')
    if action=='approve':form.get_by_role('checkbox',name='已独立核对原凭单与现场依据，确认本次更正及其影响',exact=True).check()
    form.get_by_role('button',name={'approve':'确认独立批准','reject':'确认退回申请','cancel':'确认撤回申请'}[action],exact=True).click()
    expect(form).not_to_be_visible()
    expect(panel).to_contain_text('最终处理')
    expect(dialog.get_by_role('alert')).to_have_count(0)

def supplies(task):return base+f'/tasks/{task}/cleaning/supplies'
def correction_path(task,kind):return base+f'/tasks/{task}/cleaning/'+('supply-placement-reversals' if kind=='PLACEMENT' else 'supply-missing-corrections')

def create_task(room,title):
    task=post(manager,base+'/tasks',{'locationId':room,'title':title,'description':'跨任务纠错待办独立开发样例','category':'CLEANING','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=4)).isoformat()})['id']
    post(manager,base+f'/tasks/{task}/cleaning',{'version':0,'cleaningType':'CHECKOUT','sourceReference':'前台人工确认合成场景','selfTemplateId':standard,'spotTemplateId':standard})
    post(manager,base+f'/tasks/{task}/transitions',{'version':get(manager,base+f'/tasks/{task}')['version'],'action':'ASSIGN','assigneeId':cleaner_id,'note':'指定原保洁作业'})
    post(manager,supplies(task)+'/approve',{'version':get(manager,base+f'/tasks/{task}')['version'],'storeId':origin,'note':'核定本房免费客用品三瓶上限','items':[{'itemId':water,'suggestedQuantity':3,'requiredForAcceptance':False}]})
    post(worker,base+f'/tasks/{task}/cleaning/start',{'version':get(worker,base+f'/tasks/{task}')['version']})
    state=get(worker,supplies(task))
    post(worker,supplies(task)+'/initial',{'version':state['taskVersion'],'round':1,'note':'合成原凭单二瓶，待核实一瓶缺货','lines':[{'planItemId':state['items'][0]['id'],'placedQuantity':2,'missingQuantity':1,'note':'演示数据，并非真实酒店实物'}]})
    return task

def request(task,kind,actor=None):
    actor=actor or worker
    source_id=get(actor,supplies(task))['records'][0]['lines'][0]['id'] if kind=='PLACEMENT' else get(actor,supplies(task))['items'][0]['id']
    route=correction_path(task,kind);source=get(actor,route+'/source/'+source_id)
    body={'sourceSha256':source['sourceSha256'],'reason':'开发合成原记录多记，须独立核实','evidence':'现场与原凭单逐项核对，仅未发出误记，非实际退回'}
    if kind=='PLACEMENT':body.update(receiptLineId=source_id,quantity=1,restoreMissing=0,confirmedNotIssued=True)
    else:body.update(planItemId=source_id,missingQuantity=0 if source['source']['currentMissing'] else 1)
    return post(actor,route,body)['id']

def balance():
    return float(next(row['quantity'] for row in get(manager,base+'/stock')['balances'] if row['item_id']==water and row['location_id']==origin))

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me');assert me['development']
    original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    counter_id=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-CORRECTION-QUEUE-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':2,'note':'跨任务补物纠错集中核对独立开发样例'})['id']
    base=f'/properties/{store}';grants=[]
    try:
        for uid,role in [(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR'),(counter_id,'MANAGER')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅本次新样例店临时授权'})
            grants.append((uid,role))
        room1=post(manager,base+'/catalog/locations',{'name':'待办301','kind':'ROOM'})['id']
        room2=post(manager,base+'/catalog/locations',{'name':'待办302','kind':'ROOM'})['id']
        origin=post(manager,base+'/catalog/locations',{'name':'纠错原库','kind':'STORE'})['id']
        water=post(manager,base+'/catalog/items',{'code':'WATER','name':'饮用水','unit':'瓶','referencePrice':'2','minimumQuantity':'0'})['id']
        post(manager,base+'/stock-movements',{'itemId':water,'toLocationId':origin,'kind':'RECEIPT','quantity':20,'note':'独立样例原库实收二十瓶'})
        standard=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 品质标准','kind':'QUALITY','items':[{'key':'surface','label':'表面清洁','standard':'无明显污渍','noteRequired':True,'failurePriority':'HIGH'}],'applicability':{'locationKinds':['ROOM'],'roles':['STAFF','SUPERVISOR','MANAGER'],'modes':['SELF','SPOT']}})['id']
        post(manager,base+f'/catalog/templates/{standard}/publish',{'editVersion':0,'note':'新店独立样例标准'})
        worker=login(browser,'cleaner',True);supervisor=login(browser,'supervisor');counter=login(browser,'engineer')
        for page in [manager,worker,supervisor,counter]:enter(page)
        task1=create_task(room1,SAMPLE+' 301原清洁');task2=create_task(room2,SAMPLE+' 302原清洁')
        missing=request(task1,'MISSING');reversal=request(task1,'PLACEMENT');other=request(task2,'PLACEMENT')
        q=open_queue(manager)
        expect(q.locator('.correction-queue-row')).to_have_count(3)
        expect(q.locator('.correction-queue-row').first).to_contain_text('缺货误报更正')
        expect(q.locator('.correction-queue-summary')).to_contain_text('可见待核实 3')
        close(manager)
        checks.append('Managers discover both correction kinds across two rooms from the work inbox, oldest pending first, with independent and personal counts')

        q=open_queue(worker,True);d=detail(q,row_for(q,'待办302','实际补物误记冲正'))
        expect(d.get_by_role('button',name='核对并批准本申请',exact=True)).to_have_count(0)
        expect(d).to_contain_text('原实际记录人')
        assert worker.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        d.screenshot(path=str(OUT/'190-correction-queue-mobile.png'))
        decide(q,d,'cancel');assert balance()==16
        close(worker)
        checks.append('A mobile original worker opens the task-page entry, reviews original evidence, cannot self-approve and withdraws only their pending request without stock changes')

        q=open_queue(supervisor);d=detail(q,row_for(q,'待办301','缺货误报更正'))
        for name in ['核对并批准本申请','退回本申请','撤回本申请']:expect(d.get_by_role('button',name=name,exact=True)).to_have_count(0)
        close(supervisor)
        checks.append('Supervisor visibility remains read-only and grants no inventory or independent manager decision permission')

        q=open_queue(manager);q.get_by_label('纠错处理范围',exact=True).select_option('TO_REVIEW')
        q.get_by_label('纠错类型',exact=True).select_option('MISSING')
        q.get_by_label('搜索房间、任务或物品',exact=True).fill('待办301')
        q.get_by_role('button',name='筛选纠错记录',exact=True).click()
        expect(q.locator('.correction-queue-row')).to_have_count(1)
        d=detail(q,q.locator('.correction-queue-row'));decide(q,d,'approve')
        assert get(manager,supplies(task1))['items'][0]['missing_quantity']==0 and balance()==16
        close(manager)
        checks.append('Type, room search and independent-review filters lead to the exact original missing correction; explicit evidence approval changes missing quantities without stock writes')

        q=open_queue(manager);d=detail(q,row_for(q,'待办301','实际补物误记冲正'))
        expect(d).to_contain_text('来源已变化');expect(d.get_by_role('button',name='核对并批准本申请',exact=True)).to_have_count(0)
        expect(d).to_contain_text('当前来源')
        decide(q,d,'reject');assert balance()==16;close(manager)
        checks.append('A changed missing source disables approval of an old placement reversal and permits independent rejection with unchanged stock')

        fresh=request(task1,'PLACEMENT')
        q=open_queue(manager);d=detail(q,row_for(q,'待办301','实际补物误记冲正'));decide(q,d,'approve')
        assert balance()==17 and get(manager,supplies(task1))['items'][0]['placed_quantity']==1
        expect(q.locator('.correction-queue-row')).to_have_count(0)
        q.screenshot(path=str(OUT/'191-correction-queue-approved.png'))
        d.get_by_role('button',name='打开原清洁任务',exact=True).click()
        expect(manager.get_by_role('dialog').locator('.cleaning-task')).to_be_visible();close(manager)
        checks.append('Fresh placement approval reuses the original atomic command, credits exactly one unit, refreshes pending counts and opens the original cleaning task')

        own=request(task1,'MISSING',manager)
        q=open_queue(manager);q.get_by_label('纠错处理范围',exact=True).select_option('MINE')
        d=detail(q,row_for(q,'待办301','缺货误报更正'))
        expect(d.get_by_role('button',name='核对并批准本申请',exact=True)).to_have_count(0)
        decide(q,d,'cancel');close(manager)
        checks.append('A manager who requested a correction is excluded from independent review and can withdraw it through their personal filter')

        blocked=request(task2,'PLACEMENT')
        count=post(counter,base+'/stock-counts',{'itemId':water,'locationId':origin})['id']
        post(counter,base+f'/stock-counts/{count}/submit',{'version':0,'countedQuantity':17,'note':'合成样例：在途冲正之后独立现场实盘当前余量'})
        post(manager,base+f'/stock-counts/{count}/approve',{'version':1,'note':'另一管理者核对实盘，不更改原补物凭单'})
        q=open_queue(manager);d=detail(q,row_for(q,'待办302','实际补物误记冲正'))
        expect(d).to_contain_text('后续已有批准实盘');expect(d.get_by_role('button',name='核对并批准本申请',exact=True)).to_have_count(0)
        post(manager,correction_path(task2,'PLACEMENT')+f'/{blocked}/approve',{'version':0,'note':'旧申请不能绕过实盘边界'},409)
        decide(q,d,'reject');assert balance()==17;close(manager)
        checks.append('A later approved physical count is explained in the cross-task detail, disables approval, still blocks the original API and permits rejection without double credit')

        for _ in range(21):
            history=request(task1,'MISSING')
            post(worker,correction_path(task1,'MISSING')+f'/{history}/cancel',{'version':0,'note':'合成分页历史，仅撤回自己的新样例'})
        q=open_queue(manager);q.get_by_label('纠错状态',exact=True).select_option('CANCELLED')
        expect(q.locator('.correction-queue-row')).to_have_count(20)
        q.get_by_role('button',name='纠错下一页',exact=True).click();expect(q.locator('.correction-queue-row')).to_have_count(3)
        q.get_by_label('搜索房间、任务或物品',exact=True).fill('%')
        q.get_by_role('button',name='筛选纠错记录',exact=True).click();expect(q).to_contain_text('当前筛选下没有可见的纠错申请')
        close(manager)
        checks.append('Historical records paginate beyond twenty without truncation; literal wildcard search yields an empty result and resets pagination')

        members=get(manager,base+'/administration')['members']
        membership=next(row for row in members if row['id']==cleaner_id)
        post(manager,base+f'/administration/members/{cleaner_id}',{'version':membership['version'],'role':'STAFF','enabled':False,'note':'仅撤销本次样例店临时保洁授权'})
        get(worker,base+'/supply-corrections',403)
        get(worker,base+f'/supply-corrections/PLACEMENT/{fresh}',403)
        assert not errors,errors
        checks.append('Revocation immediately blocks list and known-request detail in an old session; zero browser exceptions and no 390px horizontal overflow')
    finally:
        members=get(manager,base+'/administration')['members']
        for uid,role in grants:
            row=next((entry for entry in members if entry['id']==uid),None)
            if row and row['enabled']:
                post(manager,base+f'/administration/members/{uid}',{'version':row['version'],'role':role,'enabled':False,'note':'撤销本次新样例店临时授权；原门店权限保留'})
        browser.close()

result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Read-only cross-task discovery and exact original commands; no physical-count reconciliation, automatic review, new stock authority or external notifications'}
(OUT/'supply-correction-queue-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False,indent=2))
