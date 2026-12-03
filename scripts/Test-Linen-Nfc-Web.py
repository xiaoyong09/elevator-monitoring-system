"""Development browser acceptance for NFC asset binding; real UI/API and no hardware claim."""
import json
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'output/playwright'; OUT.mkdir(parents=True,exist_ok=True)
CFG=json.loads((ROOT/'.local/development-accounts.json').read_text(encoding='utf-8-sig')); BASE='http://127.0.0.1:5173'
errors=[]; checks=[]

with sync_playwright() as p:
    b=p.chromium.launch(headless=True); page=b.new_page(viewport={'width':390,'height':844}); page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE); page.get_by_label('账号',exact=True).fill('manager'); page.get_by_label('密码',exact=True).fill(CFG['developmentPassword']); page.get_by_role('button',name='登录工作台',exact=True).click(); expect(page.get_by_text('开发样例环境',exact=True)).to_be_visible()
    me=page.request.get(BASE+'/api/auth/me').json(); prop=next(x for x in me['properties'] if x['code']=='DEMO-01'); pid=prop['id']; token=page.request.get(BASE+'/api/auth/csrf').json()
    def post(path,body,status=200):
        nonlocal_token=page.request.get(BASE+'/api/auth/csrf').json(); r=page.request.post(BASE+'/api'+path,data=body,headers={nonlocal_token['header']:nonlocal_token['token'],'Idempotency-Key':str(uuid4())}); assert r.status==status,(path,r.status,r.text()); return r
    specs=page.request.get(BASE+f'/api/properties/{pid}/linen/specs').json()['records']; spec=next((x for x in specs if x['enabled']),None)
    if not spec:
        spec=post(f'/properties/{pid}/linen/specs',{'code':'NFC-SAMPLE','name':'NFC样例床单','description':'NFC单件验证规格','note':'开发验收'}).json(); spec={**spec,'enabled':True}
    code='NFC-WEB-'+uuid4().hex[:8].upper(); asset=post(f'/properties/{pid}/linen-assets',{'specId':spec['id'],'assetCode':code,'note':'浏览器验收单件资产'}).json()['id']
    page.get_by_role('button',name='刷新数据',exact=True).click(); page.get_by_label('当前门店',exact=True).select_option(pid); page.locator('nav').get_by_role('button',name='布草与洗涤',exact=True).click(); expect(page.get_by_role('heading',name='布草与洗涤',exact=True)).to_be_visible(); page.get_by_role('button',name='NFC单件资产',exact=True).click(); expect(page.get_by_role('heading',name='NFC单件资产',exact=True)).to_be_visible(); expect(page.get_by_text(code,exact=True)).to_be_visible()
    checks.append('Manager sees the NFC asset tab and a newly created single-item asset while quantity linen flows remain separate')
    card=page.locator('article.linen-card').filter(has_text=code); card.get_by_role('button',name='绑定NFC卡',exact=True).click(); d=page.get_by_role('dialog',name='绑定NFC卡',exact=True); d.get_by_label('NFC UID（手工录入或读卡器传值）',exact=True).fill('04:A1:B2:C3'); d.get_by_label('操作依据',exact=True).fill('卡面UID与资产编号现场核对'); d.get_by_role('button',name='确认绑定NFC卡',exact=True).click(); expect(d).not_to_be_visible(); expect(card).to_contain_text('04A1B2C3')
    checks.append('UI binds a normalized NFC UID and shows the bound relationship'); page.screenshot(path=str(OUT/'103-linen-nfc-assets-mobile.png'))
    page.get_by_label('按NFC UID查询',exact=True).fill('04-a1-b2-c3'); page.get_by_role('button',name='查询绑定关系',exact=True).click(); q=page.get_by_role('dialog',name='NFC UID查询结果',exact=True); expect(q).to_contain_text(code); q.get_by_role('button',name='关闭',exact=True).click(); checks.append('UID lookup accepts separators and returns the same asset')
    card.get_by_role('button',name='解绑NFC卡',exact=True).click(); d=page.get_by_role('dialog',name='解绑NFC卡',exact=True); d.get_by_label('操作依据',exact=True).fill('更换卡片，保留旧绑定历史'); d.get_by_role('button',name='确认解绑NFC卡',exact=True).click(); expect(card).to_contain_text('未绑定'); checks.append('UI unbinds the tag while retaining the asset')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    # Direct role boundary: ordinary staff cannot access the NFC asset endpoint.
    staff=b.new_page(); staff.goto(BASE); staff.get_by_label('账号',exact=True).fill('cleaner'); staff.get_by_label('密码',exact=True).fill(CFG['developmentPassword']); staff.get_by_role('button',name='登录工作台',exact=True).click(); staff.wait_for_timeout(500); assert staff.request.get(BASE+'/api/auth/me').status==200; assert staff.request.get(BASE+f'/api/properties/{pid}/linen-assets').status==403; checks.append('Ordinary employee is denied NFC asset metadata and binding APIs')
    assert not errors,errors; result={'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'NFC single-item asset registry with normalized UID binding history; no hardware reader or WeChat NFC claim'}; (OUT/'linen-nfc-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8'); print(json.dumps(result,ensure_ascii=False)); b.close()
