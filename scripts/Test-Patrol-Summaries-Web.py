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
SAMPLE='巡视摘要验收 '+uuid4().hex[:9]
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


def summaries(page):
    panel=page.get_by_role('dialog').locator('details.patrol-summaries')
    if not panel.evaluate('(e)=>e.open'):panel.locator('summary').first.click()
    expect(panel.get_by_role('button',name='保存当前来源并准备摘要',exact=True)).to_be_visible()
    return panel


def new_summary(page):
    panel=summaries(page)
    panel.get_by_role('button',name='保存当前来源并准备摘要',exact=True).click()
    draft=panel.locator('section.patrol-summary-draft')
    expect(draft).to_contain_text('来源已保存，待生成')
    return draft


def generate(page):
    draft=new_summary(page)
    draft.get_by_role('button',name='生成待核对摘要',exact=True).click()
    expect(draft).to_contain_text('待人工核对')
    expect(draft).to_contain_text('规则摘要，未采用模型结果')
    return draft


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me')
    original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-PATROL-SUMMARY-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':2,'note':'来源摘要研发验收样例'})['id']
    base=f'/properties/{store}'
    grants=[]
    try:
        for uid,role in [(supervisor_id,'SUPERVISOR'),(cleaner_id,'STAFF')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅新样例店临时岗位'})
            grants.append((uid,role))
        locations={name:post(manager,base+'/catalog/locations',{'name':name,'kind':'PUBLIC'})['id'] for name in ['摘要检查点位','摘要未查点位']}
        template=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 原标准','kind':'SAFETY','items':[{'key':'passage','label':'通道核对','standard':'按原条件实际观察','noteRequired':True,'failurePriority':'NORMAL'}],'applicability':{'locationKinds':['PUBLIC'],'roles':['MANAGER','SUPERVISOR'],'modes':['ROUTINE']}})['id']
        post(manager,base+f'/catalog/templates/{template}/publish',{'editVersion':0,'note':'合成开发标准，真实标准待签认'})
        supervisor=login(browser,'supervisor',True)
        worker=login(browser,'cleaner',True)
        now=datetime.now(timezone.utc)
        title=SAMPLE+' 两点巡视'
        plan=post(supervisor,base+'/patrol-plans',{'title':title,'startsAt':(now-timedelta(seconds=1)).isoformat(),'dueAt':(now+timedelta(hours=1)).isoformat(),'basis':'FIXED','purpose':'摘要需引用固定事实并由人核对','mode':'ROUTINE','templateId':template,'points':[{'locationId':uid,'assigneeId':supervisor_id} for uid in locations.values()]})['id']
        post(manager,base+f'/patrol-plans/{plan}/approve',{'version':0,'note':'核对原范围与期限'})
        for actor in [manager,supervisor,worker]:enter(actor)
        caps=get(manager,base+'/patrol-summaries/capability')
        assert caps['configured'] is False,'This script verifies the unconfigured development fallback; do not send samples to a configured provider.'
        assert get(manager,'/capabilities')['patrolSummary']['ruleBasedAvailable'] is True
        open_plan(supervisor,title)
        draft=generate(supervisor)
        expect(draft).to_contain_text('应查 2，已查 0，已独立复核 0')
        expect(summaries(supervisor)).to_contain_text('当前使用规则摘要，模型未配置')
        expect(summaries(supervisor).get_by_role('checkbox')).to_have_count(0)
        expect(draft.get_by_label('核对后的巡视摘要',exact=True)).to_be_visible()
        assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        draft.screenshot(path=str(OUT/'176-patrol-summary-mobile-draft.png'))
        checks.append('Unconfigured development UI explicitly generates a rule-based source summary with exact two-point counts and no fake AI output or external-data opt-in')

        original_text=draft.locator('pre.summary-text').first.inner_text()
        draft.locator('details').filter(has=supervisor.get_by_text('核对固定来源清单',exact=True)).locator('summary').click()
        expect(draft.locator('article.patrol-summary-source')).to_have_count(2)
        draft.locator('article.patrol-summary-source').first.get_by_role('button',name='查看原点位记录',exact=True).click()
        expect(supervisor.get_by_role('dialog')).to_be_visible()
        corrected=original_text+'\n人工核对：尚未实查，不代表合格，按原安排补查。'
        draft.get_by_label('核对后的巡视摘要',exact=True).fill(corrected)
        draft.get_by_label('摘要核对与修正说明',exact=True).fill('核对两个原点位与原期限，补充人工跟进说明')
        draft.get_by_role('button',name='确认保存人工摘要',exact=True).click()
        expect(draft).to_contain_text('已人工确认')
        expect(draft.get_by_role('heading',name='人工确认版本',exact=True)).to_be_visible()
        expect(draft.locator('pre.summary-text').first).to_have_text(original_text)
        expect(draft.locator('pre.summary-text').nth(1)).to_contain_text('人工核对：尚未实查')
        details=get(manager,base+f'/patrol-plans/{plan}')
        assert details['counts']['inspected']==0 and details['counts']['accepted']==0
        draft.screenshot(path=str(OUT/'177-patrol-summary-human-confirmation.png'))
        close(supervisor)
        checks.append('Mobile manager-role user opens fixed source citations, corrects and confirms a separate human version; original draft survives and patrol completion remains zero')

        history=get(manager,base+f'/patrol-summaries?planId={plan}')['records']
        confirmed=history[0]['id']
        open_plan(manager,title)
        panel=summaries(manager)
        panel.locator('article.patrol-summary-history').first.get_by_role('button',name='查看摘要与来源',exact=True).click()
        draft=panel.locator('section.patrol-summary-draft')
        expect(draft).to_contain_text('人工核对：尚未实查')
        expect(draft.get_by_role('button',name='确认保存人工摘要',exact=True)).to_have_count(0)
        close(manager)
        checks.append('Another current management user can verify preserved original and human summary, while creator-only generation and decisions remain protected')

        open_plan(supervisor,title)
        draft=generate(supervisor)
        old_id=get(manager,base+f'/patrol-summaries?planId={plan}')['records'][0]['id']
        detail=get(manager,base+f'/patrol-plans/{plan}')
        point_id=next(x['id'] for x in detail['items'] if x['location_id']==locations['摘要未查点位'])
        post(supervisor,base+f'/patrol-plans/items/{point_id}/missing-note',{'version':0,'note':'合成样例：新记录出现，旧摘要不能继续确认'})
        draft.get_by_role('button',name='刷新摘要记录',exact=True).click()
        expect(draft).to_contain_text('原巡视记录已有变化')
        expect(draft.get_by_role('button',name='确认保存人工摘要',exact=True)).to_have_count(0)
        stale=get(manager,base+f'/patrol-summaries/{old_id}')
        assert stale['sourceCurrent'] is False
        prompt(supervisor,'原记录变化，保留旧摘要作为历史并弃用')
        draft.get_by_role('button',name='弃用本摘要',exact=True).click()
        expect(draft).to_contain_text('已弃用')
        close(supervisor)
        checks.append('A new missing-note record invalidates old snapshot confirmation; history remains readable and creator can discard without changing actual patrol records')

        open_plan(supervisor,title)
        execute(supervisor,'摘要检查点位',False)
        draft=generate(supervisor)
        expect(draft).to_contain_text('应查 2，已查 1，已独立复核 0')
        expect(draft).to_contain_text('未消除问题 1 项')
        expect(draft).to_contain_text('最近未查说明原文摘录')
        current_id=get(manager,base+f'/patrol-summaries?planId={plan}')['records'][0]['id']
        current=get(manager,base+f'/patrol-summaries/{current_id}')
        assert current['input_tokens'] is None and current['output_tokens'] is None
        assert current['provider_model']=='NONE' and current['failure_code'] is None
        close(supervisor)
        checks.append('A fresh summary reflects real failed inspection, unresolved remediation and latest missing-note source; unconfigured rules report no invented model tokens or fees')

        post(worker,base+f'/patrol-summaries/{current_id}/generate',{},403)
        get(worker,base+f'/patrol-summaries/{confirmed}',403)
        post(manager,base+f'/patrol-summaries/{current_id}/confirm',{'version':2,'finalText':'不可代原作者确认','note':'测试权限'},403)
        assert not errors,errors
        checks.append('Staff cannot access summary sources and another manager cannot confirm a creator-owned draft; all real browser pages have zero exceptions')
    finally:
        for uid,role in grants:
            post(manager,base+f'/administration/members/{uid}',{'version':0,'role':role,'enabled':False,'note':'结束本新样例店临时岗位'})
    get(supervisor,base+f'/patrol-summaries/{current_id}',403)
    checks.append('Only temporary new-store roles are revoked at cleanup and former creator immediately loses source and summary access')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Real source snapshots, explicit rule fallback, human correction and confirmation; no live provider call, speech, model quality or labor saving claim'}
    (OUT/'patrol-summaries-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
