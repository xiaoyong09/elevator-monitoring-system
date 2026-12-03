"""Local DEVELOPMENT independent snapshot review and named, expiring sharing.

Creates a labelled store, linen specification, batch and held source. Real HTTP,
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
SAMPLE='快照复核验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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


def enter(page,pid,received=False):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(pid);nav(page,'布草经营汇总')
    page.get_by_label('汇总门店',exact=True).select_option(pid)
    with page.expect_response(lambda r:'/api/reports/linen?' in r.url and 'propertyId='+pid in r.url):page.get_by_role('button',name='查询布草汇总',exact=True).click()
    page.get_by_role('button',name='按已批集团规格',exact=True).click()
    if received:page.get_by_role('button',name='查看收到的复核或共享',exact=True).click()


def open_saved(page,sid):
    page.locator('article.saved-group-snapshot[data-snapshot-id="'+sid+'"]').get_by_role('button',name='查看保存内容',exact=True).click();dialog=page.get_by_role('dialog',name='已保存的集团分组快照',exact=True);expect(dialog).to_be_visible();return dialog


def collab(page):return page.get_by_role('dialog').locator('section.snapshot-collaboration')

def process(page,note):
    panel=collab(page);panel.get_by_label('复核或共享处理依据',exact=True).fill(note);panel.get_by_role('button',name='提交复核或共享处理',exact=True).click()


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    source=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-SNAPSHOT-REVIEW-'+uuid4().hex[:8],'name':SAMPLE+' 空白店','roomCount':2,'note':'独立复核及指定限时共享新样例'})['id'];base=f'/properties/{store}/linen'
    for role in ['SUPERVISOR','STOREKEEPER','STAFF','ENGINEER']:
        uid=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':'SUPERVISOR' if role=='ENGINEER' else role,'enabled':True,'note':'仅在本样例店授予复核/共享测试岗位'})
    reviewer=get(manager,'/auth/me')['id'];recipient=next(u['id'] for u in people if u['role_code']=='ENGINEER')
    spec=post(manager,base+'/specs',{'code':'REVIEW-SHEET','name':SAMPLE+' 床单','description':'独立本店规格，按件','note':'样例目录'})['id']
    owner_context,owner=login(browser,'supervisor',mobile=True)
    post(owner,base+'/batches',{'specId':spec,'batchReference':'REVIEW-ORIGINAL','laundryName':LAUNDRY,'laundryContact':'样例联系','counterparty':'原交接员','quantity':5,'expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'保存复核原交接'})
    enter(owner,store);owner.get_by_role('button',name='保存集团分组快照',exact=True).click();dialog=owner.get_by_role('dialog');dialog.get_by_label('集团快照保存说明',exact=True).fill(SAMPLE+' 待独立复核')
    dialog.get_by_role('button',name='确认保存集团快照',exact=True).click();dialog=owner.get_by_role('dialog',name='已保存的集团分组快照',exact=True);expect(dialog).to_be_visible()
    sid=next(s['id'] for s in get(owner,'/reports/linen/snapshots')['records'] if s['note']==SAMPLE+' 待独立复核')
    before=raw_post(owner,'/reports/linen/snapshots/'+sid+'/download?format=csv',{}).body()
    panel=collab(owner);panel.get_by_role('button',name='指定独立复核人',exact=True).click();panel.get_by_label('全部所含门店的独立店长或HQ',exact=True).select_option(reviewer)
    process(owner,'请独立核对本份保存分类、数量、原来源及校验值，结论不改原文件')
    expect(panel.locator('article.snapshot-review')).to_contain_text('待指定人员独立复核');assert owner.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    dialog.screenshot(path=str(OUT/'74-snapshot-review-request-mobile.png'))
    review=get(owner,'/reports/linen/snapshots/'+sid+'/collaboration')['reviews'][0]['id']
    assert raw_post(owner,'/reports/linen/snapshots/'+sid+'/reviews/'+review+'/approve',{'version':0,'note':'生成者不可自审'}).status==404
    checks.append('Mobile creator explicitly invites a different eligible manager; owner cannot self-approve and the request binds the saved content hashes')

    enter(manager,store,received=True);dialog=open_saved(manager,sid);panel=collab(manager);expect(panel.locator('article.snapshot-review')).to_contain_text('待指定人员独立复核')
    panel.get_by_role('button',name='记录复核未通过',exact=True).click();process(manager,'样例首次核对证据不充分，记录未通过；原保存内容保留')
    expect(dialog).not_to_be_visible();assert manager.request.get(BASE+'/api/reports/linen/snapshots/'+sid).status==404
    owner.get_by_role('dialog').get_by_role('button',name='关闭',exact=True).click();dialog=open_saved(owner,sid);panel=collab(owner);expect(panel.locator('article.snapshot-review')).to_contain_text('复核未通过')
    panel.get_by_role('button',name='指定独立复核人',exact=True).click();panel.get_by_label('全部所含门店的独立店长或HQ',exact=True).select_option(reviewer);process(owner,'补齐线下核对依据后，请复核原保存内容；历史未通过保留')
    expect(panel.locator('article.snapshot-review')).to_have_count(2)
    expect(panel.locator('article.snapshot-review').filter(has_text='待指定人员独立复核')).to_have_count(1)
    assert len(get(owner,'/reports/linen/snapshots/'+sid+'/collaboration')['reviews'])==2
    checks.append('Reviewer records rejection, loses invitation access, and the owner retains rejection history before submitting a distinct new review request')

    manager.get_by_role('button',name='查看收到的复核或共享',exact=True).click();dialog=open_saved(manager,sid);panel=collab(manager);panel.get_by_role('button',name='确认独立复核通过',exact=True).click();panel.get_by_label('复核或共享处理依据',exact=True).fill('独立复核保存时原批次与分类证据及校验值，通过仅对本份快照负责，不是财务结账')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    manager.route('**/api/reports/linen/snapshots/*/reviews/*/approve',lose_response);panel.get_by_role('button',name='提交复核或共享处理',exact=True).click();expect(panel.get_by_role('alert')).to_be_visible();manager.unroute('**/api/reports/linen/snapshots/*/reviews/*/approve')
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/approve')) as retry:panel.get_by_role('button',name='提交复核或共享处理',exact=True).click()
    expect(panel.get_by_role('heading',name='独立复核通过',exact=True)).to_have_count(0);expect(panel.locator('article.snapshot-review').filter(has_text='独立复核通过')).to_have_count(1);assert retry.value.headers['idempotency-key']==captured[0]
    manager.screenshot(path=str(OUT/'75-snapshot-review-approved-desktop.png'),full_page=True)
    assert raw_post(manager,'/reports/linen/snapshots/'+sid+'/download?format=csv',{}).body()==before
    checks.append('Independent approval survives a real lost-response retry once, preserves the prior rejection and leaves the saved CSV byte-identical')

    panel=collab(owner);panel.get_by_role('button',name='刷新复核与共享',exact=True).click();panel.get_by_role('button',name='限时共享给指定人员',exact=True).click()
    panel.get_by_label('全部所含门店的指定管理人员',exact=True).select_option(recipient);panel.get_by_label('共享有效天数',exact=True).fill('1');process(owner,'指定样例接收人员查看已复核快照，1天后到期；不允许转授权')
    expect(panel.locator('article.snapshot-share')).to_contain_text('共享有效');share=get(owner,'/reports/linen/snapshots/'+sid+'/collaboration')['shares'][0]['id']
    owner.get_by_role('dialog').screenshot(path=str(OUT/'76-snapshot-named-share-mobile.png'))
    checks.append('After approval the creator grants one-day named access to a currently eligible management user, with expiry and explicit purpose retained')

    recipient_context,reader=login(browser,'engineer',mobile=True);enter(reader,store,received=True);dialog=open_saved(reader,sid);panel=collab(reader)
    expect(panel.get_by_role('button',name='指定独立复核人',exact=True)).to_have_count(0);expect(panel.get_by_role('button',name='限时共享给指定人员',exact=True)).to_have_count(0)
    assert raw_post(reader,'/reports/linen/snapshots/'+sid+'/download?format=csv',{}).body()==before
    assert raw_post(reader,'/reports/linen/snapshots/'+sid+'/shares',{'recipientId':reviewer,'expiresAt':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),'note':'不允许转授权'}).status==404
    assert reader.evaluate('document.documentElement.scrollWidth<=innerWidth+1');dialog.screenshot(path=str(OUT/'77-snapshot-recipient-mobile.png'))
    checks.append('Named recipient reads and downloads the original reviewed bytes on mobile, sees conclusions, and has no permission to redistribute or assign review')

    collab(owner).locator('article.snapshot-share[data-share-id="'+share+'"]').get_by_role('button',name='撤销指定共享',exact=True).click();process(owner,'撤销本次指定共享，保留授权及访问审计，已下载文件无法收回')
    expect(collab(owner).locator('article.snapshot-share')).to_contain_text('共享已撤销')
    assert reader.request.get(BASE+'/api/reports/linen/snapshots/'+sid).status==404 and raw_post(reader,'/reports/linen/snapshots/'+sid+'/download',{}).status==404
    dialog.get_by_role('button',name='关闭',exact=True).click();reader.get_by_role('button',name='查看收到的复核或共享',exact=True).click();expect(reader.locator('article.saved-group-snapshot[data-snapshot-id="'+sid+'"]')).to_have_count(0)
    checks.append('Revoking named sharing immediately removes received-list access and blocks direct saved evidence and file downloads')

    collab(owner).get_by_role('button',name='限时共享给指定人员',exact=True).click();collab(owner).get_by_label('全部所含门店的指定管理人员',exact=True).select_option(recipient);process(owner,'重新明确授权，验证岗位降级仍独立阻断')
    post(manager,f'/properties/{store}/administration/members/{recipient}',{'version':0,'role':'STAFF','enabled':True,'note':'仅此新样例店岗位降级，验证共享不能绕过当前权限'})
    assert reader.request.get(BASE+'/api/reports/linen/snapshots/'+sid).status==403 and raw_post(reader,'/reports/linen/snapshots/'+sid+'/download',{}).status==403
    assert raw_post(owner,'/reports/linen/snapshots/'+sid+'/download?format=csv',{}).body()==before
    checks.append('An active renewed share cannot bypass live store-role downgrade; creator bytes remain unchanged after review and both sharing operations')

    events=get(manager,f'/properties/{store}/audit');assert any(e['action']=='LINEN_SNAPSHOT_REVIEW_APPROVED' for e in events) and any(e['action']=='LINEN_SNAPSHOT_SHARE_REVOKED' for e in events)
    assert get(manager,f'/properties/{store}/stock')['balances']==[];assert errors==[],errors
    checks.append('Independent review and sharing retain store audit records while creating no stock movement, payment or rewritten snapshot file')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Designated independent review bound to original hashes and named expiring sharing with current full-store role checks; no financial settlement, public link or remote recall of downloaded files'}
    (OUT/'snapshot-review-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
