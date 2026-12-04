"""Synthetic single-count return correction acceptance; --pilot is labelled loopback HTTPS only."""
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
    section = dialog.locator('article.supply-receipt').filter(has_text='单端实盘水 ' + suffix).get_by_role('region', name='原退库受控入账', exact=True)
    expect(section).to_be_visible()
    return dialog, section

def preview(section):
    section.get_by_role('button', name='预览原退库入账影响', exact=True).click()
    section.get_by_role('button', name='核对单端实盘补差', exact=True).click()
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
        'code': '00-SINGLE-RETURN-' + suffix, 'name': '单端实盘关联合成验收 ' + suffix, 'roomCount': 1, 'note': '非真实酒店业务'})['id']
    base = f'/properties/{store}'
    actors, grants = {}, []
    try:
        for label, role in [('clerk', 'STOREKEEPER'), ('verifier', 'MANAGER'), ('countReviewer', 'MANAGER'), ('approver', 'MANAGER')]:
            username = 'singlereturn.' + label.lower() + '.' + suffix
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
        item = post(manager, base + '/catalog/items', {'code': 'SINGLERETURN-' + suffix, 'name': '单端实盘水 ' + suffix, 'unit': '瓶', 'referencePrice': 2, 'minimumQuantity': 0})['id']
        def movement(kind, quantity, origin=None, destination=None, original_id=None):
            return post(manager, base + '/stock-movements', {'itemId': item, 'kind': kind, 'quantity': quantity, 'fromLocationId': origin, 'toLocationId': destination, 'sourceMovementId': original_id, 'note': '本机单端实盘合成验收'})['id']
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
        section.get_by_role('button', name='预览原退库入账影响', exact=True).click()
        expect(section).to_contain_text('本入口禁止直接调整')
        section.get_by_role('button', name='核对两端实盘关联', exact=True).click()
        expect(section).to_contain_text('尚未具备两端最新后续实盘')
        assert section.get_by_role('button', name='申请两端实盘关联核对', exact=True).count() == 0
        close(manager)
        checks.append('Legacy direct and two-sided modes remain blocked for a single approved endpoint count')
        dialog, section = open_case(manager)
        form = preview(section)
        expect(form).to_contain_text(debit)
        expect(form).to_contain_text('该端库存量和版本不变')
        expect(form).to_contain_text('未实盘，增加 1 瓶')
        def fill(form):
            form.get_by_label('原退库入账处理原因', exact=True).fill('逐端核对：实盘端保留，只对未实盘端补差，不是新实物调拨')
            form.get_by_label('酒店主账处理或待处理凭单编号', exact=True).fill('LOCAL-SINGLE-COUNT-' + suffix)
        fill(form)
        form.get_by_role('button', name='申请单端实盘补差', exact=True).click()
        assert not form.get_by_role('checkbox').evaluate('(el)=>el.checkValidity()')
        assert get(manager, base + '/material-return-postings?caseId=' + case)['total'] == 0
        before = balances()
        form.get_by_role('checkbox').check()
        form.get_by_role('button', name='申请单端实盘补差', exact=True).click()
        expect(section).to_contain_text('待独立批准入账')
        stale = get(manager, base + '/material-return-postings?caseId=' + case)['records'][0]['id']
        assert balances() == before
        assert section.get_by_role('button', name='独立批准原退库入账', exact=True).count() == 0
        post(count_reviewer, base + f'/material-return-postings/{stale}/approve', {'version': 0, 'note': '原实盘参与人不能自审补差', 'confirmedOriginalPath': True}, 409, count_reviewer_id)
        close(manager)
        checks.append('Single endpoint evidence, exact affected side and explicit acknowledgement are required; count participant cannot approve')
        old_debit = debit
        debit = count(source, 6)
        dialog, section = open_case(approver)
        approver.once('dialog', lambda d: d.accept('最新实盘已变化，不沿用旧申请'))
        section.get_by_role('button', name='独立批准原退库入账', exact=True).click()
        expect(section.get_by_role('alert')).to_contain_text('已变化')
        approver.once('dialog', lambda d: d.accept('保留旧凭单，退回重新核对'))
        section.get_by_role('button', name='退回原退库入账', exact=True).click()
        expect(section).to_contain_text('已退回入账')
        close(approver)
        dialog, section = open_case(manager)
        form = preview(section)
        expect(form).to_contain_text(debit)
        fill(form)
        form.get_by_role('checkbox').check()
        form.get_by_role('button', name='申请单端实盘补差', exact=True).click()
        expect(section).to_contain_text('待独立批准入账')
        posting = next(row['id'] for row in get(manager, base + '/material-return-postings?caseId=' + case)['records'] if row['status'] == 'REVIEW')
        close(manager)
        checks.append('New zero-difference count invalidates pending snapshot and resubmission retains the rejected original evidence')
        before = balances()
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
        approver.once('dialog', lambda d: d.accept('只增加未实盘发出端一瓶，实盘接收端不变'))
        with approver.expect_event('requestfailed', predicate=lambda req: req.url == route and req.method == 'POST'):
            section.get_by_role('button', name='独立批准原退库入账', exact=True).click()
        expect(section.get_by_role('alert')).to_be_visible()
        approver.unroute(route)
        section.get_by_role('button', name='刷新原退库入账记录', exact=True).click()
        expect(section).to_contain_text('已完成单端补差 · 已实盘端未变')
        close(approver)
        approver.reload()
        approver.wait_for_load_state('networkidle')
        dialog, section = open_case(approver)
        expect(section).to_contain_text('已完成单端补差 · 已实盘端未变')
        after = balances()
        assert next(row for row in after if row['location_id'] == source) == next(row for row in before if row['location_id'] == source)
        assert next(row['quantity'] for row in after if row['location_id'] == target) == 4
        movements = get(manager, base + '/stock-movements')
        correction = [row for row in movements if row['item_id'] == item and row['kind'] == 'RETURN_REVERSAL_SINGLE']
        assert len(correction) == 1 and correction[0]['from_location_id'] is None and correction[0]['to_location_id'] == target
        checks.append('Lost approval response refreshes to one single-endpoint adjustment while counted balance and version remain unchanged')
        receipt = approver.request.get(BASE + '/api' + base + f'/material-return-postings/{posting}/commands/approve/{lost_key[0]}', headers={'X-Expected-Actor': approver_id})
        assert receipt.status == 200 and 'no-store' in receipt.headers['cache-control']
        assert receipt.json()['result']['movementId'] == correction[0]['id']
        rows = get(manager, base + '/material-return-postings?caseId=' + case)['records']
        posted = next(row for row in rows if row['id'] == posting)
        rejected = next(row for row in rows if row['id'] == stale)
        assert posted['source']['singleCount']['id'] == debit and rejected['source']['singleCount']['id'] == old_debit
        checks.append('Original private noncached receipt matches the one correction; posted and rejected snapshots retain distinct count evidence')
        approver.set_viewport_size({'width': 390, 'height': 844})
        section.get_by_text('已完成单端补差 · 已实盘端未变', exact=True).scroll_into_view_if_needed()
        dialog.screenshot(path=str(OUT / ('220-pilot-single-return.png' if pilot else '219-single-return.png')))
        assert approver.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        close(approver)
        source_row = next(row for row in get(manager, base + '/stock-return-sources') if row['id'] == transfer)
        assert source_row['returned_quantity'] == 1 and source_row['recorded_returned_quantity'] == 2
        movement('RETURN', 4, target, source, transfer)
        post(manager, base + '/stock-movements', {'itemId': item, 'kind': 'RETURN', 'quantity': 1, 'fromLocationId': target, 'toLocationId': source, 'sourceMovementId': transfer, 'note': '不能超退'}, 409)
        checks.append('Effective capacity reopens once for real returns without permitting over-return; mobile history fits 390px')
        first_item = item
        objects = {'store': store, 'item': item, 'source': source, 'target': target, 'transfer': transfer, 'returned': returned,
            'case': case, 'posting': posting, 'stalePosting': stale, 'oldCount': old_debit, 'count': debit,
            'sourceSha256': posted['source_sha256'], 'expectedBalance': [10, 0]}
        item = post(manager, base + '/catalog/items', {'code': 'SINGLE-CREDIT-' + suffix, 'name': '单端实盘水另一方向 ' + suffix, 'unit': '瓶', 'referencePrice': 2, 'minimumQuantity': 0})['id']
        movement('RECEIPT', 10, destination=source)
        transfer = movement('TRANSFER', 5, source, target)
        returned = movement('RETURN', 2, target, source, transfer)
        fact_source = get(clerk, endpoint + '/source/RETURN_FACT/' + returned)
        case2 = post(clerk, endpoint, {'kind': 'RETURN_FACT', 'sourceId': returned, 'sourceSha256': fact_source['sourceSha256'], 'quantity': 1, 'actualAt': (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(), 'reason': '另一方向原退库多记合成事实', 'evidence': '合成原始凭单核对', 'confirmedShadowOnly': True})['id']
        post(verifier, endpoint + f'/{case2}/verify', {'version': 0, 'note': '独立核对原误记', 'mainLedgerReference': 'LOCAL-FACT-CREDIT-' + suffix})
        credit = count(target, 4)
        before2 = balances()
        preview2 = get(manager, base + '/material-return-postings/source/' + case2 + '?singleCount=true')
        assert preview2['source']['singleCountReady'] and preview2['source']['singleCountSide'] == 'CREDIT'
        posting2 = post(manager, base + '/material-return-postings', {'caseId': case2, 'sourceSha256': preview2['sourceSha256'], 'reason': '已实盘发出端不变，未实盘接收端减少一瓶', 'ledgerReference': 'LOCAL-CREDIT-' + suffix, 'confirmedInternalPosting': True, 'confirmedCountsRebased': True, 'singleCountId': credit, 'singleCountSide': 'CREDIT'}, actor=me['id'])['id']
        post(approver, base + f'/material-return-postings/{posting2}/approve', {'version': 0, 'note': '核对单端实盘与原路径，只减少未实盘端', 'confirmedOriginalPath': True}, actor=approver_id)
        after2 = balances()
        assert next(row for row in after2 if row['location_id'] == target) == next(row for row in before2 if row['location_id'] == target)
        assert next(row['quantity'] for row in after2 if row['location_id'] == source) == 6
        assert not [row for row in get(manager, base + '/stock-movements') if row['item_id'] in (first_item, item) and row['kind'] in ('CONSUME', 'COUNTED_CONSUME')]
        objects['opposite'] = {'item': item, 'case': case2, 'posting': posting2, 'count': credit, 'returned': returned, 'expectedBalance': [6, 4]}
        checks.append('Opposite counted endpoint preserves its balance and version while only the uncounted receiving endpoint is debited, with no consumption')
        assert not errors, errors
        checks.append('Both correction directions complete without browser page errors')
        (ROOT / ('.local/pilot/single-return-objects.json' if pilot else '.local/single-return-objects.json')).write_text(json.dumps(objects), encoding='utf-8')
    finally:
        for uid, role in reversed(grants):
            member = next(row for row in get(manager, base + '/administration')['members'] if row['id'] == uid)
            if member['enabled']:
                post(manager, base + f'/administration/members/{uid}', {'version': member['version'], 'role': role, 'enabled': False, 'note': '单端实盘合成验收结束，撤销专用岗位'})
    (OUT / ('pilot-single-return-result.json' if pilot else 'single-return-result.json')).write_text(json.dumps({
        'passed': len(checks), 'checks': checks, 'pageErrors': errors, 'scope': 'labelled loopback HTTPS' if pilot else 'synthetic development'}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': len(checks), 'pageErrors': errors}, ensure_ascii=False))
    browser.close()
