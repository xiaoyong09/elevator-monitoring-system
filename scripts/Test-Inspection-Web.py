"""DEVELOPMENT-only inspection scope, manual spot check and major safety review.

Uses a newly labelled blank store, explicit sample memberships and real workers.
No passwords, production data or system clock are changed.
"""
import json
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
BASE='http://127.0.0.1:5173'
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
SAMPLE='检查复核验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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


def wait_until(check,seconds=60):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        result=check()
        if result:return result
        time.sleep(.5)
    raise AssertionError('Expected actual worker result not observed')


def task_detail(page):
    nav(page,'任务与客需')
    page.get_by_role('button',name=RISK,exact=True).click()
    return page.get_by_role('dialog')


def close(page):page.get_by_role('dialog').get_by_role('button',name='关闭',exact=True).click()


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');source=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01');manager_id=me['id']
    reference=get(manager,f'/properties/{source}/reference')
    cleaner_id=next(x['id'] for x in reference['people'] if x['role_code']=='STAFF')
    supervisor_id=next(x['id'] for x in reference['people'] if x['role_code']=='SUPERVISOR')
    engineer_id=next(x['id'] for x in reference['people'] if x['role_code']=='ENGINEER')
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-INSPECT-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'检查适用与重大隐患复核独立样例'})['id']
    base=f'/properties/{store}'
    for user,role in [(cleaner_id,'STAFF'),(supervisor_id,'SUPERVISOR'),(engineer_id,'ENGINEER')]:
        post(manager,base+f'/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'仅新店验收授权'})
    room=post(manager,base+'/catalog/locations',{'name':'检查客房','kind':'ROOM'})['id']
    public=post(manager,base+'/catalog/locations',{'name':'公共区域','kind':'PUBLIC'})['id']
    enter(manager);nav(manager,'基础资料');manager.get_by_role('tab',name='检查标准',exact=True).click()
    manager.get_by_role('button',name='新建标准',exact=True).click();dialog=manager.get_by_role('dialog')
    TITLE=SAMPLE+' 安全标准';RISK=SAMPLE+' 重大通道问题'
    dialog.get_by_label('标准名称',exact=True).fill(TITLE)
    dialog.get_by_label('标准类别',exact=True).select_option('SAFETY')
    for label in ['公共区域','库位','设备点位','工程','库管','总部','日常检查']:
        dialog.get_by_role('checkbox',name=label,exact=True).uncheck()
    dialog.get_by_label('第1项检查对象',exact=True).fill(RISK)
    dialog.get_by_label('第1项合格条件',exact=True).fill('仅验收样例：由酒店责任人批准的可见检查条件')
    dialog.get_by_label('第1项观察说明要求',exact=True).select_option('true')
    dialog.get_by_label('第1项不合格优先级',exact=True).select_option('CRITICAL')
    dialog.screenshot(path=str(OUT/'21-inspection-policy.png'))
    dialog.get_by_role('button',name='保存草稿',exact=True).click();expect(dialog).not_to_be_visible()
    row=manager.get_by_role('row').filter(has=manager.get_by_role('button',name=TITLE,exact=True))
    row.get_by_role('button',name='审核发布',exact=True).click();dialog=manager.get_by_role('dialog')
    expect(dialog.get_by_text('适用位置：客房',exact=False)).to_be_visible()
    expect(dialog.get_by_text('每次须填观察说明',exact=False)).to_be_visible()
    dialog.get_by_label('批准说明',exact=True).fill('范围、优先级、观察说明与专业复核条件由责任人核对，仅本机样例')
    dialog.get_by_role('button',name='批准并立即发布',exact=True).click();expect(dialog).not_to_be_visible()
    template=next(t for t in get(manager,base+'/catalog/templates') if t['title']==TITLE)
    assert template['applicability']=={'locationKinds':['ROOM'],'roles':['MANAGER','SUPERVISOR','STAFF'],'modes':['SELF','SPOT']}
    checks.append('Manager publishes versioned scope, required observation and critical failure priority after reviewing the exact policy')

    cleaner_context,worker=login(browser,'cleaner',mobile=True);enter(worker);nav(worker,'检查与品质')
    article=worker.locator('article.template').filter(has=worker.get_by_role('heading',name=TITLE,exact=True))
    article.get_by_role('button',name='开始检查',exact=True).click();dialog=worker.get_by_role('dialog')
    expect(dialog.get_by_label('检查位置',exact=True).locator('option')).to_have_count(2)
    assert dialog.get_by_label('检查方式',exact=True).locator('option').all_text_contents()==['员工自检']
    dialog.get_by_label('检查位置',exact=True).select_option(room)
    dialog.get_by_role('radio',name='现场检查通过',exact=True).check()
    dialog.get_by_role('button',name='提交检查记录',exact=True).click()
    assert not dialog.get_by_label('第1项现场说明',exact=True).evaluate('(el)=>el.checkValidity()')
    assert get(worker,base+'/inspections')==[]
    dialog.get_by_role('radio',name='发现问题',exact=True).check()
    dialog.get_by_label('第1项现场说明',exact=True).fill('合成验收场景：可见通道异常，先按预案联系并隔离，非真实事故')
    dialog.screenshot(path=str(OUT/'22-inspection-mobile.png'))
    assert worker.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    dialog.get_by_role('button',name='提交检查记录',exact=True).click();expect(dialog).not_to_be_visible()
    original=get(worker,base+'/inspections')[0];finding=next(f for f in get(manager,base+'/findings') if f['inspection_id']==original['id']);task=finding['task_id']
    assert finding['severity']=='CRITICAL' and original['mode']=='SELF'
    assert original['template_snapshot']['applicability']['locationKinds']==['ROOM']
    checks.append('Mobile self-check filters positions and modes, requires passing-item observation and creates one critical remediation finding')

    engineer_context,engineer=login(browser,'engineer');enter(engineer);nav(engineer,'检查与品质')
    expect(engineer.get_by_role('heading',name=TITLE,exact=True)).to_have_count(0)
    supervisor_context,supervisor=login(browser,'supervisor');enter(supervisor);nav(supervisor,'检查与品质')
    supervisor.locator('article.template').filter(has=supervisor.get_by_role('heading',name=TITLE,exact=True)).get_by_role('button',name='开始检查',exact=True).click()
    dialog=supervisor.get_by_role('dialog');dialog.get_by_label('检查位置',exact=True).select_option(room);dialog.get_by_label('检查方式',exact=True).select_option('SPOT')
    dialog.get_by_role('radio',name='现场检查通过',exact=True).check();dialog.get_by_label('第1项现场说明',exact=True).fill('主管抽检观察记录，本次所检项目符合样例条件')
    dialog.get_by_role('button',name='提交检查记录',exact=True).click();expect(dialog).not_to_be_visible()
    assert any(r['mode']=='SPOT' for r in get(supervisor,base+'/inspections'))
    checks.append('Excluded role cannot see execution template while supervisor records a separate manual spot check')

    detail=task_detail(manager);detail.get_by_label('分派给',exact=True).select_option(cleaner_id)
    detail.get_by_label('操作说明 / 验收结果',exact=True).fill('交由样例员工整改，专业紧急处置按人工预案')
    detail.get_by_role('button',name='分派任务',exact=True).click();expect(detail.locator('.detail-title .tag')).to_have_text('处理中');close(manager)
    detail=task_detail(worker);detail.get_by_label('操作说明 / 验收结果',exact=True).fill('样例整改完成，提交独立复核')
    detail.get_by_role('button',name='提交验收',exact=True).click();expect(detail.locator('.detail-title .tag')).to_have_text('待验收')
    expect(detail.get_by_label('指定独立复核人',exact=True)).to_have_count(0);close(worker)
    failed=wait_until(lambda:next((d for d in get(manager,base+'/notification-deliveries')['records'] if d['task_id']==task and d['event_type']=='TASK_SUBMIT' and d['result_code']=='NO_DESIGNATED_SAFETY_REVIEWER'),None))
    nav(manager,'待办与通知');manager.get_by_role('tab',name='通知投递',exact=True).click()
    expect(manager.get_by_text('重大安全隐患尚未指定独立复核人',exact=True)).to_be_visible()
    detail=task_detail(manager);expect(detail.get_by_role('button',name='验收并关闭',exact=True)).to_be_disabled()
    options=detail.get_by_label('指定独立复核人',exact=True).locator('option').evaluate_all('(els)=>els.map(e=>e.value)')
    assert cleaner_id not in options and supervisor_id in options
    detail.get_by_label('指定独立复核人',exact=True).select_option(supervisor_id)
    detail.get_by_label('复核人指定依据',exact=True).fill('已人工核对周主管的专业适任性，独立于原检查人与处理人')
    detail.get_by_role('button',name='确认指定复核人',exact=True).click()
    expect(detail.get_by_text('指定复核人：',exact=False)).to_contain_text('周主管')
    expect(detail.get_by_role('button',name='验收并关闭',exact=True)).to_be_disabled()
    detail.screenshot(path=str(OUT/'23-safety-designation.png'));close(manager)
    checks.append('Major safety submission visibly fails notification until owner designates an independent reviewer; unrelated manager cannot accept')

    notice=wait_until(lambda:next((n for n in get(supervisor,base+'/notifications')['records'] if n['task_id']==task and n['kind']=='TASK_SAFETY_REVIEWER'),None))
    nav(supervisor,'待办与通知');supervisor.get_by_role('tab',name='我的通知',exact=True).click();supervisor.get_by_role('button',name='刷新待办',exact=True).click()
    item=supervisor.locator('article.inbox-item').filter(has_text='重大隐患待指定人复核').filter(has=supervisor.get_by_role('button',name=RISK,exact=True))
    item.get_by_role('button',name=RISK,exact=True).click();detail=supervisor.get_by_role('dialog')
    expect(detail.get_by_role('button',name='验收并关闭',exact=True)).to_be_enabled()
    detail.get_by_label('操作说明 / 验收结果',exact=True).fill('样例现场复核要求返工')
    detail.get_by_role('button',name='退回整改',exact=True).click();expect(detail.locator('.detail-title .tag')).to_have_text('需返工');close(supervisor)
    worker.get_by_role('button',name='刷新数据',exact=True).click();detail=task_detail(worker)
    expect(detail.get_by_text('指定复核人：',exact=False)).to_contain_text('尚未指定')
    detail.get_by_label('操作说明 / 验收结果',exact=True).fill('返工补充后再次提交')
    detail.get_by_role('button',name='提交验收',exact=True).click();expect(detail.locator('.detail-title .tag')).to_have_text('待验收');close(worker)
    manager.get_by_role('button',name='刷新数据',exact=True).click();detail=task_detail(manager)
    detail.get_by_label('指定独立复核人',exact=True).select_option(supervisor_id);detail.get_by_label('复核人指定依据',exact=True).fill('返工后重新核对并指定独立复核')
    detail.get_by_role('button',name='确认指定复核人',exact=True).click();expect(detail.get_by_text('指定复核人：',exact=False)).to_contain_text('周主管');close(manager)
    supervisor.get_by_role('button',name='刷新数据',exact=True).click();detail=task_detail(supervisor)
    detail.get_by_label('操作说明 / 验收结果',exact=True).fill('再次现场核查样例整改结果，独立复核通过')
    detail.get_by_role('button',name='验收并关闭',exact=True).click();expect(detail.locator('.detail-title .tag')).to_have_text('已关闭');close(supervisor)
    assert next(f for f in get(manager,base+'/findings') if f['task_id']==task)['status']=='RESOLVED'
    nav(manager,'检查与品质');original_row=manager.get_by_role('row').filter(has_text='李阿姨').filter(has_text=TITLE)
    manager.on('dialog',lambda d:d.accept('重大整改已由指定人员独立验收，复核原检查'))
    original_row.get_by_role('button',name='复核通过',exact=True).click();expect(original_row.get_by_text('已复核',exact=True)).to_be_visible()
    checks.append('Designated reviewer receives actionable notice, return clears designation, resubmission needs fresh approval before resolution and inspection review')

    # Publish a new restricted revision while preserving the original self-check snapshot.
    nav(manager,'基础资料');manager.get_by_role('tab',name='检查标准',exact=True).click()
    row=manager.get_by_role('row').filter(has=manager.get_by_role('button',name=TITLE,exact=True))
    row.get_by_role('button',name='修订新版本',exact=True).click();dialog=manager.get_by_role('dialog')
    NEW=TITLE+' 公区抽检版';dialog.get_by_label('标准名称',exact=True).fill(NEW)
    dialog.get_by_role('checkbox',name='客房',exact=True).uncheck();dialog.get_by_role('checkbox',name='公共区域',exact=True).check()
    for label in ['店长','员工','员工自检']:dialog.get_by_role('checkbox',name=label,exact=True).uncheck()
    dialog.get_by_role('button',name='保存草稿',exact=True).click();expect(dialog).not_to_be_visible()
    row=manager.get_by_role('row').filter(has=manager.get_by_role('button',name=NEW,exact=True));row.get_by_role('button',name='审核发布',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('批准说明',exact=True).fill('新版仅主管对公区抽检，历史检查保留原范围')
    dialog.get_by_role('button',name='批准并立即发布',exact=True).click();expect(dialog).not_to_be_visible()
    worker.get_by_role('button',name='刷新数据',exact=True).click();nav(worker,'检查与品质')
    expect(worker.locator('article.template')).to_have_count(0)
    worker.get_by_role('button',name=TITLE,exact=True).click();dialog=worker.get_by_role('dialog')
    expect(dialog.get_by_text('适用位置：客房',exact=False)).to_be_visible();expect(dialog.get_by_text('每次须填观察说明',exact=False)).to_be_visible()
    assert worker.evaluate('document.documentElement.scrollWidth<=innerWidth+1');close(worker)
    checks.append('Scope revision removes employee execution access while old self-check retains original applicability, requirements and results')

    assert not errors,errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Manual checks and explicit review only; no AI, professional certification or automatic sampling'}
    (OUT/'inspection-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    for context in [manager_context,cleaner_context,supervisor_context,engineer_context]:context.close()
    browser.close()
