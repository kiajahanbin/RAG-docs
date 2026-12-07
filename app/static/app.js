const toggle = document.getElementById('theme-toggle');
document.querySelectorAll('[data-check-all]').forEach(button=>button.addEventListener('click',()=>{
  const inputs=[...button.closest('form').querySelectorAll('input[type=checkbox]')].filter(input=>input.name===button.dataset.checkAll);
  const checked=inputs.some(input=>!input.checked);inputs.forEach(input=>{input.checked=checked;});
}));
document.querySelectorAll('[data-add-tag]').forEach(button=>button.addEventListener('click',()=>{
  const form=button.closest('form');const field=form.querySelector('[name=labels]');
  const tags=field.value.split(/[,،]/).map(value=>value.trim()).filter(Boolean);
  if(!tags.includes(button.dataset.addTag))tags.push(button.dataset.addTag);
  field.value=tags.join(', ');form.querySelector('[data-tag-status]').textContent='برچسب اضافه شد؛ برای ثبت، ذخیره کنید.';
}));
document.querySelectorAll('[data-copy-answer]').forEach(button=>button.addEventListener('click',async()=>{
  const message=button.closest('.chat-message');const status=message.querySelector('[data-copy-status]');
  const sources=[...message.querySelectorAll('.message-sources a.citation')].map(link=>link.textContent.trim()+' — '+link.href);
  try{await navigator.clipboard.writeText(message.querySelector('.source-text').innerText+(sources.length?'\n\nمنابع:\n'+sources.join('\n'):''));status.textContent='پاسخ همراه منابع کپی شد';}
  catch{status.textContent='کپی خودکار در دسترس نیست؛ متن پاسخ را انتخاب کنید.';}
}));
document.querySelectorAll('[data-question]').forEach(button=>button.addEventListener('click',()=>{
  const field=document.getElementById('question');field.value=button.dataset.question;
  document.getElementById('analysis-mode').value=button.dataset.mode || 'question';
  field.focus();
}));
const composer=document.getElementById('question');
composer?.addEventListener('keydown',event=>{
  if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){
    event.preventDefault();
    const submit=composer.form.querySelector('button[type=submit]');
    if(submit&&!submit.disabled)composer.form.requestSubmit(submit);
  }
});
const transcript=document.getElementById('chat-transcript');if(transcript&&transcript.querySelector('.chat-message'))transcript.scrollTop=transcript.scrollHeight;
if(matchMedia('(max-width:767px)').matches)document.querySelector('.chat-threads')?.removeAttribute('open');
try { document.documentElement.dataset.theme = localStorage.getItem('danasand-theme') || 'light'; } catch {}
toggle?.addEventListener('click', () => {
  const theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem('danasand-theme', theme); } catch {}
});
document.querySelectorAll('nav a').forEach(link => {
  if (link.pathname === location.pathname) link.setAttribute('aria-current', 'page');
});
document.getElementById('ask-form')?.addEventListener('submit', (event) => {
  const form = event.currentTarget;
  if (!form.querySelector('input[name="document_ids"]:checked')) {
    event.preventDefault();
    const first = form.querySelector('input[name="document_ids"]');
    if (first) {
      first.setCustomValidity('حداقل یک سند را انتخاب کنید.');
      first.reportValidity();
      form.addEventListener('change', () => first.setCustomValidity(''), {once: true});
    }
    return;
  }
  form.querySelector('button[type="submit"]').disabled = true;
  document.getElementById('ask-progress').hidden = false;
});

document.getElementById('captcha-refresh')?.addEventListener('click', async (event) => {
  const button = event.currentTarget;
  const status = document.getElementById('captcha-status');
  const form = button.closest('form');
  button.disabled = true;
  status.textContent = 'در حال دریافت تصویر جدید…';
  try {
    const response = await fetch(button.dataset.url, {
      method: 'POST', credentials: 'same-origin',
      headers: {'X-CSRFToken': form.querySelector('[name="csrfmiddlewaretoken"]').value}
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'دریافت تصویر انجام نشد.');
    document.getElementById('challenge-id').value = data.id;
    document.getElementById('captcha-image').src = data.image_url;
    const audio = document.getElementById('captcha-audio');
    if (audio) { audio.pause(); audio.src=data.audio_url; audio.load(); }
    const answer = document.getElementById('challenge-answer');
    answer.value = '';
    answer.focus();
    status.textContent = 'تصویر جدید آماده است.';
  } catch (error) {
    status.textContent = error.message || 'ارتباط برقرار نشد؛ صفحه را تازه کنید.';
  } finally { button.disabled = false; }
});

(() => {
  const node = document.getElementById('document-progress');
  if (!node) return;
  let count = 0;
  const poll = async () => {
    if (++count > 120) { node.textContent = 'برای بررسی دوباره، صفحه را تازه کنید.'; return; }
    try {
      const response = await fetch(node.dataset.url, {credentials:'same-origin', headers:{Accept:'application/json'}});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) { node.textContent='برای مشاهدهٔ وضعیت دوباره وارد شوید یا صفحه را تازه کنید.'; return; }
      const data=await response.json();
      node.textContent=[data.label,data.job_label,data.error].filter(Boolean).join(' · ');
      const guidance=document.getElementById('document-next-step');
      if(guidance)guidance.textContent=data.guidance || '';
      if (data.processing==='READY' && node.dataset.initial!=='READY') { location.reload(); return; }
      if (data.terminal) return;
    } catch { node.textContent='ارتباط موقتاً قطع شده؛ بررسی مجدد انجام می‌شود.'; }
    setTimeout(poll,5000);
  };
  poll();
})();
