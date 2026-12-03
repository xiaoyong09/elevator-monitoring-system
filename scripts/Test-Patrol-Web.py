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
SAMPLE='巡视计划验收 '+uuid4().hex[:9]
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

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me')
    original=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    manager_id=me['id']
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-PATROL-'+uuid4().hex[:10],'name':SAMPLE,'roomCount':3,'note':'巡视计划独立开发验收样例'})['id']
    base=f'/properties/{store}'
    grants=[]
    try:
        for user,role in [(supervisor_id,'SUPERVISOR'),(cleaner_id,'STAFF')]:
            post(manager,base+f'/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'仅本新样例店临时授权'})
            grants.append((user,role))
        locations={name:post(manager,base+'/catalog/locations',{'name':name,'kind':'PUBLIC'})['id'] for name in ['巡视大堂','巡视楼层','巡视侧门']}
        template=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 巡视标准','kind':'SAFETY','items':[{'key':'passage','label':'巡视通道核对','standard':'通道无明显堆物','noteRequired':True,'failurePriority':'NORMAL'}],'applicability':{'locationKinds':['PUBLIC'],'roles':['MANAGER','SUPERVISOR'],'modes':['ROUTINE']}})['id']
        post(manager,base+f'/catalog/templates/{template}/publish',{'editVersion':0,'note':'仅样例检查条件，真实标准待现场签认'})
        supervisor=login(browser,'supervisor',True)
        worker=login(browser,'cleaner',True)
        enter(manager)
        enter(supervisor)
        enter(worker)
        expect(worker.locator('nav').get_by_role('button',name='巡视计划与漏查',exact=True)).to_have_count(0)
        nav(supervisor,'巡视计划与漏查')
        supervisor.get_by_role('button',name='新建巡视计划',exact=True).click()
        dialog=supervisor.get_by_role('dialog')
        title=SAMPLE+' 当班固定巡视'
        dialog.get_by_label('巡视计划名称',exact=True).fill(title)
        dialog.get_by_label('计划检查标准',exact=True).select_option(template)
        dialog.get_by_label('巡视目的 / 重点依据',exact=True).fill('固定检查三处点位，未查保留原因与原期限')
        for name in locations:
            dialog.get_by_role('checkbox',name=name,exact=True).check()
            dialog.get_by_label(name+'执行人',exact=True).select_option(supervisor_id)
        dialog.get_by_role('button',name='保存巡视草稿',exact=True).click()
        expect(supervisor.get_by_role('dialog')).to_contain_text('待批准')
        expect(supervisor.get_by_role('button',name='批准巡视计划',exact=True)).to_have_count(0)
        expect(supervisor.get_by_role('button',name='执行计划检查',exact=True)).to_have_count(0)
        plan=get(manager,base+'/patrol-plans?start='+datetime.now(timezone(timedelta(hours=8))).date().isoformat()+'&end='+datetime.now(timezone(timedelta(hours=8))).date().isoformat())['records'][0]['id']
        close(supervisor)
        dialog=open_plan(manager,title)
        prompt(manager,'店长独立核对原标准、应查三点及人员期限')
        dialog.get_by_role('button',name='批准巡视计划',exact=True).click()
        expect(dialog).to_contain_text('已批准')
        close(manager)
        checks.append('Supervisor creates three explicit expected points; only independent manager approval enables execution and staff has no patrol access')

        post(supervisor,base+'/inspections',{'templateId':template,'templateVersion':1,'locationId':locations['巡视大堂'],'mode':'ROUTINE','results':[{'key':'passage','passed':True,'note':'独立检查不得填补计划点位'}]})
        assert get(manager,base+f'/patrol-plans/{plan}')['counts']['inspected']==0
        dialog=open_plan(supervisor,title)
        prompt(supervisor,'临时需要处理其他事项，稍后继续巡视')
        point(supervisor,'巡视楼层').get_by_role('button',name='记录未查原因',exact=True).click()
        expect(point(supervisor,'巡视楼层')).to_contain_text('临时需要处理其他事项')
        assert get(manager,base+f'/patrol-plans/{plan}')['counts']['inspected']==0
        assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        point(supervisor,'巡视楼层').screenshot(path=str(OUT/'169-patrol-mobile-missing-reason.png'))
        execute(supervisor,'巡视大堂',False)
        expect(point(supervisor,'巡视大堂').get_by_role('button',name='独立复核巡视检查',exact=True)).to_have_count(0)
        close(supervisor)
        checks.append('Standalone checks and missing-reason notes do not complete planned points; mobile execution pre-fills exact point and frozen standard')

        dialog=open_plan(manager,title)
        prompt(manager,'仍有缺陷时尝试复核')
        point(manager,'巡视大堂').get_by_role('button',name='独立复核巡视检查',exact=True).click()
        expect(dialog.get_by_role('alert')).to_contain_text('仍有未消除问题')
        point(manager,'巡视大堂').get_by_role('button',name='巡视通道核对',exact=True).click()
        task_dialog=manager.get_by_role('dialog',name='任务详情与处理轨迹',exact=True)
        task_dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('按巡视问题安排实际整改')
        task_dialog.get_by_label('分派给',exact=True).select_option(cleaner_id)
        task_dialog.get_by_role('button',name='分派任务',exact=True).click()
        expect(task_dialog.locator('.detail-title')).to_contain_text('处理中')
        close(manager)
        nav(worker,'任务与客需')
        worker.get_by_role('button',name='巡视通道核对',exact=True).click()
        task_dialog=worker.get_by_role('dialog')
        task_dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('已按现场要求完成整改，提交独立验收')
        task_dialog.get_by_role('button',name='提交验收',exact=True).click()
        expect(task_dialog.locator('.detail-title')).to_contain_text('待验收')
        close(worker)
        nav(manager,'任务与客需')
        manager.get_by_role('button',name='巡视通道核对',exact=True).click()
        task_dialog=manager.get_by_role('dialog')
        task_dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('现场核实整改后独立验收')
        task_dialog.get_by_role('button',name='验收并关闭',exact=True).click()
        expect(task_dialog.locator('.detail-title')).to_contain_text('已关闭')
        close(manager)
        dialog=open_plan(manager,title)
        prompt(manager,'关联隐患已整改验收，独立复核原巡视记录')
        point(manager,'巡视大堂').get_by_role('button',name='独立复核巡视检查',exact=True).click()
        expect(point(manager,'巡视大堂')).to_contain_text('已独立复核')
        checks.append('A failed planned check creates the original remediation task and cannot be reviewed until that task is independently accepted')

        row=point(manager,'巡视楼层')
        row.get_by_label('巡视楼层改派人员',exact=True).select_option(manager_id)
        prompt(manager,'原执行人需处理其他事项，由店长接续本点位，期限不变')
        row.get_by_role('button',name='改派点位',exact=True).click()
        expect(point(manager,'巡视楼层')).to_contain_text('原执行人需处理其他事项')
        execute(manager,'巡视楼层',True)
        expect(point(manager,'巡视楼层').get_by_role('button',name='独立复核巡视检查',exact=True)).to_have_count(0)
        close(manager)
        dialog=open_plan(supervisor,title)
        expect(point(supervisor,'巡视楼层')).to_contain_text('原执行人：')
        prompt(supervisor,'主管独立复核店长实际检查结果')
        point(supervisor,'巡视楼层').get_by_role('button',name='独立复核巡视检查',exact=True).click()
        expect(point(supervisor,'巡视楼层')).to_contain_text('已独立复核')
        close(supervisor)
        checks.append('Manager reassignment retains original person, reason and deadline; the new inspector cannot self-review and another manager role verifies the result')

        dialog=open_plan(manager,title)
        prompt(manager,'本班停止侧门后续巡视，原应查与已查记录保留')
        dialog.get_by_role('button',name='取消后续巡视',exact=True).click()
        expect(point(manager,'巡视侧门')).to_contain_text('已取消')
        data=get(manager,base+f'/patrol-plans/{plan}')
        assert data['counts']['expected']==3 and data['counts']['inspected']==2 and data['counts']['accepted']==2 and data['counts']['cancelled']==1
        dialog.screenshot(path=str(OUT/'170-patrol-manager-history.png'))
        close(manager)
        checks.append('Cancelling pending execution retains the three-point denominator, two accepted checks and one separately cancelled point')

        deadline=datetime.now(timezone.utc)+timedelta(seconds=4)
        late_title=SAMPLE+' 短窗口迟查'
        late=post(supervisor,base+'/patrol-plans',{'title':late_title,'startsAt':(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),'dueAt':deadline.isoformat(),'basis':'RISK','purpose':'真实时间短窗口演练迟查标记，不改数据库时间','mode':'ROUTINE','templateId':template,'points':[{'locationId':locations['巡视侧门'],'assigneeId':supervisor_id}]})['id']
        post(manager,base+f'/patrol-plans/{late}/approve',{'version':0,'note':'核对短窗口现场演练'})
        remaining=(deadline-datetime.now(timezone.utc)).total_seconds()+.15
        if remaining>0:time.sleep(remaining)
        dialog=open_plan(supervisor,late_title)
        expect(point(supervisor,'巡视侧门')).to_contain_text('逾期未查')
        assert get(manager,base+f'/patrol-plans/{late}')['counts']['missing']==1
        execute(supervisor,'巡视侧门',True)
        expect(point(supervisor,'巡视侧门')).to_contain_text('超过原期限后补查')
        point(supervisor,'巡视侧门').screenshot(path=str(OUT/'171-patrol-mobile-late-check.png'))
        close(supervisor)
        dialog=open_plan(manager,late_title)
        prompt(manager,'原期限之后的补查已核对，迟查事实保留')
        point(manager,'巡视侧门').get_by_role('button',name='独立复核巡视检查',exact=True).click()
        assert get(manager,base+f'/patrol-plans/{late}')['counts']['lateInspected']==1
        expect(point(manager,'巡视侧门')).to_contain_text('超过原期限后补查')
        close(manager)
        checks.append('Real elapsed deadline creates an overdue point; late execution and independent review preserve the original late label')
        get(worker,base+f'/patrol-plans/{late}',403)
        get(manager,f'/properties/{original}/patrol-plans/{late}',404)
        assert not errors,errors
        checks.append('Current staff and cross-store permissions protect plans and all tested pages have zero browser exceptions')
    finally:
        for user,role in grants:
            post(manager,base+f'/administration/members/{user}',{'version':0,'role':role,'enabled':False,'note':'撤销本新巡视样例店临时授权'})
    get(supervisor,base+f'/patrol-plans/{plan}',403)
    checks.append('Revoking the temporary new-store supervisor role immediately blocks plan history access')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Approved explicit one-time fixed/risk scope, actual check/review and late facts; no recurring scheduler, random sampling, external notification, AI or professional certification'}
    (OUT/'patrol-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()