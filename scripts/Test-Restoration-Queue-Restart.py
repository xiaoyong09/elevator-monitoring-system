"""Read-only checks for labelled restoration-queue acceptance facts; --capture saves the pre-restart session privately."""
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
obj=json.loads((root/(prefix+'restoration-queue-objects.json')).read_text(encoding='utf-8'))
checks=[]
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True);ctx=browser.new_context(ignore_https_errors=args.pilot)
 session=root/(prefix+'restoration-queue-session.json')
 if not args.capture and session.exists():
  previous=browser.new_context(ignore_https_errors=args.pilot,storage_state=str(session));assert previous.request.get(base+'/api/auth/me').status==401;checks.append('Pre-restart authenticated session is invalidated')
 csrf=ctx.request.get(base+'/api/auth/csrf').json();r=ctx.request.post(base+'/api/auth/login',form={'username':cfg['administrator'] if args.pilot else 'manager','password':cfg['administratorPassword'] if args.pilot else cfg['developmentPassword']},headers={csrf['header']:csrf['token']});assert r.status==200
 if args.capture:ctx.storage_state(path=str(session));print(json.dumps({'captured':True}));browser.close();raise SystemExit
 def get(path):
  r=ctx.request.get(base+'/api'+path);assert r.status==200,(path,r.status);return r.json()
 me=get('/auth/me');assert me['development'] is not args.pilot
 b='/properties/'+obj['store'];queue=b+'/supply-corrections'
 history=get(queue+'?kind=RESTORATION&status=ALL&search='+obj['itemName']);second=get(queue+'?kind=RESTORATION&status=ALL&search='+obj['itemName']+'&page=1')
 assert history['total']==24 and len(history['records'])==20 and len(second['records'])==4;assert len({x['id'] for x in history['records']+second['records']})==24;checks.append('Complete restoration history and stable pagination survive restart')
 assert get(queue+'?kind=RESTORATION&search='+obj['itemName'])['total']==0;checks.append('Terminal restoration records remain outside pending work')
 approved=get(queue+'/RESTORATION/'+obj['first']);rejected=get(queue+'/RESTORATION/'+obj['stale']);cancelled=get(queue+'/RESTORATION/'+obj['cancelled'])
 assert approved['status']=='APPROVED' and rejected['status']=='REJECTED' and cancelled['status']=='CANCELLED' and approved['sourceSha256']==obj['sourceSha256'];assert approved['reversal_id']==obj['reversal'] and approved['reversalEffective']==2;assert not any(approved[k] for k in ['canApprove','canReject','canCancel']);checks.append('Original approved, rejected and withdrawn records retain their evidence and final controls')
 balance=next(x for x in get(b+'/stock')['balances'] if x['item_id']==obj['item'] and x['location_id']==obj['cart']);assert balance['quantity']==obj['expectedBalance'];checks.append('Exactly-once stock outcome remains unchanged by queue reads or restart')
 originals=get(b+'/supply-reinstatements?reversalId='+obj['reversal'])['records']+get(b+'/supply-reinstatements?reversalId='+obj['reversal']+'&page=1')['records'];original=next(x for x in originals if x['id']==obj['first']);assert original['source_sha256']==approved['sourceSha256']
 movements=[x for x in get(b+'/stock-movements') if x['item_id']==obj['item'] and x['kind']=='SUPPLY_REINSTATEMENT'];assert len(movements)==1 and movements[0]['id']==original['movement_id'];checks.append('Queue decisions still reference one original dedicated restoration movement')
 anonymous=browser.new_context(ignore_https_errors=args.pilot);assert anonymous.request.get(base+'/api'+queue+'/RESTORATION/'+obj['first']).status==401;checks.append('Known restoration detail stays private after restart')
 out=root/('output/playwright/pilot-restoration-queue-restart.json' if args.pilot else 'output/playwright/restoration-queue-restart.json');out.write_text(json.dumps({'passed':len(checks),'checks':checks,'scope':'read-only restart validation'},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks)}));browser.close()
