"""Local development identity acceptance. Uses disposable sample accounts, never demo-account passwords."""
import json
import time
from datetime import datetime
from datetime import timedelta, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
STAMP=datetime.now().strftime('%m%d%H%M%S')
SAMPLE='人员验收 '+STAMP
USERNAME='identity-'+STAMP
TEMP='Temporary_'+uuid4().hex
PERSONAL='Personal_'+uuid4().hex
RESET='Reset_'+uuid4().hex
FINAL='Final_'+uuid4().hex
checks,errors=[],[]

def login(browser,username,password,mobile=False):
    context=browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page=context.new_page()
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:5173');page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(username);page.get_by_label('密码',exact=True).fill(password)
    page.get_by_role('button',name='登录工作台',exact=True).click()
    if username=='manager':
        expect(page.get_by_text('开发样例环境',exact=True)).to_be_visible()
        me=context.request.get('http://127.0.0.1:5173/api/auth/me').json()
        assert me['development'],'Identity acceptance requires DEVELOPMENT samples'
        store=next(s['id'] for s in me['properties'] if s['code']=='DEMO-01')
        page.get_by_label('当前门店',exact=True).select_option(store)
    return context,page

def nav(page):
    page.locator('nav').get_by_role('button',name='门店与人员',exact=True).click()
    expect(page.get_by_role('heading',name='门店与人员',exact=True)).to_be_visible()

def tab(page,name):page.get_by_role('tab',name=name,exact=True).click()
def row(page,text):return page.locator('.content table').get_by_role('row').filter(has_text=text)
def change_password(page,old,new):
    expect(page.get_by_role('heading',name='修改登录密码',exact=True)).to_be_visible()
    page.get_by_label('当前密码',exact=True).fill(old)
    page.get_by_label('新密码',exact=True).fill(new)
    page.get_by_label('确认新密码',exact=True).fill(new)
    page.get_by_role('button',name='更新密码并重新登录',exact=True).click()
    expect(page.get_by_role('button',name='登录工作台',exact=True)).to_be_visible()

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager_context,manager=login(browser,'manager',CONFIG['developmentPassword'])
    expect(manager.get_by_text('开发样例环境',exact=True)).to_be_visible()
    nav(manager)
    manager.get_by_role('button',name='开通本店员工',exact=True).click()
    dialog=manager.get_by_role('dialog')
    dialog.get_by_label('员工姓名',exact=True).fill(SAMPLE+' 员工')
    dialog.get_by_label('登录账号',exact=True).fill(USERNAME)
    dialog.get_by_label('初始临时密码',exact=True).fill(TEMP)
    dialog.get_by_label('开通依据',exact=True).fill('仅用于本机权限验收，非真实员工')
    dialog.get_by_role('button',name='开通账号',exact=True).click()
    expect(dialog).not_to_be_visible();expect(row(manager,USERNAME)).to_have_count(1)
    worker_context,worker=login(browser,USERNAME,TEMP,mobile=True)
    change_password(worker,TEMP,PERSONAL)
    worker.get_by_label('账号',exact=True).fill(USERNAME);worker.get_by_label('密码',exact=True).fill(PERSONAL)
    worker.get_by_role('button',name='登录工作台',exact=True).click()
    expect(worker.get_by_role('heading',name='任务与客需',exact=True)).to_be_visible()
    expect(worker.locator('nav').get_by_role('button',name='门店与人员',exact=True)).to_have_count(0)
    checks.append('New account must change temporary password before entering mobile workspace')

    manager.get_by_role('button',name='快速报事',exact=True).click();dialog=manager.get_by_role('dialog')
    title=SAMPLE+' 交接工单'
    dialog.get_by_label('问题标题',exact=True).fill(title)
    dialog.get_by_label('位置',exact=True).select_option(label='301')
    dialog.get_by_label('类别',exact=True).select_option('QUALITY')
    dialog.get_by_label('具体情况',exact=True).fill('用于账号撤权后的工单交接验证，非真实酒店问题')
    dialog.get_by_role('button',name='创建报事',exact=True).click();expect(dialog).not_to_be_visible()
    manager.locator('nav').get_by_role('button',name='任务与客需',exact=True).click()
    manager.get_by_role('button',name=title,exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('分派给',exact=True).select_option(label=SAMPLE+' 员工 · 保洁员工')
    dialog.get_by_label('操作说明 / 验收结果',exact=True).fill('分派新账号处理样例')
    dialog.get_by_role('button',name='分派任务',exact=True).click();expect(dialog.locator('.detail-title .tag')).to_have_text('处理中')
    dialog.get_by_role('button',name='关闭',exact=True).click()
    worker.get_by_role('button',name='刷新数据',exact=True).click();expect(worker.get_by_role('button',name=title,exact=True)).to_be_visible()

    nav(manager);tab(manager,'门店资料');manager.get_by_role('button',name='新增门店',exact=True).click();dialog=manager.get_by_role('dialog')
    store_name=SAMPLE+' 验证店'
    dialog.get_by_label('门店名称',exact=True).fill(store_name)
    dialog.get_by_label('门店编码',exact=True).fill('ID-'+STAMP)
    dialog.get_by_label('登记房间数',exact=True).fill('12')
    dialog.get_by_label('维护依据',exact=True).fill('独立空白样例店，不复制期初库存')
    dialog.get_by_role('button',name='保存门店',exact=True).click();expect(dialog).not_to_be_visible()
    row(manager,store_name).get_by_role('button',name='管理此店人员',exact=True).click()
    manager.get_by_role('button',name='授权已有账号',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('选择组织账号',exact=True).select_option(label=SAMPLE+' 员工 · '+USERNAME)
    dialog.get_by_label('授权或交接说明',exact=True).fill('授权第二家样例店，保持首店权限')
    dialog.get_by_role('button',name='保存授权',exact=True).click();expect(dialog).not_to_be_visible()
    worker.get_by_role('button',name='刷新数据',exact=True).click()
    expect(worker.get_by_label('当前门店',exact=True).locator('option').filter(has_text=store_name)).to_have_count(1)
    checks.append('Create blank store and grant existing employee explicit second-store membership')

    manager.get_by_role('button',name='返回工作门店',exact=True).click()
    row(manager,USERNAME).get_by_role('button',name='调整授权',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('本店访问权限',exact=True).select_option('false')
    dialog.get_by_label('授权或交接说明',exact=True).fill('撤销首店，保留第二店；未完工单待重新分派')
    dialog.get_by_role('button',name='保存授权',exact=True).click();expect(dialog).not_to_be_visible()
    worker.get_by_role('button',name='刷新数据',exact=True).click()
    expect(worker.get_by_label('当前门店',exact=True)).to_have_value(manager.get_by_label('当前门店',exact=True).locator('option').filter(has_text=store_name).get_attribute('value'))
    expect(worker.get_by_role('button',name=title,exact=True)).to_have_count(0)
    manager.locator('nav').get_by_role('button',name='任务与客需',exact=True).click()
    manager.get_by_role('button',name=title,exact=True).click();dialog=manager.get_by_role('dialog')
    expect(dialog.locator('.detail-title .tag')).to_have_text('待接单')
    expect(dialog.get_by_text('人员撤权或授权到期，退回待分派',exact=False)).to_be_visible()
    dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Revoking one store updates existing session, preserves second store, returns unfinished task')

    nav(manager);tab(manager,'组织账号')
    row(manager,USERNAME).get_by_role('button',name='重置密码',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('新的临时密码',exact=True).fill(RESET)
    dialog.get_by_label('操作及交接依据',exact=True).fill('已核实样例账号本人，验证所有旧会话失效')
    dialog.get_by_role('button',name='重置并要求改密',exact=True).click();expect(dialog).not_to_be_visible()
    worker.get_by_role('button',name='刷新数据',exact=True).click()
    expect(worker.get_by_role('button',name='登录工作台',exact=True)).to_be_visible()
    worker.get_by_label('账号',exact=True).fill(USERNAME);worker.get_by_label('密码',exact=True).fill(RESET)
    worker.get_by_role('button',name='登录工作台',exact=True).click();change_password(worker,RESET,FINAL)
    worker.get_by_label('账号',exact=True).fill(USERNAME);worker.get_by_label('密码',exact=True).fill(FINAL)
    worker.get_by_role('button',name='登录工作台',exact=True).click()
    expect(worker.get_by_role('heading',name='任务与客需',exact=True)).to_be_visible()
    checks.append('Password reset invalidates existing mobile session and forces another personal password change')

    manager.get_by_role('button',name='刷新数据',exact=True).click();tab(manager,'组织账号')
    row(manager,USERNAME).get_by_role('button',name='全局停用',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('操作及交接依据',exact=True).fill('样例离职，全局停用；保留历史')
    dialog.get_by_role('button',name='确认全局停用',exact=True).click();expect(dialog).not_to_be_visible()
    worker.get_by_role('button',name='刷新数据',exact=True).click()
    expect(worker.get_by_role('button',name='登录工作台',exact=True)).to_be_visible()
    row(manager,USERNAME).get_by_role('button',name='恢复账号',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('操作及交接依据',exact=True).fill('恢复演示账号以验证已撤销门店不自动恢复')
    dialog.get_by_role('button',name='恢复账号',exact=True).click();expect(dialog).not_to_be_visible()
    worker.get_by_label('账号',exact=True).fill(USERNAME);worker.get_by_label('密码',exact=True).fill(FINAL)
    worker.get_by_role('button',name='登录工作台',exact=True).click()
    expect(worker.get_by_label('当前门店',exact=True).locator('option')).to_have_count(1)
    checks.append('Global disable ends all-store session; restore does not restore revoked first-store authorization')

    tab(manager,'账号审计')
    expect(manager.get_by_text('PASSWORD_RESET',exact=True).first).to_be_visible()
    expect(manager.get_by_text('ACCOUNT_STATE_CHANGED',exact=True).first).to_be_visible()
    assert TEMP not in manager.locator('body').inner_text() and RESET not in manager.locator('body').inner_text()
    manager.screenshot(path=str(OUT/'10-identity-audit.png'),full_page=True)
    tab(manager,'本店人员');manager.screenshot(path=str(OUT/'11-members-desktop.png'),full_page=True)
    mobile_context,mobile=login(browser,'manager',CONFIG['developmentPassword'],mobile=True)
    expect(mobile.get_by_text('开发样例环境',exact=True)).to_be_visible();nav(mobile)
    expect(row(mobile,USERNAME)).to_have_count(1)
    assert mobile.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    mobile.screenshot(path=str(OUT/'12-members-mobile.png'),full_page=True)
    checks.append('Identity audit excludes passwords and 390px mobile members view has no page overflow')

    # Verify the actual scheduled worker, not just calling the expiry service in a unit test.
    source_id=manager.get_by_label('当前门店',exact=True).input_value()
    def post(path,body):
        token=manager.request.get('http://127.0.0.1:5173/api/auth/csrf').json()
        response=manager.request.post('http://127.0.0.1:5173/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})
        assert response.status==200, f'HTTP {response.status} for {path}'
        return response.json()
    expiry=post(f'/properties/{source_id}/administration/users',{'username':'expiry-'+STAMP,'displayName':SAMPLE+' 临时人员','temporaryPassword':'Expire_'+uuid4().hex,'role':'STAFF','validUntil':(datetime.now(timezone.utc)+timedelta(seconds=5)).isoformat(),'note':'验证实际30秒定时回收程序'})
    references=manager.request.get(f'http://127.0.0.1:5173/api/properties/{source_id}/reference').json()
    location=next(l['id'] for l in references['locations'] if l['name']=='301')
    task=post(f'/properties/{source_id}/tasks',{'locationId':location,'title':SAMPLE+' 到期交接','description':'临时授权到期任务回收样例','category':'QUALITY','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()})
    post(f'/properties/{source_id}/tasks/{task["id"]}/transitions',{'version':0,'action':'ASSIGN','assigneeId':expiry['id'],'note':'到期前分配样例任务'})
    deadline=time.monotonic()+45
    reclaimed=False
    while time.monotonic()<deadline:
        detail=manager.request.get(f'http://127.0.0.1:5173/api/properties/{source_id}/tasks/{task["id"]}').json()
        if detail['status']=='OPEN' and any(e['action']=='ACCESS_HANDOVER' and e['actor']=='系统' for e in detail['events']):
            reclaimed=True;break
        time.sleep(1)
    assert reclaimed,'Scheduled expiry did not return task within 45 seconds'
    checks.append('Actual scheduled expiry reclaims unfinished task and records SYSTEM executor')
    assert not errors,errors
    browser.close()

(OUT/'identity-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False))
