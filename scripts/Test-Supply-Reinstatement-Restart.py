"""Read-only checks for labelled placement-restoration acceptance facts; --capture saves the pre-restart session privately."""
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
obj=json.loads((root/(prefix+'placement-restoration-objects.json')).read_text(encoding='utf-8'))
checks=[]
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True);ctx=browser.new_context(ignore_https_errors=args.pilot)
 session=root/(prefix+'placement-restoration-session.json')
 if not args.capture and session.exists():
  previous=browser.new_context(ignore_https_errors=args.pilot,storage_state=str(session));assert previous.request.get(base+'/api/auth/me').status==401;checks.append('Pre-restart authenticated session is invalidated')
 csrf=ctx.request.get(base+'/api/auth/csrf').json();r=ctx.request.post(base+'/api/auth/login',form={'username':cfg['administrator'] if args.pilot else 'manager','password':cfg['administratorPassword'] if args.pilot else cfg['developmentPassword']},headers={csrf['header']:csrf['token']});assert r.status==200
 if args.capture:ctx.storage_state(path=str(session));print(json.dumps({'captured':True}));browser.close();raise SystemExit
 def get(path):
  r=ctx.request.get(base+'/api'+path);assert r.status==200,(path,r.status);return r.json()
 me=get('/auth/me');assert me['development'] is not args.pilot
 b='/properties/'+obj['store'];s=get(b+'/tasks/'+obj['task']+'/cleaning/supplies');item=next(x for x in s['items'] if x['id']==obj['plan']);assert item['placed_quantity']==obj['expectedPlaced'] and item['outstanding_quantity']==obj['expectedRemaining'];checks.append('Net placement and shortage survive restart')
 balance=next(x for x in get(b+'/stock')['balances'] if x['item_id']==obj['item'] and x['location_id']==obj['cart']);assert balance['quantity']==obj['expectedBalance'];checks.append('Original-store quantity survives restart')
 history=get(b+'/supply-reinstatements?reversalId='+obj['reversal'])['records'];direct=next(x for x in history if x['id']==obj['direct']);linked=next(x for x in history if x['id']==obj['linked']);stale=next(x for x in history if x['id']==obj['stale']);assert direct['status']==linked['status']=='APPROVED' and direct['movement_id']==obj['directMovement'] and linked['movement_id'] is None and linked['absorbed_count_id']==obj['count'];assert stale['status']=='REJECTED' and stale['source']['countBoundary']['id']==obj['oldCount'];checks.append('Direct, count-linked and rejected restoration histories retain original facts')
 reversal=next(x for x in get(b+'/tasks/'+obj['task']+'/cleaning/supply-placement-reversals')['records'] if x['id']==obj['reversal']);assert reversal['status']=='APPROVED' and reversal['quantity']==3 and reversal['effective_quantity']==1 and reversal['stock_movement_id'];checks.append('Original approved reversal stays immutable with separate effective remainder')
 initial=next(x for x in s['records'] if x['kind']=='INITIAL');line=next(x for x in initial['lines'] if x['id']==obj['line']);assert line['placed_quantity']==4 and line['effective_placed_quantity']==3;assert len(s['records'])==2;checks.append('Original initial receipt and distinct true supplement remain separate')
 day=datetime.fromisoformat(initial['created_at'].replace('Z','+00:00')).astimezone(timezone(timedelta(hours=8))).date().isoformat();report=get(b+f'/reports/consumption?start={day}&end={day}');rows=[x for x in report['records'] if x['name']==item['item_name']];assert sum(float(x['quantity']) for x in rows)==4 and len(rows)==2;checks.append('Consumption counts original net quantity once, without an extra restoration debit')
 movements=[x for x in get(b+'/stock-movements') if x['item_id']==obj['item'] and x['kind']=='SUPPLY_REINSTATEMENT'];assert len(movements)==1 and movements[0]['id']==obj['directMovement'];checks.append('Exactly one dedicated original-price restoration debit survives')
 anonymous=browser.new_context(ignore_https_errors=args.pilot);assert anonymous.request.get(base+'/api'+b+'/supply-reinstatements?reversalId='+obj['reversal']).status==401;checks.append('Restoration history stays private after restart')
 out=root/('output/playwright/pilot-placement-restoration-restart.json' if args.pilot else 'output/playwright/placement-restoration-restart.json');out.write_text(json.dumps({'passed':len(checks),'checks':checks,'scope':'read-only restart validation'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks)}));browser.close()
