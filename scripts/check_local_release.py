"""Fail-closed local release evidence gate; never certifies production readiness."""
import argparse,hashlib,json,time
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def inspect(path,validate,max_age_hours=168):
    try:
        content=path.read_bytes();data=json.loads(content)
        age=time.time()-path.stat().st_mtime
        fresh=0<=age<=max_age_hours*3600
        passed=bool(validate(data)) and fresh
        return {'passed':passed,'fresh':fresh,'sha256':hashlib.sha256(content).hexdigest(),
                'evidence':str(path.relative_to(ROOT)),'age_hours':round(age/3600,2)}
    except (OSError,ValueError,TypeError,KeyError):
        return {'passed':False,'evidence':str(path),'reason':'Missing, unreadable or invalid evidence'}

def converter_status(path=None):
    path=path or ROOT/'var/converter/launcher-heartbeat'
    try:
        age=time.time()-path.stat().st_mtime
        return {'passed':0<=age<420,'age_seconds':round(age,2),'scope':'live local converter heartbeat'}
    except OSError:
        return {'passed':False,'reason':'Local converter heartbeat unavailable'}


def build_report():
    # Use the newest run even when it failed: an older success must not hide it.
    candidates=list((ROOT/'var/verification').glob('multiuser-load*.json'))
    multiuser=max(candidates,key=lambda path:path.stat().st_mtime) if candidates else ROOT/'var/verification/multiuser-load.json'
    gates={
      'multiuser_load':inspect(multiuser,lambda d:
          d['passed'] is True and d['users']>=5 and d['tenants']>=5 and
          d['requests']>=100 and d['peak_overlapping_requests']>=2 and
          d['cross_tenant_denials']>=25 and not d['failures'] and d['p95_seconds']<=5),
      'converter_live':converter_status(),
      'isolated_restore':inspect(ROOT/'var/backups/latest-drill.json',lambda d:
          d['tables_verified']>0 and d['files_verified']>0 and d['rls_policies']>0 and
          set(d['security_catalogs_verified'])=={'policies','rls_flags','definer_functions'}),
      'authenticated_load':inspect(ROOT/'var/verification/local-load.json',lambda d:
          d['passed'] is True and not d['failures'] and d['requests']>=60 and d['documents']>=100 and
          d['concurrency']>=5 and d['p95_seconds']<=5 and
          d['routes']['tenant_denied']['statuses']==[404]),
      'live_queue_denial':inspect(ROOT/'var/verification/live-queue.json',lambda d:
          d['passed'] is True and d['provider_called'] is False and
          d['observed']=={'state':'FINISHED','status':'FAILED','payload_cleared':True,
              'attempt':'FAILED','error':'QUEUE_PREFLIGHT_FAILED'}),
    }
    return {'generated_at':datetime.now(timezone.utc).isoformat(),'local_checks_passed':all(v['passed'] for v in gates.values()),
       'gates':gates,'production_ready':False,
       'unverified':['Production TLS and network configuration','Off-host recovery and representative customer-scale load',
         'Independent security review','Human domain-specific answer/OCR acceptance','Production monitoring and incident response']}

if __name__=='__main__':
    report=build_report();output=ROOT/'var/verification/local-release.json';output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))
    raise SystemExit(0 if report['local_checks_passed'] else 1)
