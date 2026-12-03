"""Local DEVELOPMENT saved group classification, frozen physical evidence and permission-scoped downloads.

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
SAMPLE='集团快照验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(pid);nav(page,'布草经营汇总')
    page.get_by_label('汇总门店',exact=True).select_option(pid)
    with page.expect_response(lambda r:'/api/reports/linen?' in r.url and 'propertyId='+pid in r.url):page.get_by_role('button',name='查询布草汇总',exact=True).click()
    page.get_by_role('button',name='按已批集团规格',exact=True).click()


def dispatch(page,base,spec,qty,ref):
    return post(page,base+'/batches',{'specId':spec,'batchReference':ref,'laundryName':LAUNDRY,'laundryContact':'样例联系','counterparty':'原交接员','quantity':qty,'expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'快照验收原送洗，保留原记录'})['id']


def save_dialog(page,note):
    page.get_by_role('button',name='保存集团分组快照',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('集团快照保存说明',exact=True).fill(note);return dialog


def open_saved(page,sid):
    card=page.locator('article.saved-group-snapshot[data-snapshot-id="'+sid+'"]');card.get_by_role('button',name='查看保存内容',exact=True).click();return page.get_by_role('dialog')


def download_file(page,dialog,label,name):
    with page.expect_download() as item:dialog.get_by_role('button',name=label,exact=True).click()
    item.value.save_as(str(OUT/name));return (OUT/name).read_bytes()


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    source=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-GROUP-SNAP-'+uuid4().hex[:9],'name':SAMPLE+' 空白店','roomCount':2,'note':'保存时分类与实物来源本机验收'})['id'];base=f'/properties/{store}/linen'
    for role in ['SUPERVISOR','STOREKEEPER','STAFF']:
        uid=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'明确授予样例岗位'})
    spec=post(manager,base+'/specs',{'code':'SNAP-SHEET','name':SAMPLE+' 床单','description':'160x240cm，纯棉，单位件','note':'本店独立规格'})['id']
    group=post(manager,base+'/group-specs',{'code':'SNAP-'+uuid4().hex[:10].upper(),'name':SAMPLE+' 集团床单','usage':'单人床床单','dimensions':'160x240cm，容差2cm','material':'纯棉100%','note':'集团规格原文与快照分类'})['id']
    supervisor_context,supervisor=login(browser,'supervisor',mobile=True);stock_context,stock=login(browser,'stock',mobile=True)
    batch=dispatch(supervisor,base,spec,10,'SNAP-ORIGINAL')
    post(stock,base+'/batches/'+batch+'/return',{'version':0,'returnReference':'SNAP-RETURN','acceptedQuantity':5,'heldQuantity':5,'counterparty':'原交回员','qualityNote':'原合格5件、隔离5件'})
    lot=get(stock,base+'/quality')['lots'][0]['id'];mapping=post(stock,base+'/spec-mappings',{'specId':spec,'groupSpecId':group,'evidenceReference':'样例规格原件','note':'用途尺寸材质逐项一致，1件对1件'})['id'];post(manager,base+'/spec-mappings/'+mapping+'/approve',{'version':0,'note':'独立批准本店映射'})
    enter(manager,store);note=SAMPLE+' 保存原合格与当前映射';dialog=save_dialog(manager,note)
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    manager.route('**/api/reports/linen/snapshots',lose_response);dialog.get_by_role('button',name='确认保存集团快照',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();manager.unroute('**/api/reports/linen/snapshots')
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/reports/linen/snapshots')) as retry:dialog.get_by_role('button',name='确认保存集团快照',exact=True).click()
    expect(manager.get_by_role('dialog',name='已保存的集团分组快照',exact=True)).to_be_visible();assert retry.value.headers['idempotency-key']==captured[0]
    saved=next(s for s in get(manager,'/reports/linen/snapshots')['records'] if s['note']==note);sid=saved['id'];detail=get(manager,'/reports/linen/snapshots/'+sid)
    assert saved['batch_count']==1 and saved['property_count']==1 and len([s for s in get(manager,'/reports/linen/snapshots')['records'] if s['note']==note])==1
    manager.screenshot(path=str(OUT/'70-group-snapshot-desktop.png'),full_page=True)
    checks.append('Saving selected store classification and physical sources survives a real lost-response retry using the same key and creates exactly one immutable snapshot')

    dialog=manager.get_by_role('dialog');csv=download_file(manager,dialog,'下载保存的集团CSV','group-snapshot-before.csv');raw=download_file(manager,dialog,'下载完整证据JSON','group-snapshot-before.json');payload=json.loads(raw)
    assert hashlib.sha256(csv).hexdigest()==detail['csvSha256'] and hashlib.sha256(raw).hexdigest()==detail['payloadSha256']
    assert payload['batches'][0]['mapping_id']==mapping and payload['batches'][0]['mapping_version']==1 and payload['sources'][batch]['returns'][0]['reference']=='SNAP-RETURN' and len(payload['sources'][batch]['qualityLots'])==1
    assert payload['stateBasis']=='SAVED_AT_GENERATION' and payload['classificationBasis']=='SAVED_APPROVED_MAPPING' and b'linen-group-snapshot-v1' in csv
    assert 'confirmed_bill_amount' not in raw.decode('utf-8');dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Saved CSV and complete evidence JSON match their SHA256 values and contain stable mapping approval, batch counts, original receipt and quality-source identifiers without financial amounts')

    post(manager,base+'/spec-mappings/'+mapping+'/retire',{'version':1,'note':'独立撤销后检查旧快照分类不改'})
    disposal=post(stock,base+'/disposals',{'lotId':lot,'quantity':2,'reason':'DAMAGED','method':'RECYCLE','note':'隔离2件破损实际处置'})['id'];post(manager,base+'/disposals/'+disposal+'/approve',{'version':0,'note':'独立批准'})
    post(stock,base+'/disposals/'+disposal+'/dispose',{'version':1,'actualQuantity':2,'disposalDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'reference':'AFTER-SNAPSHOT','witness':'样例接收员','evidence':'处置原件存放样例店','note':'2件全部实际完成'})
    current=get(manager,'/reports/linen/grouped?propertyId='+store);assert current['coverage']['unmapped_batch_count']==1 and current['records'][0]['disposed_quantity']==2
    dialog=open_saved(manager,sid);expect(dialog.locator('article.frozen-group')).to_contain_text(SAMPLE+' 集团床单')
    later_csv=download_file(manager,dialog,'下载保存的集团CSV','group-snapshot-after.csv');later_json=download_file(manager,dialog,'下载完整证据JSON','group-snapshot-after.json');assert later_csv==csv and later_json==raw
    dialog.locator('article.frozen-batch').get_by_role('button',name='查看保存的来源',exact=True).click();expect(dialog.get_by_text('SNAP-RETURN',exact=True)).to_be_visible();expect(dialog.get_by_text('保存时无此类记录',exact=True)).to_have_count(4)
    dialog.screenshot(path=str(OUT/'71-group-snapshot-evidence.png'));dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Retiring the live mapping and recording later physical disposal changes current reports while both downloaded snapshot files stay byte-identical and saved evidence retains the earlier state')

    dialog=save_dialog(manager,SAMPLE+' 后续状态另存');dialog.get_by_role('button',name='确认保存集团快照',exact=True).click();dialog=manager.get_by_role('dialog',name='已保存的集团分组快照',exact=True);expect(dialog.locator('article.frozen-group')).to_contain_text('未映射')
    next_saved=next(s for s in get(manager,'/reports/linen/snapshots')['records'] if s['note']==SAMPLE+' 后续状态另存');next_payload=raw_post(manager,'/reports/linen/snapshots/'+next_saved['id']+'/download?format=json',{}).json();assert next_payload['groups'][0]['disposed_quantity']==2 and next_payload['groups'][0]['unresolved_quality_quantity']==3
    dialog.get_by_role('button',name='关闭',exact=True).click();assert len([s for s in get(manager,'/reports/linen/snapshots')['records'] if s['id'] in [sid,next_saved['id']]])==2
    checks.append('A later save creates a separate current-state snapshot with unmapped classification and two disposed pieces instead of overwriting the original')

    enter(supervisor,store);dialog=save_dialog(supervisor,SAMPLE+' 主管数量快照');dialog.get_by_role('button',name='确认保存集团快照',exact=True).click();dialog=supervisor.get_by_role('dialog',name='已保存的集团分组快照',exact=True);expect(dialog).to_be_visible()
    sup=next(s for s in get(supervisor,'/reports/linen/snapshots')['records'] if s['note']==SAMPLE+' 主管数量快照');assert raw_post(manager,'/reports/linen/snapshots/'+sup['id']+'/download',{}).status==404
    assert supervisor.request.get(BASE+'/api/reports/linen/snapshots/'+sid).status==404
    assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1');dialog.screenshot(path=str(OUT/'72-group-snapshot-supervisor-mobile.png'));dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Mobile supervisor can save a quantity-only snapshot, while managers and supervisors cannot read each other saved records even when both manage the same store')

    for i in range(21):dispatch(supervisor,base,spec,1,'SNAP-PAGE-'+str(i))
    supervisor.get_by_role('button',name='刷新布草汇总',exact=True).click();dialog=save_dialog(supervisor,SAMPLE+' 22批分页');dialog.get_by_role('button',name='确认保存集团快照',exact=True).click();dialog=supervisor.get_by_role('dialog',name='已保存的集团分组快照',exact=True);expect(dialog).to_be_visible()
    expect(dialog.locator('article.frozen-batch')).to_have_count(20);expect(dialog.locator('article.frozen-batch').filter(has_text='SNAP-ORIGINAL')).to_be_visible();dialog.get_by_role('button',name='快照下一页',exact=True).click();expect(dialog.locator('article.frozen-batch')).to_have_count(2);expect(dialog.locator('article.frozen-batch').filter(has_text='SNAP-ORIGINAL')).to_have_count(0);dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Saved batches paginate within fixed stored evidence and retain fixed ascending batch order across two pages after 21 more real dispatches')

    supervisor_id=next(u['id'] for u in people if u['role_code']=='SUPERVISOR');post(manager,f'/properties/{store}/administration/members/{supervisor_id}',{'version':0,'role':'STAFF','enabled':True,'note':'验收结束降为普通员工，检查旧快照不可读取'})
    assert supervisor.request.get(BASE+'/api/reports/linen/snapshots/'+sup['id']).status==403
    assert raw_post(supervisor,'/reports/linen/snapshots/'+sup['id']+'/download',{}).status==403
    assert stock.request.get(BASE+'/api/reports/linen/snapshots').status==403
    checks.append('Live role revocation blocks old saved snapshot reads and downloads; storekeeper has no management snapshot access')

    events=get(manager,f'/properties/{store}/audit');assert any(e['action']=='LINEN_GROUP_SNAPSHOT_CREATED' and e['object_id']==sid for e in events) and any(e['action']=='LINEN_GROUP_SNAPSHOT_DOWNLOADED' and e['object_id']==sid for e in events)
    assert get(manager,f'/properties/{store}/stock')['balances']==[]
    manager.get_by_role('button',name='刷新布草汇总',exact=True).click();manager.screenshot(path=str(OUT/'73-group-snapshot-history-desktop.png'),full_page=True)
    checks.append('Save and successful downloads keep store-scoped audit records, and report evidence persistence creates no consumable balance or payment fact')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Creator-owned immutable saved group classification and quantity evidence, byte-stable CSV/JSON with hashes; no arbitrary historical state, electronic signature, financial amount, payment or NFC'}
    (OUT/'group-snapshot-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
