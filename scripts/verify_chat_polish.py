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
from app.core.models import Document, Version, Chunk
doc=Document.objects.create(organization=org,owner=user,title='سند آزمایشی دارای هشدار اعداد',processing='READY')
version=Version.objects.create(document=doc,original_name='synthetic.pdf',storage_key=name+'/synthetic.pdf',sha256='0'*64,size=0,media_type='application/pdf',scan_status='CLEAN',extraction_stats={'numeric_accuracy_unverified':True})
from django.conf import settings
assert settings.PRIVATE_STORAGE_BACKEND=='local', 'Browser PDF fixture requires local storage'
from app.documents.services import storage_path
from pypdf import PdfWriter
file_path=storage_path(version.storage_key)
file_path.parent.mkdir(parents=True,exist_ok=True)
writer=PdfWriter();pdf_page=writer.add_blank_page(width=400,height=600)
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
pdf_page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
stream=DecodedStreamObject();stream.set_data(b'BT /F1 18 Tf 35 520 Td (Synthetic evidence 12) Tj ET')
pdf_page[NameObject('/Contents')]=writer._add_object(stream)
writer.add_blank_page(width=400,height=600)
with file_path.open('wb') as output: writer.write(output)
doc.current_version=version;doc.save()
chunk=Chunk.objects.create(version=version,ordinal=0,locator="page:1",text="Synthetic evidence 12",normalized="synthetic evidence 12")
from PIL import Image
image_doc=Document.objects.create(organization=org,owner=user,title='تصویر آزمایشی',processing='READY')
image_version=Version.objects.create(document=image_doc,original_name='synthetic.png',storage_key=name+'/synthetic.png',sha256='1'*64,size=0,media_type='image/png',scan_status='CLEAN')
Image.new('RGB',(900,600),(220,235,245)).save(storage_path(image_version.storage_key))
image_doc.current_version=image_version;image_doc.save()
image_chunk=Chunk.objects.create(version=image_version,ordinal=0,locator='page:1',text='متن تصویر آزمایشی',normalized='test')
from app.core.models import Conversation,Message
thread=Conversation.objects.create(organization=org,owner=user)
message=Message.objects.create(conversation=thread,question='آزمون تطبیق عدد',answer='طبق ماده ۹۹ نرخ ۳۰ درصد است.',status='DONE',citations=[str(chunk.pk)])
message.dependencies.add(version)
from app.core.models import AIRequestAttempt
AIRequestAttempt.objects.create(message=message,model='synthetic-browser',status='SUCCEEDED',diagnostics={'retrieval_degraded':'embedding_unavailable'})
session=SessionStore()
session[SESSION_KEY]=str(user.pk)
session[BACKEND_SESSION_KEY]='django.contrib.auth.backends.ModelBackend'
session[HASH_SESSION_KEY]=user.get_session_auth_hash()
session['born']=session['last']=session['mfa_at']=time.time()
session.save()
print(json.dumps({'user':user.pk,'name':name,'session':session.session_key,'org':str(org.id),'chunk':str(chunk.id),'image_chunk':str(image_chunk.id),'thread':str(thread.id)}))
""")
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='msedge',headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1000})
        context.add_cookies([{'name':'sessionid','value':data['session'],'url':'http://127.0.0.1:8000','httpOnly':True}])
        page=context.new_page(); errors=[]
        page.on('console',lambda message:print(message.text) if 'Content Security' in message.text or 'Refused' in message.text else None)
        page.on('pageerror',lambda error:errors.append(str(error)))
        response=page.goto(f"http://127.0.0.1:8000/o/{data['org']}/chat/")
        assert response.status==200 and '/accounts/' not in page.url
        # New journey controls: opt-in recovery and offline submission protection.
        page.locator('.draft-options summary').click()
        page.locator('#remember-draft').check()
        page.locator('#question').fill('پیش‌نویس آزمایشی بازیابی شبکه')
        page.locator('#analysis-mode').select_option('overview')
        page.reload()
        assert page.locator('#question').input_value()=='پیش‌نویس آزمایشی بازیابی شبکه'
        assert page.locator('#analysis-mode').input_value()=='overview'
        assert page.locator('#remember-draft').is_checked()
        context.set_offline(True)
        page.wait_for_function('() => navigator.onLine === false')
        page.locator('#ask-form button[type=submit]').click()
        assert page.locator('#connection-status').is_visible()
        assert page.locator('#question').input_value()=='پیش‌نویس آزمایشی بازیابی شبکه'
        assert not page.locator('#ask-form button[type=submit]').is_disabled()
        context.set_offline(False)
        page.wait_for_function('() => navigator.onLine === true')
        page.locator('.draft-options summary').click()
        page.locator('#discard-draft').click()
        assert page.locator('#question').input_value()==''
        assert page.evaluate("Object.keys(sessionStorage).filter(key=>key.startsWith('danasand-draft:')).length") == 0
        page.locator('.draft-options summary').click()
        page.locator('#analysis-mode').select_option('question')
        assert page.locator('.workspace-assistant').is_visible()
        page.locator('.chat-source-drawer > summary').click()
        assert page.locator('.source-quality-warning').count()==1
        page.locator('[data-close-sources]').click()
        assert not page.locator('.source-picker-panel').is_visible()
        output=Path(__file__).resolve().parents[1]/'var/verification'
        output.mkdir(parents=True,exist_ok=True)
        for theme in ['light','dark']:
            page.locator('html').evaluate('(node,theme)=>node.dataset.theme=theme',theme)
            for width in [1440,768,390]:
                page.set_viewport_size({'width':width,'height':1000})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),(theme,width)
                assert page.locator('#question').is_visible()
                assert page.locator('.chat-transcript').evaluate('(e)=>e.clientHeight >= e.scrollHeight-2'), 'Transcript clips content'
                page.locator('.chat-source-drawer > summary').click()
                assert page.locator('.source-picker-panel').is_visible()
                page.locator('[name=document_ids]').first.check()
                page.locator('[data-close-sources]').click()
                assert page.locator('#question').evaluate('(e)=>document.activeElement===e')
                assert page.locator('.chat-compose').bounding_box()['height'] < 450, ('Composer dominates screen',theme,width,page.locator('.chat-compose').bounding_box()['height'])

                page.wait_for_load_state('networkidle')
                assert page.locator('.profile-link').is_visible(),(theme,width,page.locator('.profile-link').evaluate('(e)=>({display:getComputedStyle(e).display,rect:e.getBoundingClientRect().toJSON()})'))
                page.screenshot(path=str(output/f'chat-polish-{theme}-{width}.png'),full_page=True,animations="disabled")
                page.locator('#guide-restore').click()
                assert page.locator('#assistant-panel').is_visible()
                assert page.locator('#assistant-launcher').get_attribute('aria-expanded')=='true'
                assert page.locator('#assistant-close').evaluate('(e)=>document.activeElement===e')
                bounds=page.locator('#assistant-panel').bounding_box()
                assert bounds['x']>=0 and bounds['x']+bounds['width']<=width
                page.screenshot(path=str(output/f'assistant-{theme}-{width}.png'),full_page=False,animations="disabled")
                page.keyboard.press('Escape')
                assert not page.locator('#assistant-panel').is_visible()
                assert page.locator('#assistant-launcher').evaluate('(e)=>document.activeElement===e')
                page.locator('#assistant-launcher').click()
                page.locator('[data-assistant-focus]').click()
                assert not page.locator('#assistant-panel').is_visible()
                assert page.locator('#question').evaluate('(e)=>document.activeElement===e')
        page.locator('.chat-prompts button').first.click()
        assert page.locator('#question').evaluate('(e)=>document.activeElement===e')
        page.locator('[data-focus-chat]').click()
        assert not page.locator('.chat-threads').is_visible()
        page.locator('[data-focus-chat]').click()
        assert page.locator('.chat-threads').is_visible()
        page.emulate_media(reduced_motion='reduce')
        card=page.locator('.chat-prompts button').first
        assert card.evaluate('(e)=>getComputedStyle(e).transitionDuration')=='0s'
        assert card.evaluate('(e)=>getComputedStyle(e).transform')=='none'
        assert page.locator('.assistant-orb').first.evaluate('(e)=>getComputedStyle(e,"::before").animationName')=='none'
        page.set_viewport_size({'width':320,'height':600})
        page.locator('#assistant-launcher').click()
        bounds=page.locator('#assistant-panel').bounding_box()
        assert bounds['x']>=0 and bounds['y']>=0 and bounds['x']+bounds['width']<=320
        page.locator('#assistant-panel details summary').focus()
        page.keyboard.press('Tab')
        assert not page.locator('#assistant-panel').is_visible(), 'Panel obscures keyboard focus outside it'
        page.set_viewport_size({'width':1440,'height':1000})
        page.locator('[data-focus-chat]').click()
        page.locator('#assistant-launcher').click()
        page.keyboard.press('Escape')
        assert page.locator('body').evaluate('(e)=>e.classList.contains("chat-focus")')
        page.keyboard.press('Escape')
        assert not page.locator('body').evaluate('(e)=>e.classList.contains("chat-focus")')
        page.emulate_media(reduced_motion='no-preference')
        assert page.locator('#ask-progress').get_attribute('role')=='status'
        assert page.locator('#wait-time').get_attribute('aria-live')=='off'
        response=page.goto(f"http://127.0.0.1:8000/o/{data['org']}/evidence/{data['chunk']}/")
        assert response.status==200
        page.locator('canvas[data-rendered-page="1"]').wait_for(timeout=30000)
        assert page.locator('canvas').get_attribute('data-highlight-count')=='1'
        page.locator('[data-pdf-highlight]').click()
        page.wait_for_function("() => document.querySelector('canvas').dataset.highlightCount==='0'")
        page.locator('[data-pdf-highlight]').click()
        page.wait_for_function("() => document.querySelector('canvas').dataset.highlightCount==='1'")
        page.locator('[data-pdf-next]').click()
        page.locator('canvas[data-rendered-page="2"]').wait_for()
        assert page.locator('canvas').get_attribute('data-highlight-count')=='0'
        page.locator('[data-pdf-prev]').click()
        page.locator('canvas[data-rendered-page="1"]').wait_for()
        old_width=page.locator('canvas').evaluate('(e)=>e.width')
        page.locator('[data-pdf-zoom]').click()
        page.wait_for_function('(oldWidth)=>document.querySelector("canvas").width>oldWidth',arg=old_width)
        page.locator('[data-pdf-zoom]').click()
        page.locator('details.panel').evaluate('(node)=>node.open=true')
        assert page.locator('#corrected-text').is_visible()
        assert '????' not in page.locator('main').inner_text()
        for theme in ['light','dark']:
            page.locator('html').evaluate('(node,theme)=>node.dataset.theme=theme',theme)
            for width in [1440,390]:
                page.set_viewport_size({'width':width,'height':1000})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),('evidence',theme,width)
                page.wait_for_timeout(1500)
                page.screenshot(path=str(output/f'evidence-{theme}-{width}.png'),full_page=False,animations="disabled")
        original=page.locator('a[target="_blank"]')
        assert original.count()==1
        pdf_response=context.request.get('http://127.0.0.1:8000'+original.get_attribute('href').split('#')[0])
        assert pdf_response.status==200
        assert pdf_response.headers['content-type']=='application/pdf'
        assert pdf_response.body().startswith(b'%PDF-')
        assert pdf_response.headers['x-frame-options']=='DENY'
        assert "frame-ancestors 'none'" in pdf_response.headers['content-security-policy']
        assert page.locator('canvas[data-rendered-page="1"]').is_visible()
        with page.expect_popup() as popup_event:
            original.click()
        popup=popup_event.value
        popup.wait_for_load_state('domcontentloaded')
        assert '/original/' in popup.url
        popup.close()
        response=page.goto(f"http://127.0.0.1:8000/o/{data['org']}/evidence/{data['image_chunk']}/")
        assert response.status==200
        page.wait_for_function("() => document.querySelector('.evidence-original-image').naturalWidth===900")
        page.locator('[data-image-zoom]').click()
        assert page.locator('[data-image-zoom]').get_attribute('aria-pressed')=='true'
        assert page.locator('.evidence-original-image').evaluate('(e)=>e.clientWidth>e.parentElement.clientWidth')
        page.locator('[data-image-zoom]').click()
        for theme in ['light','dark']:
            page.locator('html').evaluate('(node,theme)=>node.dataset.theme=theme',theme)
            for width in [1440,390]:
                page.set_viewport_size({'width':width,'height':1000})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=str(output/f'evidence-image-{theme}-{width}.png'),full_page=True)
        page.goto(f"http://127.0.0.1:8000/o/{data['org']}/chat/?conversation_id={data['thread']}")
        warning=page.locator('[aria-label="بررسی تطابق اعداد پاسخ"]')
        assert warning.is_visible()
        assert '99' in warning.inner_text() and '30' in warning.inner_text()
        assert page.locator('.message-sources a').count()==1
        assert 'جست‌وجوی جایگزین' in page.locator('.chat-assistant').inner_text()
        page.locator('.message-sources a').first.click()
        assert page.locator('#source-inspector').is_visible()
        page.locator('#inspector-content canvas').wait_for(timeout=30000)
        assert page.locator('#inspector-content').inner_text()
        page.screenshot(path=str(output/'workbench-source.png'),full_page=False)
        page.set_viewport_size({'width':1440,'height':1000})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert page.locator('.chat-main').is_visible()
        page.screenshot(path=str(output/'workbench-source-desktop.png'),full_page=False)
        page.locator('#inspector-close').click()
        assert not page.locator('#source-inspector').is_visible()
        assert page.locator('.message-sources a').first.evaluate('(e)=>document.activeElement===e')
        source_url=page.locator('.message-sources a').first.get_attribute('href')
        page.route('**'+source_url,lambda route:route.fulfill(status=403,body='denied'))
        page.locator('.message-sources a').first.click()
        page.wait_for_function("() => document.getElementById('inspector-status').textContent.includes('ممکن نشد')")
        assert page.locator('#inspector-content').inner_text()==''
        page.locator('#inspector-close').click()
        page.unroute('**'+source_url)
        page.locator('#navigation-toggle').click()
        assert page.locator('#workspace-navigation').is_visible()
        page.locator('#navigation-toggle').click()
        assert not page.locator('#workspace-navigation').is_visible()
        page.locator('#assistant-launcher').click()
        page.locator('#guide-dismiss').click()
        assert not page.locator('.workspace-assistant').is_visible()
        page.locator('#guide-restore').click()
        assert page.locator('#assistant-panel').is_visible()
        page.locator('#assistant-close').click()

        page.screenshot(path=str(output/'answer-numeric-review.png'),full_page=True)
        page.goto(f"http://127.0.0.1:8000/supervisor/organization/{data['org']}/edit/")
        page.locator('[name=budget_amount]').fill('17.50')
        page.locator('[name=budget_currency]').select_option('USD')
        page.locator('[name=reason]').fill('Synthetic budget browser verification')
        page.locator('main button[type=submit]').click()
        page.wait_for_url('**/supervisor/')
        page.goto(f"http://127.0.0.1:8000/supervisor/organization/{data['org']}/edit/")
        assert float(page.locator('[name=budget_amount]').input_value())==17.5
        assert page.locator('[name=budget_currency]').input_value()=='USD'
        page.screenshot(path=str(output/'supervisor-budget.png'),full_page=True)
        # Exercise the assistant's actual browser POST/poll/render flow without a paid call.
        page.goto(f"http://127.0.0.1:8000/o/{data['org']}/chat/")
        page.locator('#guide-restore').click()
        page.locator('#assistant-scope').select_option('selected')
        page.locator('#assistant-question').fill('Synthetic assistant question')
        page.locator('#assistant-ask [type=submit]').click()
        assert 'سند انتخاب کنید' in page.locator('#assistant-status').inner_text()
        page.locator('#assistant-scope').select_option('all')
        requests=[]
        def assistant_response(route):
            requests.append((route.request.method, route.request.post_data or ''))
            if route.request.method == 'POST':
                body=f'<form id="ask-form"><input name="conversation_id" value="{data["thread"]}"></form><section class="request-state" data-created="2026-11-21T12:00:00Z" data-queued-request>در صف پردازش</section>'
            else:
                body=f'<form id="ask-form"><input name="conversation_id" value="{data["thread"]}"></form><article class="chat-assistant" data-created="2026-11-21T12:00:00Z"><div class="source-text">Synthetic verified answer</div><a class="citation" href="/o/{data["org"]}/evidence/{data["chunk"]}/">Synthetic source</a><a class="citation" href="https://evil.invalid/">unsafe</a></article><section class="request-state" data-created="2026-11-20T12:00:00Z">Old failed request must not hide new answer</section>'
            route.fulfill(status=200,content_type='text/html; charset=utf-8',body=body)
        pattern=f'**/o/{data["org"]}/chat/**'
        page.route(pattern,assistant_response)
        page.locator('#assistant-ask [type=submit]').click()
        page.locator('#assistant-result').get_by_text('Synthetic verified answer', exact=True).wait_for(state='visible')
        assert [r[0] for r in requests]==['POST','GET'], requests
        assert 'Synthetic assistant question' in requests[0][1]
        assert 'csrfmiddlewaretoken' in requests[0][1] and 'submission_token' in requests[0][1]
        assert page.locator('#assistant-result a.citation').count()==1
        assert page.locator('#assistant-conversation').is_visible()
        assert page.locator('#assistant-ask [type=submit]').is_enabled()
        page.screenshot(path=str(output/'assistant-operational-1440.png'),full_page=False)
        page.locator('#assistant-new').click()
        assert page.locator('#assistant-result').inner_text()==''
        assert page.locator('#assistant-ask [name=conversation_id]').input_value()==''
        page.unroute(pattern,assistant_response)
        for route in ['/', f'/o/{data["org"]}/', '/supervisor/']:
            response=page.goto('http://127.0.0.1:8000'+route)
            assert response.status==200, (route, response.status)
            for width in [1440,390]:
                page.set_viewport_size({'width':width,'height':1000})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),(route,width)
                name='home' if route=='/' else 'library' if route.startswith('/o/') else 'supervisor'
                page.screenshot(path=str(output/f'engagement-{name}-{width}.png'),full_page=True)
        page.goto('http://127.0.0.1:8000/supervisor/ai-costs/')
        page.locator('details summary').click()
        page.locator('form:has([name=action][value=convert]) [name=amount]').fill('2')
        page.locator('form:has([name=action][value=convert]) [name=currency]').select_option('USDT')
        for width in [1440,390]:
            page.set_viewport_size({'width':width,'height':1000})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),('cost-conversion',width)
            page.screenshot(path=str(output/f'cost-conversion-{width}.png'),full_page=True)
        page.goto(f"http://127.0.0.1:8000/o/{data['org']}/")
        # Find the library using its real navigation link, independent of route shape.
        library_link=page.locator('#workspace-navigation a').filter(has_text='کتابخانه').first
        page.goto('http://127.0.0.1:8000'+library_link.get_attribute('href'))
        page.locator('#title').fill('آزمون حفظ فرم بارگذاری')
        page.locator('#file').set_input_files({'name':'invalid.pdf','mimeType':'application/pdf','buffer':b'not a pdf'})
        token=page.locator('[name=upload_token]').input_value()
        upload_url=page.locator('#upload form').get_attribute('action')
        page.route('**'+upload_url,lambda route:route.abort(),times=1)
        page.locator('#upload button[type=submit]').click()
        page.wait_for_function("() => document.querySelector('[data-upload-status]').textContent.includes('تأیید دریافت نرسید')")
        assert page.locator('#file').evaluate('(node)=>node.files.length')==1
        assert page.locator('#title').input_value()=='آزمون حفظ فرم بارگذاری'
        assert page.locator('[name=upload_token]').input_value()==token
        page.locator('#upload button[type=submit]').click()
        page.wait_for_function("() => document.querySelector('[data-upload-status]').textContent.includes('محتوای فایل')")
        assert page.locator('#file').evaluate('(node)=>node.files.length')==1
        for width in [1440,390]:
            page.set_viewport_size({'width':width,'height':1000})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),('library',width)
            page.screenshot(path=str(output/f'journey-library-{width}.png'),full_page=True)
        assert not errors,errors
        browser.close()
    print('Chat visual checks passed: light/dark at 1440, 768 and 390; no horizontal overflow or JS errors. No AI call.')
finally:
    django("""
import json
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from app.core.models import PlatformSupervisor,Organization,Membership,Role,Document
user=get_user_model().objects.get(pk=%r,username=%r)
assert user.username.startswith('supervisor-smoke-')
org=Organization.objects.get(pk=%r,name=user.username)
from app.documents.storage import delete
for document in Document.objects.filter(organization=org).select_related('current_version'):
    if document.current_version:
        assert document.current_version.storage_key.startswith(user.username+'/')
        delete(document.current_version.storage_key)
from app.core.models import Conversation
Conversation.objects.filter(organization=org).delete()
Document.objects.filter(organization=org).delete()
Membership.objects.filter(organization=org).delete()
Role.objects.filter(organization=org).delete()
from app.core.models import Budget
Budget.objects.filter(organization=org).delete()
org.delete()
Session.objects.filter(session_key=%r).delete()
user.delete()
print(json.dumps({'cleaned':True}))
""" % (data['user'],data['name'],data['org'],data['session']))
