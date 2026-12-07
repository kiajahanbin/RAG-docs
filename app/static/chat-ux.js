(() => {
  const form = document.getElementById('ask-form');
  if (!form) return;
  const drawer = form.querySelector('.chat-source-drawer');
  drawer.querySelector('[data-close-sources]')?.addEventListener('click', () => {
    drawer.open = false; document.getElementById('question').focus();
  });
  drawer.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.stopPropagation(); drawer.open = false; drawer.querySelector('summary').focus(); }
  });
  document.addEventListener('click', event => {
    if (drawer.open && !drawer.contains(event.target)) drawer.open = false;
  });
  const boxes = [...form.querySelectorAll('[name=document_ids]')];
  const field = form.querySelector('#question');
  const mode = form.querySelector('#analysis-mode');
  const status = document.createElement('p');
  status.className = 'composer-validation';
  status.id = 'composer-validation';
  field.setAttribute('aria-describedby', 'mode-help composer-validation');
  status.setAttribute('role','alert');
  status.hidden = true;
  field.before(status);
  const search = form.querySelector('[data-source-search]');
  const normalize = text => text.normalize('NFKC').replace(/ي/g,'ی').replace(/ك/g,'ک').toLocaleLowerCase('fa').trim();
  const refresh = () => {
    const count = boxes.filter(box => box.checked).length;
    const badge = document.getElementById('source-count');
    if (badge) badge.textContent = count.toLocaleString('fa-IR') + ' سند';
    boxes.forEach(box => box.setCustomValidity(''));
    status.hidden = true;
    field.removeAttribute('aria-invalid');
  };
  search?.addEventListener('input', () => {
    let visible = 0;
    boxes.forEach(box => {
      const row = box.closest('label');
      row.hidden = !normalize(row.textContent).includes(normalize(search.value));
      if (!row.hidden) visible++;
    });
    form.querySelector('[data-source-empty]').hidden = visible !== 0;
  });
  form.querySelectorAll('[data-source-action]').forEach(button => button.addEventListener('click', () => {
    boxes.forEach(box => {
      if (button.dataset.sourceAction === 'clear') box.checked = false;
      else if (!box.closest('label').hidden) box.checked = true;
    });
    refresh();
  }));
  boxes.forEach(box => box.addEventListener('change',refresh));
  mode?.addEventListener('change',refresh);
  const resize = () => {
    field.style.height = 'auto';
    field.style.height = Math.min(field.scrollHeight,120) + 'px';
  };
  field.addEventListener('input', () => { resize(); status.hidden = true; field.removeAttribute('aria-invalid'); });
  document.querySelectorAll('[data-question]').forEach(button => button.addEventListener('click',resize));
  form.addEventListener('submit', event => {
    const count = boxes.filter(box => box.checked).length;
    let error = '';
    if (!count) error = boxes.length ? 'برای شروع، حداقل یک سند را انتخاب کنید.' : 'هنوز سند آماده‌ای در دسترس شما نیست. وضعیت پردازش اسناد را بررسی کنید.';
    else if (mode.value === 'compare' && (count < 2 || count > 12)) error = 'برای مقایسه، بین ۲ تا ۱۲ سند انتخاب کنید.';
    else if (!field.value.trim()) error = 'پرسش خود را بنویسید.';
    if (error) {
      event.preventDefault(); event.stopImmediatePropagation();
      status.textContent = error; status.hidden = false;
      if (count === 0 || mode.value === 'compare') {
        drawer.open = true; (search || boxes[0])?.focus();
      } else { field.setAttribute('aria-invalid', 'true'); field.focus(); }
      return;
    }
    form.setAttribute('aria-busy','true');
  }, true);
  let waitTimer;
  form.addEventListener('submit', event => {
    if (event.defaultPrevented) return;
    clearInterval(waitTimer);
    const started = Date.now();
    const elapsed = document.getElementById('wait-time');
    const hint = document.getElementById('wait-help');
    const update = () => {
      const seconds = Math.floor((Date.now() - started) / 1000);
      if (elapsed) elapsed.textContent = 'زمان سپری‌شده: ' + seconds.toLocaleString('fa-IR') + ' ثانیه';
      if (seconds >= 30 && hint) hint.textContent = 'پاسخ بیشتر از معمول زمان برده است. زمان پایان مشخص نیست؛ تحلیل اسناد بلند ممکن است چند دقیقه طول بکشد.';
    };
    update(); waitTimer = setInterval(update, 1000);
  });
  window.addEventListener('pagehide', () => clearInterval(waitTimer));
  window.addEventListener('pageshow', () => {
    clearInterval(waitTimer);
    const elapsed = document.getElementById('wait-time');
    if (elapsed) elapsed.textContent = '';
    const hint = document.getElementById('wait-help');
    if (hint) hint.textContent = 'لطفاً این صفحه را باز نگه دارید؛ ارسال مجدد لازم نیست.';
    form.removeAttribute('aria-busy');
    const submit = form.querySelector('[type=submit]');
    if (submit && submit.dataset.available === 'true') submit.disabled = false;
    const progress = document.getElementById('ask-progress');
    if (progress) progress.hidden = true;
    refresh(); resize();
  });
  const help = document.getElementById('mode-help');
  const descriptions = {
    question: 'پاسخ متمرکز با شواهد مرتبط از اسناد انتخابی.',
    overview: 'مرور سریع بخش‌های منتخب؛ مناسب برای آشنایی اولیه با سند.',
    summary: 'خلاصهٔ همهٔ بخش‌ها در محدودهٔ ظرفیت؛ برای اسناد بلند زمان بیشتری لازم است.',
    compare: 'حداقل دو سند انتخاب کنید؛ شباهت‌ها و تفاوت‌ها با ارجاع بررسی می‌شوند.'
  };
  const updateHelp = () => { if (help) help.textContent = descriptions[mode.value] || ''; };
  mode.addEventListener('change',updateHelp);
  document.querySelectorAll('[data-question]').forEach(button => button.addEventListener('click',updateHelp));
  const threadSearch = document.getElementById('thread-search');
  threadSearch?.addEventListener('input', () => {
    let shown = 0;
    document.querySelectorAll('.chat-thread').forEach(thread => {
      thread.hidden = !normalize(thread.textContent).includes(normalize(threadSearch.value));
      if (thread.closest('.thread-row')) thread.closest('.thread-row').hidden = thread.hidden;
      if (!thread.hidden) shown++;
    });
    document.getElementById('thread-empty').hidden = shown > 0 || !threadSearch.value.trim();
  });
  const focusButton = document.querySelector('[data-focus-chat]');
  const setFocus = enabled => {
    document.body.classList.toggle('chat-focus',enabled);
    focusButton?.setAttribute('aria-pressed',String(enabled));
    if (focusButton) focusButton.textContent = enabled ? 'خروج از تمرکز' : 'حالت تمرکز';
  };
  focusButton?.addEventListener('click', () => setFocus(!document.body.classList.contains('chat-focus')));
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && document.getElementById('assistant-panel')?.hidden !== false) setFocus(false); });
  document.body.classList.add('conversation-page');
  updateHelp(); refresh(); resize();
})();
// Refresh only an idle queue view; never discard an unsent question or active form.
if (document.querySelector('[data-queued-request]')) {
  let dirty=false;
  const composerForm=document.getElementById('ask-form');
  composerForm?.addEventListener('input',()=>{dirty=true;});
  composerForm?.addEventListener('change',()=>{dirty=true;});
  setInterval(() => {
    const form=document.getElementById('ask-form');
    if (!dirty && !document.hidden && !document.getElementById('question')?.value.trim()
        && !form?.contains(document.activeElement) && !document.querySelector('form[aria-busy="true"]')) {
      location.reload();
    }
  }, 10000);
}
