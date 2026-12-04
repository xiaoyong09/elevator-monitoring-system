"""Read retained labelled single-count return corrections after pilot backup/restart; no business writes."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
config = json.loads((ROOT / '.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
objects = json.loads((ROOT / '.local/pilot/single-return-objects.json').read_text(encoding='utf-8'))
assert config['tenantName'] == '首店试点组织（待实施核对）' and config['storeName'] == '首店试点门店（空白）'
base = f"https://localhost:{config['httpsPort']}/api"
prefix = f"/properties/{objects['store']}"
checks = []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(ignore_https_errors=True)
    def get(path):
        response = context.request.get(base + path)
        assert response.status == 200, f'{path}: HTTP {response.status}'
        return response.json()
    csrf = get('/auth/csrf')
    response = context.request.post(base + '/auth/login', form={'username': config['administrator'], 'password': config['administratorPassword']}, headers={csrf['header']: csrf['token']})
    assert response.status == 200, f'Login HTTP {response.status}'
    assert not get('/auth/me')['development']
    path = prefix + '/material-return-postings?caseId=' + objects['case']
    history = get(path)
    assert history['total'] == 2
    posted = next(row for row in history['records'] if row['id'] == objects['posting'])
    rejected = next(row for row in history['records'] if row['id'] == objects['stalePosting'])
    assert posted['status'] == 'POSTED' and posted['posting_mode'] == 'SINGLE_COUNT' and posted['single_count_side'] == 'DEBIT'
    assert posted['source_sha256'] == objects['sourceSha256'] and rejected['status'] == 'REJECTED'
    assert posted['source']['singleCount']['id'] == objects['count'] and rejected['source']['singleCount']['id'] == objects['oldCount']
    checks.append('Posted and rejected single-count corrections retain original snapshots and hashes')
    movements = get(prefix + '/stock-movements')
    original = next(row for row in movements if row['id'] == objects['returned'])
    assert original['kind'] == 'RETURN' and original['quantity'] == 2
    corrections = [row for row in movements if row['item_id'] == objects['item'] and row['kind'] == 'RETURN_REVERSAL_SINGLE']
    assert len(corrections) == 1 and corrections[0]['id'] == posted['movement_id'] and corrections[0]['from_location_id'] is None and corrections[0]['to_location_id'] == objects['target']
    transfer = next(row for row in get(prefix + '/stock-return-sources') if row['id'] == objects['transfer'])
    assert transfer['returned_quantity'] == transfer['quantity'] == 5 and transfer['recorded_returned_quantity'] == 6
    balances = get(prefix + '/stock')['balances']
    assert [next(row['quantity'] for row in balances if row['item_id'] == objects['item'] and row['location_id'] == objects[key]) for key in ('source', 'target')] == objects['expectedBalance']
    other = objects['opposite']
    other_posted = next(row for row in get(prefix + '/material-return-postings?caseId=' + other['case'])['records'] if row['id'] == other['posting'])
    assert other_posted['posting_mode'] == 'SINGLE_COUNT' and other_posted['single_count_side'] == 'CREDIT' and other_posted['source']['singleCount']['id'] == other['count']
    assert [next(row['quantity'] for row in balances if row['item_id'] == other['item'] and row['location_id'] == objects[key]) for key in ('source', 'target')] == other['expectedBalance']
    assert not [row for row in movements if row['item_id'] in (objects['item'], other['item']) and row['kind'] in ('CONSUME', 'COUNTED_CONSUME')]
    checks.append('Both correction directions, original return capacity and real return balances survive without duplicate corrections or consumption')
    members = {row['id']: row for row in get(prefix + '/administration')['members']}
    for row in (posted, rejected, other_posted):
        count = row['source']['singleCount']
        assert count['counterName'] and count['approverName'] and count['countNote'] and count['approvalNote']
        assert not members[count['counterId']]['enabled'] and not members[count['approvedBy']]['enabled']
    checks.append('Original count evidence survives while all dedicated count participants remain revoked')
    anonymous = browser.new_context(ignore_https_errors=True)
    assert anonymous.request.get(base + path).status == 401
    checks.append('Restarted correction history remains inaccessible to anonymous callers')
    output = ROOT / 'output/playwright/pilot-single-return-restart-result.json'
    output.write_text(json.dumps({'passed': len(checks), 'checks': checks, 'scope': 'labelled loopback restart, read-only'}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': len(checks), 'scope': 'pilot single return restart'}))
    browser.close()
