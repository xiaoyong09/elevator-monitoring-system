"""Local DEVELOPMENT daily operating denominator acceptance.

Creates a labelled empty store and daily aggregate source references. Real HTTP,
PostgreSQL, UI actions and permissions; a lost-response fault only affects transport.
"""
import json
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
BASE='http://127.0.0.1:5173'
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
SAMPLE='经营分母验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
checks,errors=[],[]
LAUNDRY=SAMPLE+' 洗涤方'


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


def raw_post(page,path,body,key=None):
    token=get(page,'/auth/csrf');return page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':key or str(uuid4())})


def enter(page,pid):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(pid);nav(page,'每日经营分母');expect(page.locator('.denominator-summary')).to_be_visible()


def filter_days(page,start,end):
    page.get_by_label('分母开始日期',exact=True).fill(start);page.get_by_label('分母结束日期',exact=True).fill(end);page.get_by_role('button',name='查询经营分母',exact=True).click()
    expect(page.locator('.denominator-summary')).to_contain_text(start+' 至 '+end)


def submit_day(page,day,occupied,source):
    page.get_by_role('button',name='登记每日经营分母',exact=True).click();dialog=page.get_by_role('dialog',name='登记已结束营业日分母',exact=True)
    for label,value in [('上海营业日',day),('当日可售房量','10'),('当日入住间夜',str(occupied)),('当日去重清洁房数','8'),('分母原凭证编号与来源',source),('分母登记说明','原日报汇总，房间每夜去重、清洁房间当日去重，非客人信息')]:dialog.get_by_label(label,exact=True).fill(value)
    dialog.get_by_role('button',name='提交分母独立核对',exact=True).click();expect(dialog).not_to_be_visible();expect(page.locator('.denominator-summary')).to_contain_text(day+' 至 '+day)


def process(page,rid,label,note):
    page.locator('article.operating-day[data-day-id="'+rid+'"]').get_by_role('button',name=label,exact=True).click();dialog=page.get_by_role('dialog');dialog.get_by_label('分母处理依据',exact=True).fill(note);dialog.get_by_role('button',name='确认分母处理',exact=True).click();expect(dialog).not_to_be_visible()


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);mc,manager=login(browser,'manager')
    original=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{original}/reference')['people']
    store=post(manager,f'/properties/{original}/administration/stores',{'code':'ZZ-DENOMINATOR-'+uuid4().hex[:8],'name':SAMPLE+' 空白店','roomCount':12,'note':'每日分母独立核对新样例，不接真实PMS'})['id']
    supervisor_id=next(x['id'] for x in people if x['role_code']=='SUPERVISOR');staff_id=next(x['id'] for x in people if x['role_code']=='STAFF')
    for uid,role in [(supervisor_id,'SUPERVISOR'),(staff_id,'STAFF')]:post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'仅此分母验收店岗位'})
    sc,supervisor=login(browser,'supervisor',mobile=True);enter(supervisor,store);base=f'/properties/{store}/operating-denominators'
    end=(datetime.now(timezone(timedelta(hours=8))).date()-timedelta(days=1)).isoformat();start=(datetime.fromisoformat(end).date()-timedelta(days=1)).isoformat()
    def body(day,occupied):return {'businessDate':day,'availableRooms':10,'occupiedRoomNights':occupied,'cleanedRooms':8,'sourceReference':SAMPLE+' 原日报 '+day,'note':'测试汇总依据，无个人信息'}
    def records(page=manager):return get(page,base+'?start='+start+'&end='+end)['records']
    submit_day(supervisor,end,0,SAMPLE+' 原日报零入住');zero=records()[0]['id'];card=supervisor.locator('article.operating-day[data-day-id="'+zero+'"]');expect(card).to_contain_text('待独立核对')
    expect(supervisor.locator('.denominator-summary')).to_contain_text('已核对 0/1 天');expect(card.get_by_role('button',name='独立核对通过',exact=True)).to_have_count(0)
    assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1');supervisor.screenshot(path=str(OUT/'82-operating-denominator-mobile.png'),full_page=True)
    checks.append('Mobile supervisor submits explicit zero occupancy with original capacity/source; pending does not count and self-approval is unavailable')
    assert raw_post(supervisor,base,body(datetime.now(timezone(timedelta(hours=8))).date().isoformat(),3)).status==400
    bad=body(start,11);assert raw_post(supervisor,base,bad).status==400
    assert raw_post(supervisor,base+'/'+zero+'/approve',{'version':0,'note':'主管不可批准'}).status==403
    assert raw_post(supervisor,base,body(end,1)).status==409
    checks.append('Server rejects unfinished dates, occupancy above available rooms, unqualified approval and duplicate current daily records')
    enter(manager,store);filter_days(manager,end,end);manager.locator('article.operating-day[data-day-id="'+zero+'"]').get_by_role('button',name='独立核对通过',exact=True).click();dialog=manager.get_by_role('dialog');dialog.get_by_label('分母处理依据',exact=True).fill('对照原营业日报，零入住已独立核对，含免费入住按房去重')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    pattern='**/api'+base+'/'+zero+'/approve';manager.route(pattern,lose_response);dialog.get_by_role('button',name='确认分母处理',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();manager.unroute(pattern)
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/approve')) as request:dialog.get_by_role('button',name='确认分母处理',exact=True).click()
    expect(dialog).not_to_be_visible();assert request.value.headers['idempotency-key']==captured[0]
    expect(manager.locator('.denominator-summary')).to_contain_text('已核对 1/1 天');assert get(manager,base+'?start='+end+'&end='+end)['summary']['occupiedRoomNights']==0
    manager.screenshot(path=str(OUT/'83-operating-denominator-approved-desktop.png'),full_page=True)
    checks.append('Independent manager approval survives a committed-but-lost response retry once and valid zero becomes a complete one-day denominator')
    nav(manager,'多店比较');manager.get_by_label('耗用开始日期',exact=True).fill(end);manager.get_by_label('耗用结束日期',exact=True).fill(end);manager.get_by_role('button',name='应用日期',exact=True).click()
    row=manager.get_by_role('row').filter(has_text=SAMPLE+' 空白店');expect(row).to_contain_text('0 间夜');row.get_by_role('button',name='SKU明细',exact=True).click();expect(manager.locator('.comparison-denominator')).to_contain_text('区间入住间夜为零，不能作除数');expect(manager.locator('.comparison-denominator')).to_contain_text('集团基准价未统一')
    with manager.expect_download() as event:manager.get_by_role('button',name='导出当前汇总',exact=True).click()
    event.value.save_as(OUT/'denominator-comparison.csv');import csv
    csv_rows=list(csv.reader((OUT/'denominator-comparison.csv').read_text(encoding='utf-8-sig').splitlines()));csv_row=next(r for r in csv_rows if r[0]==SAMPLE+' 空白店');assert csv_row[4]=='0' and csv_row[6:8]==['1','1'] and csv_row[5]=='条件不足不计算'
    checks.append('Comparison UI/CSV distinguish approved zero from missing coverage and retain explicit cost-comparison blockers without division or ranking')
    nav(manager,'每日经营分母');filter_days(manager,end,end);process(manager,zero,'独立作废分母','原日报更正，撤出分母但保留原核对及零记录')
    expect(manager.locator('.denominator-summary')).to_contain_text('已核对 0/1 天');assert get(manager,base+'?start='+end+'&end='+end)['summary']['occupiedRoomNights'] is None
    supervisor.get_by_role('button',name='刷新分母记录',exact=True).click();expect(supervisor.locator('article.operating-day[data-day-id="'+zero+'"]')).to_contain_text('已作废保留历史')
    submit_day(supervisor,end,6,SAMPLE+' 更正日报6间夜');replacement=next(r['id'] for r in records() if r['status']=='REVIEW');assert get(manager,base+'?start='+end+'&end='+end)['summary']['occupiedRoomNights'] is None
    manager.get_by_role('button',name='刷新分母记录',exact=True).click();process(manager,replacement,'独立核对通过','独立核对更正原件，6间夜，原零数据历史保留')
    assert get(manager,base+'?start='+end+'&end='+end)['summary']['occupiedRoomNights']==6
    checks.append('Independent void immediately makes the date missing; corrected resubmission stays pending until independently approved and preserves old figures')
    filter_days(supervisor,start,end);summary=get(manager,base+'?start='+start+'&end='+end)['summary'];assert summary['occupiedRoomNights'] is None and summary['approvedPartialTotals']['occupiedRoomNights']==6 and summary['missingDates']==[start]
    expect(supervisor.locator('.denominator-summary')).to_contain_text('已核对 1/2 天');expect(supervisor.locator('.denominator-summary')).to_contain_text('部分累计：入住 6 间夜')
    own=post(manager,base,body(start,4))['id'];assert raw_post(manager,base+'/'+own+'/approve',{'version':0,'note':'登记人自审不允许'}).status==409;post(manager,base+'/'+own+'/cancel',{'version':0,'note':'取消自登，另由主管登记独立核对'})
    rejected=post(supervisor,base,body(start,4))['id'];post(manager,base+'/'+rejected+'/reject',{'version':0,'note':'原凭证去重依据不足，未通过不能计入'})
    assert get(manager,base+'?start='+start+'&end='+end)['summary']['occupiedRoomNights'] is None
    checks.append('Two-day coverage exposes the exact missing date and partial subtotal; own submission cannot self-approve and cancelled/rejected records never fill gaps')
    submit_day(supervisor,start,4,SAMPLE+' 补齐去重原日报');last=next(r['id'] for r in records() if r['status']=='REVIEW');filter_days(manager,start,end);process(manager,last,'独立核对通过','补齐去重依据后独立通过，旧未通过与取消保留')
    filter_days(supervisor,start,end);supervisor.get_by_role('button',name='刷新分母记录',exact=True).click();expect(supervisor.locator('.denominator-summary')).to_contain_text('已核对 2/2 天');summary=get(manager,base+'?start='+start+'&end='+end)['summary'];assert summary['occupiedRoomNights']==10 and summary['cleanedRooms']==16 and summary['missingDates']==[]
    assert len(records())==5;assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1');supervisor.screenshot(path=str(OUT/'84-operating-denominator-complete-mobile.png'),full_page=True);manager.screenshot(path=str(OUT/'85-operating-denominator-history-desktop.png'),full_page=True)
    checks.append('Complete two-day coverage sums only current approved records, retains void/cancel/reject history and remains readable on mobile')
    cc,cleaner=login(browser,'cleaner',mobile=True);expect(cleaner.locator('nav').get_by_role('button',name='每日经营分母',exact=True)).to_have_count(0);assert cleaner.request.get(BASE+'/api'+base).status==403
    post(manager,f'/properties/{store}/administration/members/{supervisor_id}',{'version':0,'role':'STAFF','enabled':True,'note':'仅本样例店降岗，验证实时权限'})
    assert supervisor.request.get(BASE+'/api'+base).status==403 and raw_post(supervisor,base,body((datetime.fromisoformat(start).date()-timedelta(days=1)).isoformat(),1)).status==403
    audit=get(manager,f'/properties/{store}/audit');assert any(e['action']=='OPERATING_DENOMINATOR_VOID' for e in audit) and any(e['action']=='OPERATING_DENOMINATOR_APPROVED' for e in audit)
    assert get(manager,f'/properties/{store}/stock')['balances']==[] and not errors,errors
    checks.append('Ordinary employees have no denominator data access; current downgrade blocks existing sessions, audit remains traceable and no stock/payment is created')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Development manual aggregate daily denominators, independent review, source/capacity history, missing-versus-zero coverage and comparison gate; no PMS integration, actual costs or ranking'}
    (OUT/'denominator-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
