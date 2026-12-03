"""Local DEVELOPMENT tenant group definitions, independent local mapping and current approved classification.

Creates a labelled store, linen specification, batch and held source. Real HTTP,
PostgreSQL, UI actions and permissions; a lost-response fault only affects transport.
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
SAMPLE='集团映射验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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


def raw_post(page,path,body):
    token=get(page,'/auth/csrf');return page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})


def enter(page,pid):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(pid);nav(page,'布草与洗涤');page.get_by_role('button',name='集团规格映射',exact=True).click()


def mapping_card(page,mid):return page.locator('article.linen-mapping-card[data-record-id="'+mid+'"]')

def group_card(page,gid):return page.locator('article.group-spec-card[data-record-id="'+gid+'"]')


def request(page,spec,group,base):
    page.get_by_role('button',name='申请本店规格映射',exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('本店启用规格',exact=True).select_option(spec);dialog.get_by_label('集团启用规格',exact=True).select_option(group)
    dialog.get_by_label('规格核对凭证与存放位置',exact=True).fill('样例采购标签、尺寸测量记录及规格原件存放本店')
    dialog.get_by_label('用途尺寸材质逐项核对结论',exact=True).fill('单人床用途、160x240cm容差2cm、纯棉100%，按样例逐项核对，1件对应1件')
    dialog.get_by_role('button',name='提交映射待审核',exact=True).click();expect(dialog).not_to_be_visible()
    return get(page,base+'/spec-mappings')['records'][0]['id']


def decision(page,mid,kind):
    title={'approve':'独立批准映射','reject':'驳回映射申请','cancel':'取消待批映射','retire':'独立撤销映射'}[kind]
    mapping_card(page,mid).get_by_role('button',name=title,exact=True).click();dialog=page.get_by_role('dialog')
    dialog.get_by_label('映射或目录处理依据',exact=True).fill('独立核对实物/标签的用途、尺寸、材质与件单位，保留原规格和全部审核历史')
    dialog.get_by_role('button',name='确认'+title,exact=True).click();expect(dialog).not_to_be_visible()


def grouped(page,pid=None):return get(page,'/reports/linen/grouped'+('?propertyId='+pid if pid else ''))


def dispatch(page,base,spec,qty,ref):
    return post(page,base+'/batches',{'specId':spec,'batchReference':ref,'laundryName':LAUNDRY,'laundryContact':'样例联系','counterparty':'原送洗交接员','quantity':qty,'expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'集团映射只分类，不改本店交接'})['id']


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    source=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    stores=[]
    for suffix in ['甲店','乙店']:
        stores.append(post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-GROUP-MAP-'+uuid4().hex[:9],'name':SAMPLE+' '+suffix,'roomCount':2,'note':'新建集团映射样例店，不改真实资料'})['id'])
    store,second=stores;base=f'/properties/{store}/linen';other=f'/properties/{second}/linen'
    for pid in stores:
        for role in ['SUPERVISOR','STOREKEEPER','STAFF']:
            uid=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{pid}/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'明确授予集团映射样例岗位'})
    specbody={'code':'SAME-CODE','name':SAMPLE+' 床单','description':'单人床160x240cm容差2cm、纯棉100%、单位件；按样例实物核对','note':'同编码不自动视为同集团规格'}
    spec=post(manager,base+'/specs',specbody)['id'];spec2=post(manager,other+'/specs',specbody)['id']
    supervisor_context,supervisor=login(browser,'supervisor',mobile=True);stock_context,stock=login(browser,'stock',mobile=True)
    batch=dispatch(supervisor,base,spec,3,'GROUP-ORIGINAL-A');dispatch(supervisor,other,spec2,7,'GROUP-ORIGINAL-B')
    original=get(manager,base+'/batches/'+batch)
    enter(manager,store);manager.get_by_role('button',name='新增集团布草规格',exact=True).click();dialog=manager.get_by_role('dialog');code='MAP-'+uuid4().hex[:10].upper()
    dialog.get_by_label('集团规格编码',exact=True).fill(code);dialog.get_by_label('集团规格名称',exact=True).fill(SAMPLE+' 集团床单')
    dialog.get_by_label('集团用途说明',exact=True).fill('单人床客房床单');dialog.get_by_label('尺寸及容差要求',exact=True).fill('160x240cm，容差2cm');dialog.get_by_label('材质及成分要求',exact=True).fill('纯棉100%，标签与实物核对')
    dialog.get_by_label('集团目录建立依据',exact=True).fill('样例集团统一定义，原文保留，不自动分类门店编码')
    dialog.get_by_role('button',name='确认建立集团规格',exact=True).click();expect(dialog).not_to_be_visible();group=next(g['id'] for g in get(manager,base+'/group-specs')['records'] if g['code']==code)
    assert grouped(manager,store)['coverage']['unmapped_sent_quantity']==3 and grouped(manager,second)['coverage']['unmapped_sent_quantity']==7
    own=request(manager,spec,group,base);expect(mapping_card(manager,own).get_by_role('button',name='独立批准映射',exact=True)).to_have_count(0)
    assert raw_post(manager,base+'/spec-mappings/'+own+'/approve',{'version':0,'note':'申请人不可自审'}).status==409;decision(manager,own,'cancel')
    checks.append('Tenant catalog owner records explicit purpose, dimensions, material and piece unit; same local code stays unmapped and manager cannot approve own mapping')

    enter(stock,store);expect(stock.get_by_role('button',name='新增集团布草规格',exact=True)).to_have_count(0);mapping=request(stock,spec,group,base)
    assert grouped(manager,store)['coverage']['mapped_batch_count']==0
    assert stock.evaluate('document.documentElement.scrollWidth<=innerWidth+1');stock.screenshot(path=str(OUT/'66-group-mapping-mobile.png'),full_page=True)
    enter(manager,store);mapping_card(manager,mapping).get_by_role('button',name='独立批准映射',exact=True).click();dialog=manager.get_by_role('dialog')
    dialog.get_by_label('映射或目录处理依据',exact=True).fill('独立核对原规格与集团用途/尺寸/材质均相符，1件对应1件，不改原批次')
    captured=[]
    def lose_response(route):
        captured.append(route.request.headers['idempotency-key']);response=route.fetch();assert response.ok;route.abort('failed')
    manager.route('**/api/properties/*/linen/spec-mappings/*/approve',lose_response);dialog.get_by_role('button',name='确认独立批准映射',exact=True).click();expect(dialog.get_by_role('alert')).to_be_visible();manager.unroute('**/api/properties/*/linen/spec-mappings/*/approve')
    with manager.expect_request(lambda r:r.method=='POST' and r.url.endswith('/approve')) as retry:dialog.get_by_role('button',name='确认独立批准映射',exact=True).click()
    expect(dialog).not_to_be_visible();assert retry.value.headers['idempotency-key']==captured[0]
    active=next(m for m in get(manager,base+'/spec-mappings')['records'] if m['id']==mapping);assert active['status']=='ACTIVE' and active['version']==1
    manager.screenshot(path=str(OUT/'67-group-mapping-review-desktop.png'),full_page=True)
    checks.append('Mobile pending request does not classify any batch; independent approval with a real lost-response retry records one active mapping at version one')

    enter(stock,second);second_mapping=request(stock,spec2,group,other);enter(manager,second);decision(manager,second_mapping,'approve')
    aggregate=next(g for g in grouped(manager)['records'] if g['group_spec_id']==group);assert aggregate['sent_quantity']==10 and aggregate['property_count']==2 and aggregate['local_spec_count']==2
    nav(manager,'布草经营汇总');manager.get_by_role('button',name='按已批集团规格',exact=True).click();card=manager.locator('article.group-report-card[data-group-id="'+group+'"]');expect(card).to_be_visible();expect(card).to_contain_text('原批次 2 批')
    card.get_by_role('button',name='查看分组本店来源',exact=True).click();dialog=manager.get_by_role('dialog');expect(dialog.locator('article.group-member')).to_have_count(2)
    dialog.locator('article.group-member').filter(has_text=spec).get_by_role('button',name='追溯本店原批次',exact=True).click();dialog=manager.get_by_role('dialog');expect(dialog.get_by_role('heading',name='GROUP-ORIGINAL-A',exact=True)).to_be_visible();dialog.get_by_role('button',name='关闭',exact=True).click()
    manager.screenshot(path=str(OUT/'68-group-report-desktop.png'),full_page=True)
    checks.append('Two independently approved local mappings merge only under the same explicit tenant definition; grouped ten pieces trace back through both local specs and original batches')

    enter(manager,store);group_card(manager,group).get_by_role('button',name='停用集团规格',exact=True).click();dialog=manager.get_by_role('dialog');dialog.get_by_label('映射或目录处理依据',exact=True).fill('暂停新申请和批准，已有两店映射与原定义保留');dialog.get_by_role('button',name='确认停用集团规格',exact=True).click();expect(dialog).not_to_be_visible()
    aggregate=next(g for g in grouped(manager)['records'] if g['group_spec_id']==group);assert aggregate['sent_quantity']==10 and aggregate['group_enabled'] is False
    assert raw_post(stock,base+'/spec-mappings',{'specId':spec,'groupSpecId':group,'evidenceReference':'样例','note':'停用定义不可新建'}).status==409
    checks.append('Disabling the group definition blocks new/approved requests while keeping existing ten-piece classification visible and marked disabled')

    decision(manager,mapping,'retire');assert grouped(manager,store)['coverage']['unmapped_sent_quantity']==3
    aggregate=next(g for g in grouped(manager)['records'] if g['group_spec_id']==group);assert aggregate['sent_quantity']==7
    after=get(manager,base+'/batches/'+batch)
    for key in ['specification','version','sent_quantity','accepted_quantity','held_quantity','status']:assert after[key]==original[key]
    history=next(m for m in get(manager,base+'/spec-mappings')['records'] if m['id']==mapping);assert history['decided_by'] and history['retired_by'] and history['version']==2
    checks.append('Independent retirement returns the first store old batch to unmapped, keeps the second store classified, and preserves original local snapshot, counts and approval/retirement history')

    group_card(manager,group).get_by_role('button',name='恢复集团规格',exact=True).click();dialog=manager.get_by_role('dialog');dialog.get_by_label('映射或目录处理依据',exact=True).fill('原定义确认后恢复新申请，原历史仍保留');dialog.get_by_role('button',name='确认恢复集团规格',exact=True).click();expect(dialog).not_to_be_visible()
    enter(stock,store);rejected=request(stock,spec,group,base);enter(manager,store);decision(manager,rejected,'reject');assert grouped(manager,store)['coverage']['mapped_batch_count']==0
    enter(stock,store);replacement=request(stock,spec,group,base);enter(manager,store);decision(manager,replacement,'approve');assert grouped(manager,store)['coverage']['mapped_batch_count']==1
    assert len(get(manager,base+'/spec-mappings')['records'])==4
    checks.append('Rejected remapping leaves the batch unclassified; a fresh independently approved request restores classification without deleting cancelled, retired or rejected history')

    enter(supervisor,store);expect(supervisor.get_by_role('button',name='新增集团布草规格',exact=True)).to_have_count(0);expect(mapping_card(supervisor,replacement).get_by_role('button',name='独立撤销映射',exact=True)).to_have_count(0)
    nav(supervisor,'布草经营汇总');supervisor.get_by_role('button',name='按已批集团规格',exact=True).click();expect(supervisor.locator('article.group-report-card[data-group-id="'+group+'"]')).to_be_visible()
    assert 'amount' not in json.dumps(grouped(supervisor,store));assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1');supervisor.screenshot(path=str(OUT/'69-group-report-supervisor-mobile.png'),full_page=True)
    assert raw_post(supervisor,base+'/spec-mappings/'+replacement+'/retire',{'version':1,'note':'主管不能撤销'}).status==403
    checks.append('Supervisor can view physical classification and history but cannot maintain tenant definitions or retire mappings; grouped response exposes no financial amount')

    cleaner_context,cleaner=login(browser,'cleaner',mobile=True)
    assert cleaner.request.get(BASE+'/api'+base+'/group-specs').status==403
    assert stock.request.get(BASE+'/api/reports/linen/grouped').status==403
    assert raw_post(manager,other+'/spec-mappings/'+replacement+'/approve',{'version':0,'note':'跨店不能审核'}).status==404
    assert get(manager,f'/properties/{store}/stock')['balances']==[]
    assert errors==[],errors
    checks.append('Employee cannot read mapping catalog, storekeeper cannot use management grouped reporting, cross-store review is denied and classification creates no stock movement')
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Current independently approved tenant group-spec mapping, one piece per piece; no historic as-of classification, auto equivalence, cost ranking or NFC'}
    (OUT/'group-spec-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
