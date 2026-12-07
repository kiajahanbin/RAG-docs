"""Disposable local Docker smoke fixtures and real Edge browser checks.

Run prepare, browser, check, cleanup in that order while the converter launcher runs.
No password or session token is printed. Cleanup removes only this run's fixture.
"""
import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / 'var/local-smoke.json'


def django(source):
    result = subprocess.run(['docker', 'compose', '--env-file', '.env', 'run', '--rm', '-T', '--no-deps', '-v', str(ROOT/'app')+':/app/app:ro', 'migration',
        'python', 'manage.py', 'shell', '--no-imports'], input=source, text=True,
        encoding='utf-8', capture_output=True, cwd=ROOT, timeout=60)
    if result.returncode:
        raise RuntimeError('Docker smoke command failed: ' + result.stderr[-2500:])
    return json.loads(result.stdout.strip().splitlines()[-1])


def prepare():
    if STATE.exists():
        raise RuntimeError('Clean up the previous smoke fixture first.')
    data = django('''
import io, json, uuid, time
from django.contrib.auth import get_user_model, SESSION_KEY, BACKEND_SESSION_KEY, HASH_SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore
from django.core.files.uploadedfile import SimpleUploadedFile
from docx import Document as Word
from app.core.models import Organization, Role, Membership, MFADevice
from app.authorization.policy import PERMISSIONS
from app.accounts.security import begin_enrollment
from app.documents.services import upload
from django.conf import settings
assert not settings.PRODUCTION
name = 'local-smoke-' + uuid.uuid4().hex
user = get_user_model().objects.create_user(name)
org = Organization.objects.create(name=name)
role = Role.objects.create(organization=org, name='smoke', capabilities=sorted(PERMISSIONS))
Membership.objects.create(organization=org, user=user, role=role)
begin_enrollment(user)
MFADevice.objects.filter(user=user).update(confirmed=True)
word = Word(); word.add_paragraph('Local Docker smoke evidence: the project budget is 123 units.')
stream = io.BytesIO(); word.save(stream)
doc = upload(user, org.id, SimpleUploadedFile('smoke.docx', stream.getvalue()), 'Local Docker smoke', '')
session = SessionStore()
session[SESSION_KEY] = str(user.pk)
session[BACKEND_SESSION_KEY] = 'django.contrib.auth.backends.ModelBackend'
session[HASH_SESSION_KEY] = user.get_session_auth_hash()
session['born'] = session['last'] = session['mfa_at'] = time.time()
session.save()
print(json.dumps({'user': user.pk, 'name': name, 'org': str(org.id), 'doc': str(doc.id), 'session': session.session_key}))
''')
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(data), encoding='utf-8')
    print('Created disposable Docker smoke fixture; session token kept locally.')


def browser(data):
    from playwright.sync_api import sync_playwright
    artifacts = ROOT / 'var/verification'
    artifacts.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        context.add_cookies([{'name': 'sessionid', 'value': data['session'], 'url': 'http://127.0.0.1:8000', 'httpOnly': True}])
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        base = f"http://127.0.0.1:8000/o/{data['org']}/"
        for suffix in ['', f"documents/{data['doc']}/", 'manage/', 'workflows/', 'reports/', 'collaboration/', 'graph/', 'trash/', 'audit/']:
            response = page.goto(base + suffix)
            assert response.status == 200, (suffix, response.status)
            assert '/accounts/' not in page.url, suffix
            assert page.locator('html').get_attribute('dir') == 'rtl'
        page.goto(base)
        page.screenshot(path=str(artifacts / 'library-desktop.png'), full_page=True)
        page.set_viewport_size({'width': 390, 'height': 844})
        page.screenshot(path=str(artifacts / 'library-mobile.png'), full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile overflow'
        assert not errors, errors
        browser.close()
    print('Edge: 9 authenticated pages returned 200; RTL, mobile width and JavaScript checks passed.')


def check(data):
    result = django('''
import json
from app.core.models import Document, Job
from app.retrieval.services import search
from app.reports.services import create_report
doc = Document.objects.get(pk=%r)
job = Job.objects.get(version=doc.current_version)
assert job.status == 'DONE', (job.status, job.error_code)
assert doc.current_version.scan_status == 'CLEAN'
assert search(doc.owner, doc.organization_id, 'budget')
reports = [create_report(doc.owner, doc.organization_id, 'Smoke report', fmt, ['title']) for fmt in ('csv','xlsx','docx','pdf')]
assert all(r.status == 'READY' for r in reports)
print(json.dumps({'processing': doc.processing, 'antivirus': doc.current_version.scan_status, 'chunks': doc.current_version.chunks.count(), 'reports': len(reports)}))
''' % data['doc'])
    print(json.dumps(result))


def retry(data):
    result = django('''
import json
from app.core.models import Job, Outbox
job = Job.objects.get(version__document_id=%r)
assert job.status == 'FAILED'
Outbox.objects.update_or_create(job=job, defaults={'delivered_at': None})
print(json.dumps({'queued': True}))
''' % data['doc'])
    print(json.dumps(result))


def cleanup(data):
    django('''
import json
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from app.core.models import AuditEvent, Document, Membership, Organization, Report, Role
from app.documents.services import storage_path
user = get_user_model().objects.get(pk=%r, username=%r)
assert user.username.startswith('local-smoke-')
org = Organization.objects.get(pk=%r, name=user.username)
for report in Report.objects.filter(organization=org):
    if report.storage_key: storage_path(report.storage_key).unlink(missing_ok=True)
Report.objects.filter(organization=org).delete()
for doc in Document.objects.filter(organization=org, owner=user):
    for key in doc.versions.values_list('storage_key', flat=True): storage_path(key).unlink(missing_ok=True)
    doc.delete()
Membership.objects.filter(organization=org).delete()
Role.objects.filter(organization=org).delete()
AuditEvent.objects.filter(organization=org).delete()
org.delete()
Session.objects.filter(session_key=%r).delete()
user.delete()
print(json.dumps({'cleaned': True}))
''' % (data['user'], data['name'], data['org'], data['session']))
    STATE.unlink()
    print('Disposable account, session, documents and reports removed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['prepare', 'browser', 'check', 'retry', 'cleanup'])
    action = parser.parse_args().action
    if action == 'prepare':
        prepare()
    else:
        globals()[action](json.loads(STATE.read_text(encoding='utf-8')))
