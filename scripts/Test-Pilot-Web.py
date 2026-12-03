"""Local loopback pilot acceptance only. Never reads development credentials or writes a real hotel."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
CONFIG_PATH=ROOT/'.local/pilot/configuration.json'
CONFIG=json.loads(CONFIG_PATH.read_text(encoding='utf-8-sig'))
assert CONFIG['tenantName']=='首店试点组织（待实施核对）' and CONFIG['storeName']=='首店试点门店（空白）', 'Only the dedicated local acceptance installation is allowed'
BASE=f"https://localhost:{CONFIG['httpsPort']}"
OUT=ROOT/'output/playwright'
OUT.mkdir(parents=True,exist_ok=True)
checks,errors=[],[]

def get(page,path,status=200):
    response=page.request.get(BASE+'/api'+path)
    assert response.status==status, f'{path}: HTTP {response.status}'
    return response.json()

def post(page,path,body):
    token=get(page,'/auth/csrf')
    response=page.request.post(BASE+'/api'+path,data=body,headers={token['header']:token['token'],'Idempotency-Key':str(uuid4())})
    assert response.status==200, f'{path}: HTTP {response.status}'
    return response.json()

def login(page,password):
    page.get_by_label('账号',exact=True).fill(CONFIG['administrator'])
    page.get_by_label('密码',exact=True).fill(password)
    page.get_by_role('button',name='登录工作台',exact=True).click()

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    context=browser.new_context(ignore_https_errors=True,viewport={'width':1440,'height':1000})
    page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
    response=page.goto(BASE);page.wait_for_load_state('networkidle')
    assert response.status==200
    expect(page.get_by_label('账号',exact=True)).to_be_visible()
    assert '/@vite/client' not in page.content()
    checks.append('Packaged production frontend served through the same HTTPS origin')
    get(page,'/auth/me',401)
    readiness=page.request.get(BASE+'/actuator/health/readiness')
    assert readiness.status==200 and readiness.json()['status']=='UP' and 'components' not in readiness.json()
    checks.append('Anonymous business access denied; readiness exposes status without component details')

    password=CONFIG.get('administratorPassword',CONFIG['temporaryPassword'])
    login(page,password)
    if 'administratorPassword' not in CONFIG:
        expect(page.get_by_label('当前密码',exact=True)).to_be_visible()
        me=get(page,'/auth/me');assert me['passwordChangeRequired'] and not me['development']
        get(page,f"/properties/{me['properties'][0]['id']}/reference",403)
        new_password='Accepted_'+uuid4().hex
        page.get_by_label('当前密码',exact=True).fill(password)
        page.get_by_label('新密码',exact=True).fill(new_password)
        page.get_by_label('确认新密码',exact=True).fill(new_password)
        page.get_by_role('button',name='更新密码并重新登录',exact=True).click()
        expect(page.get_by_label('账号',exact=True)).to_be_visible()
        get(page,'/auth/me',401)
        CONFIG['administratorPassword']=new_password
        CONFIG_PATH.write_text(json.dumps(CONFIG,ensure_ascii=False,indent=2),encoding='utf-8')
        login(page,new_password)
        checks.append('First-login password change required; business denied until changed and original session revoked')
    else:
        checks.append('Previously changed administrator credential remains usable without bootstrap reset')
    expect(page.get_by_label('当前门店',exact=True)).to_be_visible()
    me=get(page,'/auth/me');assert not me['development'] and not me['passwordChangeRequired'] and me['tenantAdmin']
    assert len(me['properties'])==1
    store=me['properties'][0]['id'];base=f'/properties/{store}'
    assert me['properties'][0]['code']=='PILOT-01'
    assert not page.get_by_text('开发样例环境',exact=True).count()
    checks.append('A single initial tenant administrator and blank store; no development banner or demo identities')
    cookie=next(c for c in context.cookies() if c['name']=='JSESSIONID')
    assert cookie['secure'] and cookie['httpOnly'] and cookie['sameSite']=='Lax'
    checks.append('Session cookie is Secure, HttpOnly and SameSite Lax')
    reference=get(page,base+'/reference')
    sample_name='本机部署验收位置 '+uuid4().hex[:8]
    location=post(page,base+'/catalog/locations',{'name':sample_name,'kind':'ROOM'})['id']
    task=post(page,base+'/tasks',{'locationId':location,'title':'本机HTTPS部署验收样例 '+uuid4().hex[:8],'description':'仅验证部署与恢复，不表示真实酒店事项','category':'SERVICE','priority':'NORMAL','dueAt':(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()})['id']
    page.locator('nav').get_by_role('button',name='任务与客需',exact=True).click()
    expect(page.get_by_role('heading',name='任务与客需',exact=True)).to_be_visible()
    title=get(page,base+'/tasks/'+task)['title']
    page.get_by_role('button',name=title,exact=True).click()
    dialog=page.get_by_role('dialog')
    image=OUT/'pilot-synthetic-evidence.png'
    page.locator('.brand').first.screenshot(path=str(image))
    dialog.get_by_label('上传任务照片',exact=True).set_input_files(str(image))
    expect(dialog.get_by_alt_text('人工复核证据照片')).to_be_visible()
    media=get(page,base+f'/tasks/{task}/evidence')[0]['id']
    checks.append('Runtime database account can create a labelled task and persist private photo evidence')
    context.storage_state(path=str(ROOT/'.local/pilot/acceptance-session.json'))
    (ROOT/'.local/pilot/acceptance-objects.json').write_text(json.dumps({'store':store,'task':task,'media':media}),encoding='utf-8')
    dialog.get_by_role('button',name='关闭',exact=True).click()
    page.screenshot(path=str(OUT/'192-pilot-https-desktop.png'),full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    page.reload();page.wait_for_load_state('networkidle')
    expect(page.get_by_label('当前门店',exact=True)).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    page.screenshot(path=str(OUT/'193-pilot-https-mobile.png'),full_page=True)
    checks.append('Packaged frontend renders at desktop and 390px mobile widths without page overflow')

    other=browser.new_context(ignore_https_errors=True)
    anon=other.new_page();anon.goto(BASE);anon.wait_for_load_state('networkidle')
    denied=anon.request.get(BASE+'/api'+base+f'/media/{media}')
    assert denied.status==401
    token=get(anon,'/auth/csrf');unknown='unknown-'+uuid4().hex
    for _ in range(10):
        result=anon.request.post(BASE+'/api/auth/login',form={'username':unknown,'password':'synthetic-invalid-password'},headers={token['header']:token['token']})
        assert result.status==401
    result=anon.request.post(BASE+'/api/auth/login',form={'username':unknown,'password':'synthetic-invalid-password'},headers={token['header']:token['token']})
    assert result.status==429 and 'retry-after' in result.headers
    checks.append('Actual HTTPS login limits unknown accounts after ten attempts and supplies Retry-After')
    assert not errors,errors
    (OUT/'pilot-foundation-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'scope':'local-loopback-packaged-HTTPS-only','verifiedAt':datetime.now(timezone.utc).isoformat()},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':len(checks),'pageErrors':errors,'scope':'local pilot'},ensure_ascii=False))
    browser.close()
