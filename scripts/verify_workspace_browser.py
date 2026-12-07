"""Exercise the new workspace with disposable data, without sending text to AI."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from smoke_docker import django, STATE, ROOT

data=json.loads(STATE.read_text(encoding='utf-8'))
fixture=django('''
import json
from django.contrib.auth import get_user_model
from app.core.models import Document,Membership,Conversation,Message
doc=Document.objects.get(pk=%r)
assert doc.processing=='READY',doc.processing
owner=doc.owner
assert owner.username.startswith('local-smoke-')
member=Membership.objects.get(user=owner,organization=doc.organization)
users=[]
for index in range(2):
    user,_=get_user_model().objects.get_or_create(username=owner.username+'-reader-'+str(index))
    Membership.objects.get_or_create(user=user,organization=doc.organization,defaults={'role':member.role})
    users.append(user.pk)
thread=Conversation.objects.create(owner=owner,organization=doc.organization,title='گفتگوی آزمایشی')
message=Message.objects.create(conversation=thread,question='بودجه پروژه چقدر است؟',answer='بودجه پروژه ۱۲۳ واحد است.',status='DONE',citations=[str(doc.current_version.chunks.first().pk)])
message.dependencies.add(doc.current_version)
pending=Message.objects.create(conversation=thread,question='pending test',status='PENDING')
pending.dependencies.add(doc.current_version)
print(json.dumps({'thread':str(thread.pk),'users':users}))
''' % data['doc'])
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='msedge',headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1000})
        context.add_cookies([{'name':'sessionid','value':data['session'],'url':'http://127.0.0.1:8000','httpOnly':True}])
        page=context.new_page();errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        base=f"http://127.0.0.1:8000/o/{data['org']}/"
        response=page.goto(base+'chat/?conversation_id='+fixture['thread'])
        assert response.status==200
        assert page.locator('.chat-user').count()==1
        assert page.locator('.chat-assistant').count()==1
        assert page.locator('.citation').count()==1
        assert page.locator('.request-state form').count()==1
        page.locator('.request-state form button').click()
        assert page.locator('.request-state form').count()==0

        page.locator('#thread-search').fill('no-matching-thread-zzzz')
        assert page.locator('#thread-empty').is_visible()
        assert page.locator('.chat-thread:visible').count()==0
        page.locator('#thread-search').fill('')
        page.locator('[data-focus-chat]').click()
        assert page.locator('[data-focus-chat]').get_attribute('aria-pressed')=='true'
        assert page.locator('.chat-threads').is_hidden()
        page.keyboard.press('Escape')
        assert page.locator('.chat-threads').is_visible()
        page.locator('#analysis-mode').select_option('summary')
        assert page.locator('#mode-help').inner_text()
        page.locator('#analysis-mode').select_option('question')

        drawer=page.locator('.chat-source-drawer')
        drawer.evaluate('(node) => node.open = true')
        search=page.locator('[data-source-search]')
        search.fill('nonexistent-source-zzzz')
        assert page.locator('[data-source-empty]').is_visible()
        search.fill('')
        page.locator('[data-source-action=clear]').click()
        page.locator('#question').fill('test question')
        page.locator('#ask-form button[type=submit]').click()
        assert page.locator('.composer-validation').is_visible()
        assert page.locator('#ask-progress').is_hidden()
        page.locator('[data-source-action=select]').click()
        page.locator('#analysis-mode').select_option('compare')
        page.locator('#ask-form button[type=submit]').click()
        assert page.locator('.composer-validation').is_visible()
        assert page.locator('#ask-progress').is_hidden()
        page.locator('#analysis-mode').select_option('question')
        page.locator('#theme-toggle').click()
        page.screenshot(path=str(ROOT/'var/verification/chat-ux-dark.png'),full_page=True,animations="disabled")
        page.locator('#theme-toggle').click()
        for width in (1440,768,390):
            page.set_viewport_size({'width':width,'height':1000})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),width
            page.screenshot(path=str(ROOT/f'var/verification/chat-{width}.png'),full_page=True,animations="disabled")
        page.goto(base+'chat/')
        page.set_viewport_size({'width':1440,'height':1000})
        page.locator('.chat-source-drawer').evaluate('(node) => node.open = false')
        page.screenshot(path=str(ROOT/'var/verification/chat-redesign-welcome.png'),full_page=True,animations='disabled')
        assert page.locator('.chat-prompts button').count()==2
        page.goto(base)
        page.goto(base+f"documents/{data['doc']}/")
        page.locator('[data-add-tag]').first.click()
        assert page.locator('input[name="labels"]').input_value()
        for user in fixture['users']:
            page.locator(f'input[name="user_ids"][value="{user}"]').check()
        form=page.locator('form').filter(has=page.locator('input[name="user_ids"]')).first
        assert form.locator('input[name="user_ids"]:checked').count()==2
        form.locator('input[name="actions"][value="document.query"]').check()
        form.locator('button[type="submit"]').click()
        assert page.locator('.error').count()==0
        assert not errors,errors
        browser.close()
    print('Workspace: thread, citations, 3 viewport widths, tag chips and bulk collaborator submission passed.')
finally:
    django('''
import json
from django.contrib.auth import get_user_model
from app.core.models import Membership
Membership.objects.filter(user_id__in=%r,user__username__startswith='local-smoke-').delete()
get_user_model().objects.filter(pk__in=%r,username__startswith='local-smoke-').delete()
print(json.dumps({'removed_readers':True}))
''' % (fixture['users'],fixture['users']))
