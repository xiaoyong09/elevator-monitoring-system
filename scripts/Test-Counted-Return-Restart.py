"""Read retained labelled two-sided count facts after pilot backup/restart; no business writes."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
config = json.loads((ROOT / '.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
objects = json.loads((ROOT / '.local/pilot/counted-return-objects.json').read_text(encoding='utf-8'))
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
    assert posted['status'] == 'POSTED' and posted['posting_mode'] == 'COUNT_LINKED' and posted['movement_id'] is None
    assert posted['source_sha256'] == objects['sourceSha256'] and rejected['status'] == 'REJECTED'
    assert posted['source']['debitCount']['id'] == objects['debit'] and rejected['source']['debitCount']['id'] == objects['oldDebit']
    assert posted['source']['creditCount']['id'] == objects['credit']
    checks.append('Posted and rejected linkages retain their original two-sided count snapshots and hash')
    movements = get(prefix + '/stock-movements')
    original = next(row for row in movements if row['id'] == objects['returned'])
    assert original['kind'] == 'RETURN' and original['quantity'] == 2
    assert not [row for row in movements if row['item_id'] == objects['item'] and row['kind'] in ('RETURN_REVERSAL', 'CONSUME')]
    transfer = next(row for row in get(prefix + '/stock-return-sources') if row['id'] == objects['transfer'])
    assert transfer['returned_quantity'] == transfer['quantity'] == 5 and transfer['recorded_returned_quantity'] == 6
    balances = [row for row in get(prefix + '/stock')['balances'] if row['item_id'] == objects['item']]
    assert [next(row['quantity'] for row in balances if row['location_id'] == objects[key]) for key in ('source', 'target')] == objects['expectedBalance']
    checks.append('Original return, count-adjusted effective capacity and real-return balances survive without duplicate movements')
    members = {row['id']: row for row in get(prefix + '/administration')['members']}
    for side in ('debitCount', 'creditCount'):
        count = posted['source'][side]
        assert count['counterName'] and count['approverName'] and count['countNote'] and count['approvalNote']
        assert not members[count['counterId']]['enabled'] and not members[count['approvedBy']]['enabled']
    checks.append('Original count names and evidence survive while temporary acceptance roles remain revoked')
    anonymous = browser.new_context(ignore_https_errors=True)
    assert anonymous.request.get(base + path).status == 401
    checks.append('Application restart keeps count linkage history inaccessible to anonymous callers')
    output = ROOT / 'output/playwright/pilot-counted-return-restart-result.json'
    output.write_text(json.dumps({'passed': len(checks), 'checks': checks, 'scope': 'labelled loopback restart, read-only'}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': len(checks), 'scope': 'pilot counted return restart'}))
    browser.close()
