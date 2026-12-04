"""Weak-network acceptance against the local DEVELOPMENT sample only.

Creates two labelled stores and one disposable employee. Never changes seeded
account passwords. Network faults affect the browser transport; business writes,
permissions, receipts and cancellation use the real backend and PostgreSQL.
"""
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/playwright'
OUT.mkdir(parents=True, exist_ok=True)
BASE = 'http://127.0.0.1:5173'
CONFIG = json.loads((ROOT / '.local/development-accounts.json').read_text(encoding='utf-8-sig'))
STAMP = datetime.now().strftime('%m%d%H%M%S') + uuid4().hex[:4]
SAMPLE = '弱网验收 ' + STAMP
USERNAME = 'draft-' + STAMP
TEMP = 'Temporary_' + uuid4().hex
PERSONAL = 'Personal_' + uuid4().hex
checks, errors = [], []
worker_session = None


def api(context, path, body=None, expected=200, headers=None):
    request_headers = dict(headers or {})
    if body is None:
        response = context.request.get(BASE + '/api' + path, headers=request_headers)
    else:
        token = context.request.get(BASE + '/api/auth/csrf').json()
        request_headers.update({token['header']: token['token'], 'Idempotency-Key': str(uuid4())})
        request_headers.update(headers or {})
        response = context.request.post(BASE + '/api' + path, data=body, headers=request_headers)
    assert response.status == expected, f'{path}: HTTP {response.status}, expected {expected}'
    return response.json() if response.status != 204 else None


def api_login(context, username, password):
    token = context.request.get(BASE + '/api/auth/csrf').json()
    response = context.request.post(BASE + '/api/auth/login', form={'username': username, 'password': password},
                                    headers={token['header']: token['token']})
    assert response.ok, f"Development login failed: HTTP {response.status}, Retry-After={response.headers.get('retry-after','none')}"


def page_in(context):
    page = context.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_load_state('networkidle')
    expect(page.get_by_text('开发样例环境', exact=True)).to_be_visible()
    return page


def worker(browser, mobile=False):
    global worker_session
    context = browser.new_context(storage_state=worker_session, viewport={'width': 390, 'height': 844} if mobile else {'width': 1440, 'height': 1000})
    # These scenarios need isolated browser storage, not fifteen new logins. Respect the
    # production login limit; renew only after a logout or account replacement invalidates it.
    me = context.request.get(BASE + '/api/auth/me')
    if me.status != 200 or me.json()['username'] != USERNAME:
        api_login(context, USERNAME, PERSONAL)
        worker_session = context.storage_state()
    page = page_in(context)
    page.get_by_label('当前门店', exact=True).select_option(STORE_A)
    return context, page


def form(page, title, location=None):
    page.get_by_role('button', name='快速报事', exact=True).click()
    dialog = page.get_by_role('dialog')
    expect(dialog.get_by_label('问题标题', exact=True)).to_be_enabled()
    dialog.get_by_label('问题标题', exact=True).fill(title)
    dialog.get_by_label('位置', exact=True).select_option(location or ROOM_A)
    dialog.get_by_label('具体情况', exact=True).fill('本机弱网验收样例，不是真实客诉或隐患。')
    return dialog


def drafts(page):
    return page.evaluate("""() => new Promise((resolve,reject) => {
      const r=indexedDB.open('hotel-ops-task-drafts',1);
      r.onsuccess=()=>{const db=r.result;const q=db.transaction('tasks').objectStore('tasks').getAll();
        q.onsuccess=()=>{resolve(q.result);db.close()};q.onerror=()=>reject(q.error)};
      r.onerror=()=>reject(r.error);
    })""")


def current_draft(page, property_id=None):
    rows = [d for d in drafts(page) if d['userId'] == worker_id and d['propertyId'] == (property_id or STORE_A)]
    assert len(rows) == 1, f'Expected one scoped draft, got {len(rows)}'
    return rows[0]


def saved(dialog):
    expect(dialog.get_by_role('status')).to_contain_text('已保存本机草稿')


def tasks(context, title):
    return [t for t in api(context, f'/properties/{STORE_A}/tasks') if t['title'] == title]


def lose_response(page, commit=False):
    captured = []

    def fail(route):
        captured.append({'key': route.request.headers['idempotency-key'], 'payload': route.request.post_data_json})
        if commit:
            response = route.fetch()
            assert response.ok, 'Real task commit failed'
            captured[-1]['id'] = response.json()['id']
        route.abort('failed')

    page.route('**/api/properties/*/tasks', fail)
    return captured


def pending(dialog):
    expect(dialog.get_by_role('heading', name='请求结果待核对', exact=True)).to_be_visible()
    expect(dialog.get_by_role('button', name='按原请求安全重试', exact=True)).to_be_enabled()
    expect(dialog.get_by_role('alert')).to_be_visible()


def age_draft(page):
    page.evaluate("""() => new Promise((resolve,reject) => {
      const r=indexedDB.open('hotel-ops-task-drafts',1);r.onsuccess=()=>{
        const db=r.result;const tx=db.transaction('tasks','readwrite');const store=tx.objectStore('tasks');
        const q=store.openCursor();q.onsuccess=()=>{const c=q.result;if(c){c.update({...c.value,updatedAt:Date.now()-25*3600000});c.continue()}};
        tx.oncomplete=()=>{db.close();resolve()};tx.onerror=()=>reject(tx.error);
      };r.onerror=()=>reject(r.error);
    })""")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=True)
    admin = browser.new_context()
    api_login(admin, 'manager', CONFIG['developmentPassword'])
    assert api(admin, '/auth/me')['development'], 'This acceptance script requires DEVELOPMENT samples'
    initial = next(s['id'] for s in api(admin, '/auth/me')['properties'] if s['code'] == 'DEMO-01')
    stores, rooms = [], []
    for suffix in ('A', 'B'):
        store = api(admin, f'/properties/{initial}/administration/stores', {
            'code': 'ZZ-DRAFT-' + STAMP + '-' + suffix, 'name': SAMPLE + ' ' + suffix + '店', 'roomCount': 2,
            'note': '仅用于本机弱网与草稿隔离验收，不复制任何真实数据'})['id']
        stores.append(store)
        rooms.append(api(admin, f'/properties/{store}/catalog/locations', {'name': '草稿验收房间', 'kind': 'ROOM'})['id'])
    STORE_A, STORE_B = stores
    ROOM_A, ROOM_B = rooms
    worker_id = api(admin, f'/properties/{STORE_A}/administration/users', {
        'username': USERNAME, 'displayName': SAMPLE + ' 员工', 'temporaryPassword': TEMP,
        'role': 'STAFF', 'validUntil': None, 'note': '本轮验收专用账号'})['id']
    api(admin, f'/properties/{STORE_B}/administration/members/{worker_id}', {
        'version': None, 'role': 'STAFF', 'enabled': True, 'validUntil': None, 'note': '验证草稿按门店隔离'})
    provision = browser.new_context()
    api_login(provision, USERNAME, TEMP)
    api(provision, '/auth/password', {'currentPassword': TEMP, 'newPassword': PERSONAL})
    provision.close()

    # Ordinary typing must keep focus, including spaces (previously closed the modal).
    context, page = worker(browser, mobile=True)
    dialog = form(page, '')
    title = SAMPLE + ' keyboard typing'
    field = dialog.get_by_label('问题标题', exact=True)
    field.press_sequentially(title, delay=35)
    expect(field).to_have_value(title)
    expect(field).to_be_focused()
    saved(dialog)
    checks.append('Mobile keyboard typing retains focus and autosaves without closing the dialog')

    # Only an already opened page is supported offline; a cold offline app launch is not claimed.
    context.set_offline(True)
    dialog.get_by_label('具体情况', exact=True).fill('离线内容保存在此浏览器，不会被计入正式工单。')
    dialog.get_by_role('button', name='保存本机草稿', exact=True).click()
    saved(dialog)
    expect(dialog.get_by_role('button', name='创建报事', exact=True)).to_be_disabled()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    dialog.screenshot(path=str(OUT / '16-draft-offline-mobile.png'))
    dialog.get_by_role('button', name='关闭', exact=True).click()
    page.get_by_role('button', name='继续本机草稿', exact=True).click()
    dialog = page.get_by_role('dialog')
    expect(dialog.get_by_label('问题标题', exact=True)).to_have_value(title)
    dialog.get_by_role('button', name='关闭', exact=True).click()
    context.set_offline(False)
    page.reload();page.wait_for_load_state('networkidle')
    page.get_by_role('button', name='继续本机草稿', exact=True).click()
    dialog = page.get_by_role('dialog')
    expect(dialog.get_by_label('问题标题', exact=True)).to_have_value(title)
    expect(dialog.get_by_label('具体情况', exact=True)).to_have_value('离线内容保存在此浏览器，不会被计入正式工单。')
    assert not tasks(context, title)
    checks.append('Offline save survives online reload and does not create a task before confirmation')
    context.close()

    # A failing permission check must not discard text entered just before submit/close.
    context, page = worker(browser)
    title = SAMPLE + ' close during validation'
    dialog = form(page, title)
    page.evaluate("""() => {
      window.__draftFetch=window.fetch;window.__heldDraftChecks=[];
      window.fetch=(input,init)=>String(input)==='/api/auth/me'
        ?new Promise((resolve,reject)=>window.__heldDraftChecks.push(()=>window.__draftFetch(input,init).then(resolve,reject)))
        :window.__draftFetch(input,init);
    }""")
    dialog.get_by_role('button', name='创建报事', exact=True).click()
    saved(dialog)
    page.wait_for_function('window.__heldDraftChecks.length > 0')
    dialog.get_by_role('button', name='关闭', exact=True).click()
    expect(dialog).not_to_be_visible()
    page.evaluate('() => {window.fetch=window.__draftFetch;window.__heldDraftChecks.forEach(release=>release())}')
    page.wait_for_load_state('networkidle')
    page.reload();page.wait_for_load_state('networkidle')
    page.get_by_role('button', name='继续本机草稿', exact=True).click()
    expect(page.get_by_role('dialog').get_by_label('问题标题', exact=True)).to_have_value(title)
    assert not tasks(context, title)
    checks.append('Closing during stalled pre-submit validation saves the latest text and prevents later submission')
    context.close()

    context, page = worker(browser, mobile=True)
    title = SAMPLE + ' committed but response lost'
    dialog = form(page, title)
    dialog.get_by_label('类别', exact=True).select_option('SAFETY')
    captured = lose_response(page, commit=True)
    dialog.get_by_role('button', name='创建报事', exact=True).click();pending(dialog)
    original = current_draft(page)
    assert original['pending']['key'] == captured[0]['key']
    assert len(tasks(context, title)) == 1
    page.unroute('**/api/properties/*/tasks')
    page.reload();page.wait_for_load_state('networkidle')
    page.get_by_role('button', name='核对报事请求', exact=True).click()
    dialog = page.get_by_role('dialog')
    expect(dialog.get_by_role('heading', name='服务器已保存报事', exact=True)).to_be_visible()
    assert current_draft(page)['taskId'] == captured[0]['id']
    assert len([f for f in api(admin, f'/properties/{STORE_A}/findings') if f['task_id'] == captured[0]['id']]) == 1
    dialog.screenshot(path=str(OUT / '17-draft-reconciled-mobile.png'))
    dialog.get_by_role('button', name='查看已提交任务', exact=True).click()
    expect(page.get_by_role('dialog').get_by_role('heading', name=title, exact=True)).to_be_visible()
    assert drafts(page) == []
    checks.append('Lost response after real commit reconciles after refresh to exactly one task and safety finding')
    context.close()

    context, page = worker(browser)
    title = SAMPLE + ' original retry'
    dialog = form(page, title)
    captured = lose_response(page)
    dialog.get_by_role('button', name='创建报事', exact=True).click();pending(dialog)
    frozen = current_draft(page)
    assert not tasks(context, title)
    expect(dialog.get_by_label('问题标题', exact=True)).to_be_disabled()
    page.unroute('**/api/properties/*/tasks')
    page.reload();page.wait_for_load_state('networkidle')
    page.get_by_role('button', name='核对报事请求', exact=True).click()
    dialog = page.get_by_role('dialog')
    expect(dialog.get_by_text('暂未查到已保存结果', exact=False)).to_be_visible()
    assert current_draft(page)['pending'] == frozen['pending']
    with page.expect_request(lambda r: r.method == 'POST' and r.url.endswith('/tasks')) as request:
        dialog.get_by_role('button', name='按原请求安全重试', exact=True).click()
    assert request.value.headers['idempotency-key'] == captured[0]['key']
    assert request.value.post_data_json == captured[0]['payload']
    expect(dialog.get_by_role('heading', name='服务器已保存报事', exact=True)).to_be_visible()
    assert len(tasks(context, title)) == 1
    dialog.get_by_role('button', name='完成核对', exact=True).click()
    checks.append('Never-delivered request remains pending after refresh and retries identical content and key once')
    context.close()

    context, page = worker(browser)
    title = SAMPLE + ' cancel before delivery'
    dialog = form(page, title)
    captured = lose_response(page)
    dialog.get_by_role('button', name='创建报事', exact=True).click();pending(dialog)
    page.unroute('**/api/properties/*/tasks')
    dialog.get_by_role('button', name='停止原请求并重新编辑', exact=True).click()
    expect(dialog.get_by_label('问题标题', exact=True)).to_be_enabled()
    assert current_draft(page)['pending'] is None
    result = api(context, f'/properties/{STORE_A}/tasks', captured[0]['payload'], expected=409,
                 headers={'Idempotency-Key': captured[0]['key'], 'X-Expected-Actor': worker_id})
    assert result['code'] == 'COMMAND_CANCELLED'
    assert not tasks(context, title)
    dialog.get_by_label('问题标题', exact=True).fill(title + ' revised')
    dialog.get_by_role('button', name='创建报事', exact=True).click()
    expect(dialog).not_to_be_visible()
    assert len(tasks(context, title + ' revised')) == 1
    checks.append('Stopping an uncommitted request rejects late delivery and permits a new edited request')
    context.close()

    context, page = worker(browser)
    title = SAMPLE + ' late stop after commit'
    dialog = form(page, title)
    captured = lose_response(page, commit=True)
    dialog.get_by_role('button', name='创建报事', exact=True).click();pending(dialog)
    page.unroute('**/api/properties/*/tasks')
    dialog.get_by_role('button', name='停止原请求并重新编辑', exact=True).click()
    expect(dialog.get_by_role('heading', name='服务器已保存报事', exact=True)).to_be_visible()
    assert tasks(context, title)[0]['status'] == 'OPEN'
    checks.append('Stopping after server commit returns the existing task without cancelling it')
    context.close()

    context, page = worker(browser)
    title = SAMPLE + ' multiple tabs'
    dialog = form(page, title);saved(dialog)
    other = page_in(context)
    other.get_by_label('当前门店', exact=True).select_option(STORE_A)
    other.get_by_role('button', name='继续本机草稿', exact=True).click()
    second = other.get_by_role('dialog')
    expect(second.get_by_label('问题标题', exact=True)).to_have_value(title)
    dialog.get_by_label('问题标题', exact=True).fill(title + ' updated');saved(dialog)
    expect(second.get_by_role('button', name='重新读取本机草稿', exact=True)).to_be_visible()
    expect(second.get_by_label('问题标题', exact=True)).to_be_disabled()
    second.get_by_role('button', name='重新读取本机草稿', exact=True).click()
    expect(second.get_by_label('问题标题', exact=True)).to_have_value(title + ' updated')
    checks.append('Other-tab edits lock stale forms and recover the latest revision without overwriting it')
    context.close()

    context, page = worker(browser)
    title = SAMPLE + ' store isolation'
    dialog = form(page, title);saved(dialog)
    dialog.get_by_role('button', name='关闭', exact=True).click()
    page.get_by_label('当前门店', exact=True).select_option(STORE_B)
    expect(page.get_by_role('button', name='继续本机草稿', exact=True)).not_to_be_visible()
    dialog = form(page, title + ' B', ROOM_B);saved(dialog)
    dialog.get_by_role('button', name='关闭', exact=True).click()
    page.get_by_label('当前门店', exact=True).select_option(STORE_A)
    page.get_by_role('button', name='继续本机草稿', exact=True).click()
    expect(page.get_by_role('dialog').get_by_label('问题标题', exact=True)).to_have_value(title)
    assert len(drafts(page)) == 2
    checks.append('Draft content is isolated by store within one employee account')
    context.close()

    context, page = worker(browser)
    dialog = form(page, SAMPLE + ' expired editing');saved(dialog)
    age_draft(page)
    page.reload();page.wait_for_load_state('networkidle')
    expect(page.get_by_role('button', name='继续本机草稿', exact=True)).not_to_be_visible()
    assert drafts(page) == []
    checks.append('Editing drafts older than 24 hours are removed from local storage')
    context.close()

    context, page = worker(browser)
    dialog = form(page, SAMPLE + ' expired pending')
    captured = lose_response(page)
    dialog.get_by_role('button', name='创建报事', exact=True).click();pending(dialog)
    page.unroute('**/api/properties/*/tasks')
    age_draft(page)
    page.reload();page.wait_for_load_state('networkidle')
    page.get_by_role('button', name='核对报事请求', exact=True).click()
    dialog = page.get_by_role('dialog')
    expect(dialog.get_by_role('button', name='按原请求安全重试', exact=True)).to_be_disabled()
    expired = current_draft(page)
    assert expired['fields'] is None and expired['pending']['payload'] is None
    assert expired['pending']['key'] == captured[0]['key']
    dialog.get_by_role('button', name='停止原请求并重新编辑', exact=True).click()
    expect(dialog.get_by_label('问题标题', exact=True)).to_be_enabled()
    expect(dialog.get_by_label('问题标题', exact=True)).to_have_value('')
    checks.append('Expired pending drafts scrub content but retain the receipt key for safe resolution')
    context.close()

    context, page = worker(browser, mobile=True)
    dialog = form(page, SAMPLE + ' logout pending')
    captured = lose_response(page)
    dialog.get_by_role('button', name='创建报事', exact=True).click();pending(dialog)
    page.unroute('**/api/properties/*/tasks')
    dialog.get_by_role('button', name='关闭', exact=True).click()
    page.get_by_role('button', name='退出当前账号', exact=True).click()
    expect(page.get_by_role('button', name='登录工作台', exact=True)).to_be_visible()
    row = current_draft(page)
    assert row['fields'] is None and row['pending']['payload'] is None
    page.get_by_label('账号', exact=True).fill('manager')
    page.get_by_label('密码', exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button', name='登录工作台', exact=True).click()
    expect(page.get_by_text('开发样例环境', exact=True)).to_be_visible()
    page.get_by_label('当前门店', exact=True).select_option(STORE_A)
    expect(page.get_by_role('button', name='核对报事请求', exact=True)).not_to_be_visible()
    dialog = form(page, SAMPLE + ' other account')
    assert current_draft(page)['pending']['key'] == captured[0]['key']
    expect(dialog.get_by_role('heading', name='请求结果待核对', exact=True)).not_to_be_visible()
    checks.append('Logout scrubs pending content and another account cannot view or submit the previous draft')
    context.close()

    context, page = worker(browser)
    dialog = form(page, SAMPLE + ' account changed')
    saved(dialog)
    api_login(context, 'manager', CONFIG['developmentPassword'])
    dialog.get_by_role('button', name='创建报事', exact=True).click()
    expect(page.get_by_role('button', name='登录工作台', exact=True)).to_be_visible()
    assert not tasks(admin, SAMPLE + ' account changed')
    assert drafts(page) == []
    checks.append('A session switched to a different account cannot submit the old employee draft')
    context.close()

    context = browser.new_context()
    context.add_init_script("indexedDB.open=()=>{throw new Error('验收注入：本机存储不可用')}")
    api_login(context, USERNAME, PERSONAL)
    page = page_in(context)
    page.get_by_label('当前门店', exact=True).select_option(STORE_A)
    title = SAMPLE + ' unavailable storage'
    dialog = form(page, title)
    dialog.get_by_role('button', name='创建报事', exact=True).click()
    expect(dialog.get_by_role('alert')).to_contain_text('本机存储不可用')
    assert not tasks(context, title)
    checks.append('Unavailable local storage blocks submission with an explicit error and no server task')
    context.close()

    # Revocation uses only this script's disposable membership; the second store remains valid.
    context, page = worker(browser)
    dialog = form(page, SAMPLE + ' revoked pending')
    captured = lose_response(page)
    dialog.get_by_role('button', name='创建报事', exact=True).click();pending(dialog)
    page.unroute('**/api/properties/*/tasks')
    api(admin, f'/properties/{STORE_A}/administration/members/{worker_id}', {
        'version': 0, 'role': 'STAFF', 'enabled': False, 'validUntil': None, 'note': '验证撤权清理本机草稿'})
    dialog.get_by_role('button', name='按原请求安全重试', exact=True).click()
    expect(page.get_by_label('当前门店', exact=True)).to_have_value(STORE_B)
    # Storage settles after the permissions refresh.
    page.wait_for_function("""() => new Promise(resolve => {
      const r=indexedDB.open('hotel-ops-task-drafts',1);r.onsuccess=()=>{
        const q=r.result.transaction('tasks').objectStore('tasks').getAll();
        q.onsuccess=()=>{resolve(q.result.every(d=>d.fields===null&&d.pending?.payload===null));r.result.close()};
      };
    })""")
    assert current_draft(page)['pending']['key'] == captured[0]['key']
    assert not tasks(admin, SAMPLE + ' revoked pending')
    checks.append('Live revocation prevents retry, scrubs local content and preserves the unrelated store')
    context.close()

    account = next(m for m in api(admin, f'/properties/{STORE_A}/administration')['members'] if m['id'] == worker_id)
    api(admin, f'/properties/{STORE_A}/administration/users/{worker_id}/state', {
        'version': account['account_version'], 'enabled': False, 'note': '弱网验收结束，停用本轮专用账号'})

    assert not errors, errors
    result = {'passed': len(checks), 'checks': checks, 'pageErrors': errors, 'sample': SAMPLE,
              'scope': 'Local development Web only; no WeChat mini-program or external delivery'}
    (OUT / 'drafts-result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    admin.close()
    browser.close()
