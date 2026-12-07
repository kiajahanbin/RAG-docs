import socket
import time
from pathlib import Path
from django.conf import settings
from django.utils import timezone
from app.core.models import ServiceHeartbeat,Job


def beat(name):
    ServiceHeartbeat.objects.update_or_create(name=name,defaults={'last_seen':timezone.now()})


def snapshot():
    result=[]
    for name in ['scheduler','worker']:
        record=ServiceHeartbeat.objects.filter(name=name).first()
        result.append({'name':name,'healthy':bool(record and (timezone.now()-record.last_seen).total_seconds()<90)})
    try:
        import redis
        broker=redis.Redis.from_url(settings.CELERY_BROKER_URL,socket_connect_timeout=1,socket_timeout=1)
        ok=bool(broker.ping())
    except Exception:
        ok=False
    result.append({'name':'broker','healthy':ok})
    try:
        with socket.create_connection((settings.ANTIVIRUS_HOST,settings.ANTIVIRUS_PORT),timeout=1) as sock:
            sock.sendall(b'zPING\0');ok=b'PONG' in sock.recv(64)
    except OSError:
        ok=False
    result.append({'name':'antivirus','healthy':ok})
    try:
        path=Path(settings.CONVERTER_SPOOL_ROOT)/'launcher-heartbeat'
        ok=time.time()-path.stat().st_mtime<420
    except (OSError,TypeError):
        ok=False
    result.append({'name':'converter','healthy':ok})
    oldest=Job.objects.filter(status='PENDING').order_by('created_at').first()
    return result, int((timezone.now()-oldest.created_at).total_seconds()) if oldest else 0
