"""Development-only shift handover acceptance on real HTTP/PostgreSQL and mobile UI.

Creates a labelled blank store and explicit grants for existing sample accounts.
No password, clock or database state is changed to fake business outcomes.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
BASE='http://127.0.0.1:5173'
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
SAMPLE='交班验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
checks,errors=[],[]


def get(page,path):
    response=page.request.get(BASE+'/api'+path)
    assert response.status==200,f'{path}: HTTP {response.status}'
    return response.json()


def post(page,path,body):
    token=get(page,'/auth/csrf')
    response=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})
    assert response.status==200,f'{path}: HTTP {response.status}'
    return response.json()


def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name);page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click();expect(page.get_by_text('开发样例环境',exact=True)).to_be_visible()
    assert get(page,'/auth/me')['development'],'Development samples required'
    return context,page


def nav(page,name):
    page.locator('nav').get_by_role('button',name=name,exact=True).click()
    expect(page.get_by_role('heading',name=name,exact=True)).to_be_visible()


def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(store)
    nav(page,'交班与承接')


def create_task(title,category='SERVICE'):
    return post(manager,base+'/tasks',{'locationId':room,'title':SAMPLE+' '+title,'description':'现场样例：核对未消除风险、等待条件及原期限后继续跟进','category':category,'priority':'HIGH','dueAt':due})['id']


def transition(page,task,version,action,assignee=None):
    body={'version':version,'action':action,'note':'交班样例现场记录，等待备件到店后继续处理'}
    if assignee:body['assigneeId']=assignee
    return post(page,base+f'/tasks/{task}/transitions',body)


def offer(page,title):
    page.get_by_role('button',name='交班清单',exact=True).click()
    card=page.locator('article.handover-card').filter(has_text=title)
    card.get_by_role('button',name='提出交接',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('接班人及已批准班次',exact=True).select_option(shift+'/'+cleaner_id)
    dialog.get_by_label('交班重点与待办条件',exact=True).fill('现场已封闭风险点，备件到店后继续；按原期限跟进，未承接前我继续负责')
    dialog.get_by_role('button',name='提交交接待承接',exact=True).click();expect(dialog).not_to_be_visible()
    return next(h for h in get(page,base+'/handovers')['records'] if h['status']=='PENDING' and title in json.loads(h['task_snapshot'])['title'])


def decide(page,title,button,note):
    card=page.locator('article.handover-card').filter(has_text=title)
    card.get_by_role('button',name=button,exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('逐项核对与承接说明' if button=='核对并承接' else '退回 / 撤回原因',exact=True).fill(note)
    return dialog


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');manager_id=me['id'];source=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
    people=get(manager,f'/properties/{source}/reference')['people']
    engineer_id=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    cleaner_id=next(x['id'] for x in people if x['display_name']=='李阿姨')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    stock_id=next(x['id'] for x in people if x['role_code']=='STOREKEEPER')
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-HANDOVER-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'仅开发样例逐项交班验收'})['id'];base=f'/properties/{store}'
    for user,role in [(engineer_id,'ENGINEER'),(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR'),(stock_id,'STOREKEEPER')]:
        post(manager,base+f'/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'明确授予交班样例店岗位'})
    room=post(manager,base+'/catalog/locations',{'name':'交班样例公共区','kind':'PUBLIC'})['id']
    now=datetime.now(timezone.utc);due=(now+timedelta(hours=2)).isoformat()
    shift=post(manager,base+'/duty-shifts',{'title':SAMPLE+' 接班组','startsAt':(now-timedelta(minutes=5)).isoformat(),'endsAt':(now+timedelta(hours=4)).isoformat(),'memberIds':[manager_id,supervisor_id,engineer_id,cleaner_id],'primaryContact':supervisor_id,'secondaryContact':manager_id,'note':'核对线下交接人与替代联系安排'})['id']
    task=create_task('待料隐患','SAFETY');transition(manager,task,0,'ASSIGN',engineer_id);transition(manager,task,1,'WAIT')
    finding=get(manager,base+f'/tasks/{task}')['finding_id'];post(manager,base+f'/findings/{finding}/control',{'note':'封闭样例区域、安排线下值守，隐患尚未消除'})
    original=get(manager,base+f'/tasks/{task}')
    engineer_context,engineer=login(browser,'engineer',mobile=True);enter(engineer)
    engineer.get_by_role('button',name='交班清单',exact=True).click()
    expect(engineer.get_by_text('等待条件：',exact=False)).to_be_visible();expect(engineer.get_by_text('临时措施：',exact=False)).to_be_visible()
    assert engineer.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    engineer.screenshot(path=str(OUT/'30-handover-queue-mobile.png'),full_page=True)
    checks.append('Mobile outgoing worker sees an automatic unfinished-task queue with original deadline, waiting condition and unresolved risk measures')

    h=offer(engineer,'待料隐患');assert get(manager,base+f'/tasks/{task}')['assignee_id']==engineer_id
    assert len([x for x in get(engineer,base+'/handovers')['records'] if x['status']=='PENDING'])==1
    checks.append('Worker proposes one named shift recipient while ownership and original task version remain unchanged')

    cleaner_context,cleaner=login(browser,'cleaner',mobile=True);enter(cleaner)
    assert cleaner.request.get(BASE+'/api'+base+f'/tasks/{task}').status==404
    expect(cleaner.get_by_text('临时措施：',exact=False)).to_be_visible()
    dialog=decide(cleaner,'待料隐患','退回交接','尚未现场核对，退回原处理人继续负责');dialog.get_by_role('button',name='确认退回',exact=True).click();expect(dialog).not_to_be_visible()
    assert get(manager,base+f'/tasks/{task}')['assignee_id']==engineer_id
    checks.append('Designated recipient can inspect the offered snapshot but no unrelated task details; declining preserves original ownership and reason')

    engineer.get_by_role('button',name='刷新交班',exact=True).click();h=offer(engineer,'待料隐患')
    cleaner.get_by_role('button',name='刷新交班',exact=True).click();dialog=decide(cleaner,'待料隐患','核对并承接','已现场核对封闭、备件、值守与原期限，本人继续跟进')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    cleaner.route('**/api/properties/*/handovers/*/accept',lose_response)
    dialog.get_by_role('button',name='确认本人承接',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible()
    cleaner.unroute('**/api/properties/*/handovers/*/accept')
    with cleaner.expect_request(lambda r:r.method=='POST' and r.url.endswith('/accept')) as retry:
        dialog.get_by_role('button',name='确认本人承接',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0]
    current=get(cleaner,base+f'/tasks/{task}');assert current['version']==3 and current['assignee_id']==cleaner_id and current['status']=='WAITING'
    assert current['due_at']==original['due_at'] and current['waiting_reason']==original['waiting_reason'] and current['finding_status']=='TEMPORARY_CONTROL'
    assert len([e for e in current['events'] if e['action']=='SHIFT_HANDOVER'])==1
    cleaner.get_by_role('button',name='交接记录',exact=True).click();assert cleaner.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    cleaner.screenshot(path=str(OUT/'31-handover-accepted-mobile.png'),full_page=True)
    checks.append('Mobile recipient accepts personally; a real lost-response retry creates one transfer while deadline, WAITING state and unresolved finding remain intact')

    assert engineer.request.get(BASE+'/api'+base+f'/tasks/{task}').status==404
    cleaner.locator('article.handover-card').filter(has=cleaner.get_by_text('已承接',exact=True)).get_by_role('button',name='查看当前任务',exact=True).click();dialog=cleaner.get_by_role('dialog')
    expect(dialog.get_by_role('button',name='恢复处理',exact=True)).to_be_visible()
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('备件已到，接班人继续实际处理')
    dialog.get_by_role('button',name='恢复处理',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('处理中')
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('接班人完成现场作业，交由不同管理者复核')
    dialog.get_by_role('button',name='提交验收',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('待验收');expect(dialog.get_by_role('button',name='验收并关闭',exact=True)).to_have_count(0)
    transition(manager,task,5,'ACCEPT');assert get(manager,base+f'/tasks/{task}')['due_at']==original['due_at'];dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Original worker loses task access after transfer; recipient resumes and submits the same task for independent manager acceptance without extending its deadline')

    changed=create_task('期间变化');transition(manager,changed,0,'ASSIGN',engineer_id)
    engineer.get_by_role('button',name='刷新交班',exact=True).click();old=offer(engineer,'期间变化');transition(manager,changed,1,'WAIT')
    cleaner.get_by_role('button',name='刷新交班',exact=True).click();cleaner.get_by_role('button',name='待我承接（1）',exact=True).click()
    dialog=decide(cleaner,'期间变化','核对并承接','核对时发现原任务已发生变化，服务器应阻止旧承接');dialog.get_by_role('button',name='确认本人承接',exact=True).click()
    expect(dialog.get_by_role('alert')).to_contain_text('任务或隐患措施已变化');dialog.screenshot(path=str(OUT/'32-handover-conflict.png'));dialog.get_by_role('button',name='取消',exact=True).click()
    assert get(manager,base+f'/tasks/{changed}')['assignee_id']==engineer_id
    engineer.get_by_role('button',name='交接记录',exact=True).click();dialog=decide(engineer,'期间变化','撤回交接','任务等待条件变化，撤回保留记录后重新交接');dialog.get_by_role('button',name='确认撤回',exact=True).click();expect(dialog).not_to_be_visible()
    checks.append('A task changed during pending handover blocks stale acceptance; withdrawing preserves history and current worker ownership')

    engineer.get_by_role('button',name='刷新交班',exact=True).click();fresh=offer(engineer,'期间变化');post(manager,base+f'/duty-shifts/{shift}/cancel',{'version':0,'note':'样例班次取消，人工核对替代安排'})
    cleaner.get_by_role('button',name='刷新交班',exact=True).click();dialog=decide(cleaner,'期间变化','核对并承接','原批准班次已撤销，不能强制转交');dialog.get_by_role('button',name='确认本人承接',exact=True).click();expect(dialog.get_by_role('alert')).to_contain_text('班次');dialog.get_by_role('button',name='取消',exact=True).click()
    dialog=decide(cleaner,'期间变化','退回交接','班次撤销，交由原处理人继续并安排替代班次');dialog.get_by_role('button',name='确认退回',exact=True).click();expect(dialog).not_to_be_visible()
    checks.append('Cancelling a shift blocks pending acceptance while still allowing an explicit decline and retaining the original responsible worker')

    stock_context,stock=login(browser,'stock',mobile=True);enter(stock)
    assert get(stock,base+'/handovers')['records']==[] and get(stock,base+'/handovers/context')['tasks']==[]
    enter(manager);manager.get_by_role('button',name='交接记录',exact=True).click();expect(manager.get_by_text('已承接',exact=True)).to_be_visible();expect(manager.get_by_role('button',name='核对并承接',exact=True)).to_have_count(0)
    manager.screenshot(path=str(OUT/'33-handover-history-desktop.png'),full_page=True)
    checks.append('Unrelated employee cannot read handover snapshots; manager can inspect complete history but cannot accept on behalf of the designated recipient')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Development manual item-by-item handover only; no WeChat mini-program, external delivery, AI summary or attendance'}
    (OUT/'handovers-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
