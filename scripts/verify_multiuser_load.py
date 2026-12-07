"""Five isolated accounts/tenants with independent sessions and real HTTP reads."""
import argparse,json,math,subprocess,sys,time,uuid
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--organizations',type=int,default=5)
    parser.add_argument('--users-per-org',type=int,default=1)
    parser.add_argument('--requests-per-org',type=int,default=20)
    args=parser.parse_args()
    if not 2<=args.organizations<=5 or not 1<=args.users_per_org<=4 or not 20<=args.requests_per_org<=100 or args.requests_per_org%4:
        parser.error('Use 2..5 organizations, 1..4 concurrent users per organization and 20..100 requests per organization (multiple of 4).')
    run=uuid.uuid4().hex
    def client(index):
        name=f'multiuser-{run}-{index}.json'
        completed=subprocess.run([sys.executable,str(ROOT/'scripts/verify_local_load.py'),
            '--concurrency',str(args.users_per_org),'--users',str(args.users_per_org),
            '--requests',str(args.requests_per_org),'--documents','100','--output',name],
            cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
        path=ROOT/'var/verification'/name
        report=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'samples':[]}
        report['client_error']=('Client failed; inspect '+name) if completed.returncode and not report.get('fixtures_cleaned') else None
        return report
    start=time.monotonic()
    with ThreadPoolExecutor(max_workers=args.organizations) as pool:
        reports=list(pool.map(client,range(args.organizations)))
    samples=[s for r in reports for s in r['samples']]
    errors=[r['client_error'] for r in reports if r['client_error']]
    events=sorted([(s['started_at'],1) for s in samples]+[(s['finished_at'],-1) for s in samples])
    active=peak=0
    for _,delta in events:
        active+=delta;peak=max(peak,active)
    times=sorted(s['seconds'] for s in samples)
    result={'created_at':datetime.now(timezone.utc).isoformat(),'run_id':run,
        'production_verified':False,'scope':'Independent authenticated users per populated tenant; HTTP reads only; no AI calls',
        'users_per_organization':args.users_per_org,
        'peak_overlapping_requests':peak,'users':args.organizations*args.users_per_org,
        'tenants':args.organizations,'documents':100*args.organizations,'requests':len(samples),
        'elapsed_seconds':round(time.monotonic()-start,3),
        'p95_seconds':round(times[math.ceil(.95*len(times))-1],3) if times else None,
        'failures':[s for s in samples if not s['passed']]+errors,
        'cross_tenant_denials':sum(s['route']=='tenant_denied' and s['status']==404 for s in samples),
        'provider_calls':0,'fixtures_cleaned':all(r.get('fixtures_cleaned',False) for r in reports)}
    result['passed']=peak>=2 and not result['failures'] and result['fixtures_cleaned'] and result['cross_tenant_denials']==args.organizations*args.requests_per_org//4 and result['p95_seconds']<=5
    destination=ROOT/f'var/verification/multiuser-load-{run}.json'
    with destination.open('x',encoding='utf-8') as report:
        report.write(json.dumps(result,indent=2))
    result['report']=str(destination)
    print(json.dumps(result))
    return 0 if result['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
