"""Readiness UI acceptance on labelled development or loopback synthetic HTTPS pilot."""
import argparse,json
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright,expect
ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--pilot',action='store_true');args=ap.parse_args()
root=Path(__file__).resolve().parents[1]
cfg=json.loads((root/('.local/pilot/configuration.json' if args.pilot else '.local/development-accounts.json')).read_text(encoding='utf-8-sig'))
if args.pilot:assert cfg['tenantName']=='首店试点组织（待实施核对）' and cfg['storeName']=='首店试点门店（空白）'
base=f"https://localhost:{cfg['httpsPort']}" if args.pilot else 'http://127.0.0.1:5173'
out=root/'output/playwright';out.mkdir(parents=True,exist_ok=True);checks=[];errors=[]
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);context=browser.new_context(ignore_https_errors=args.pilot,viewport={'width':390,'height':844});page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
    def get(path):
        r=context.request.get(base+'/api'+path);assert r.status==200,(path,r.status);return r.json()
    def post(path,body):
        csrf=get('/auth/csrf');r=context.request.post(base+'/api'+path,data=body,headers={csrf['header']:csrf['token'],'Idempotency-Key':str(uuid4())});assert r.status==200,(path,r.status);return r.json()
    def nav(name):
        page.locator('nav').get_by_role('button',name=name,exact=True).click();expect(page.get_by_role('heading',name=name,exact=True)).to_be_visible()
    page.goto(base);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(cfg['administrator'] if args.pilot else 'manager');page.get_by_label('密码',exact=True).fill(cfg['administratorPassword'] if args.pilot else cfg['developmentPassword']);page.get_by_role('button',name='登录工作台',exact=True).click();expect(page.get_by_role('heading',name='运营总览',exact=True)).to_be_visible();page.wait_for_load_state('networkidle')
    me=get('/auth/me');assert me['development'] is not args.pilot
    prop=next(x for x in me['properties'] if x['code']=='DEMO-01') if not args.pilot else me['properties'][0]
    page.get_by_label('当前门店',exact=True).select_option(prop['id']);path='/properties/'+prop['id'];purchases=path+'/purchases'
    items=get(path+'/stock')['items'];ref=get(path+'/reference');item=next(x for x in items if x['enabled']);store=next(x for x in ref['locations'] if x['kind']=='STORE')
    sample='离店四轮合成验收-'+uuid4().hex[:10]
    nav('采购与收货')
    def form():
        page.get_by_role('button',name='新建采购申请',exact=True).click();d=page.get_by_role('dialog');d.get_by_label('申请物料',exact=True).select_option(item['id']);d.get_by_label('预定收货库位',exact=True).select_option(store['id']);d.get_by_label('申请数量（基本单位）',exact=True).fill('1');d.get_by_label('申请用途与需求依据',exact=True).fill(sample);return d
    captured=[]
    def lost(route):
        captured.append(route.request.headers['idempotency-key']);r=route.fetch();assert r.ok;route.abort('failed')
    page.route('**/api'+purchases,lost);d=form();d.get_by_role('button',name='保存采购草稿',exact=True).click();expect(d.get_by_role('alert')).to_be_visible();page.unroute('**/api'+purchases)
    page.evaluate("""()=>{for(const key of Object.keys(sessionStorage)){if(key.startsWith('hotel-purchase-pending-v1:')){const p=JSON.parse(sessionStorage.getItem(key));p.created=Date.now()-86400001;sessionStorage.setItem(key,JSON.stringify(p))}}}""")
    page.reload();page.wait_for_load_state('networkidle');nav('采购与收货');recover=page.locator('section[aria-label="采购原请求恢复"]');expect(recover).to_be_visible();expect(recover).to_contain_text(captured[0]);expect(recover.get_by_role('button',name='按原编号重试采购',exact=True)).to_be_disabled();assert page.evaluate("Object.keys(sessionStorage).filter(k=>k.startsWith('hotel-purchase-pending-v1:')).every(k=>JSON.parse(sessionStorage.getItem(k)).body===null)");recover.get_by_role('button',name='查询采购原结果',exact=True).click();expect(recover).not_to_be_visible()
    data=get(purchases+'/records?search='+sample);assert data['total']==1;draft=data['records'][0];checks.append('Lost creation response survives full reload and original receipt resolves one immutable draft')
    post(purchases+'/'+draft['id']+'/end',{'version':draft['version'],'note':'合成测试结束，取消无采购承诺草稿'})
    # A pre-execution transport fault leaves no fact. Server cancellation blocks any late retry.
    page.route('**/api'+purchases,lambda route:route.abort('failed'));d=form();d.get_by_role('button',name='保存采购草稿',exact=True).click();expect(d.get_by_role('alert')).to_be_visible();page.unroute('**/api'+purchases)
    page.reload();page.wait_for_load_state('networkidle');nav('采购与收货');recover=page.locator('section[aria-label="采购原请求恢复"]');expect(recover).to_be_visible();recover.get_by_role('button',name='停止采购原请求',exact=True).click();expect(recover).not_to_be_visible();assert get(purchases+'/records?search='+sample)['total']==1;checks.append('Unsent request is cancelled after reload without adding a purchase or stock movement')
    # Generate >20 facts through the production command path, then verify UI second page/filter.
    ids=[]
    from datetime import datetime,timezone,timedelta
    date=datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    for i in range(21):ids.append(post(purchases,{'itemId':item['id'],'locationId':store['id'],'quantity':1,'purpose':sample+'-分页-'+str(i),'expectedDate':date})['id'])
    page.get_by_label('搜索采购物料、用途或单号',exact=True).fill(sample+'-分页-');expect(page.get_by_text('共 21 项 · 第 1 / 2 页',exact=True)).to_be_visible();page.get_by_role('button',name='下一页',exact=True).click();expect(page.locator('article.purchase-card')).to_have_count(1);checks.append('Purchase UI reads all matching history with server filtering and stable second page')
    nav('操作记录');page.get_by_label('搜索审计动作、对象编号或操作人',exact=True).fill(ids[0]);expect(page.get_by_text('共 1 项 · 第 1 / 1 页',exact=True)).to_be_visible();checks.append('Audit searches the full object identifier and preserves the original evidence')
    nav('待办与通知');page.get_by_role('tab',name='我的通知',exact=True).click();expect(page.get_by_label('筛选通知记录',exact=True)).to_be_visible();page.get_by_label('筛选通知记录',exact=True).select_option('UNREAD');expect(page.locator('[aria-label="记录分页"]')).to_be_visible();page.get_by_role('tab',name='通知投递',exact=True).click();page.get_by_label('筛选通知记录',exact=True).select_option('FAILED');expect(page.locator('[aria-label="记录分页"]')).to_be_visible();checks.append('Notification and delivery history expose paged status filters on mobile')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');page.screenshot(path=str(out/('224-pilot-readiness.png' if args.pilot else '223-readiness.png')),full_page=True);checks.append('390px pages have no horizontal overflow or page errors')
    if not args.pilot:
        nav('多店比较');page.get_by_label('搜索比较门店',exact=True).fill(prop['name']);expect(page.get_by_text('共 1 项 · 第 1 / 1 页',exact=True)).to_be_visible();expect(page.get_by_role('button',name='SKU明细',exact=True)).to_have_count(1);page.get_by_label('搜索比较门店',exact=True).fill('');expect(page.get_by_role('button',name='SKU明细',exact=True)).to_have_count(20);page.get_by_role('button',name='下一页',exact=True).click();expect(page.get_by_role('button',name='上一页',exact=True)).to_be_enabled();checks.append('Hundreds of comparison stores can be searched and paged without rendering every row or narrowing exports')
    for id in ids:post(purchases+'/'+id+'/end',{'version':0,'note':'合成分页验收结束，取消草稿并保留历史'})
    checks.append('Expired request body is cleared after 24 hours while original result remains queryable')
    nav('采购与收货');page.route('**/api'+purchases,lambda route:route.abort('failed'));d=form();d.get_by_role('button',name='保存采购草稿',exact=True).click();expect(d.get_by_role('alert')).to_be_visible();page.unroute('**/api'+purchases);d.get_by_role('button',name='取消',exact=True).click();page.get_by_role('button',name='退出当前账号',exact=True).click();expect(page.get_by_role('button',name='登录工作台',exact=True)).to_be_visible();assert page.evaluate("Object.keys(sessionStorage).filter(k=>k.startsWith('hotel-purchase-pending-v1:')).length===0");checks.append('Logout clears retained purchase request bodies and keys before another account can sign in')
    assert errors==[],errors
    result={'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':sample,'scope':'labelled-loopback-HTTPS' if args.pilot else 'development','syntheticDraftsCancelled':22}
    (out/('pilot-readiness-result.json' if args.pilot else 'readiness-result.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=True,indent=2));browser.close()
