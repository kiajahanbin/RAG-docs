"""Verify scheduler/broker/worker with a disposable, denied source; no provider call."""
import json
import subprocess
import time
from pathlib import Path


def run(code):
    result=subprocess.run(['docker','compose','run','--rm','-T','--no-deps',
        '-v',str(Path('app').resolve())+':/app/app:ro','migration','python','manage.py','shell','--no-imports'],input=code,text=True,
        encoding='utf-8',capture_output=True,timeout=40)
    if result.returncode:
        raise RuntimeError(result.stderr[-1000:])
    return json.loads(result.stdout.strip().splitlines()[-1])


data=run("""
import uuid,json
from app.core.models import Organization,Role,Membership,Document,Version,Chunk,Conversation,Message,AIRequestAttempt,Grant
from django.contrib.auth import get_user_model
name='queue-smoke-'+uuid.uuid4().hex
user=get_user_model().objects.create_user(name)
org=Organization.objects.create(name=name,external_ai_classifications=[0])
role=Role.objects.create(organization=org,name='test',capabilities=['document.query','document.view_metadata'])
Membership.objects.create(user=user,organization=org,role=role)
doc=Document.objects.create(organization=org,owner=user,title='synthetic queue check',processing='READY')
version=Version.objects.create(document=doc,original_name='synthetic.txt',storage_key=name,sha256='0'*64,size=0,media_type='text/plain',scan_status='CLEAN')
doc.current_version=version;doc.save()
chunk=Chunk.objects.create(version=version,ordinal=0,locator='test',text='synthetic',normalized='synthetic')
thread=Conversation.objects.create(organization=org,owner=user)
message=Message.objects.create(conversation=thread,question='synthetic')
message.dependencies.add(version)
attempt=AIRequestAttempt.objects.create(message=message,model='queue-smoke-disabled-model')
Grant.objects.create(document=doc,user=user,action='document.query',effect='deny')
message.queue_payload={'message':str(message.pk),'attempt':str(attempt.pk),'previous':[],
 'chunks':{str(chunk.pk):chunk.text},'revisions':{str(doc.pk):doc.revision},
 'request':{'model':'queue-smoke-disabled-model'}}
message.queue_state='QUEUED';message.save()
print(json.dumps({'message':str(message.pk),'org':str(org.pk),'user':user.pk,'name':name}))
""")
started=time.monotonic()
try:
    state=None
    for _ in range(12):
        state=run("""
import json
from app.core.models import Message,AIRequestAttempt
m=Message.objects.get(pk=%r)
a=AIRequestAttempt.objects.get(message=m)
print(json.dumps({'state':m.queue_state,'status':m.status,'payload_cleared':not m.queue_payload,'attempt':a.status,'error':a.error_code}))
""" % data['message'])
        if state['state']=='FINISHED': break
        time.sleep(2)
    assert state=={'state':'FINISHED','status':'FAILED','payload_cleared':True,
                  'attempt':'FAILED','error':'QUEUE_PREFLIGHT_FAILED'},state
    report={'passed':True,'elapsed_seconds':round(time.monotonic()-started,3),'observed':state,'provider_called':False}
    destination=Path('var/verification/live-queue.json');destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Live queue verified: scheduler and worker consumed the request, rejected revoked access before provider dispatch, and cleared evidence.')
finally:
    run("""
import json
from app.core.models import Organization,Conversation,Document,Membership,Role
from django.contrib.auth import get_user_model
org=Organization.objects.get(pk=%r,name=%r)
Conversation.objects.filter(organization=org).delete()
Document.objects.filter(organization=org).delete()
Membership.objects.filter(organization=org).delete()
Role.objects.filter(organization=org).delete()
org.delete()
get_user_model().objects.filter(pk=%r,username=%r).delete()
print(json.dumps({'cleaned':True}))
""" % (data['org'],data['name'],data['user'],data['name']))
