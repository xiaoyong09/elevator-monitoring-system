"""DEVELOPMENT-only periodic maintenance with a real scheduler and task execution.

Creates a labelled store, equipment and explicitly approved plans. No server clock,
database business timestamps or existing account passwords are changed.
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
BASE='http://127.0.0.1:5173'
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
SAMPLE='维保验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
CHINA=timezone(timedelta(hours=8))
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
    page.get_by_role('button',name='登录工作台',exact=True).click()
    expect(page.get_by_text('开发样例环境',exact=True)).to_be_visible()
    assert get(page,'/auth/me')['development'],'Development samples required'
    return context,page


def nav(page,name):
    page.locator('nav').get_by_role('button',name=name,exact=True).click()
    expect(page.get_by_role('heading',name=name,exact=True)).to_be_visible()


def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(store)
    nav(page,'周期维保')


def wait_until(check,seconds=45):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        result=check()
        if result:return result
        time.sleep(.5)
    raise AssertionError('Expected actual scheduled maintenance result was not observed')


def plan_form(page,title,first):
    page.get_by_role('button',name='批准维保计划',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('维保设备',exact=True).select_option(asset)
    dialog.get_by_label('维保计划名称',exact=True).fill(title)
    dialog.get_by_label('作业要求与验收依据',exact=True).fill('本机验收样例：核对厂家要求，检查滤网并记录现场结果，不能代替真实专业维保。')
    dialog.get_by_label('首次执行时间（北京时间）',exact=True).fill(first.astimezone(CHINA).strftime('%Y-%m-%dT%H:%M'))
    dialog.get_by_label('重复周期（天）',exact=True).fill('30')
    dialog.get_by_label('执行后验收期限（小时）',exact=True).fill('24')
    dialog.get_by_label('计划批准依据',exact=True).fill('仅新建样例设备的调度演练，专业作业和周期由酒店另行核对')
    return dialog


def stop_plan(page,title):
    row=page.get_by_role('row').filter(has=page.get_by_text(title,exact=True)).filter(has_text='已批准')
    row.get_by_role('button',name='停用计划',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('停用依据与后续安排',exact=True).fill('本轮验收结束，保留已生成任务，后续专业义务线下核对')
    dialog.get_by_role('button',name='确认停用计划',exact=True).click();expect(dialog).not_to_be_visible()


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');source=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
    people=get(manager,f'/properties/{source}/reference')['people']
    engineering=next(x for x in people if x['role_code']=='ENGINEER');engineer_id=engineering['id']
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-MAINT-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'本机周期维保独立验收样例'})['id']
    base=f'/properties/{store}'
    for user,role in [(engineer_id,'ENGINEER'),(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR')]:
        post(manager,base+f'/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'维保验收样例店岗位授权'})
    location=post(manager,base+'/catalog/locations',{'name':'维保设备点','kind':'PLANT'})['id']
    enter(manager);nav(manager,'设备设施')
    manager.get_by_role('button',name='登记设备',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('设备名称',exact=True).fill(SAMPLE+' 空调');dialog.get_by_label('设备编码',exact=True).fill('AC-'+uuid4().hex[:8])
    dialog.get_by_label('位置',exact=True).select_option(location);dialog.get_by_label('型号',exact=True).fill('验收样例型号')
    dialog.get_by_role('button',name='保存设备',exact=True).click();expect(dialog).not_to_be_visible()
    asset=get(manager,base+'/assets')[0]['id']
    nav(manager,'周期维保');TITLE=SAMPLE+' 滤网保养';TASK='维保 · '+TITLE
    first=datetime.now(timezone.utc)-timedelta(minutes=1)
    dialog=plan_form(manager,TITLE,first)
    dialog.screenshot(path=str(OUT/'24-maintenance-approval.png'))
    dialog.get_by_role('button',name='批准并启用计划',exact=True).click();expect(dialog).not_to_be_visible()
    plan=get(manager,base+'/maintenance')['plans'][0]
    assert plan['title']==TITLE and plan['status']=='APPROVED'
    occurrence=wait_until(lambda:next((o for o in get(manager,base+'/maintenance')['occurrences'] if o['plan_id']==plan['id']),None))
    task_id=occurrence['task_id'];original_deadline=occurrence['due_at'];original_snapshot=occurrence['plan_snapshot']
    task=get(manager,base+f'/tasks/{task_id}')
    assert task['created_by'] is None and task['creation_executor']=='SYSTEM'
    assert task['status']=='OPEN' and task['maintenance']['plan_id']==plan['id']
    manager.get_by_role('button',name='刷新维保',exact=True).click()
    expect(manager.get_by_role('button',name=TASK,exact=True)).to_be_visible()
    manager.screenshot(path=str(OUT/'25-maintenance-desktop.png'),full_page=True)
    checks.append('Manager registers equipment and explicitly approves a plan; real worker creates one unassigned task with SYSTEM creator and original deadline')

    engineer_context,engineer=login(browser,'engineer',mobile=True);enter(engineer)
    expect(engineer.get_by_role('button',name='批准维保计划',exact=True)).to_have_count(0)
    expect(engineer.get_by_role('button',name=TASK,exact=True)).to_have_count(0)
    cleaner_context,cleaner=login(browser,'cleaner',mobile=True);enter(cleaner)
    assert get(cleaner,base+'/maintenance')['plans']==[] and get(cleaner,base+'/maintenance')['occurrences']==[]
    checks.append('Non-managers cannot approve plans or read unassigned work; ordinary employee sees no other maintenance records')

    wait_until(lambda:any(n['task_id']==task_id and n['kind']=='TASK_CREATED' for n in get(manager,base+'/notifications')['records']))
    manager.get_by_role('button',name=TASK,exact=True).click();dialog=manager.get_by_role('dialog')
    expect(dialog.get_by_text('系统按批准计划生成',exact=False)).to_be_visible()
    options=dialog.get_by_label('分派给',exact=True).locator('option').evaluate_all('(els)=>els.map(e=>e.value)')
    assert engineer_id in options and cleaner_id not in options
    dialog.get_by_label('分派给',exact=True).select_option(engineer_id)
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('核对样例工程岗位与线下专业要求后分派')
    dialog.get_by_role('button',name='分派任务',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('处理中')
    dialog.get_by_role('button',name='关闭',exact=True).click()
    engineer.get_by_role('button',name='刷新维保',exact=True).click()
    expect(engineer.get_by_role('button',name=TASK,exact=True)).to_be_visible()
    assert engineer.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    engineer.screenshot(path=str(OUT/'26-maintenance-mobile.png'),full_page=True)
    engineer.get_by_role('button',name='查看本期要求',exact=True).click();dialog=engineer.get_by_role('dialog')
    expect(dialog.get_by_text('本机验收样例：',exact=False)).to_be_visible()
    dialog.get_by_role('button',name='打开关联工单',exact=True).click();dialog=engineer.get_by_role('dialog')
    expect(dialog.get_by_text('系统按批准计划生成',exact=False)).to_be_visible()
    checks.append('Manager receives actual creation notice and assigns eligible engineering staff; mobile assignee reads fixed requirements and opens the same task')

    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('等待现场作业条件，不计完成')
    dialog.get_by_role('button',name='等待外部条件',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('等待条件')
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('条件具备恢复现场样例作业')
    dialog.get_by_role('button',name='恢复处理',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('处理中')
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('完成样例作业，结果和现场依据已核对，提交独立验收')
    dialog.get_by_role('button',name='提交验收',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('待验收')
    expect(dialog.get_by_role('button',name='验收并关闭',exact=True)).to_have_count(0)
    dialog.get_by_role('button',name='关闭',exact=True).click()
    manager.get_by_role('button',name='刷新维保',exact=True).click();manager.get_by_role('button',name=TASK,exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('不同人员按批准要求核验样例维保结果')
    dialog.get_by_role('button',name='验收并关闭',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('已关闭');dialog.get_by_role('button',name='关闭',exact=True).click()
    assert get(manager,base+f'/tasks/{task_id}')['due_at']==original_deadline
    checks.append('Engineer records waiting/resume and submits work, cannot self-accept; independent manager accepts while original deadline is unchanged')

    # Enough actual scheduled rounds elapsed while the task was being handled; refresh is read-only.
    for _ in range(3):manager.get_by_role('button',name='刷新维保',exact=True).click()
    same=[o for o in get(manager,base+'/maintenance')['occurrences'] if o['plan_id']==plan['id']]
    assert len(same)==1 and same[0]['task_id']==task_id and same[0]['status']=='CLOSED'
    stop_plan(manager,TITLE)
    stopped=next(p for p in get(manager,base+'/maintenance')['plans'] if p['id']==plan['id'])
    preserved=next(o for o in get(manager,base+'/maintenance')['occurrences'] if o['task_id']==task_id)
    assert stopped['status']=='STOPPED' and preserved['plan_snapshot']==original_snapshot and preserved['due_at']==original_deadline
    checks.append('Repeated refresh and scheduled retries keep one period; stopping preserves accepted task, original requirements and deadline')

    # A future plan is stopped through the UI before it is due; it must never produce a task.
    FUTURE=SAMPLE+' 未来计划';dialog=plan_form(manager,FUTURE,datetime.now(timezone.utc)+timedelta(days=1))
    dialog.get_by_role('button',name='批准并启用计划',exact=True).click();expect(dialog).not_to_be_visible()
    future=next(p for p in get(manager,base+'/maintenance')['plans'] if p['title']==FUTURE)
    assert not any(o['plan_id']==future['id'] for o in get(manager,base+'/maintenance')['occurrences'])
    stop_plan(manager,FUTURE)
    checks.append('Future approved plan does not create work early and can be stopped with an explicit reason before dispatch')

    # Retain an unfinished task after stopping its plan; stopping must not close or cancel it.
    UNFINISHED=SAMPLE+' 停计划保留未完';dialog=plan_form(manager,UNFINISHED,datetime.now(timezone.utc)-timedelta(minutes=1))
    dialog.get_by_role('button',name='批准并启用计划',exact=True).click();expect(dialog).not_to_be_visible()
    unfinished=next(p for p in get(manager,base+'/maintenance')['plans'] if p['title']==UNFINISHED)
    last=wait_until(lambda:next((o for o in get(manager,base+'/maintenance')['occurrences'] if o['plan_id']==unfinished['id']),None))
    manager.get_by_role('button',name='刷新维保',exact=True).click();stop_plan(manager,UNFINISHED)
    assert get(manager,base+f"/tasks/{last['task_id']}")['status']=='OPEN'
    checks.append('Stopping a plan after generation leaves its unfinished task OPEN for real follow-up')

    assert not errors,errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local development periodic plans and manual acceptance; no equipment control or professional certification'}
    (OUT/'maintenance-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    for context in [manager_context,engineer_context,cleaner_context]:context.close()
    browser.close()
