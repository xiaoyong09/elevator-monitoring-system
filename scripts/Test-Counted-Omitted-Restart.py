"""Read labelled count-absorbed omitted facts and their corrections after restart."""
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
config=json.loads((ROOT/'.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
objects=json.loads((ROOT/'.local/pilot/counted-omitted-objects.json').read_text(encoding='utf-8'))
assert config['tenantName']=='首店试点组织（待实施核对）' and config['storeName']=='首店试点门店（空白）'
base=f"https://localhost:{config['httpsPort']}/api";prefix=f"/properties/{objects['store']}";checks=[]
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);context=browser.new_context(ignore_https_errors=True)
    def get(path):
        response=context.request.get(base+path);assert response.status==200,f'{path}: HTTP {response.status}';return response.json()
    csrf=get('/auth/csrf');response=context.request.post(base+'/auth/login',form={'username':config['administrator'],'password':config['administratorPassword']},headers={csrf['header']:csrf['token']});assert response.status==200,f'Login HTTP {response.status}';assert not get('/auth/me')['development']
    path=prefix+'/material-omitted-postings?caseId='+objects['case'];history=get(path);assert history['total']==2
    posted=next(row for row in history['records'] if row['id']==objects['posting']);stale=next(row for row in history['records'] if row['id']==objects['stalePosting'])
    assert posted['status']=='POSTED' and posted['posting_mode']=='COUNT_LINKED' and posted['absorbed_count_id']==objects['count']
    assert posted['source_sha256']==objects['sourceSha256'] and posted['movement_id']==objects['movement'] and posted['effective_quantity']==0
    assert stale['status']=='REJECTED' and stale['absorbed_count_id']==objects['oldCount']
    checks.append('Posted and rejected absorption requests retain their own count references, source hash and effective quantity')
    movement=next(row for row in get(prefix+'/stock-movements') if row['id']==objects['movement']);assert movement['kind']=='COUNTED_CONSUME' and movement['quantity']==1 and movement['from_location_id']==objects['cart']
    balance=next(row['quantity'] for row in get(prefix+'/stock')['balances'] if row['item_id']==objects['item'] and row['location_id']==objects['cart']);assert balance==objects['expectedBalance']
    correction=next(row for row in get(prefix+'/material-omitted-reversals?postingId='+objects['posting'])['records'] if row['id']==objects['correction'])
    assert correction['status']=='APPROVED' and correction['movement_id'] is None and correction['absorbed_count_id']==objects['count']
    assert not [row for row in get(prefix+'/stock-movements') if row['item_id']==objects['item'] and row['kind']=='OMITTED_REVERSAL']
    checks.append('Absorbed fact and its count-linked correction retain no duplicate stock deduction or invented stock return')
    supply=get(prefix+f"/tasks/{objects['task']}/cleaning/supplies");line=next(row for row in supply['items'] if row['id']==objects['plan'])
    assert line['omitted_posted_quantity']==0 and line['outstanding_quantity']==objects['expectedRemaining'] and line['placed_quantity']==1
    assert len(supply['records'])==2;initial=next(row for row in supply['records'] if row['kind']=='INITIAL');assert initial['lines'][0]['placed_quantity']==0 and initial['lines'][0]['missing_quantity']==3
    day=datetime.fromisoformat(movement['created_at'].replace('Z','+00:00')).astimezone(timezone(timedelta(hours=8))).date().isoformat();record=next(row for row in get(prefix+f'/reports/consumption?start={day}&end={day}')['records'] if row['id']==objects['movement']);assert record['source_kind']=='COUNTED_CONSUME' and record['quantity']==0 and record['original_quantity']==1
    checks.append('Corrected net consumption, restored shortage and separate real delivery survive with original receipt unchanged')
    members={row['id']:row for row in get(prefix+'/administration')['members']};assert not members[posted['decided_by']]['enabled'] and not members[correction['decided_by']]['enabled'] and not members[posted['source']['countBoundary']['approvedBy']]['enabled']
    anonymous=browser.new_context(ignore_https_errors=True);assert anonymous.request.get(base+path).status==401
    checks.append('All temporary approval roles remain revoked and anonymous history access remains denied')
    (ROOT/'output/playwright/pilot-counted-omitted-restart-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'scope':'labelled loopback restart, read-only'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'scope':'pilot counted omitted restart'}));browser.close()
