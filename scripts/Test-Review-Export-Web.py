"""Local DEVELOPMENT immutable review certificate acceptance.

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
SAMPLE='复核凭单验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-REVIEW-EXPORT-'+uuid4().hex[:8],'name':SAMPLE+' 空白店','roomCount':2,'note':'独立复核及指定限时共享新样例'})['id'];base=f'/properties/{store}/linen'
    for role in ['SUPERVISOR','STOREKEEPER','STAFF','ENGINEER']:
        uid=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':'SUPERVISOR' if role=='ENGINEER' else role,'enabled':True,'note':'仅在本样例店授予复核/共享测试岗位'})
    reviewer=get(manager,'/auth/me')['id'];recipient=next(u['id'] for u in people if u['role_code']=='ENGINEER')
    spec=post(manager,base+'/specs',{'code':'REVIEW-SHEET','name':SAMPLE+' 床单','description':'独立本店规格，按件','note':'样例目录'})['id']
    owner_context,owner=login(browser,'supervisor',mobile=True)
    post(owner,base+'/batches',{'specId':spec,'batchReference':'REVIEW-ORIGINAL','laundryName':LAUNDRY,'laundryContact':'样例联系','counterparty':'原交接员','quantity':5,'expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'保存复核原交接'})
    enter(owner,store);owner.get_by_role('button',name='保存集团分组快照',exact=True).click();dialog=owner.get_by_role('dialog');dialog.get_by_label('集团快照保存说明',exact=True).fill(SAMPLE)
    dialog.get_by_role('button',name='确认保存集团快照',exact=True).click();dialog=owner.get_by_role('dialog',name='已保存的集团分组快照',exact=True);expect(dialog).to_be_visible()
    sid=next(s['id'] for s in get(owner,'/reports/linen/snapshots')['records'] if s['note']==SAMPLE);sb='/reports/linen/snapshots/'+sid
    original={f:raw_post(owner,sb+'/download?format='+f,{}).body() for f in ['json','csv']}
    panel=collab(owner)
    def invite():
        panel.get_by_role('button',name='指定独立复核人',exact=True).click();panel.get_by_label('全部所含门店的独立店长或HQ',exact=True).select_option(reviewer);process(owner,'请核对本份原文件及来源，凭单另存')
        expect(panel.locator('article.snapshot-review').filter(has_text='待指定人员独立复核')).to_have_count(1)
        return next(r['id'] for r in get(owner,sb+'/collaboration')['reviews'] if r['status']=='REVIEW')
    def export_path(rid,fmt):return sb+'/reviews/'+rid+'/export?format='+fmt
    def download_card(rid,label,filename):
        card=panel.locator('article.snapshot-review[data-review-id="'+rid+'"]')
        with owner.expect_download() as event:card.get_by_role('button',name=label,exact=True).click()
        path=OUT/filename;event.value.save_as(path);return path.read_bytes()
    first=invite();assert raw_post(owner,export_path(first,'json'),{}).status==409
    expect(panel.get_by_role('button',name='下载复核结论JSON',exact=True)).to_have_count(0)
    checks.append('Pending reviews have no certificate button and server rejects exporting a final conclusion')
    panel.get_by_role('button',name='取消待处理复核',exact=True).click();process(owner,'本次取消，未形成独立复核通过结论')
    expect(panel.locator('article.snapshot-review')).to_contain_text('申请已取消')
    cancelled=json.loads(download_card(first,'下载复核结论JSON','review-cancelled.json'));assert cancelled['status']=='CANCELLED' and cancelled['decidedBy']==get(owner,'/auth/me')['id']
    assert owner.evaluate('document.documentElement.scrollWidth<=innerWidth+1');dialog.screenshot(path=str(OUT/'78-review-certificate-mobile.png'))
    checks.append('Mobile creator downloads cancellation with actual owner as decider and no false approval')
    second=invite();post(manager,sb+'/reviews/'+second+'/reject',{'version':0,'note':'证据不足，复核未通过'})
    panel.get_by_role('button',name='刷新复核与共享',exact=True).click();expect(panel.locator('article.snapshot-review[data-review-id="'+second+'"]')).to_contain_text('复核未通过')
    rejected=json.loads(download_card(second,'下载复核结论JSON','review-rejected.json'));assert rejected['status']=='REJECTED'
    assert raw_post(manager,export_path(second,'json'),{}).status==404
    checks.append('Rejected certificate retains rejection and the former reviewer cannot bypass ended invitation')
    third=invite();enter(manager,store,received=True);review_dialog=open_saved(manager,sid);review_panel=collab(manager)
    review_panel.get_by_role('button',name='确认独立复核通过',exact=True).click();process(manager,'已核对原文件与来源 <script>window.certificateInjected=1</script> & 保留依据')
    expect(review_panel.locator('article.snapshot-review[data-review-id="'+third+'"]')).to_contain_text('独立复核通过')
    panel.get_by_role('button',name='刷新复核与共享',exact=True).click();expect(panel.locator('article.snapshot-review[data-review-id="'+third+'"]')).to_contain_text('独立复核通过')
    captured=[]
    def lose_response(route):
        response=route.fetch();assert response.ok;captured.append(response.body());route.abort('failed')
    owner.route('**/api'+export_path(third,'json'),lose_response)
    panel.locator('article.snapshot-review[data-review-id="'+third+'"]').get_by_role('button',name='下载复核结论JSON',exact=True).click();expect(panel.get_by_role('alert')).to_be_visible();owner.unroute('**/api'+export_path(third,'json'))
    approved_bytes=download_card(third,'下载复核结论JSON','review-approved.json');approved=json.loads(approved_bytes);assert approved_bytes==captured[0] and approved['status']=='APPROVED' and approved['reviewerId']==reviewer and approved['reviewVersion']==1
    assert approved['originalPayloadSha256']==hashlib.sha256(original['json']).hexdigest() and approved['originalCsvSha256']==hashlib.sha256(original['csv']).hexdigest()
    checks.append('Lost download response can be retried to obtain identical frozen bytes bound to reviewer, version and both original hashes')
    html_bytes=download_card(third,'下载可打印复核凭单','review-approved.html');assert b'<script>' not in html_bytes and b'&lt;script&gt;' in html_bytes
    printed=browser.new_page(viewport={'width':1100,'height':1000});printed.on('pageerror',lambda e:errors.append(str(e)));printed.goto((OUT/'review-approved.html').resolve().as_uri());printed.wait_for_load_state('networkidle')
    expect(printed.get_by_role('heading',name='布草快照复核结论凭单',exact=True)).to_be_visible();expect(printed.get_by_role('heading',name='独立复核通过',exact=True)).to_be_visible();assert printed.evaluate('window.certificateInjected===undefined')
    printed.screenshot(path=str(OUT/'79-review-certificate-printable.png'),full_page=True);printed.emulate_media(media='print');assert printed.locator('body').evaluate('(e)=>getComputedStyle(e).maxWidth')=='none';printed.close()
    response=raw_post(manager,export_path(third,'html'),{});assert response.body()==html_bytes and response.headers['x-content-sha256']==hashlib.sha256(html_bytes).hexdigest() and 'no-store' in response.headers['cache-control']
    checks.append('Standalone HTML opens and supports print layout, escapes executable input, and carries a matching saved-file hash')
    panel.get_by_role('button',name='限时共享给指定人员',exact=True).click();panel.get_by_label('全部所含门店的指定管理人员',exact=True).select_option(recipient);panel.get_by_label('共享有效天数',exact=True).fill('1');process(owner,'指定接收人下载凭单，一天有效')
    expect(panel.locator('article.snapshot-share')).to_contain_text('共享有效');share=get(owner,sb+'/collaboration')['shares'][0]['id']
    recipient_context,reader=login(browser,'engineer',mobile=True);enter(reader,store,received=True);rd=open_saved(reader,sid);rp=collab(reader)
    with reader.expect_download() as event:rp.locator('article.snapshot-review[data-review-id="'+third+'"]').get_by_role('button',name='下载复核结论JSON',exact=True).click()
    event.value.save_as(OUT/'review-recipient.json');assert (OUT/'review-recipient.json').read_bytes()==approved_bytes
    assert reader.evaluate('document.documentElement.scrollWidth<=innerWidth+1');rd.screenshot(path=str(OUT/'80-review-certificate-shared-mobile.png'))
    checks.append('Named recipient downloads the same certificate through mobile UI under current full-store management access')
    panel.locator('article.snapshot-share[data-share-id="'+share+'"]').get_by_role('button',name='撤销指定共享',exact=True).click();process(owner,'撤销后不能继续下载凭单')
    expect(panel.locator('article.snapshot-share')).to_contain_text('共享已撤销');assert raw_post(reader,export_path(third,'html'),{}).status==404
    panel.get_by_role('button',name='限时共享给指定人员',exact=True).click();panel.get_by_label('全部所含门店的指定管理人员',exact=True).select_option(recipient);process(owner,'再次授权以验证当前岗位检查')
    post(manager,f'/properties/{store}/administration/members/{recipient}',{'version':0,'role':'STAFF','enabled':True,'note':'仅凭单验收新店降级'})
    assert raw_post(reader,export_path(third,'json'),{}).status==403
    checks.append('Share revocation and current membership downgrade block subsequent certificate downloads even when a saved artifact exists')
    for fmt in ['json','csv']:assert raw_post(owner,sb+'/download?format='+fmt,{}).body()==original[fmt]
    events=get(manager,f'/properties/{store}/audit');assert any(e['action']=='LINEN_REVIEW_CERTIFICATE_CREATED' for e in events) and any(e['action']=='LINEN_REVIEW_CERTIFICATE_DOWNLOADED' for e in events)
    assert len(get(owner,sb+'/collaboration')['reviews'])==3 and get(manager,f'/properties/{store}/stock')['balances']==[];assert not errors,errors
    manager.screenshot(path=str(OUT/'81-review-certificate-desktop.png'),full_page=True)
    checks.append('Each terminal history stays distinct, export audit is recorded, and original JSON/CSV and inventory remain unchanged')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Development-only immutable terminal-review certificates; JSON and printable HTML, current access on every download; no signature or financial settlement'}
    (OUT/'review-export-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
