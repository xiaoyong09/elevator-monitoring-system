"""Development-only approved patrol scope, missed points and independent review.
Creates a labelled blank store and revokes only its temporary memberships.
"""
import json
import time
from datetime import datetime,timezone,timedelta
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
BASE='http://127.0.0.1:5173'
SAMPLE='巡视提醒验收 '+uuid4().hex[:9]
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
    page.goto(BASE)
    page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(name)
    page.get_by_label('密码',exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click()
    expect(page.get_by_label('当前门店',exact=True)).to_be_visible()
    return page

def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.get_by_label('当前门店',exact=True).select_option(store)

def nav(page,name):
    page.get_by_role('button',name='刷新数据',exact=True).click()
    page.locator('nav').get_by_role('button',name=name,exact=True).click()
    expect(page.get_by_role('heading',name=name,exact=True)).to_be_visible()

def open_plan(page,title):
    nav(page,'巡视计划与漏查')
    article=page.locator('article.patrol-plan').filter(has=page.get_by_role('heading',name=title,exact=True))
    article.get_by_role('button',name='查看应查与执行',exact=True).click()
    dialog=page.get_by_role('dialog')
    expect(dialog.get_by_role('heading',name=title,exact=True)).to_be_visible()
    return dialog

def close(page):
    page.get_by_role('dialog').get_by_role('button',name='关闭',exact=True).click()

def point(page,name):
    return page.get_by_role('dialog').locator('article.patrol-point').filter(has=page.get_by_role('heading',name=name,exact=True))

def prompt(page,note):
    page.once('dialog',lambda dialog:dialog.accept(note))

def execute(page,name,passed=True):
    row=point(page,name)
    row.get_by_role('button',name='执行计划检查',exact=True).click()
    form=row.locator('.cleaning-check-form')
    expect(form.get_by_text('计划点位：'+name,exact=False)).to_be_visible()
    expect(form.get_by_label('检查位置',exact=True)).to_have_count(0)
    form.get_by_role('radio',name='现场检查通过' if passed else '发现问题',exact=True).check()
    form.get_by_label('第1项现场说明',exact=True).fill('本次现场核对记录' if passed else '合成场景：此点位发现待整改问题')
    form.get_by_role('button',name='提交检查记录',exact=True).click()
    expect(form).not_to_be_visible()
    expect(point(page,name)).to_contain_text('已查待复核')

def wait_until(check,seconds=100):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        result=check()
        if result:return result
        time.sleep(.5)
    raise AssertionError('Actual patrol reminder worker result not observed')

def reminder_tab(page):
    nav(page,'待办与通知')
    page.get_by_role('tab',name='巡视提醒',exact=True).click()
    expect(page.get_by_role('heading',name='巡视逾期提醒',exact=True)).to_be_visible()
    return page.locator('.patrol-reminders')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me')
    original=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-PATROL-REMINDER-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':2,'note':'独立巡视提醒与回执开发验收'})['id']
    base=f'/properties/{store}'
    granted=False
    try:
        post(manager,base+f'/administration/members/{supervisor_id}',{'version':None,'role':'SUPERVISOR','enabled':True,'note':'仅本新提醒样例店临时授权'})
        granted=True
        room=post(manager,base+'/catalog/locations',{'name':'提醒验收通道','kind':'PUBLIC'})['id']
        template=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 标准','kind':'SAFETY','items':[{'key':'passage','label':'通道检查','standard':'按现场标准核对可见通道','noteRequired':True,'failurePriority':'NORMAL'}],'applicability':{'locationKinds':['PUBLIC'],'roles':['MANAGER','SUPERVISOR'],'modes':['ROUTINE']}})['id']
        post(manager,base+f'/catalog/templates/{template}/publish',{'editVersion':0,'note':'开发样例标准，不代表专业签认'})
        supervisor=login(browser,'supervisor',True)
        enter(manager)
        enter(supervisor)
        policy=get(manager,base+'/patrol-reminders/policy')
        assert not policy['policy']['enabled']
        panel=reminder_tab(manager)
        panel.get_by_role('button',name='巡视提醒规则',exact=True).click()
        dialog=manager.get_by_role('dialog')
        dialog.get_by_label('巡视自动提醒状态',exact=True).select_option('true')
        dialog.get_by_label('巡视第二级升级间隔分钟',exact=True).fill('1')
        dialog.get_by_label('巡视提醒批准依据',exact=True).fill('本店真实短窗口站内提醒验收；知悉与跟进不替代实际检查')
        dialog.get_by_role('button',name='批准并保存巡视规则',exact=True).click()
        expect(dialog).not_to_be_visible()
        assert get(manager,base+'/patrol-reminders/policy')['policy']['enabled']
        checks.append('Patrol reminder policy defaults off and manager explicitly enables first-level assignee and one-minute approver escalation in the real UI')

        title=SAMPLE+' 逾期未查计划'
        due=datetime.now(timezone.utc)+timedelta(seconds=5)
        plan=post(supervisor,base+'/patrol-plans',{'title':title,'startsAt':(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),'dueAt':due.isoformat(),'basis':'FIXED','purpose':'真实时间演练逾期提醒与回执','mode':'ROUTINE','templateId':template,'points':[{'locationId':room,'assigneeId':supervisor_id}]})['id']
        post(manager,base+f'/patrol-plans/{plan}/approve',{'version':0,'note':'核对接收人与原期限'})
        first=wait_until(lambda:next((n for n in get(supervisor,base+'/patrol-reminders/inbox')['records'] if n['plan_id']==plan and n['level']==1),None))
        assert get(manager,base+'/patrol-reminders/inbox')['records']==[]
        panel=reminder_tab(supervisor)
        expect(panel.get_by_role('button',name='巡视提醒规则',exact=True)).to_have_count(0)
        card=panel.locator('article.inbox-item').filter(has_text=title)
        expect(card).to_contain_text('巡视逾期待执行')
        card.get_by_role('button',name='标为已读',exact=True).click()
        expect(card).to_contain_text('已读')
        current=get(supervisor,base+'/patrol-reminders/inbox')['records'][0]
        assert current['read_at'] and current['acknowledged_at'] is None
        checks.append('Actual scheduled worker delivers only to the assigned supervisor and read state remains distinct from acknowledgement')

        card.get_by_role('button',name='确认知悉并说明安排',exact=True).click()
        dialog=supervisor.get_by_role('dialog')
        dialog.get_by_label('巡视处理说明',exact=True).fill('已联系现场，稍后前往通道核实')
        dialog.get_by_role('button',name='保存巡视处理记录',exact=True).click()
        expect(dialog).not_to_be_visible()
        card.get_by_role('button',name='记录巡视跟进',exact=True).click()
        dialog=supervisor.get_by_role('dialog')
        dialog.get_by_label('巡视处理说明',exact=True).fill('已确认临时现场安排，尚未实际检查')
        dialog.get_by_role('button',name='保存巡视处理记录',exact=True).click()
        expect(dialog).not_to_be_visible()
        expect(card).to_contain_text('已确认临时现场安排')
        assert get(manager,base+f'/patrol-plans/{plan}')['counts']['inspected']==0
        assert len(get(supervisor,base+'/patrol-reminders/inbox')['records'][0]['receipts'])==2
        assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        card.screenshot(path=str(OUT/'172-patrol-reminder-mobile-receipt.png'))
        checks.append('Recipient separately acknowledges and appends follow-up on 390px mobile while the original point remains uninspected')

        second=wait_until(lambda:next((n for n in get(manager,base+'/patrol-reminders/inbox')['records'] if n['plan_id']==plan and n['level']==2),None),110)
        panel=reminder_tab(manager)
        card=panel.locator('article.inbox-item').filter(has_text=title)
        expect(card).to_contain_text('需批准人跟进')
        card.get_by_role('button',name='确认知悉并说明安排',exact=True).click()
        dialog=manager.get_by_role('dialog')
        dialog.get_by_label('巡视处理说明',exact=True).fill('批准人已知悉升级，联系原执行人及时补查')
        dialog.get_by_role('button',name='保存巡视处理记录',exact=True).click()
        expect(dialog).not_to_be_visible()
        panel.get_by_role('tab',name='巡视投递记录',exact=True).click()
        expect(panel).to_contain_text('周主管')
        expect(panel).to_contain_text('陈店长')
        expect(panel).to_contain_text('联系原执行人及时补查')
        panel.screenshot(path=str(OUT/'173-patrol-reminder-escalation-delivery.png'))
        checks.append('A real minute of still-uninspected time escalates to the original plan approver despite supervisor acknowledgement, with delivery attempts and both handling records visible')

        panel=reminder_tab(supervisor)
        card=panel.locator('article.inbox-item').filter(has_text=title)
        card.get_by_role('button',name=title+' · 提醒验收通道',exact=True).click()
        dialog=supervisor.get_by_role('dialog',name='巡视计划与执行记录',exact=True)
        expect(dialog).to_contain_text(title)
        expect(point(supervisor,'提醒验收通道')).to_contain_text('逾期未查')
        execute(supervisor,'提醒验收通道',True)
        expect(point(supervisor,'提醒验收通道')).to_contain_text('超过原期限后补查')
        close(supervisor)
        panel=reminder_tab(supervisor)
        card=panel.locator('article.inbox-item').filter(has_text=title)
        expect(card).to_contain_text('历史提醒')
        expect(card.get_by_role('button',name='记录巡视跟进',exact=True)).to_have_count(0)
        post(supervisor,base+'/patrol-reminders/notifications/'+first['id']+'/follow-up',{'note':'不能给旧提醒追加当前处理'},409)
        open_plan(manager,title)
        prompt(manager,'原期限后补查已独立核实，保留迟查与原处理回执')
        point(manager,'提醒验收通道').get_by_role('button',name='独立复核巡视检查',exact=True).click()
        expect(point(manager,'提醒验收通道')).to_contain_text('已独立复核')
        assert get(manager,base+f'/patrol-plans/{plan}')['counts']['lateInspected']==1
        close(manager)
        checks.append('Reminder opens the original plan; actual late inspection invalidates old reminders, then independent review preserves lateness and prior handling history')

        panel=reminder_tab(supervisor)
        panel.get_by_role('tab',name='巡视投递记录',exact=True).click()
        expect(panel.get_by_role('button',name='重排巡视提醒',exact=True)).to_have_count(0)
        get(manager,f'/properties/{original}/patrol-reminders/inbox',200)
        post(manager,base+'/patrol-reminders/notifications/'+first['id']+'/acknowledge',{'note':'批准人不能代接收人确认'},404)
        attempts=get(manager,base+'/patrol-reminders/deliveries')['records']
        assert len(attempts)==2 and all(r['status']=='LOCAL_READY' for r in attempts)
        assert all(r['attemptsHistory'] for r in attempts)
        assert not errors,errors
        checks.append('Current-role recipient ownership protects acknowledgements and delivery history; real scheduled delivery has one durable notice per level with zero page errors')
    finally:
        policy=get(manager,base+'/patrol-reminders/policy')['policy']
        if policy['enabled']:
            post(manager,base+'/patrol-reminders/policy',{'version':policy['version'],'enabled':False,'escalationMinutes':policy['escalation_minutes'],'note':'开发验收结束，停用仅本新样例店规则'})
        if granted:
            post(manager,base+f'/administration/members/{supervisor_id}',{'version':0,'role':'SUPERVISOR','enabled':False,'note':'结束仅本新样例店临时岗位'})
    get(supervisor,base+'/patrol-reminders/inbox',403)
    checks.append('Test cleanup disables only the new-store patrol policy and revokes its temporary role; former recipient immediately loses inbox access')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Actual one-minute two-level in-app patrol reminders, read/acknowledge/follow-up and late inspection review; no external delivery, AI or automatic completion'}
    (OUT/'patrol-reminders-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()