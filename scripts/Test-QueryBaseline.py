"""Read-only local query benchmark; measured data is not a production capacity claim."""
import argparse, concurrent.futures, http.cookiejar, json, math, time, urllib.request, urllib.parse
from pathlib import Path

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--base-url',default='http://127.0.0.1:8080')
    ap.add_argument('--samples',type=int,default=30)
    ap.add_argument('--concurrency',type=int,default=1)
    ap.add_argument('--property-code',default='DEMO-01')
    ap.add_argument('--output',default='.local/readiness-query-baseline.json')
    args=ap.parse_args();origin=urllib.parse.urlsplit(args.base_url)
    if origin.scheme!='http' or origin.hostname not in ('127.0.0.1','localhost') or origin.username or origin.password or origin.query or origin.fragment or origin.path not in ('','/'):
        ap.error('This benchmark is restricted to an HTTP loopback development origin.')
    if not 1<=args.samples<=1000 or not 1<=args.concurrency<=16:ap.error('samples must be 1..1000 and concurrency 1..16')
    root=Path(__file__).resolve().parents[1]
    config=json.loads((root/'.local/development-accounts.json').read_text(encoding='utf-8-sig'))
    jar=http.cookiejar.CookieJar();client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    base=args.base_url.rstrip('/')+'/api'
    def get(path):
        with client.open(base+path,timeout=15) as r:return json.load(r)
    csrf=get('/auth/csrf');body=urllib.parse.urlencode({'username':'manager','password':config['developmentPassword']}).encode()
    with client.open(urllib.request.Request(base+'/auth/login',data=body,headers={csrf['header']:csrf['token'],'Content-Type':'application/x-www-form-urlencoded'}),timeout=15) as r:r.read()
    me=get('/auth/me')
    if not me['development']:raise RuntimeError('Development profile required')
    prop=next(p for p in me['properties'] if p['code']==args.property_code)['id']
    paths=['/task-records?status=ALL','/audit-records','/purchases/records','/notification-records']
    report={'schemaVersion':1,'scope':'read-only-development-query-baseline','concurrency':args.concurrency,'samplesPerEndpoint':args.samples,'productionCapacityValidated':False,'results':[]}
    # Fixed cookies after login; each worker uses a separate opener and sends no mutations.
    cookies='; '.join(f'{c.name}={c.value}' for c in jar)
    def measure(path):
        began=time.perf_counter()
        try:
            request=urllib.request.Request(base+'/properties/'+prop+path,headers={'Cookie':cookies})
            with urllib.request.build_opener().open(request,timeout=15) as r:
                data=json.load(r)
                if not isinstance(data.get('records'),list):raise RuntimeError('Unexpected response shape')
            return {'ms':round((time.perf_counter()-began)*1000,3),'ok':True,'total':data['total']}
        except Exception:return {'ms':round((time.perf_counter()-began)*1000,3),'ok':False}
    for path in paths:
        measure(path) # warmup is excluded
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:results=list(pool.map(measure,[path]*args.samples))
        values=sorted(x['ms'] for x in results);failures=sum(not x['ok'] for x in results)
        report['results'].append({'path':path,'totalRecords':next((x['total'] for x in results if x['ok']),None),'failures':failures,'p50Ms':values[math.ceil(len(values)*.5)-1],'p95Ms':values[math.ceil(len(values)*.95)-1],'maxMs':max(values),'targetP95Ms':2000,'targetMet':failures==0 and values[math.ceil(len(values)*.95)-1]<=2000})
    report['success']=all(r['targetMet'] for r in report['results'])
    dest=(root/args.output).resolve();dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
    if not report['success']:raise SystemExit(1)

if __name__=='__main__':main()
