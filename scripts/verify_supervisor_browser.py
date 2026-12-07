"""Browser verification using a temporary supervisor; never changes customer accounts."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from smoke_docker import django

data = django("""
import uuid,time,json
from django.contrib.auth import get_user_model, SESSION_KEY, BACKEND_SESSION_KEY, HASH_SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore
from app.accounts.security import begin_enrollment
from app.core.models import PlatformSupervisor, MFADevice, Organization, Role, Membership
name='supervisor-smoke-'+uuid.uuid4().hex
user=get_user_model().objects.create_user(name)
begin_enrollment(user)
MFADevice.objects.filter(user=user).update(confirmed=True)
PlatformSupervisor.objects.create(user=user)
org=Organization.objects.create(name=name)
from app.authorization.policy import PERMISSIONS
role=Role.objects.create(organization=org,name='smoke',capabilities=sorted(PERMISSIONS))
Membership.objects.create(user=user,organization=org,role=role)
session=SessionStore()
session[SESSION_KEY]=str(user.pk)
session[BACKEND_SESSION_KEY]='django.contrib.auth.backends.ModelBackend'
session[HASH_SESSION_KEY]=user.get_session_auth_hash()
session['born']=session['last']=session['mfa_at']=time.time()
session.save()
print(json.dumps({'user':user.pk,'name':name,'session':session.session_key,'org':str(org.id)}))
""")
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='msedge',headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1000})
        context.add_cookies([{'name':'sessionid','value':data['session'],'url':'http://127.0.0.1:8000','httpOnly':True}])
        page=context.new_page()
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        response=page.goto('http://127.0.0.1:8000/supervisor/')
        assert response.status==200 and page.url.endswith('/supervisor/')
        assert page.locator('html').get_attribute('dir')=='rtl'
        assert page.locator('form.supervisor-action').count()>0
        path=Path(__file__).resolve().parents[1]/'var/verification'
        path.mkdir(parents=True,exist_ok=True)
        page.locator('.profile-link').click()
        assert page.url.endswith('/accounts/profile/')
        page.locator('[name=first_name]').fill('Profile test')
        page.locator('[name=last_name]').fill('User')
        page.locator('main form button[type=submit]').click()
        assert page.locator('[name=first_name]').input_value()=='Profile test'
        for theme in ['light','dark']:
            page.locator('html').evaluate('(node, theme) => node.dataset.theme = theme',theme)
            for width in [1440,390]:
                page.set_viewport_size({'width':width,'height':1000})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),('profile',theme,width)
                assert page.locator('.profile-link').is_visible()
                for link in page.locator('.supervisor-link').all():
                    assert link.is_visible()
                page.screenshot(path=str(path/f'profile-{theme}-{width}.png'),full_page=True,animations='disabled')
        page.locator('html').evaluate('(node) => node.dataset.theme = "light"')
        page.set_viewport_size({'width':1440,'height':1000})
        page.goto('http://127.0.0.1:8000/supervisor/')

        page.screenshot(path=str(path/'supervisor-desktop.png'),full_page=True)
        page.set_viewport_size({'width':390,'height':844})
        page.screenshot(path=str(path/'supervisor-mobile.png'),full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile overflow'
        response=page.goto('http://127.0.0.1:8000/o/'+data['org']+'/')
        assert response.status==200
        assert page.locator('a[href$="/billing/"]').count()==0
        assert context.request.get('http://127.0.0.1:8000/o/'+data['org']+'/billing/').status==404
        for width in [360,768,1280,1920]:
            page.set_viewport_size({'width':width,'height':900})
            response=page.goto('http://127.0.0.1:8000/supervisor/roles/?organization='+data['org']+'&preset=questioner')
            assert response.status==200
            assert page.locator('input[name="capabilities"]:checked').count()==3
            assert page.locator('.permission-option').count()==33
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),('roles',width)
            if width in [360,1280]:
                page.screenshot(path=str(path/f'roles-{width}.png'),full_page=True)
        for route in ['/supervisor/users/'+str(data['user'])+'/memberships/?organization='+data['org'],'/supervisor/user/new/','/supervisor/organization/new/','/o/'+data['org']+'/resources/role/','/o/'+data['org']+'/resources/team/','/o/'+data['org']+'/resources/folder/','/o/'+data['org']+'/support/']:
            for width in [360,768,1280,1920]:
                page.set_viewport_size({'width':width,'height':900})
                response=page.goto('http://127.0.0.1:8000'+route)
                assert response.status==200,(route,response.status)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),(route,width)
        assert not errors,errors
        browser.close()
    print('Supervisor desktop/mobile rendering, RTL, billing navigation and direct-route blocking passed.')
finally:
    django("""
import json
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from app.core.models import PlatformSupervisor,Organization,Membership,Role
user=get_user_model().objects.get(pk=%r,username=%r)
assert user.username.startswith('supervisor-smoke-')
org=Organization.objects.get(pk=%r,name=user.username)
Membership.objects.filter(organization=org).delete()
Role.objects.filter(organization=org).delete()
org.delete()
Session.objects.filter(session_key=%r).delete()
user.delete()
print(json.dumps({'cleaned':True}))
""" % (data['user'],data['name'],data['org'],data['session']))
