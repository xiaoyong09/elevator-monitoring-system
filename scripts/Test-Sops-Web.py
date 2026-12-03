"""Development-only effective SOP versions, original-text lookup and exact-version acknowledgement.

Uses a labelled blank property and explicit sample memberships. Real HTTP and UI;
only the lost-response test faults browser transport, never business data or clocks.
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
SAMPLE='SOP验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    nav(page,'SOP知识')


def management(page):
    page.get_by_role('button',name='版本管理',exact=True).click()


def version_card(page,title,version):
    return page.locator('article.sop-card').filter(has_text=title).filter(has_text=f'{CODE} · v{version} ·')


def write_editor(page,title,text,code=None):
    dialog=page.get_by_role('dialog')
    if code:dialog.get_by_label('SOP编码',exact=True).fill(code)
    dialog.get_by_label('SOP标题',exact=True).fill(title)
    dialog.get_by_label('原标准来源与版本',exact=True).fill('本机验收样例标准 v1，非酒店正式SOP')
    dialog.get_by_label('现场联系人及联系安排',exact=True).fill('当班主管，按线下值班电话联系')
    dialog.get_by_label('章节1原文',exact=True).fill(text)
    return dialog


def publish(page,title,version,schedule=False):
    version_card(page,title,version).get_by_role('button',name='核对并发布',exact=True).click();dialog=page.get_by_role('dialog')
    expect(dialog.get_by_text('原文引用：'+CODE+f' · v{version} · §step1',exact=True)).to_be_visible()
    if schedule:
        dialog.get_by_label('生效安排',exact=True).select_option('true')
        dialog.get_by_label('预约生效时间',exact=True).fill((datetime.now(CHINA)+timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'))
    dialog.get_by_label('原文核对与批准依据',exact=True).fill('独立核对样例来源、全部原文、岗位、联系人及生效时段后批准')
    dialog.get_by_role('button',name='批准发布SOP',exact=True).click();expect(dialog).not_to_be_visible()


def finish(page,card,button):
    card.get_by_role('button',name=button,exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('取消 / 撤回原因',exact=True).fill('样例现场安排改变，保留原文和批准历史')
    dialog.get_by_role('button',name='确认结束版本',exact=True).click();expect(dialog).not_to_be_visible()


CHINA=timezone(timedelta(hours=8));CODE='SOP-DEMO';TITLE=SAMPLE+' 停机核验';TEXT='关闭样例设备电源后确认隔离。\n未确认安全不得复位，保持现场值守并联系主管。\n<script>window.sopInjected=true</script>'
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    me=get(manager,'/auth/me');source=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{source}/reference')['people']
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    cleaner_id=next(x['id'] for x in people if x['display_name']=='李阿姨')
    engineer_id=next(x['id'] for x in people if x['role_code']=='ENGINEER')
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-SOP-'+uuid4().hex[:12],'name':SAMPLE+' 空白店','roomCount':2,'note':'仅开发SOP版本验收，不复制正式标准'})['id'];base=f'/properties/{store}/sops'
    for user,role in [(supervisor_id,'SUPERVISOR'),(cleaner_id,'STAFF'),(engineer_id,'ENGINEER')]:
        post(manager,f'/properties/{store}/administration/members/{user}',{'version':None,'role':role,'enabled':True,'note':'明确授予本机SOP样例岗位'})
    supervisor_context,supervisor=login(browser,'supervisor');enter(supervisor);management(supervisor)
    supervisor.get_by_role('button',name='起草SOP',exact=True).click();dialog=write_editor(supervisor,TITLE,TEXT,CODE)
    dialog.get_by_role('button',name='保存SOP草稿',exact=True).click();expect(dialog).not_to_be_visible()
    draft=get(manager,base+'/manage')['records'][0]
    assert get(manager,base)['records']==[]
    expect(supervisor.get_by_role('button',name='核对并发布',exact=True)).to_have_count(0)
    enter(manager);management(manager);publish(manager,TITLE,1)
    checks.append('Supervisor drafts sourced original sections and intended roles; a different manager reviews the exact original and approves publication')

    cleaner_context,cleaner=login(browser,'cleaner',mobile=True);enter(cleaner)
    expect(cleaner.get_by_role('button',name='版本管理',exact=True)).to_have_count(0)
    cleaner.get_by_label('检索SOP原文',exact=True).fill('隔离');cleaner.get_by_role('button',name='检索',exact=True).click()
    cleaner.get_by_role('button',name='查阅完整原文',exact=True).click();dialog=cleaner.get_by_role('dialog')
    expect(dialog.get_by_text(TEXT,exact=True)).to_be_visible();expect(dialog.get_by_text('原文引用：SOP-DEMO · v1 · §step1',exact=True)).to_be_visible()
    assert not cleaner.evaluate('Boolean(window.sopInjected)')
    assert cleaner.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    dialog.screenshot(path=str(OUT/'34-sop-original-mobile.png'))
    checks.append('Mobile employee searches permitted current original text and reads source, contact and versioned section reference; embedded HTML remains inert text')

    dialog.get_by_role('checkbox',name='我已阅读上述版本原文，了解适用范围与联系人',exact=True).check()
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    cleaner.route('**/api/properties/*/sops/*/acknowledge',lose_response)
    dialog.get_by_role('button',name='记录本人知悉',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible()
    cleaner.unroute('**/api/properties/*/sops/*/acknowledge')
    with cleaner.expect_request(lambda r:r.method=='POST' and r.url.endswith('/acknowledge')) as retry:
        dialog.get_by_role('button',name='记录本人知悉',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0]
    assert len(get(manager,base+'/'+draft['id']+'/readers'))==1
    cleaner.get_by_role('button',name='我的知悉记录',exact=True).click();expect(cleaner.get_by_text(TITLE+' · v1',exact=True)).to_be_visible()
    cleaner.screenshot(path=str(OUT/'35-sop-ack-mobile.png'),full_page=True)
    checks.append('Real committed acknowledgement with lost response retries the same key and leaves one exact-version receipt, explicitly separate from training qualification')

    supervisor.get_by_role('button',name='刷新SOP',exact=True).click();version_card(supervisor,TITLE,1).get_by_role('button',name='修订新版本',exact=True).click()
    dialog=write_editor(supervisor,TITLE,'第二版只供工程岗位：核对隔离后记录专业处理人。')
    dialog.get_by_role('checkbox',name='员工',exact=True).uncheck();dialog.get_by_role('checkbox',name='工程',exact=True).check()
    dialog.get_by_role('button',name='保存SOP草稿',exact=True).click();expect(dialog).not_to_be_visible()
    manager.get_by_role('button',name='刷新SOP',exact=True).click();publish(manager,TITLE,2)
    cleaner.get_by_role('button',name='当前有效',exact=True).click();cleaner.get_by_role('button',name='刷新SOP',exact=True).click()
    expect(cleaner.get_by_role('button',name='查阅完整原文',exact=True)).to_have_count(0)
    assert cleaner.request.get(BASE+'/api'+base+'/'+draft['id']).status==404
    assert get(cleaner,base+'/acknowledgements')[0]['version']==1
    engineer_context,engineer=login(browser,'engineer',mobile=True);enter(engineer)
    engineer.get_by_role('button',name='查阅完整原文',exact=True).click();dialog=engineer.get_by_role('dialog')
    expect(dialog.get_by_text('原文引用：SOP-DEMO · v2 · §step1',exact=True)).to_be_visible()
    expect(dialog.get_by_role('button',name='记录本人知悉',exact=True)).to_be_disabled();dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('New role-limited version removes old employee access without falling back; historical knowledge receipt stays on v1 and engineer reads unacknowledged v2')

    supervisor.get_by_role('button',name='刷新SOP',exact=True).click();version_card(supervisor,TITLE,2).get_by_role('button',name='修订新版本',exact=True).click()
    dialog=write_editor(supervisor,TITLE,'预约第三版样例原文，未到时不得替代第二版。');dialog.get_by_role('button',name='保存SOP草稿',exact=True).click();expect(dialog).not_to_be_visible()
    manager.get_by_role('button',name='刷新SOP',exact=True).click();publish(manager,TITLE,3,schedule=True)
    engineer.get_by_role('button',name='刷新SOP',exact=True).click();assert get(engineer,base)['records'][0]['version']==2
    expect(version_card(manager,TITLE,3).get_by_text('待生效',exact=True)).to_be_visible()
    finish(manager,version_card(manager,TITLE,3),'取消预约');assert get(engineer,base)['records'][0]['version']==2
    checks.append('Scheduled v3 stays hidden before its approved time; cancelling that schedule retains v2 and original approval history')

    finish(manager,version_card(manager,TITLE,2),'撤回版本')
    engineer.get_by_role('button',name='刷新SOP',exact=True).click();assert get(engineer,base)['records']==[] and get(cleaner,base)['records']==[]
    expect(version_card(manager,TITLE,1).get_by_text('已被替代',exact=True)).to_be_visible()
    version_card(manager,TITLE,1).get_by_role('button',name='查看知悉记录',exact=True).click();dialog=manager.get_by_role('dialog')
    expect(dialog.get_by_text('李阿姨 · 员工',exact=True)).to_be_visible();dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Withdrawing v2 exposes no older v1 as current, while manager can still inspect the immutable v1 personal receipt')

    supervisor.get_by_role('button',name='起草SOP',exact=True).click();dialog=write_editor(supervisor,SAMPLE+' 取消后续写','未批准样例草稿','SOP-CANCEL')
    dialog.get_by_role('button',name='保存SOP草稿',exact=True).click();expect(dialog).not_to_be_visible()
    cancel_card=supervisor.locator('article.sop-card').filter(has_text=SAMPLE+' 取消后续写');finish(supervisor,cancel_card,'取消草稿')
    cancel_card.get_by_role('button',name='修订新版本',exact=True).click();dialog=supervisor.get_by_role('dialog')
    dialog.get_by_label('章节1原文',exact=True).fill('取消后修订第二版，不复用原版本号')
    dialog.get_by_role('button',name='保存SOP草稿',exact=True).click();expect(dialog).not_to_be_visible()
    assert len([v for v in get(manager,base+'/manage')['records'] if v['code']=='SOP-CANCEL'])==2
    checks.append('Cancelling an initial draft retains its code history and permits a new numbered draft instead of deleting or rewriting it')

    stale=post(supervisor,base,{'code':'SOP-STALE','sourceId':None,'content':{'title':SAMPLE+' 过期阅读','roles':['STAFF'],'sections':[{'key':'step1','title':'样例步骤','text':'阅读时有效，确认时须重新核对当前版本'}],'sourceReference':'仅本机样例原标准','contact':'当班主管'}})
    post(manager,base+'/'+stale['id']+'/publish',{'editVersion':0,'reviewHash':stale['contentHash'],'effectiveFrom':None,'effectiveUntil':None,'note':'独立核对样例来源与有效安排'})
    cleaner.get_by_label('检索SOP原文',exact=True).fill('');cleaner.get_by_role('button',name='检索',exact=True).click()
    cleaner.get_by_role('button',name='刷新SOP',exact=True).click();cleaner.get_by_role('button',name='查阅完整原文',exact=True).click();dialog=cleaner.get_by_role('dialog')
    post(manager,base+'/'+stale['id']+'/end',{'editVersion':1,'note':'员工打开后撤回，确认时不可沿用旧阅读'})
    dialog.get_by_role('checkbox',name='我已阅读上述版本原文，了解适用范围与联系人',exact=True).check();dialog.get_by_role('button',name='记录本人知悉',exact=True).click()
    expect(dialog.get_by_role('alert')).to_contain_text('重新检索原文');expect(dialog.get_by_role('button',name='记录本人知悉',exact=True)).to_be_disabled();dialog.screenshot(path=str(OUT/'36-sop-stale-read.png'));assert get(manager,base+'/'+stale['id']+'/readers')==[]
    dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('A version withdrawn after the employee opened it cannot gain a stale acknowledgement; server rechecks current validity at confirmation')

    assert cleaner.request.get(BASE+'/api'+base+'/manage').status==403
    manager.get_by_role('button',name='刷新SOP',exact=True).click();expect(manager.locator('article.sop-card')).to_have_count(6);manager.screenshot(path=str(OUT/'37-sop-versions-desktop.png'),full_page=True)
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Local approved original text and version-specific acknowledgement only; no AI answers, training qualification or WeChat mini-program'}
    (OUT/'sops-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
