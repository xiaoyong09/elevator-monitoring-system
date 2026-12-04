"""Read-only checks of labelled return/followup acceptance facts after pilot restart."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
config = json.loads((ROOT / '.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
objects = json.loads((ROOT / '.local/pilot/return-followup-objects.json').read_text(encoding='utf-8'))
assert config['tenantName'] == '首店试点组织（待实施核对）'
assert config['storeName'] == '首店试点门店（空白）'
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
    response = context.request.post(base + '/auth/login', form={
        'username': config['administrator'], 'password': config['administratorPassword']
    }, headers={csrf['header']: csrf['token']})
    assert response.status == 200, f'Login HTTP {response.status}'
    assert not get('/auth/me')['development']

    postings = get(prefix + '/material-return-postings?caseId=' + objects['case'])
    assert postings['total'] == 1
    posted = postings['records'][0]
    assert posted['id'] == objects['posting'] and posted['status'] == 'POSTED'
    assert posted['source']['returnId'] == objects['returned']
    assert posted['source']['transferId'] == objects['transfer']
    assert posted['source']['quantity'] == 1 and posted['version'] == 1
    movements = get(prefix + '/stock-movements')
    original = next(row for row in movements if row['id'] == objects['returned'])
    reversal = [row for row in movements if row['source_movement_id'] == objects['returned']]
    assert original['kind'] == 'RETURN' and original['quantity'] == 2
    assert len(reversal) == 1 and reversal[0]['id'] == posted['movement_id']
    assert reversal[0]['kind'] == 'RETURN_REVERSAL' and reversal[0]['quantity'] == 1
    assert reversal[0]['from_location_id'] == original['to_location_id']
    assert reversal[0]['to_location_id'] == original['from_location_id']
    assert reversal[0]['reference_unit_price'] == original['reference_unit_price']
    checks.append('Posted correction retains one exact original-path movement and unchanged original return')

    page = 0
    while True:
        results = get(prefix + f'/material-return-postings?page={page}')
        rejected = next((row for row in results['records'] if row['id'] == objects['blockedPosting']), None)
        if rejected is not None:
            break
        page += 1
        assert page * results['pageSize'] < results['total'], 'Missing rejected posting'
    assert rejected['status'] == 'REJECTED' and rejected['movement_id'] is None
    transfer = next(row for row in get(prefix + '/stock-return-sources') if row['id'] == objects['transfer'])
    assert transfer['returned_quantity'] == transfer['quantity'] == 5
    assert transfer['recorded_returned_quantity'] == 6
    balances = [row for row in get(prefix + '/stock')['balances'] if row['item_id'] == objects['item']]
    assert [next(row['quantity'] for row in balances if row['location_id'] == objects[key])
            for key in ('source', 'target')] == objects['expectedBalance']
    checks.append('Effective return capacity and balances survive; count-blocked rejection creates no movement')

    path = prefix + f"/tasks/{objects['serviceTask']}/cleaning/service-exceptions"
    exception = next(row for row in get(path)['records'] if row['id'] == objects['exception'])
    assert exception['status'] == 'OPEN' and exception['version'] == 0
    assert exception['route_version'] == objects['routeVersion'] == 2
    assert exception['original_responsible_id'] != exception['responsible_id']
    assert exception['original_followup_at'] != exception['followup_at']
    assert not exception['responsible_available']  # Synthetic acceptance revoked temporary memberships.
    history = get(path + f"/{objects['exception']}/followups")
    assert history['total'] == 2
    reassigned, contact = history['records']
    assert reassigned['action'] == 'REASSIGN' and contact['action'] == 'CONTACT'
    assert contact['outcome'] == 'NO_ANSWER'
    assert reassigned['before'] == contact['after']
    assert reassigned['after']['responsibleId'] == exception['responsible_id']
    assert contact['before']['responsibleId'] == exception['original_responsible_id']
    assert all(row['note'] and len(row['evidence_sha256']) == 64 for row in history['records'])
    checks.append('Contact and reassignment history survives without resolving restrictions or overwriting original routing')

    people = get(path + '/contacts')['people']
    assert exception['responsible_id'] not in {row['id'] for row in people}
    anonymous = browser.new_context(ignore_https_errors=True)
    assert anonymous.request.get(base + path + f"/{objects['exception']}/followups").status == 401
    checks.append('Revoked synthetic contacts remain unavailable and anonymous history access stays blocked')
    output = ROOT / 'output/playwright/pilot-return-followup-restart-result.json'
    output.write_text(json.dumps({'passed': len(checks), 'checks': checks,
                                 'scope': 'labelled loopback restart, read-only business checks'},
                                ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': len(checks), 'scope': 'pilot return/followup restart'}))
    browser.close()
