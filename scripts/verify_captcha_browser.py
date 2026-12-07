from pathlib import Path
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser=p.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page(viewport={'width':390,'height':950})
    errors=[]
    page.on('pageerror',lambda error: errors.append(str(error)))
    page.goto('http://127.0.0.1:8000/accounts/login/')
    page.locator('#captcha-image').wait_for()
    assert page.locator('#captcha-image').evaluate('(img) => img.complete && img.naturalWidth === 260')
    audio_url=page.locator('#captcha-audio').get_attribute('src')
    audio=page.request.get('http://127.0.0.1:8000'+audio_url)
    assert audio.status==200 and audio.body().startswith(b'RIFF')
    old=page.locator('#challenge-id').input_value()
    page.locator('[name=username]').fill('test-refresh')
    page.locator('[name=password]').fill('not-a-real-password')
    page.locator('#captcha-refresh').click()
    page.wait_for_function("(old) => document.getElementById('challenge-id').value !== old",arg=old)
    assert page.locator('[name=username]').input_value()=='test-refresh'
    assert page.locator('[name=password]').input_value()=='not-a-real-password'
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.locator('[name=password]').fill('')
    Path('var/verification').mkdir(parents=True,exist_ok=True)
    page.screenshot(path='var/verification/login-captcha.png',full_page=True)
    assert not errors, errors
    browser.close()
print('PASS: mobile CAPTCHA image, refresh, retained input, no overflow or JS errors.')
