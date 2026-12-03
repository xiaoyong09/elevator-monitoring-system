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
SAMPLE='巡视异常验收 '+uuid4().hex[:9]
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


def exception_panel(page,name):
    row=point(page,name)
    section=row.locator('details.patrol-exceptions')
    if not section.get_attribute('open') and not section.evaluate('(e)=>e.open'):
        section.locator('summary').click()
    expect(section.get_by_role('button',name='刷新异常记录',exact=True)).to_be_visible()
    return section


def report(page,name,kind='BLOCKED',no_photo=''):
    panel=exception_panel(page,name)
    panel.get_by_role('button',name='报告巡视异常',exact=True).click()
    form=panel.locator('form.patrol-exception-form')
    form.get_by_label('异常类型',exact=True).select_option(kind)
    form.get_by_label('巡视异常现场原因',exact=True).fill('开发合成场景：现场限制，暂未完成实际核查')
    form.get_by_label('异常凭证编号或联系来源',exact=True).fill('合成联系凭证 '+SAMPLE)
    form.get_by_label('异常替代核实依据',exact=True).fill('核对值班记录与负责人的联系安排，真实情况需现场复核')
    form.get_by_label('异常后续责任与安排',exact=True).fill('原执行人联系现场补查，原期限保留')
    form.get_by_label('无法拍照原因（有照片可留空）',exact=True).fill(no_photo)
    form.get_by_role('button',name='保存异常草稿',exact=True).click()
    expect(form).not_to_be_visible()
    row=panel.locator('article.patrol-exception').first
    expect(row).to_contain_text('异常草稿')
    return row


def report_action(page,row,action,note):
    prompt(page,note)
    row.get_by_role('button',name=action,exact=True).click()


def png_bytes():
    import struct,zlib
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',20,20,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+b'\x99\xbb\xaa'*20)*20))+chunk(b'IEND',b'')


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    manager=login(browser,'manager')
    me=get(manager,'/auth/me')
    original=next(x['id'] for x in me['properties'] if x['code']=='DEMO-01')
    people=get(manager,f'/properties/{original}/reference')['people']
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR')
    cleaner_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'00-PATROL-EXCEPTION-'+uuid4().hex[:8],'name':SAMPLE,'roomCount':2,'note':'正式异常流程开发验收样例'})['id']
    base=f'/properties/{store}'
    grants=[]
    try:
        for uid,role in [(supervisor_id,'SUPERVISOR'),(cleaner_id,'STAFF')]:
            post(manager,base+f'/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅新样例店临时岗位'})
            grants.append((uid,role))
        locations={name:post(manager,base+'/catalog/locations',{'name':name,'kind':'PUBLIC'})['id'] for name in ['异常证据点位','不适用待核实点位']}
        template=post(manager,base+'/catalog/templates',{'title':SAMPLE+' 原标准','kind':'SAFETY','items':[{'key':'passage','label':'通道核对','standard':'按原标准实际观察','noteRequired':True,'failurePriority':'NORMAL'}],'applicability':{'locationKinds':['PUBLIC'],'roles':['MANAGER','SUPERVISOR'],'modes':['ROUTINE']}})['id']
        post(manager,base+f'/catalog/templates/{template}/publish',{'editVersion':0,'note':'开发合成标准，现场标准待签认'})
        supervisor=login(browser,'supervisor',True)
        worker=login(browser,'cleaner',True)
        now=datetime.now(timezone.utc)
        title=SAMPLE+' 两点原计划'
        plan=post(supervisor,base+'/patrol-plans',{'title':title,'startsAt':(now-timedelta(seconds=1)).isoformat(),'dueAt':(now+timedelta(hours=1)).isoformat(),'basis':'FIXED','purpose':'异常核实不能取代实际检查','mode':'ROUTINE','templateId':template,'points':[{'locationId':uid,'assigneeId':supervisor_id} for uid in locations.values()]})['id']
        post(manager,base+f'/patrol-plans/{plan}/approve',{'version':0,'note':'独立核对原范围及期限'})
        original_due=get(manager,base+f'/patrol-plans/{plan}')['plan']['due_at']
        for actor in [manager,supervisor,worker]:enter(actor)
        expect(worker.locator('nav').get_by_role('button',name='巡视计划与漏查',exact=True)).to_have_count(0)
        open_plan(supervisor,title)
        row=report(supervisor,'异常证据点位')
        report_action(supervisor,row,'提交异常核实','尚无照片且无无法拍照原因，不允许提交')
        expect(exception_panel(supervisor,'异常证据点位').get_by_role('alert')).to_contain_text('请上传必要凭证照片')
        checks.append('Assigned supervisor records fixed reason, source and responsibility; missing photo and missing no-photo reason cannot be submitted as complete evidence')

        photo_form=row.locator('form.patrol-exception-photo')
        photo_form.get_by_label('异常凭证照片',exact=True).set_input_files({'name':'synthetic-development.png','mimeType':'image/png','buffer':png_bytes()})
        photo_form.get_by_label('异常照片内容与来源说明',exact=True).fill('合成开发验收图片，非真实酒店现场')
        photo_form.get_by_role('button',name='保存异常照片',exact=True).click()
        expect(row.get_by_role('img',name='巡视异常凭证照片')).to_have_count(1)
        expect(row.get_by_role('img').first).to_be_visible()
        assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        row.screenshot(path=str(OUT/'174-patrol-exception-mobile-evidence.png'))
        report_action(supervisor,row,'提交异常核实','核对原说明及全部照片后提交独立核实')
        expect(row).to_contain_text('待独立核实')
        expect(row.locator('form.patrol-exception-photo')).to_have_count(0)
        expect(row.get_by_role('button',name='独立确认原因',exact=True)).to_have_count(0)
        close(supervisor)
        checks.append('Mobile evidence upload stores a sanitized private photo and submission freezes the manifest; reporter has no self-confirmation or subsequent upload action')

        open_plan(manager,title)
        panel=exception_panel(manager,'异常证据点位')
        row=panel.locator('article.patrol-exception').first
        expect(row.get_by_role('img').first).to_be_visible()
        report_action(manager,row,'独立确认原因','核对联系凭证及原照片，只确认原因，联系原执行人实际补查')
        expect(row).to_contain_text('原因已核实，仍需实际检查')
        expect(manager.get_by_role('dialog')).to_contain_text('原因已核实仍未查 1')
        detail=get(manager,base+f'/patrol-plans/{plan}')
        assert detail['counts']['expected']==2 and detail['counts']['inspected']==0 and detail['counts']['accepted']==0
        assert detail['plan']['due_at']==original_due
        panel.screenshot(path=str(OUT/'175-patrol-exception-independent-confirmation.png'))
        close(manager)
        checks.append('Independent manager confirms original evidence while expected denominator, uninspected count and deadline remain unchanged; confirmed-but-uninspected count is separate')

        open_plan(supervisor,title)
        execute(supervisor,'异常证据点位')
        panel=exception_panel(supervisor,'异常证据点位')
        expect(panel).to_contain_text('该点位已有实际补查')
        close(supervisor)
        open_plan(manager,title)
        prompt(manager,'核对实际补查，不沿用异常原因充当检查')
        point(manager,'异常证据点位').get_by_role('button',name='独立复核巡视检查',exact=True).click()
        expect(point(manager,'异常证据点位')).to_contain_text('已独立复核')
        detail=get(manager,base+f'/patrol-plans/{plan}')
        assert detail['counts']['accepted']==1 and detail['counts']['exceptionConfirmed']==0
        close(manager)
        checks.append('Actual inspection remains required and independently reviewed; original exception and photos survive while confirmed-uninspected count clears only after real check')

        open_plan(supervisor,title)
        row=report(supervisor,'不适用待核实点位','NOT_APPLICABLE','开发合成场景：不能安全拍照，核对替代联系凭证')
        report_action(supervisor,row,'提交异常核实','提交不适用主张，不能自行免检')
        expect(row).to_contain_text('待独立核实')
        close(supervisor)
        open_plan(manager,title)
        row=exception_panel(manager,'不适用待核实点位').locator('article.patrol-exception').first
        expect(row).to_contain_text('无法拍照原因')
        report_action(manager,row,'退回异常报告','适用性依据不足，补充核实；原标准继续有效')
        expect(row).to_contain_text('核实未通过')
        close(manager)
        checks.append('No-photo reports require an explicit reason and alternative source; not-applicable claim can be independently returned without passing or exempting the original standard')

        open_plan(supervisor,title)
        row=report(supervisor,'不适用待核实点位',no_photo='本次现场限制改核对新联系记录')
        report_action(supervisor,row,'撤回异常报告','发现说明需调整，保留原报告后另报')
        expect(row).to_contain_text('报告已撤回')
        row=report(supervisor,'不适用待核实点位',no_photo='改派前原现场记录')
        close(supervisor)
        detail=get(manager,base+f'/patrol-plans/{plan}')
        second=next(x for x in detail['items'] if x['location_id']==locations['不适用待核实点位'])
        post(manager,base+f"/patrol-plans/items/{second['id']}/reassign",{'version':second['version'],'assigneeId':me['id'],'note':'改派后旧异常不能再提交'})
        open_plan(supervisor,title)
        panel=exception_panel(supervisor,'不适用待核实点位')
        expect(panel).to_contain_text('原安排已变化或取消')
        expect(panel.get_by_role('button',name='提交异常核实',exact=True)).to_have_count(0)
        row=panel.locator('article.patrol-exception').first
        report_action(supervisor,row,'撤回异常报告','原安排变化，撤回原待提交报告')
        expect(row).to_contain_text('报告已撤回')
        close(supervisor)
        checks.append('Returned and withdrawn reports retain immutable history; reassignment disables old draft submission and photos while original reporter can withdraw it')

        staff_get=worker.request.get(BASE+'/api'+base+f"/patrol-exceptions?itemId={second['id']}")
        assert staff_get.status==403
        data=get(manager,base+f'/patrol-exceptions?itemId='+next(x['id'] for x in get(manager,base+f'/patrol-plans/{plan}')['items'] if x['location_id']==locations['异常证据点位']))
        evidence=data['records'][0]
        response=manager.request.get(BASE+'/api'+base+f"/patrol-exceptions/{evidence['id']}/photos/{evidence['photos'][0]['id']}")
        assert response.status==200 and response.headers['content-type'].startswith('image/jpeg')
        assert response.headers['cache-control']=='no-store'
        assert not errors,errors
        checks.append('Photo bytes remain privately accessible as sanitized JPEG with no-store; staff has no exception-history access and all pages have zero runtime exceptions')
    finally:
        for uid,role in grants:
            post(manager,base+f'/administration/members/{uid}',{'version':0,'role':role,'enabled':False,'note':'结束本新样例店临时岗位'})
    get(supervisor,base+f"/patrol-exceptions?itemId={second['id']}",403)
    checks.append('Cleanup revokes only new-store temporary roles; former supervisor immediately loses report and photo access')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Evidence-backed patrol exception claims, independent reason review and separate real inspection; no exemption, AI or professional certification'}
    (OUT/'patrol-exceptions-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))
    browser.close()
