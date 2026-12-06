"""Read-only checks for labelled return-restoration acceptance facts; --capture saves the pre-restart session privately."""
import argparse,json
from pathlib import Path
from datetime import datetime,timezone,timedelta
from playwright.sync_api import sync_playwright
parser=argparse.ArgumentParser();parser.add_argument('--pilot',action='store_true');parser.add_argument('--capture',action='store_true');args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
cfg=json.loads((root/('.local/pilot/configuration.json' if args.pilot else '.local/development-accounts.json')).read_text(encoding='utf-8-sig'))
if args.pilot:assert cfg['tenantName']=='首店试点组织（待实施核对）' and cfg['storeName']=='首店试点门店（空白）'
base=f"https://localhost:{cfg['httpsPort']}" if args.pilot else 'http://127.0.0.1:5173'
prefix='.local/pilot/' if args.pilot else '.local/'
obj=json.loads((root/(prefix+'return-restoration-objects.json')).read_text(encoding='utf-8'))
checks=[]
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True);ctx=browser.new_context(ignore_https_errors=args.pilot)
 session=root/(prefix+'return-restoration-session.json')
 if not args.capture and session.exists():
  previous=browser.new_context(ignore_https_errors=args.pilot,storage_state=str(session));assert previous.request.get(base+'/api/auth/me').status==401;checks.append('Pre-restart authenticated session is invalidated')
 csrf=ctx.request.get(base+'/api/auth/csrf').json();r=ctx.request.post(base+'/api/auth/login',form={'username':cfg['administrator'] if args.pilot else 'manager','password':cfg['administratorPassword'] if args.pilot else cfg['developmentPassword']},headers={csrf['header']:csrf['token']});assert r.status==200
 if args.capture:ctx.storage_state(path=str(session));print(json.dumps({'captured':True}));browser.close();raise SystemExit
 def get(path):
  r=ctx.request.get(base+'/api'+path);assert r.status==200,(path,r.status);return r.json()
 me=get('/auth/me');assert me['development'] is not args.pilot
 b='/properties/'+obj['store'];root_api=b+'/return-reinstatements'
 first=get(root_api+'?postingId='+obj['posting']);second=get(root_api+'?postingId='+obj['posting']+'&page=1');history=first['records']+second['records'];assert first['total']==24 and len(history)==24 and len({r['id'] for r in history})==24;checks.append('Complete 24-record restoration history survives restart without truncation')
 direct=next(r for r in history if r['id']==obj['direct']);linked=next(r for r in history if r['id']==obj['linked']);stale=next(r for r in history if r['id']==obj['stale']);assert direct['status']==linked['status']=='APPROVED' and stale['status']=='REJECTED';assert direct['movement_id']==obj['directMovement'] and direct['receiving_count_id'] is None and direct['sending_count_id'] is None;assert linked['receiving_count_id']==obj['receivingCount'] and linked['sending_count_id'] is None;assert linked['currentSource']['correctionRemaining']==0 and linked['currentSource']['returnEffective']==3;checks.append('Direct and single-endpoint count-linked results retain original sources and current effective quantity')
 values=get(b+'/stock')['balances'];actual=[next(r['quantity'] for r in values if r['item_id']==obj['item'] and r['location_id']==loc) for loc in [obj['receiving'],obj['sending']]];assert actual==obj['expectedBalances'];checks.append('Receiving count stays preserved while exact sending adjustment survives')
 posting=next(r for r in get(b+'/material-return-postings?caseId='+obj['case'])['records'] if r['id']==obj['posting']);assert posting['status']=='POSTED' and posting['source_sha256']==obj['postingSha256'] and posting['movement_id']==obj['postingMovement'];checks.append('Original approved correction stays immutable after restoration and restart')
 moves=[r for r in get(b+'/stock-movements') if r['item_id']==obj['item']];restores=[r for r in moves if r['kind']=='RETURN_REINSTATEMENT'];assert len(restores)==2;direct_move=next(r for r in restores if r['id']==direct['movement_id']);linked_move=next(r for r in restores if r['id']==linked['movement_id']);assert direct_move['from_location_id']==obj['sending'] and direct_move['to_location_id']==obj['receiving'] and linked_move['from_location_id']==obj['sending'] and linked_move['to_location_id'] is None;assert all(r['source_movement_id']==obj['returned'] and r['reference_unit_price']==2 for r in restores);checks.append('Dedicated movements retain original price, original return and exact per-endpoint paths')
 assert len([r for r in moves if r['kind']=='RETURN'])==1 and not [r for r in moves if r['kind'] in ['CONSUME','COUNTED_CONSUME']];source=next(r for r in get(b+'/stock-return-sources') if r['id']==obj['transfer']);assert source['returned_quantity']==3 and source['recorded_returned_quantity']==3;checks.append('Restoration does not create a new physical return or consumption and restores transfer capacity correctly')
 anonymous=browser.new_context(ignore_https_errors=args.pilot);assert anonymous.request.get(base+'/api'+root_api).status==401;checks.append('Known restoration history remains private after restart')
 out=root/('output/playwright/pilot-return-restoration-restart.json' if args.pilot else 'output/playwright/return-restoration-restart.json');out.write_text(json.dumps({'passed':len(checks),'checks':checks,'scope':'read-only restart validation'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks)}));browser.close()
