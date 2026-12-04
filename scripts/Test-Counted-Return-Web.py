"""Synthetic two-sided physical count acceptance; --pilot is labelled loopback HTTPS only."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

parser = argparse.ArgumentParser()
parser.add_argument('--pilot', action='store_true')
pilot = parser.parse_args().pilot
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/playwright'
OUT.mkdir(parents=True, exist_ok=True)
config = json.loads((ROOT / ('.local/pilot/configuration.json' if pilot else '.local/development-accounts.json')).read_text(encoding='utf-8-sig'))
if pilot:
    assert config['tenantName'] == '首店试点组织（待实施核对）' and config['storeName'] == '首店试点门店（空白）'
BASE = f"https://localhost:{config['httpsPort']}" if pilot else 'http://127.0.0.1:5173'
suffix = uuid4().hex[:8]
checks, errors = [], []

def get(page, path):
    response = page.request.get(BASE + '/api' + path)
    assert response.status == 200, f'{path}: HTTP {response.status}'
    return response.json()

def post(page, path, body, status=200, actor=None):
    csrf = get(page, '/auth/csrf')
    response = page.request.post(BASE + '/api' + path, data=body, headers={
        csrf['header']: csrf['token'], 'Idempotency-Key': str(uuid4()),
        **({'X-Expected-Actor': actor} if actor else {})})
    assert response.status == status, f'{path}: HTTP {response.status} {response.text()[:150]}'
    return response.json()

def login(browser, username, password):
    context = browser.new_context(ignore_https_errors=pilot, viewport={'width': 1440, 'height': 1000})
    page = context.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    csrf = get(page, '/auth/csrf')
    response = page.request.post(BASE + '/api/auth/login', form={'username': username, 'password': password}, headers={csrf['header']: csrf['token']})
    assert response.status == 200, f'Login HTTP {response.status}'
    page.goto(BASE)
    page.wait_for_load_state('networkidle')
    return page

def open_case(page):
    page.locator('nav').get_by_role('button', name='耗材与库存', exact=True).click()
    page.get_by_role('button', name='原退库事实纠错（影子记录）', exact=True).click()
    dialog = page.get_by_role('dialog', name='退库纠错与漏记补录 · 影子记录', exact=True)
    section = dialog.locator('article.supply-receipt').filter(has_text='两端实盘水 ' + suffix).get_by_role('region', name='原退库受控入账', exact=True)
    expect(section).to_be_visible()
    return dialog, section

def preview(section):
    section.get_by_role('button', name='预览原退库入账影响', exact=True).click()
    section.get_by_role('button', name='核对两端实盘关联', exact=True).click()
    return section.locator('.return-posting-form')

def close(page):
    page.get_by_role('dialog').last.get_by_role('button', name='关闭', exact=True).click()

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    manager = login(browser, config['administrator'] if pilot else 'manager', config['administratorPassword'] if pilot else config['developmentPassword'])
    me = get(manager, '/auth/me')
    assert me['development'] is not pilot
    original = next(row['id'] for row in me['properties'] if row['code'] == ('PILOT-01' if pilot else 'DEMO-01'))
    store = original if pilot else post(manager, f'/properties/{original}/administration/stores', {
        'code': '00-COUNT-RETURN-' + suffix, 'name': '两端实盘关联合成验收 ' + suffix, 'roomCount': 1, 'note': '非真实酒店业务'})['id']
    base = f'/properties/{store}'
    actors, grants = {}, []
    try:
        for label, role in [('clerk', 'STOREKEEPER'), ('verifier', 'MANAGER'), ('countReviewer', 'MANAGER'), ('approver', 'MANAGER')]:
            username = 'countreturn.' + label.lower() + '.' + suffix
            temporary, password = 'Initial_' + uuid4().hex, 'Changed_' + uuid4().hex
            uid = post(manager, base + '/administration/users', {'username': username, 'displayName': label + '合成实盘岗位 ' + suffix, 'temporaryPassword': temporary, 'role': role, 'note': '仅本轮合成验收，结束后撤销岗位'})['id']
            grants.append((uid, role))
            page = login(browser, username, temporary)
            post(page, '/auth/password', {'currentPassword': temporary, 'newPassword': password})
            page.context.close()
            actors[label] = (login(browser, username, password), uid)
        clerk, clerk_id = actors['clerk']
        verifier, verifier_id = actors['verifier']
        count_reviewer, count_reviewer_id = actors['countReviewer']
        approver, approver_id = actors['approver']
        for page in [manager, clerk, verifier, count_reviewer, approver]:
            page.get_by_role('button', name='刷新数据', exact=True).click()
            page.get_by_label('当前门店', exact=True).select_option(store)
        source = post(manager, base + '/catalog/locations', {'name': '实盘原接收仓 ' + suffix, 'kind': 'STORE'})['id']
        target = post(manager, base + '/catalog/locations', {'name': '实盘原发出车 ' + suffix, 'kind': 'STORE'})['id']
        item = post(manager, base + '/catalog/items', {'code': 'COUNTRETURN-' + suffix, 'name': '两端实盘水 ' + suffix, 'unit': '瓶', 'referencePrice': 2, 'minimumQuantity': 0})['id']
        def movement(kind, quantity, origin=None, destination=None, original_id=None):
            return post(manager, base + '/stock-movements', {'itemId': item, 'kind': kind, 'quantity': quantity, 'fromLocationId': origin, 'toLocationId': destination, 'sourceMovementId': original_id, 'note': '本机两端实盘合成验收'})['id']
        def count(location, amount):
            cid = post(clerk, base + '/stock-counts', {'itemId': item, 'locationId': location})['id']
            post(clerk, base + f'/stock-counts/{cid}/submit', {'version': 0, 'countedQuantity': amount, 'note': '本机合成逐端清点，不代表酒店签认'})
            post(count_reviewer, base + f'/stock-counts/{cid}/approve', {'version': 1, 'note': '独立核对本端清点与账面差异'})
            return cid
        def balances():
            return [row for row in get(manager, base + '/stock')['balances'] if row['item_id'] == item]
        movement('RECEIPT', 10, destination=source)
        transfer = movement('TRANSFER', 5, source, target)
        returned = movement('RETURN', 2, target, source, transfer)
        endpoint = base + '/material-correction-cases'
        fact_source = get(clerk, endpoint + '/source/RETURN_FACT/' + returned)
        case = post(clerk, endpoint, {'kind': 'RETURN_FACT', 'sourceId': returned, 'sourceSha256': fact_source['sourceSha256'], 'quantity': 1, 'actualAt': (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(), 'reason': '原退库多记一瓶的合成事实', 'evidence': '原领物与退库凭单合成核对', 'confirmedShadowOnly': True})['id']
        post(verifier, endpoint + f'/{case}/verify', {'version': 0, 'note': '独立核对原误记，实盘处理另行留痕', 'mainLedgerReference': 'LOCAL-FACT-' + suffix})
        debit = count(source, 6)
        dialog, section = open_case(manager)
        form = preview(section)
        expect(form).to_contain_text('尚未具备两端最新后续实盘')
        assert form.get_by_role('button', name='申请两端实盘关联核对', exact=True).count() == 0
        close(manager)
        checks.append('One-sided physical count blocks direct correction and cannot enable two-sided linkage')

        credit = count(target, 4)
        dialog, section = open_case(manager)
        form = preview(section)
        expect(form).to_contain_text(debit)
        expect(form).to_contain_text(credit)
        expect(form).to_contain_text('不增减库存')
        def fill_request(form):
            form.get_by_label('原退库入账处理原因', exact=True).fill('逐端核对实盘凭单，余额已重定；仅纠正原有效退库，不再次调账')
            form.get_by_label('酒店主账处理或待处理凭单编号', exact=True).fill('LOCAL-COUNT-LINK-' + suffix)
        fill_request(form)
        form.get_by_role('button', name='申请两端实盘关联核对', exact=True).click()
        assert not form.get_by_role('checkbox').evaluate('(el)=>el.checkValidity()')
        assert get(manager, base + '/material-return-postings?caseId=' + case)['total'] == 0
        checks.append('Both endpoint count evidence and explicit no-stock-adjustment confirmation are shown and required')
        before = balances()
        form.get_by_role('checkbox').check()
        form.get_by_role('button', name='申请两端实盘关联核对', exact=True).click()
        expect(section).to_contain_text('待独立批准入账')
        stale = get(manager, base + '/material-return-postings?caseId=' + case)['records'][0]['id']
        assert balances() == before
        assert section.get_by_role('button', name='独立批准原退库入账', exact=True).count() == 0
        post(count_reviewer, base + f'/material-return-postings/{stale}/approve', {'version': 0, 'note': '原实盘批准人不得自审关联纠错', 'confirmedOriginalPath': True}, 409, count_reviewer_id)
        close(manager)
        checks.append('Request changes no balances and original count approver cannot decide the linked correction')

        old_debit = debit
        debit = count(source, 6)  # Zero difference still establishes a newer baseline.
        dialog, section = open_case(approver)
        approver.once('dialog', lambda d: d.accept('原快照不得沿用更新后的实盘'))
        section.get_by_role('button', name='独立批准原退库入账', exact=True).click()
        expect(section.get_by_role('alert')).to_contain_text('已变化')
        approver.once('dialog', lambda d: d.accept('新实盘已产生，退回原申请并保留原依据'))
        section.get_by_role('button', name='退回原退库入账', exact=True).click()
        expect(section).to_contain_text('已退回入账')
        close(approver)
        dialog, section = open_case(manager)
        form = preview(section)
        expect(form).to_contain_text(debit)
        fill_request(form)
        form.get_by_role('checkbox').check()
        form.get_by_role('button', name='申请两端实盘关联核对', exact=True).click()
        expect(section).to_contain_text('待独立批准入账')
        posting = next(row['id'] for row in get(manager, base + '/material-return-postings?caseId=' + case)['records'] if row['status'] == 'REVIEW')
        close(manager)
        checks.append('New zero-difference count invalidates the pending snapshot; rejection retains old evidence before resubmission')

        dialog, section = open_case(approver)
        route = BASE + '/api' + base + f'/material-return-postings/{posting}/approve'
        lost_key = []
        def lose_response(request):
            if request.request.method == 'POST':
                lost_key.append(request.request.headers['idempotency-key'])
                request.fetch()
                request.abort('failed')
            else:
                request.continue_()
        approver.route(route, lose_response)
        approver.once('dialog', lambda d: d.accept('独立核对两端实盘，确认仅纠正有效量、不重复调库存'))
        with approver.expect_event('requestfailed', predicate=lambda req: req.url == route and req.method == 'POST'):
            section.get_by_role('button', name='独立批准原退库入账', exact=True).click()
        expect(section.get_by_role('alert')).to_be_visible()
        approver.unroute(route)
        section.get_by_role('button', name='刷新原退库入账记录', exact=True).click()
        expect(section).to_contain_text('已关联两端实盘 · 未重复调库存')
        assert balances() == before
        movements = get(manager, base + '/stock-movements')
        assert not [row for row in movements if row['item_id'] == item and row['kind'] in ('RETURN_REVERSAL', 'CONSUME')]
        checks.append('Lost approval response refreshes to one posted linkage without changing stock versions or adding movements')
        receipt = approver.request.get(BASE + '/api' + base + f'/material-return-postings/{posting}/commands/approve/{lost_key[0]}', headers={'X-Expected-Actor': approver_id})
        assert receipt.status == 200 and 'no-store' in receipt.headers['cache-control']
        assert receipt.json()['result']['movementId'] == 'NONE'
        checks.append('Original actor can read the original no-movement result through a noncached command receipt')

        rows = get(manager, base + '/material-return-postings?caseId=' + case)['records']
        posted = next(row for row in rows if row['id'] == posting)
        rejected = next(row for row in rows if row['id'] == stale)
        assert posted['source']['debitCount']['id'] == debit and rejected['source']['debitCount']['id'] == old_debit
        approver.set_viewport_size({'width': 390, 'height': 844})
        section.get_by_text('已关联两端实盘 · 未重复调库存', exact=True).scroll_into_view_if_needed()
        dialog.screenshot(path=str(OUT / ('212-pilot-counted-return.png' if pilot else '211-counted-return.png')))
        assert approver.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        close(approver)
        source_row = next(row for row in get(manager, base + '/stock-return-sources') if row['id'] == transfer)
        assert source_row['returned_quantity'] == 1 and source_row['recorded_returned_quantity'] == 2
        movement('RETURN', 4, target, source, transfer)
        post(manager, base + '/stock-movements', {'itemId': item, 'kind': 'RETURN', 'quantity': 1, 'fromLocationId': target, 'toLocationId': source, 'sourceMovementId': transfer, 'note': '不能超退'}, 409)
        checks.append('Effective return capacity reopens for real stock return and still rejects exceeding the original transfer')
        assert not errors, errors
        checks.append('Rejected and posted count histories retain their own snapshots with no page errors or mobile overflow')
        (ROOT / ('.local/pilot/counted-return-objects.json' if pilot else '.local/counted-return-objects.json')).write_text(json.dumps({
            'store': store, 'item': item, 'source': source, 'target': target, 'transfer': transfer, 'returned': returned,
            'case': case, 'posting': posting, 'stalePosting': stale, 'oldDebit': old_debit, 'debit': debit, 'credit': credit,
            'sourceSha256': posted['source_sha256'], 'expectedBalance': [10, 0]}), encoding='utf-8')
    finally:
        for uid, role in reversed(grants):
            member = next(row for row in get(manager, base + '/administration')['members'] if row['id'] == uid)
            if member['enabled']:
                post(manager, base + f'/administration/members/{uid}', {'version': member['version'], 'role': role, 'enabled': False, 'note': '两端实盘合成验收结束，撤销专用岗位'})
    (OUT / ('pilot-counted-return-result.json' if pilot else 'counted-return-result.json')).write_text(json.dumps({
        'passed': len(checks), 'checks': checks, 'pageErrors': errors, 'scope': 'labelled loopback HTTPS' if pilot else 'synthetic development'}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': len(checks), 'pageErrors': errors}, ensure_ascii=False))
    browser.close()
