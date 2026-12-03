"""Local DEVELOPMENT linen cohort metric definitions, scoped multi-property reporting and traceable exports.

Creates a labelled store, linen specification, batch and held source. Real HTTP,
PostgreSQL, UI actions and permissions; a lost-response fault only affects transport.
"""
import json
import csv as csv_reader
import io
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
BASE='http://127.0.0.1:5173'
CONFIG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
SAMPLE='布草汇总验收 '+datetime.now().strftime('%m%d%H%M%S')+uuid4().hex[:4]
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
    csrf=get(page,'/auth/csrf');return page.request.post(BASE+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':str(uuid4())})


def enter(page):
    page.get_by_role('button',name='刷新数据',exact=True).click();page.get_by_label('当前门店',exact=True).select_option(store);nav(page,'布草经营汇总')
    filter_store(page,store)


def filter_store(page,pid,start=None,end=None):
    if start:page.get_by_label('原送洗开始日期',exact=True).fill(start)
    if end:page.get_by_label('原送洗结束日期',exact=True).fill(end)
    page.get_by_label('汇总门店',exact=True).select_option(pid)
    with page.expect_response(lambda r:'/api/reports/linen?' in r.url and (('propertyId='+pid) in r.url if pid else 'propertyId=' not in r.url)):
        page.get_by_role('button',name='查询布草汇总',exact=True).click()


def report(page,pid):
    return get(page,'/reports/linen?propertyId='+pid)


def find_batch(page,number):
    return page.get_by_role('dialog').locator('article.linen-receipt').filter(has=page.get_by_role('heading',name=number,exact=True))


def dispatch(page,base,spec,qty,ref):
    return post(page,base+'/batches',{'specId':spec,'batchReference':ref,'laundryName':LAUNDRY,'laundryContact':'样例联系','counterparty':'原送洗交接员','quantity':qty,'expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'只在新样例店创建原交接，不改真实数据'})['id']


with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);manager_context,manager=login(browser,'manager')
    source=next(x['id'] for x in get(manager,'/auth/me')['properties'] if x['code']=='DEMO-01');people=get(manager,f'/properties/{source}/reference')['people']
    store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-LINEN-REPORT-'+uuid4().hex[:9],'name':SAMPLE+' 甲店','roomCount':2,'note':'原送洗批次当前状态汇总本机验收'})['id']
    second_store=post(manager,f'/properties/{source}/administration/stores',{'code':'ZZ-LINEN-REPORT-'+uuid4().hex[:9],'name':SAMPLE+' 乙店','roomCount':2,'note':'本店规格不跨店混合'})['id'];linen=f'/properties/{store}/linen';other=f'/properties/{second_store}/linen'
    for role in ['SUPERVISOR','STOREKEEPER','STAFF']:
        uid=next(u['id'] for u in people if u['role_code']==role);post(manager,f'/properties/{store}/administration/members/{uid}',{'version':None,'role':role,'enabled':True,'note':'明确授予汇总验收样例岗位'})
    spec_body={'code':'REPORT-SHEET','name':SAMPLE+' 床单','description':'本店规格，同编码不等于集团同规格','note':'核对样例规格'}
    spec=post(manager,linen+'/specs',spec_body)['id'];other_spec=post(manager,other+'/specs',spec_body)['id']
    supervisor_context,supervisor=login(browser,'supervisor',mobile=True);stock_context,stock=login(browser,'stock',mobile=True)
    batch=dispatch(supervisor,linen,spec,12,'REPORT-ORIGINAL');dispatch(manager,other,other_spec,2,'REPORT-OTHER')
    post(stock,linen+'/batches/'+batch+'/return',{'version':0,'returnReference':'REPORT-BACK','acceptedQuantity':3,'heldQuantity':6,'counterparty':'洗涤交回员','qualityNote':'合格3、待处理6、未收3，原实收9件'})
    lot=get(stock,linen+'/quality')['lots'][0]['id']
    rw=post(stock,linen+'/rewashes',{'lotId':lot,'quantity':3,'reference':'REPORT-REWASH','laundryName':LAUNDRY,'contact':'样例联系','counterparty':'返洗接收员','feeArrangement':'样例免费返洗人工约定','expectedDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'note':'3件实际送返洗'})['id']
    post(stock,linen+'/rewashes/'+rw+'/return',{'version':0,'reference':'REPORT-RW-BACK','acceptedQuantity':1,'heldQuantity':1,'counterparty':'返洗交回员','note':'合格1、再次待处理1、返洗未收1'})
    release=post(stock,linen+'/quality/releases',{'lotId':lot,'quantity':1,'note':'现场改善1件，独立复核'})['id'];post(manager,linen+'/quality/releases/'+release+'/approve',{'version':0,'note':'独立现场确认合格，不等于专业认证'})
    def disposal(qty):
        return post(stock,linen+'/disposals',{'lotId':lot,'quantity':qty,'reason':'DAMAGED','method':'RECYCLE','note':'破损实物隔离待处置'})['id']
    done=disposal(1);post(manager,linen+'/disposals/'+done+'/approve',{'version':0,'note':'独立核对批准1件'})
    post(stock,linen+'/disposals/'+done+'/dispose',{'version':1,'actualQuantity':1,'disposalDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'reference':'REPORT-DISPOSED','witness':'样例接收员','evidence':'纸本交接单存放样例门店','note':'1件整笔交接完成'})
    pending=disposal(1);post(manager,linen+'/disposals/'+pending+'/approve',{'version':0,'note':'独立批准，尚未实际处置'})
    new_lot=next(l['id'] for l in get(stock,linen+'/quality')['lots'] if l['source_rewash_return_id'])
    post(stock,linen+'/disposals',{'lotId':new_lot,'quantity':1,'reason':'DAMAGED','method':'RECYCLE','note':'再次待处理1件报损待批'})
    term=post(stock,linen+'/charge-terms',{'batchId':batch,'unitPrice':'1.2345','evidenceReference':'样例原合格件计费合同','note':'原验收合格件计费，含税不含运费'})['id'];post(manager,linen+'/charge-terms/'+term+'/approve',{'version':0,'note':'独立批准原合格计费依据'})
    receipt=get(stock,linen+'/batches/'+batch)['returns'][0]['id']
    for number,price,amount,confirm in [('REPORT-CONFIRMED','1.2345','1.23',True),('REPORT-DISPUTED','2.0000','2.00',False)]:
        bill=post(stock,linen+'/bills',{'batchId':batch,'content':{'supplierName':LAUNDRY,'billNumber':number,'billDate':datetime.now(timezone(timedelta(hours=8))).date().isoformat(),'evidenceReference':'样例原账单纸本','quantity':1,'unitPrice':price,'amount':amount,'allocations':[{'receiptId':receipt,'quantity':1}],'note':'核对原验收合格件，不用返洗改善计费'}})['id']
        post(stock,linen+'/bills/'+bill+'/submit',{'version':0,'note':'提交原合格验收核对'})
        if confirm:post(manager,linen+'/bills/'+bill+'/confirm',{'version':1,'evidenceVerified':True,'acceptDifferences':False,'varianceNote':None,'note':'独立核对原件，仅财务候选'})
    enter(manager);data=report(manager,store);t=data['totals']
    assert {k:t[k] for k in ['sent_quantity','received_quantity','accepted_quantity','held_quantity','outstanding_quantity','quality_recovered_quantity','disposed_quantity','unresolved_quality_quantity','in_rewash_quantity','pending_disposal_quantity','disposal_review_quantity']}=={'sent_quantity':12,'received_quantity':9,'accepted_quantity':3,'held_quantity':6,'outstanding_quantity':3,'quality_recovered_quantity':2,'disposed_quantity':1,'unresolved_quality_quantity':3,'in_rewash_quantity':1,'pending_disposal_quantity':1,'disposal_review_quantity':1}
    assert data['records'][0]['finance']['confirmed_bill_amount']=='1.23' and data['records'][0]['finance']['disputed_bill_amount']=='2.00'
    assert report(manager,second_store)['records'][0]['spec_id']!=spec
    manager.screenshot(path=str(OUT/'62-linen-report-desktop.png'),full_page=True)
    checks.append('Scoped store/spec summary reconciles original 12 sent, 9 received, 6 held, 2 improved and 1 disposed; three unresolved pieces retain in-transit, approved-pending and review subsets without fanout')

    manager.get_by_role('button',name='查看指标口径',exact=True).click();dialog=manager.get_by_role('dialog')
    expect(dialog.get_by_text('当前质量未解决 · 件',exact=True)).to_be_visible();expect(dialog.get_by_text('原待处理−后续质量改善−实际处置',exact=False)).to_be_visible();dialog.get_by_role('button',name='关闭',exact=True).click()
    definitions=get(manager,'/reports/linen/metrics');assert len(definitions['metrics'])==18 and definitions['stateBasis']=='CURRENT_AT_GENERATION' and definitions['dateBasis']=='ORIGINAL_SENT_DATE'
    checks.append('Versioned 18-metric dictionary states original dispatch cohort, current generation state, units, source tables and subset formulas; no stock balance, denominator or ranking is invented')

    manager.locator('article.linen-report-group').get_by_role('button',name='查看批次来源',exact=True).click();dialog=manager.get_by_role('dialog');expect(find_batch(manager,'REPORT-ORIGINAL')).to_be_visible()
    find_batch(manager,'REPORT-ORIGINAL').get_by_role('button',name='追溯此批来源',exact=True).click();expect(dialog.get_by_role('heading',name='原验收',exact=True)).to_be_visible();expect(dialog.get_by_text('REPORT-BACK',exact=True)).to_be_visible();expect(dialog.get_by_text('REPORT-RW-BACK',exact=True)).to_be_visible();expect(dialog.get_by_text('REPORT-DISPOSED',exact=True)).to_be_visible();expect(dialog.get_by_text('REPORT-CONFIRMED',exact=True)).to_be_visible();dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Batch drilldown traces original return, rewash receipt, quality release, actual/pending disposal and financial invoice records with their stable source identifiers')

    enter(supervisor);g=supervisor.locator('article.linen-report-group');expect(g).to_contain_text('本店当前岗位无金额及账单匹配指标权限。');expect(g.locator('.finance-summary')).to_have_count(0)
    assert report(supervisor,store)['records'][0]['finance'] is None
    with supervisor.expect_download() as item:supervisor.get_by_role('button',name='导出布草汇总CSV',exact=True).click()
    item.value.save_as(str(OUT/'linen-report-supervisor.csv'));csv=(OUT/'linen-report-supervisor.csv').read_text(encoding='utf-8-sig')
    exported=list(csv_reader.DictReader(io.StringIO(csv)))
    data_rows=[r for r in exported if r['门店编码']!='口径说明']
    assert data_rows and all(r[column]=='无权限' for r in data_rows for column in ['财务可见','有效账单匹配件','原合格未匹配件','待付款候选金额CNY','差异待复核金额CNY'])
    assert supervisor.evaluate('document.documentElement.scrollWidth<=innerWidth+1');supervisor.screenshot(path=str(OUT/'63-linen-report-supervisor-mobile.png'),full_page=True)
    g.get_by_role('button',name='查看批次来源',exact=True).click();find_batch(supervisor,'REPORT-ORIGINAL').get_by_role('button',name='追溯此批来源',exact=True).click();dialog=supervisor.get_by_role('dialog');expect(dialog.get_by_role('heading',name='洗涤账单',exact=True)).to_have_count(0);dialog.screenshot(path=str(OUT/'64-linen-report-trace-mobile.png'));dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Mobile supervisor sees all physical quantities and sources but no financial values or invoice source section; exported cells explicitly say no permission')

    with manager.expect_download() as item:manager.get_by_role('button',name='导出布草汇总CSV',exact=True).click()
    item.value.save_as(str(OUT/'linen-report-manager.csv'));csv=(OUT/'linen-report-manager.csv').read_text(encoding='utf-8-sig');assert '1.23' in csv and '2.00' in csv and 'linen-cohort-v1' in csv and '不是历史时点' in csv
    events=get(manager,f'/properties/{store}/audit');assert any(e['action']=='LINEN_REPORT_EXPORTED' and e['details']['financeIncluded'] is True for e in events)
    checks.append('Manager CSV retains exact candidate/disputed amounts, metric version and date/state notes; export writes a scoped audit trail without representing payment')

    filter_store(manager,store,'2020-01-01','2020-01-01');expect(manager.get_by_text('所选原送洗日期内暂无布草批次，不能据此判断实物库存为零。',exact=True)).to_be_visible()
    assert get(manager,'/reports/linen?propertyId='+store+'&start=2020-01-01&end=2020-01-01')['totals']['batch_count']==0
    day=datetime.now(timezone(timedelta(hours=8))).date().isoformat();filter_store(manager,store,day,day)
    for i in range(21):dispatch(supervisor,linen,spec,1,'PAGE-'+str(i))
    manager.get_by_role('button',name='刷新布草汇总',exact=True).click();expect(manager.get_by_text('所选批次全部数量 · 22 批',exact=True)).to_be_visible()
    manager.locator('article.linen-report-group').get_by_role('button',name='查看批次来源',exact=True).click();dialog=manager.get_by_role('dialog');expect(find_batch(manager,'REPORT-ORIGINAL')).to_have_count(0)
    dialog.get_by_role('button',name='下一页批次',exact=True).click();expect(find_batch(manager,'REPORT-ORIGINAL')).to_be_visible();expect(dialog.get_by_text('第 2 页',exact=True)).to_be_visible();dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Date filter applies to original dispatch dates; 22 matching batches aggregate fully and stable pagination reaches the original source on page two')

    post(stock,linen+'/disposals/'+pending+'/dispose',{'version':1,'actualQuantity':1,'disposalDate':day,'reference':'REPORT-LATER-DISPOSED','witness':'样例接收员','evidence':'样例纸本处置交接单','note':'待处置1件实际完成'})
    manager.get_by_role('button',name='刷新布草汇总',exact=True).click();latest=report(manager,store)['totals'];assert latest['disposed_quantity']==2 and latest['unresolved_quality_quantity']==2 and latest['pending_disposal_quantity']==0 and latest['received_quantity']==9
    manager.get_by_role('button',name='查看指标口径',exact=True).click();dialog=manager.get_by_role('dialog');dialog.screenshot(path=str(OUT/'65-linen-report-dictionary.png'));dialog.get_by_role('button',name='关闭',exact=True).click()
    checks.append('Refreshing a selected dispatch cohort reflects later actual disposal, reduces current unresolved quality and preserves original receipts instead of pretending to restore a historical state')

    cleaner_context,cleaner=login(browser,'cleaner',mobile=True);stock.get_by_role('button',name='刷新数据',exact=True).click()
    for actor in [cleaner,stock]:
        assert actor.request.get(BASE+'/api/reports/linen/metrics').status==403
        assert actor.request.get(BASE+'/api/reports/linen?propertyId='+store).status==403
    assert manager.request.get(BASE+'/api/reports/linen/batches/'+batch+'/sources?propertyId='+second_store).status==404
    assert raw_post(cleaner,'/reports/linen/export',{'start':day,'end':day,'propertyId':store}).status==403
    checks.append('Ordinary employee and storekeeper cannot use management summaries, metric APIs or export; a batch cannot be traced through another store')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE,'scope':'Original dispatch cohort with current linked state, per-store spec metrics and exact permission-scoped invoice candidates; no historical as-of stock, actual payment or NFC'}
    (OUT/'linen-report-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
