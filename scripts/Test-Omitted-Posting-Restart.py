"""Read labelled omitted posting facts after pilot restart without business writes."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
config=json.loads((ROOT/'.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
objects=json.loads((ROOT/'.local/pilot/omitted-posting-objects.json').read_text(encoding='utf-8'))
assert config['tenantName']=='首店试点组织（待实施核对）' and config['storeName']=='首店试点门店（空白）'
base=f"https://localhost:{config['httpsPort']}/api";prefix=f"/properties/{objects['store']}";checks=[]
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True);context=browser.new_context(ignore_https_errors=True)
    def get(path):
        response=context.request.get(base+path);assert response.status==200,f'{path}: HTTP {response.status}';return response.json()
    csrf=get('/auth/csrf');response=context.request.post(base+'/auth/login',form={'username':config['administrator'],'password':config['administratorPassword']},headers={csrf['header']:csrf['token']});assert response.status==200,f'Login HTTP {response.status}';assert not get('/auth/me')['development']
    path=prefix+'/material-omitted-postings?caseId='+objects['case'];history=get(path);assert history['total']==2
    posted=next(row for row in history['records'] if row['id']==objects['posting']);stale=next(row for row in history['records'] if row['id']==objects['stalePosting'])
    assert posted['status']=='POSTED' and posted['movement_id']==objects['movement'] and posted['source_sha256']==objects['sourceSha256']
    assert stale['status']=='REJECTED' and stale['movement_id'] is None
    assert posted['source']['remaining']==2 and stale['source']['remaining']==3
    checks.append('Posted omission and rejected stale request retain original shortage snapshots and hashes')
    stock=get(prefix+'/stock');balance=next(row['quantity'] for row in stock['balances'] if row['item_id']==objects['item'] and row['location_id']==objects['cart']);assert balance==objects['expectedBalance']
    movements=get(prefix+'/stock-movements');movement=next(row for row in movements if row['id']==objects['movement'])
    assert movement['kind']=='CONSUME' and movement['quantity']==1 and movement['from_location_id']==objects['cart'] and movement['to_location_id'] is None
    assert movement['reference_unit_price']==posted['source']['referencePrice'] and movement['entered_unit']==posted['source']['unit']
    supply=get(prefix+f"/tasks/{objects['task']}/cleaning/supplies")
    line=next(row for row in supply['items'] if row['id']==objects['plan'])
    assert line['omitted_posted_quantity']==1 and line['placed_quantity']==3 and line['outstanding_quantity']==0
    initial=next(row for row in supply['records'] if row['kind']=='INITIAL');assert initial['lines'][0]['placed_quantity']==0 and initial['lines'][0]['missing_quantity']==3
    assert len(supply['records'])==3
    checks.append('One linked stock movement, effective placement and remaining shortage survive while original receipts stay unchanged')
    blocked=get(prefix+'/material-omitted-postings?caseId='+objects['blockedCase']);assert blocked['total']==0
    source=get(prefix+'/material-omitted-postings/source/'+objects['blockedCase']);assert source['source']['countBlocked']
    other=get(prefix+f"/tasks/{objects['otherTask']}/cleaning/supplies")['items'][0];assert other['omitted_posted_quantity']==0 and other['outstanding_quantity']==2
    members={row['id']:row for row in get(prefix+'/administration')['members']}
    assert all(not members[posted['source'][key]]['enabled'] for key in ('caseRequesterId','caseVerifierId'))
    assert not members[posted['decided_by']]['enabled']
    checks.append('Subsequent-count blocked fact remains unposted and temporary acceptance roles remain revoked')
    anonymous=browser.new_context(ignore_https_errors=True);assert anonymous.request.get(base+path).status==401
    checks.append('Anonymous callers still cannot access posting history after application restart')
    (ROOT/'output/playwright/pilot-omitted-posting-restart-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'scope':'labelled loopback restart, read-only'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'scope':'pilot omitted posting restart'}));browser.close()
