(() => {
  const launch = document.getElementById('assistant-launcher');
  const panel = document.getElementById('assistant-panel');
  if (!launch || !panel) return;
  const close = document.getElementById('assistant-close');
  function toggle(open, restore = true) {
    panel.hidden = !open;
    launch.setAttribute('aria-expanded', String(open));
    if (open) close.focus(); else if (restore) launch.focus();
  }
  launch.addEventListener('click', () => toggle(panel.hidden));
  close.addEventListener('click', () => toggle(false));
  panel.addEventListener('focusout', event => {
    if (!event.relatedTarget && busy) return;
    if (!event.relatedTarget || !event.relatedTarget.closest('.workspace-assistant')) toggle(false, false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !panel.hidden) { toggle(false); event.preventDefault(); event.stopImmediatePropagation(); }
  });
  document.addEventListener('click', event => {
    if (!panel.hidden && !event.target.closest('.workspace-assistant') && !event.target.closest('#guide-restore')) toggle(false, false);
  });
  panel.querySelector('[data-assistant-focus]')?.addEventListener('click', event => {
    const question = document.getElementById('question');
    if (question) { event.preventDefault(); toggle(false, false); question.focus(); question.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'}); }
  });
  let busy = false;
  const form = document.getElementById('assistant-ask');
  if (!form) return;
  const status = document.getElementById('assistant-status');
  const output = document.getElementById('assistant-result');
  const conversation = document.getElementById('assistant-conversation');
  const submit = form.querySelector('[type=submit]');
  const fresh = document.getElementById('assistant-new');
  let timer;
  const finish = () => { busy = false; submit.disabled = false; fresh.disabled = false; form.removeAttribute('aria-busy'); };
  function safeURL(raw) {
    const url = new URL(raw, location.href);
    return url.origin === location.origin && url.pathname.startsWith(new URL(form.action).pathname.replace(/chat\/$/, '')) ? url : null;
  }
  async function display(response, polls = 0) {
    if (!response.ok || !safeURL(response.url)) throw new Error('دسترسی یا نشست شما تغییر کرده است. صفحه را تازه کنید؛ درخواست خودکار تکرار نشد.');
    const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
    const thread = doc.querySelector('#ask-form [name=conversation_id]')?.value;
    if (thread) {
      form.elements.conversation_id.value = thread;
      const url = new URL(form.action); url.searchParams.set('conversation_id', thread);
      conversation.href = url; conversation.hidden = false;
    }
    const error = doc.querySelector('.chat-transcript .notice.error');
    if (error) throw new Error(error.textContent.trim());
    const answer = [...doc.querySelectorAll('.chat-assistant')].pop();
    const answerTime = Date.parse(answer?.dataset.created || '') || 0;
    const states = [...doc.querySelectorAll('.request-state')].filter(node => (Date.parse(node.dataset.created || '') || 0) >= answerTime);
    const pending = states.find(node => node.matches('[data-queued-request]'));
    if (pending) {
      status.textContent = pending.textContent.trim().split('شناسهٔ پیگیری')[0];
      if (!thread || polls >= 40) { status.textContent += ' برای ادامهٔ پیگیری، گفتگو را باز کنید.'; finish(); return; }
      timer = setTimeout(async () => {
        try { await display(await fetch(conversation.href, {credentials:'same-origin', cache:'no-store'}), polls + 1); }
        catch (error) { status.textContent = error.message; finish(); }
      }, 3000);
      return;
    }
    if (states.length) {
      status.textContent = states[states.length - 1].textContent.trim().split('شناسهٔ پیگیری')[0] + ' کنترل لغو یا ادامه در صفحهٔ گفتگو در دسترس است.';
      finish(); return;
    }
    output.replaceChildren();
    if (answer) {
      const text = document.createElement('p');
      text.textContent = answer.querySelector('.source-text')?.innerText || answer.querySelector('.source-text')?.textContent || '';
      output.append(text);
      for (const warning of answer.querySelectorAll('.answer-quality-warning, aside.notice')) {
        const notice = document.createElement('p'); notice.className='notice'; notice.textContent=warning.textContent; output.append(notice);
      }
      for (const source of answer.querySelectorAll('a.citation')) {
        const url = safeURL(source.getAttribute('href')); if (!url) continue;
        const link = document.createElement('a'); link.href=url; link.textContent=source.textContent; link.className='citation'; output.append(link);
      }
      status.textContent = 'پاسخ آماده است؛ منابع را برای بررسی باز کنید.';
    } else { status.textContent = 'پاسخی برای نمایش دریافت نشد. وضعیت را در صفحهٔ گفتگو بررسی کنید.'; }
    finish();
  }
  fresh.addEventListener('click', () => {
    clearTimeout(timer); form.elements.conversation_id.value=''; form.elements.question.value='';
    output.replaceChildren(); status.textContent='گفتگوی تازه آماده است.'; conversation.hidden=true;
    form.elements.question.focus();
  });
  form.addEventListener('submit', async event => {
    event.preventDefault(); if (busy || !form.reportValidity()) return;
    const data = new FormData(form);
    if (data.get('scope') === 'selected') {
      const selected = [...document.querySelectorAll('#ask-form [name=document_ids]:checked')];
      if (!selected.length) { status.textContent='ابتدا در صفحهٔ گفتگو سند انتخاب کنید یا محدوده را تغییر دهید.'; return; }
      selected.forEach(node => data.append('document_ids', node.value));
    }
    data.set('submission_token', crypto.randomUUID());
    busy=true; submit.disabled=true; fresh.disabled=true; form.setAttribute('aria-busy','true');
    output.replaceChildren(); status.textContent='در حال ثبت پرسش و دریافت وضعیت پردازش…';
    try { await display(await fetch(form.action, {method:'POST', body:data, credentials:'same-origin'})); }
    catch (error) { status.textContent=error.message || 'ارتباط قطع شد؛ پیش از ارسال دوباره، سابقهٔ گفتگو را بررسی کنید.'; finish(); }
  });
})();
