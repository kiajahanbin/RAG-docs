"""Bounded authenticated local load check. Synthetic tenant only; no AI calls."""
import argparse,json,time,statistics,math
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from smoke_docker import django


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--concurrency',type=int,default=5)
    parser.add_argument('--requests',type=int,default=60)
    parser.add_argument('--documents',type=int,default=100)
    parser.add_argument('--users',type=int,default=1)
    parser.add_argument('--max-p95',type=float,default=5)
    parser.add_argument('--output',default='local-load.json')
    args=parser.parse_args()
    if Path(args.output).name!=args.output:
        parser.error('Output must be a filename')
    if not 1<=args.concurrency<=20 or not 10<=args.requests<=500 or not 1<=args.documents<=500 or not 1<=args.users<=20:
        parser.error('Bounded local test: concurrency 1..20, requests 10..500, documents 1..500')
    destination=Path(__file__).resolve().parents[1]/'var/verification'/args.output
    if destination.exists():
        parser.error('Report exists; choose a new output filename')
    data=django("""
import uuid,time,json
from django.contrib.auth import get_user_model,SESSION_KEY,BACKEND_SESSION_KEY,HASH_SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore
from app.core.models import Organization,Role,Membership,Document,Version,Chunk
from app.authorization.policy import PERMISSIONS
name='load-check-'+uuid.uuid4().hex
user=get_user_model().objects.create_user(name)
from app.accounts.security import begin_enrollment
from app.core.models import MFADevice
begin_enrollment(user);MFADevice.objects.filter(user=user).update(confirmed=True)
org=Organization.objects.create(name=name)
other=Organization.objects.create(name=name+'-denied')
role=Role.objects.create(organization=org,name='load',capabilities=sorted(PERMISSIONS),organization_documents=True)
Membership.objects.create(user=user,organization=org,role=role)
for i in range(%d):
 doc=Document.objects.create(organization=org,owner=user,title='Synthetic '+str(i),processing='READY')
 v=Version.objects.create(document=doc,original_name='synthetic.txt',storage_key=name+'/'+str(i),sha256='0'*64,size=0,media_type='text/plain',scan_status='CLEAN')
 doc.current_version=v;doc.save()
 chunk=Chunk.objects.create(version=v,ordinal=0,locator='page:1',text='Synthetic evidence',normalized='synthetic evidence')
session=SessionStore();session[SESSION_KEY]=str(user.pk);session[BACKEND_SESSION_KEY]='django.contrib.auth.backends.ModelBackend';session[HASH_SESSION_KEY]=user.get_session_auth_hash()
session['born']=session['last']=session['mfa_at']=time.time();session.save()
users=[user.pk];sessions=[session.session_key]
for index in range(1,%d):
 member=get_user_model().objects.create_user(name+'-member-'+str(index))
 begin_enrollment(member);MFADevice.objects.filter(user=member).update(confirmed=True)
 Membership.objects.create(user=member,organization=org,role=role)
 member_session=SessionStore();member_session[SESSION_KEY]=str(member.pk);member_session[BACKEND_SESSION_KEY]='django.contrib.auth.backends.ModelBackend';member_session[HASH_SESSION_KEY]=member.get_session_auth_hash()
 member_session['born']=member_session['last']=member_session['mfa_at']=time.time();member_session.save()
 users.append(member.pk);sessions.append(member_session.session_key)
print(json.dumps({'name':name,'user':user.pk,'users':users,'org':str(org.pk),'other':str(other.pk),'chunk':str(chunk.pk),'sessions':sessions}))
""" % (args.documents,args.users))
    started=time.monotonic()
    try:
        paths=[('library',f"/o/{data['org']}/",{200}),('chat',f"/o/{data['org']}/chat/",{200}),
               ('evidence',f"/o/{data['org']}/evidence/{data['chunk']}/",{200}),
               ('tenant_denied',f"/o/{data['other']}/evidence/{data['chunk']}/",{403,404})]
        def request(index):
            label,path,expected=paths[index%len(paths)]
            begin=time.monotonic();started_at=time.time();status=0;redirected=False
            try:
                with urlopen(Request('http://127.0.0.1:8000'+path,headers={'Cookie':'sessionid='+data['sessions'][(index//4)%args.users]}),timeout=30) as response:
                    response.read();status=response.status;redirected='/accounts/' in response.url
            except HTTPError as error:status=error.code
            except (OSError,TimeoutError):pass
            return {'route':label,'user_index':(index//4)%args.users,'started_at':started_at,'finished_at':time.time(),'seconds':time.monotonic()-begin,'status':status,'passed':status in expected and not redirected}
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool: rows=list(pool.map(request,range(args.requests)))
        timings=sorted(row['seconds'] for row in rows)
        result={'scope':'local synthetic authenticated reads; independent accounts in one populated tenant; no provider calls',
            'users':args.users,
            'created_at':datetime.now(timezone.utc).isoformat(),'production_verified':False,
            'concurrency':args.concurrency,'requests':len(rows),'documents':args.documents,
            'elapsed_seconds':round(time.monotonic()-started,3),'p50_seconds':round(statistics.median(timings),3),
            'p95_seconds':round(timings[math.ceil(.95*len(timings))-1],3),
            'samples':rows,
            'failures':[row for row in rows if not row['passed']],
            'routes':{name:{'requests':sum(r['route']==name for r in rows),'statuses':sorted({r['status'] for r in rows if r['route']==name})} for name,_,_ in paths}}
        result['max_p95_seconds']=args.max_p95
        result['passed']=not result['failures'] and result['p95_seconds']<=args.max_p95
    finally:
        django("""
import json
from app.core.models import Organization,Document,Membership,Role
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
user=get_user_model().objects.get(pk=%r,username=%r)
assert user.username.startswith('load-check-')
org=Organization.objects.get(pk=%r,name=user.username)
Document.objects.filter(organization=org).delete();Membership.objects.filter(organization=org).delete();Role.objects.filter(organization=org).delete();org.delete()
Organization.objects.get(pk=%r,name=user.username+'-denied').delete()
Session.objects.filter(session_key__in=%r).delete()
get_user_model().objects.filter(pk__in=%r,username__startswith=user.username).delete()
print(json.dumps({'cleaned':True}))
""" % (data['user'],data['name'],data['org'],data['other'],data['sessions'],data['users']))
    result['fixtures_cleaned']=True
    destination.parent.mkdir(parents=True,exist_ok=True)
    with destination.open('x',encoding='utf-8') as report:
        report.write(json.dumps(result,indent=2))
    print(json.dumps(result));return 0 if result['passed'] else 1

if __name__=='__main__':raise SystemExit(main())
