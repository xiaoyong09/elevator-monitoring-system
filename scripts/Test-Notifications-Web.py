"""Local demo only: live workers, personal inbox, explicit policy and failed delivery recovery."""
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
STAMP=datetime.now().strftime('%m%d%H%M%S')
SAMPLE='通知验收 '+STAMP
checks,errors=[],[]

def login(browser,account,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:5173');page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(account);page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click();expect(page.get_by_text('开发样例环境',exact=True)).to_be_visible()
    return context,page

def post(page,path,body):
    token=page.request.get('http://127.0.0.1:5173/api/auth/csrf').json()
    response=page.request.post('http://127.0.0.1:5173/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})
    assert response.status==200,f'HTTP {response.status} for {path}'
    return response.json()

def get(page,path):
    response=page.request.get('http://127.0.0.1:5173/api'+path)
    assert response.status==200,f'HTTP {response.status} for {path}'
    return response.json()

def wait_until(check,seconds=30):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        result=check()
        if result:return result
        time.sleep(.5)
    raise AssertionError('Expected live notification condition did not occur')

def enter(page,store):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(label=store)
    page.locator('nav').get_by_role('button',name='待办与通知',exact=True).click()
    expect(page.get_by_role('heading',name='待办与通知',exact=True)).to_be_visible()

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');source=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
    store_name=SAMPLE+' 空白店'
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'NOTE-'+STAMP,'name':store_name,'roomCount':8,'note':'本机站内提醒验证空白店，不复制任何真实业务数据'})['id']
    base=f'/properties/{store}'
    reference=get(manager,f'/properties/{source}/reference')
    cleaner_id=next(u['id'] for u in reference['people'] if u['display_name']=='李阿姨')
    supervisor_id=next(u['id'] for u in reference['people'] if u['display_name']=='周主管')
    location=post(manager,base+'/catalog/locations',{'name':'检查点A','kind':'PUBLIC'})['id']
    post(manager,base+f'/administration/members/{cleaner_id}',{'version':None,'role':'STAFF','enabled':True,'note':'仅新建样例店的任务与通知测试'})
    def task(title,due):
        return post(manager,base+'/tasks',{'locationId':location,'title':title,'description':'仅开发验收，非真实酒店问题','category':'QUALITY','priority':'CRITICAL','dueAt':due})['id']
    future=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
    unattended=task(SAMPLE+' 无人接单样例',future)
    overdue=task(SAMPLE+' 逾期样例',(datetime.now(timezone.utc)-timedelta(minutes=2)).isoformat())
    started=time.monotonic()
    enter(manager,store_name)
    expect(manager.get_by_text('自动未接单/逾期提醒：',exact=False)).to_contain_text('未启用')
    manager.get_by_role('button',name='提醒规则',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('自动提醒状态',exact=True).select_option('true')
    for label in ['低优先级等待分钟','普通优先级等待分钟','高优先级等待分钟','紧急优先级等待分钟','第二级升级间隔分钟']:
        dialog.get_by_label(label,exact=True).fill('1')
    dialog.get_by_label('批准依据与联系安排',exact=True).fill('本机1分钟规则演练；仅站内可查看，不代表电话或外部消息送达')
    dialog.get_by_role('button',name='批准并保存规则',exact=True).click();expect(dialog).not_to_be_visible()
    expect(manager.get_by_text('自动未接单/逾期提醒：',exact=False)).to_contain_text('已启用')
    checks.append('Rule requires explicit manager approval; external channels remain unconfigured')

    assigned=task(SAMPLE+' 员工处理样例',future)
    post(manager,base+f'/tasks/{assigned}/transitions',{'version':0,'action':'ASSIGN','assigneeId':cleaner_id,'note':'指定有权样例员工'})
    cleaner_context,cleaner=login(browser,'cleaner',mobile=True);enter(cleaner,store_name)
    notification=wait_until(lambda:next((n for n in get(cleaner,base+'/notifications')['records'] if n['task_id']==assigned and n['kind']=='TASK_ASSIGN'),None))
    cleaner.get_by_role('tab',name='我的通知',exact=True).click();cleaner.get_by_role('button',name='刷新待办',exact=True).click()
    item=cleaner.locator('article.inbox-item').filter(has=cleaner.get_by_role('button',name=SAMPLE+' 员工处理样例',exact=True))
    expect(item.get_by_text('任务已分派给您',exact=True)).to_be_visible()
    before=get(cleaner,base+f'/tasks/{assigned}')
    item.get_by_role('button',name='我已知悉',exact=True).click()
    expect(item.get_by_text('已知悉',exact=False)).to_be_visible()
    after=get(cleaner,base+f'/tasks/{assigned}')
    assert before['version']==after['version'] and before['status']==after['status']=='IN_PROGRESS'
    cleaner.screenshot(path=str(OUT/'13-inbox-mobile.png'),full_page=True)
    checks.append('Live worker delivers personal mobile inbox; acknowledgement does not change task state')

    item.get_by_role('button',name=SAMPLE+' 员工处理样例',exact=True).click();dialog=cleaner.get_by_role('dialog')
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('样例处理完成，提交独立复核')
    dialog.get_by_role('button',name='提交验收',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('待验收')
    dialog.get_by_role('button',name='关闭',exact=True).click()
    wait_until(lambda:any(n['task_id']==assigned and n['kind']=='TASK_SUBMIT' for n in get(manager,base+'/notifications')['records']))
    manager.get_by_role('tab',name='我的通知',exact=True).click();manager.get_by_role('button',name='刷新待办',exact=True).click()
    review=manager.locator('article.inbox-item').filter(has=manager.get_by_role('button',name=SAMPLE+' 员工处理样例',exact=True)).filter(has_text='处理结果待您验收')
    review.get_by_role('button',name=SAMPLE+' 员工处理样例',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('按演示条件完成不同人员验收')
    dialog.get_by_role('button',name='验收并关闭',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('已关闭')
    dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Submission notifies eligible independent reviewer; notification links to actual task acceptance')

    # A deliberately missing independent reviewer creates a real, diagnosable delivery failure.
    failed=task(SAMPLE+' 缺少验收人样例',future)
    post(manager,base+f'/tasks/{failed}/transitions',{'version':0,'action':'CLAIM','note':'负责人本人处理样例'})
    post(manager,base+f'/tasks/{failed}/transitions',{'version':1,'action':'SUBMIT','note':'只有本人管理岗位，需其他复核人'})
    delivery=wait_until(lambda:next((d for d in get(manager,base+'/notification-deliveries')['records'] if d['task_id']==failed and d['event_type']=='TASK_SUBMIT' and d['status']=='FAILED'),None))
    assert delivery['result_code']=='NO_ELIGIBLE_RECIPIENT'
    manager.get_by_role('tab',name='通知投递',exact=True).click();manager.get_by_role('button',name='刷新待办',exact=True).click()
    failed_row=manager.get_by_role('row').filter(has=manager.get_by_role('button',name=SAMPLE+' 缺少验收人样例',exact=True)).filter(has_text='处理结果待您验收')
    expect(failed_row.get_by_text('没有符合权限的接收人',exact=True)).to_be_visible()
    failed_row.get_by_role('button',name='查看尝试',exact=True).click();dialog=manager.get_by_role('dialog')
    expect(dialog.get_by_text('没有符合权限的接收人',exact=True).first).to_be_visible()
    dialog.get_by_role('button',name='关闭',exact=True).click()
    # Repair the missing recipient before requeueing; the live worker may run immediately.
    post(manager,base+f'/administration/members/{supervisor_id}',{'version':None,'role':'SUPERVISOR','enabled':True,'note':'补充独立复核人，仅样例新店'})
    failed_row.get_by_role('button',name='重新排队',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('排查结果与重试原因',exact=True).fill('已补充授权另一位主管作为独立复核人，修复原失败原因后重试')
    dialog.get_by_role('button',name='确认重新排队',exact=True).click();expect(dialog).not_to_be_visible()
    completed=wait_until(lambda:next((d for d in get(manager,base+'/notification-deliveries')['records'] if d['id']==delivery['id'] and d['status']=='LOCAL_READY'),None),seconds=40)
    assert completed['total_attempts']>=2
    manager.get_by_role('button',name='刷新待办',exact=True).click()
    expect(failed_row.get_by_text('站内可查看',exact=True)).to_be_visible()
    manager.screenshot(path=str(OUT/'14-notification-delivery.png'),full_page=True)
    checks.append('Real missing-recipient failure, attempt history, audited manual requeue and recovered eligibility')

    # Let the actual clock/worker reach the 1-minute threshold; do not edit database timestamps.
    remaining=max(20,100-(time.monotonic()-started))
    wait_until(lambda:any(n['task_id']==unattended and n['kind']=='UNASSIGNED_L1' for n in get(manager,base+'/notifications')['records']),seconds=remaining)
    notices=get(manager,base+'/notifications')['records']
    assert any(n['task_id']==overdue and n['kind']=='OVERDUE_L1' for n in notices)
    assert any(n['task_id']==overdue and n['kind']=='OVERDUE_L2' for n in notices)
    manager.get_by_role('tab',name='我的通知',exact=True).click();manager.get_by_role('button',name='刷新待办',exact=True).click()
    reminder=manager.locator('article.inbox-item').filter(has=manager.get_by_role('button',name=SAMPLE+' 无人接单样例',exact=True)).filter(has_text='无人接单提醒')
    expect(reminder).to_have_count(1)
    manager.screenshot(path=str(OUT/'15-unassigned-and-overdue.png'),full_page=True)
    checks.append('Actual 1-minute unassigned reminder and overdue two-level reminder arrive without duplicate records')

    mobile_context,mobile=login(browser,'manager',mobile=True);enter(mobile,store_name)
    expect(mobile.get_by_role('button',name='提醒规则',exact=True)).to_be_visible()
    assert mobile.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    mobile.screenshot(path=str(OUT/'16-workbench-mobile.png'),full_page=True)
    caps=get(manager,'/capabilities');assert caps['notifications']['configured'] is False and caps['localInbox']['configured'] is True
    checks.append('Mobile workbench has no page overflow and capabilities distinguish local inbox from external delivery')

    # Stop demo automatic reminders so later development is not flooded by this short policy.
    current=get(manager,base+'/notification-policy')['policy']
    post(manager,base+'/notification-policy',{'version':current['version'],'enabled':False,'lowMinutes':1,'normalMinutes':1,'highMinutes':1,'criticalMinutes':1,'escalationMinutes':1,'note':'实际定时验证结束，停止本样例店短周期提醒'})
    assert not errors,errors
    browser.close()

(OUT/'notifications-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False))
