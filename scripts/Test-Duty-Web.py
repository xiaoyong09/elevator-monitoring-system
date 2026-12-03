"""Local DEVELOPMENT duty roster and real scheduled reminder acceptance.

Creates a labelled blank store and uses explicit memberships for existing sample
accounts. Never changes passwords, database timestamps or the server clock.
"""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173'
STAMP=datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
SAMPLE='值班验收 '+STAMP
checks,errors=[],[]
CHINA=timezone(timedelta(hours=8))


def get(page,path):
    response=page.request.get(BASE+'/api'+path)
    assert response.status==200,f'HTTP {response.status} for {path}'
    return response.json()


def post(page,path,body):
    token=get(page,'/auth/csrf')
    response=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})
    assert response.status==200,f'HTTP {response.status} for {path}'
    return response.json()


def wait_until(check,seconds=45):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        value=check()
        if value:return value
        time.sleep(.5)
    raise AssertionError('Expected actual worker outcome was not observed')


def login(browser,name,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name);page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click()
    expect(page.get_by_text('开发样例环境',exact=True)).to_be_visible()
    assert get(page,'/auth/me')['development'],'Development samples only'
    return context,page


def nav(page,name):
    page.locator('nav').get_by_role('button',name=name,exact=True).click()
    expect(page.get_by_role('heading',name=name,exact=True)).to_be_visible()


def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(store)
    nav(page,'班次与值班')


def approve(page,title,start,end):
    page.get_by_role('button',name='批准新班次',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('班次名称',exact=True).fill(title)
    dialog.get_by_label('开始时间（北京时间）',exact=True).fill(start.astimezone(CHINA).strftime('%Y-%m-%dT%H:%M'))
    dialog.get_by_label('结束时间（北京时间）',exact=True).fill(end.astimezone(CHINA).strftime('%Y-%m-%dT%H:%M'))
    dialog.get_by_label('一级责任人',exact=True).select_option(supervisor)
    dialog.get_by_label('二级责任人',exact=True).select_option(manager_id)
    dialog.get_by_role('checkbox',name='李阿姨 · 员工',exact=True).check()
    dialog.get_by_label('批准依据与联系安排',exact=True).fill('本机值班安排验收；紧急事项按人工预案联系，不代表真实签到')
    dialog.get_by_role('button',name='批准并发布班次',exact=True).click()
    return dialog


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');source=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01');manager_id=me['id']
    people=get(manager,f'/properties/{source}/reference')['people']
    cleaner=next(x['id'] for x in people if x['display_name']=='李阿姨')
    supervisor=next(x['id'] for x in people if x['display_name']=='周主管')
    engineer=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-DUTY-'+STAMP,'name':SAMPLE+' 空白店','roomCount':4,'note':'本机班次与通知测试，不复制真实数据'})['id']
    base=f'/properties/{store}'
    for user,role in [(cleaner,'STAFF'),(supervisor,'SUPERVISOR'),(engineer,'ENGINEER')]:
        post(manager,base+f'/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'仅新建值班验收店的明确授权'})
    location=post(manager,base+'/catalog/locations',{'name':'值班检查点','kind':'PUBLIC'})['id']
    enter(manager)
    now=datetime.now(timezone.utc)
    dialog=approve(manager,SAMPLE+' 当前值班组',now-timedelta(minutes=3),now+timedelta(hours=2))
    expect(dialog).not_to_be_visible()
    card=manager.locator('article.duty-card').filter(has=manager.get_by_role('heading',name=SAMPLE+' 当前值班组',exact=True))
    expect(card.get_by_text('当前班次',exact=True)).to_be_visible()
    assert card.locator('.duty-members>span').count()==3
    manager.screenshot(path=str(OUT/'18-duty-desktop.png'),full_page=True)
    date_start=now.astimezone(CHINA).date()-timedelta(days=1)
    date_end=date_start+timedelta(days=5)
    shift=get(manager,base+f'/duty-shifts?start={date_start}&end={date_end}')['records'][0]
    checks.append('Manager approves a real current duty group with two distinct contacts and full member roster')

    dialog=approve(manager,SAMPLE+' 重叠班次',now-timedelta(minutes=2),now+timedelta(hours=1))
    expect(dialog.get_by_role('alert')).to_contain_text('该时段已有批准班次')
    dialog.get_by_role('button',name='取消',exact=True).click()
    assert len(get(manager,base+f'/duty-shifts?start={date_start}&end={date_end}')['records'])==1
    checks.append('Overlapping group is rejected through the UI without partial roster records')

    cleaner_context,worker=login(browser,'cleaner',mobile=True);enter(worker)
    expect(worker.get_by_role('heading',name=SAMPLE+' 当前值班组',exact=True)).to_be_visible()
    expect(worker.get_by_role('button',name='批准新班次',exact=True)).to_have_count(0)
    worker_card=worker.locator('article.duty-card')
    expect(worker_card.locator('.duty-members>span')).to_have_count(1)
    assert get(worker,base+f'/duty-shifts?start={date_start}&end={date_end}')['records'][0]['members'][0]['id']==cleaner
    assert worker.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    worker.screenshot(path=str(OUT/'19-duty-mobile.png'),full_page=True)
    off_context,off=login(browser,'engineer',mobile=True);enter(off)
    expect(off.get_by_text('当前日期范围没有可查看的班次',exact=True)).to_be_visible()
    checks.append('Mobile employee sees only own arrangement, off-duty employee sees no other roster, with no page overflow')

    nav(manager,'待办与通知');manager.get_by_role('button',name='提醒规则',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('自动提醒状态',exact=True).select_option('true')
    dialog.get_by_label('未接单与逾期提醒接收范围',exact=True).select_option('true')
    for label in ['低优先级等待分钟','普通优先级等待分钟','高优先级等待分钟','紧急优先级等待分钟','第二级升级间隔分钟']:
        dialog.get_by_label(label,exact=True).fill('1')
    dialog.get_by_label('批准依据与联系安排',exact=True).fill('仅在验收样例店启用按班次接收；两级责任人与替代途径已人工确认')
    dialog.get_by_role('button',name='批准并保存规则',exact=True).click();expect(dialog).not_to_be_visible()
    expect(manager.get_by_text('自动未接单/逾期提醒：',exact=False)).to_contain_text('按当前班次')
    policy=get(manager,base+'/notification-policy')['policy'];assert policy['duty_routing']
    checks.append('Duty-based reminder routing requires explicit policy approval and remains separate from external delivery')

    def task(title):
        task_id=post(manager,base+'/tasks',{'locationId':location,'title':title,'description':'本机值班提醒样例','category':'SERVICE','priority':'CRITICAL','dueAt':(datetime.now(timezone.utc)-timedelta(minutes=3)).isoformat()})['id']
        post(manager,base+f'/tasks/{task_id}/transitions',{'version':0,'action':'ASSIGN','assigneeId':cleaner,'note':'值班员工处理样例'})
        return task_id

    task_id=task(SAMPLE+' 两级逾期')
    supervisor_context,lead=login(browser,'supervisor');enter(lead)
    def notifications(page,task_id):return [n for n in get(page,base+'/notifications')['records'] if n['task_id']==task_id and n['kind'].startswith('OVERDUE')]
    wait_until(lambda:len(notifications(worker,task_id))==2)
    assert {n['kind'] for n in notifications(lead,task_id)}=={'OVERDUE_L1'}
    assert {n['kind'] for n in notifications(manager,task_id)}=={'OVERDUE_L2'}
    assert not notifications(off,task_id)
    nav(manager,'待办与通知');manager.get_by_role('tab',name='通知投递',exact=True).click()
    deliveries=get(manager,base+'/notification-deliveries')['records']
    first=next(d for d in deliveries if d['task_id']==task_id and d['event_type']=='TASK_REMINDER' and any(a['duty_contact_name']=='周主管' for a in get(manager,base+f"/notification-deliveries/{d['id']}/attempts")))
    row=manager.get_by_role('row').filter(has=manager.get_by_role('button',name=SAMPLE+' 两级逾期',exact=True)).filter(has_text='TASK_REMINDER')
    manager.get_by_role('button',name='刷新待办',exact=True).click()
    expect(row.first).to_be_visible()
    row.first.get_by_role('button',name='查看尝试',exact=True).click()
    expect(manager.get_by_role('dialog').get_by_text('投递时班次：',exact=False)).to_be_visible()
    manager.get_by_role('dialog').get_by_role('button',name='关闭',exact=True).click()
    checks.append('Actual scheduler routes level one to primary, level two to secondary and both to on-duty assignee; attempts retain roster evidence')

    nav(manager,'班次与值班')
    card=manager.locator('article.duty-card').filter(has=manager.get_by_role('heading',name=SAMPLE+' 当前值班组',exact=True))
    card.get_by_role('button',name='撤销班次',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('撤销原因',exact=True).fill('演练班次缺口，未完工单保持待处理')
    dialog.get_by_role('button',name='确认撤销班次',exact=True).click();expect(dialog).not_to_be_visible()
    expect(card.get_by_text('已撤销',exact=True)).to_be_visible()
    assert get(manager,base+f'/tasks/{task_id}')['status']=='IN_PROGRESS'
    gap_task=task(SAMPLE+' 无当班组')
    failed=wait_until(lambda:next((d for d in get(manager,base+'/notification-deliveries')['records'] if d['task_id']==gap_task and d['result_code']=='NO_ACTIVE_DUTY_SHIFT'),None))
    assert not notifications(manager,gap_task) and not notifications(lead,gap_task) and not notifications(worker,gap_task)
    nav(manager,'待办与通知');manager.get_by_role('tab',name='通知投递',exact=True).click()
    failed_row=manager.get_by_role('row').filter(has=manager.get_by_role('button',name=SAMPLE+' 无当班组',exact=True)).filter(has_text='当前没有已批准的值班组')
    manager.get_by_role('button',name='刷新待办',exact=True).click();expect(failed_row.first).to_be_visible()
    manager.screenshot(path=str(OUT/'20-duty-gap-delivery.png'),full_page=True)
    checks.append('Cancelling preserves history and existing tasks; a real roster gap fails visibly without broadcasting to managers')

    nav(manager,'班次与值班')
    dialog=approve(manager,SAMPLE+' 替代值班组',datetime.now(timezone.utc)-timedelta(minutes=1),datetime.now(timezone.utc)+timedelta(hours=2))
    expect(dialog).not_to_be_visible()
    nav(manager,'待办与通知');manager.get_by_role('tab',name='通知投递',exact=True).click()
    # Requeue one failed event explicitly; another may recover through normal backoff.
    current=next(d for d in get(manager,base+'/notification-deliveries')['records'] if d['id']==failed['id'])
    if current['status']=='FAILED':
        post(manager,base+f"/notification-deliveries/{failed['id']}/retry",{'note':'替代值班组已批准，重新核对当前责任人'})
    wait_until(lambda:len(notifications(worker,gap_task))==2)
    assert len(notifications(lead,gap_task))==1 and len(notifications(manager,gap_task))==1
    attempts=get(manager,base+f"/notification-deliveries/{failed['id']}/attempts")
    assert len(attempts)>=2 and any(a['duty_shift_title']==SAMPLE+' 替代值班组' for a in attempts)
    checks.append('Approving a replacement roster recovers failed reminders with historical attempts and no duplicate personal notifications')

    # Ensure overnight groups can be queried on the next local calendar day.
    tomorrow=datetime.now(CHINA).replace(hour=23,minute=0,second=0,microsecond=0)+timedelta(days=1)
    nav(manager,'班次与值班');dialog=approve(manager,SAMPLE+' 跨日夜班',tomorrow,tomorrow+timedelta(hours=8))
    expect(dialog).not_to_be_visible()
    next_day=(tomorrow+timedelta(hours=8)).date().isoformat()
    worker.get_by_role('button',name='刷新数据',exact=True).click();nav(worker,'班次与值班')
    worker.get_by_label('班次开始日期',exact=True).fill(next_day);worker.get_by_label('班次结束日期',exact=True).fill(next_day)
    expect(worker.get_by_role('heading',name=SAMPLE+' 跨日夜班',exact=True)).to_be_visible()
    checks.append('Overnight shift appears when querying its following local calendar day')

    # Stop only the short-cycle rule created by this script; preserve the sample history.
    policy=get(manager,base+'/notification-policy')['policy']
    post(manager,base+'/notification-policy',{'version':policy['version'],'enabled':False,'dutyRouting':True,'lowMinutes':1,'normalMinutes':1,'highMinutes':1,'criticalMinutes':1,'escalationMinutes':1,'note':'值班验收结束，关闭本样例店短周期规则'})
    assert not errors,errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Approved duty arrangements and local inbox only; no attendance or external delivery'}
    (OUT/'duty-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    for context in [manager_context,cleaner_context,supervisor_context,off_context]:context.close()
    browser.close()
