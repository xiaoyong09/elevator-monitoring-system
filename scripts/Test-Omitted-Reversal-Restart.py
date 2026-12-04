"""Read labelled posted omission corrections after pilot restart; no business writes."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
config=json.loads((ROOT/'.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
objects=json.loads((ROOT/'.local/pilot/omitted-reversal-objects.json').read_text(encoding='utf-8'))
assert config['tenantName']=='首店试点组织（待实施核对）' and config['storeName']=='首店试点门店（空白）'
base=f"https://localhost:{config['httpsPort']}/api";prefix=f"/properties/{objects['store']}";checks=[]
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);context=browser.new_context(ignore_https_errors=True)
    def get(path):
        response=context.request.get(base+path);assert response.status==200,f'{path}: HTTP {response.status}';return response.json()
    csrf=get('/auth/csrf');response=context.request.post(base+'/auth/login',form={'username':config['administrator'],'password':config['administratorPassword']},headers={csrf['header']:csrf['token']});assert response.status==200,f'Login HTTP {response.status}';assert not get('/auth/me')['development']
    path=prefix+'/material-omitted-reversals?postingId='+objects['posting'];history=get(path);assert history['total']==3 and history['effectiveQuantity']==objects['expectedEffective']
    direct=next(row for row in history['records'] if row['id']==objects['direct']);linked=next(row for row in history['records'] if row['id']==objects['linked']);stale=next(row for row in history['records'] if row['id']==objects['stale'])
    assert direct['status']=='APPROVED' and direct['movement_id']==objects['directMovement'] and direct['absorbed_count_id'] is None
    assert linked['status']=='APPROVED' and linked['movement_id'] is None and linked['absorbed_count_id']==objects['count'] and linked['source_sha256']==objects['linkedSha256']
    assert stale['status']=='REJECTED' and stale['absorbed_count_id']==objects['oldCount']
    checks.append('Direct, count-linked and rejected corrections retain their original treatments, count references and hashes')
    original=next(row for row in get(prefix+'/material-omitted-postings?caseId='+objects['case'])['records'] if row['id']==objects['posting'])
    assert original['status']=='POSTED' and original['quantity']==3 and original['effective_quantity']==1 and original['movement_id']==objects['originalMovement']
    movements=get(prefix+'/stock-movements');original_movement=next(row for row in movements if row['id']==objects['originalMovement']);assert original_movement['kind']=='CONSUME' and original_movement['quantity']==3
    credits=[row for row in movements if row['item_id']==objects['item'] and row['kind']=='OMITTED_REVERSAL'];assert len(credits)==1 and credits[0]['id']==objects['directMovement'] and credits[0]['quantity']==1
    assert credits[0]['reference_unit_price']==original_movement['reference_unit_price'] and credits[0]['to_location_id']==objects['cart']
    balance=next(row['quantity'] for row in get(prefix+'/stock')['balances'] if row['item_id']==objects['item'] and row['location_id']==objects['cart']);assert balance==objects['expectedBalance']
    checks.append('Original posting and consumption stay unchanged while exactly one original-price correction credit survives')
    supply=get(prefix+f"/tasks/{objects['task']}/cleaning/supplies");line=next(row for row in supply['items'] if row['id']==objects['plan'])
    assert line['outstanding_quantity']==objects['expectedRemaining'] and line['omitted_posted_quantity']==1 and line['placed_quantity']==2
    assert len(supply['records'])==2;initial=next(row for row in supply['records'] if row['kind']=='INITIAL');assert initial['lines'][0]['placed_quantity']==0 and initial['lines'][0]['missing_quantity']==4
    members={row['id']:row for row in get(prefix+'/administration')['members']};assert not members[direct['decided_by']]['enabled'] and not members[linked['source']['countBoundary']['approvedBy']]['enabled']
    checks.append('Restored shortage and later real delivery remain separate, with original receipt preserved and synthetic roles revoked')
    anonymous=browser.new_context(ignore_https_errors=True);assert anonymous.request.get(base+path).status==401
    checks.append('Correction history remains inaccessible anonymously after restart')
    (ROOT/'output/playwright/pilot-omitted-reversal-restart-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'scope':'labelled loopback restart, read-only'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'scope':'pilot omitted reversal restart'}));browser.close()
