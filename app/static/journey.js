/* Opt-in, tab-local drafts. No source text, answers or credentials are persisted. */
(() => {
  document.querySelector('form[action$="/logout/"]')?.addEventListener('submit',()=>{
    try{Object.keys(sessionStorage).filter(name=>name.startsWith('danasand-draft:')).forEach(name=>sessionStorage.removeItem(name));}catch{}
  });
  const form=document.getElementById('ask-form');
  if(!form)return;
  const field=form.querySelector('#question'),mode=form.querySelector('#analysis-mode');
  const remember=document.getElementById('remember-draft'),status=document.getElementById('draft-status');
  const boxes=[...form.querySelectorAll('[name=document_ids]')];
  const key='danasand-draft:'+form.dataset.draftKey;
  const submission=form.querySelector('[name=submission_token]'),freshToken=submission.value;
  let expiry;
  const remove=()=>{try{sessionStorage.removeItem(key);}catch{}};
  const expireAfter=delay=>{clearTimeout(expiry);expiry=setTimeout(()=>{remove();status.textContent='مهلت نگهداری پیش‌نویس پایان یافت؛ متن فعلی هنوز در صفحه است.';},Math.max(0,delay));};
  const save=(pending=false)=>{
    if(!remember.checked)return;
    try{
      sessionStorage.setItem(key,JSON.stringify({question:field.value,mode:mode.value,
        documents:boxes.filter(box=>box.checked).map(box=>box.value),time:Date.now(),pending,submissionToken:submission.value}));
      expireAfter(3600000);
      status.textContent='پیش‌نویس در همین برگه نگهداری شد.';
    }catch{status.textContent='ذخیره در این مرورگر ممکن نیست؛ پیش از خروج متن را کپی کنید.';}
  };
  try{
    // Expired drafts from all conversations of this tab are removed.
    for(const name of Object.keys(sessionStorage).filter(name=>name.startsWith('danasand-draft:'))){
      try{const row=JSON.parse(sessionStorage.getItem(name));if(!row.time || Date.now()-row.time>3600000)sessionStorage.removeItem(name);}catch{sessionStorage.removeItem(name);}
    }
    const draft=JSON.parse(sessionStorage.getItem(key)||'null');
    if(draft && typeof draft.question==='string' && Array.isArray(draft.documents)){
      remember.checked=true;
      expireAfter(3600000-(Date.now()-draft.time));
      if(!field.value){
        field.value=draft.question.slice(0,4000);
        if([...mode.options].some(option=>option.value===draft.mode))mode.value=draft.mode;
        boxes.forEach(box=>{box.checked=draft.documents.includes(box.value);});
        if(draft.pending && /^[0-9a-f-]{36}$/i.test(draft.submissionToken||''))submission.value=draft.submissionToken;
        field.dispatchEvent(new Event('input',{bubbles:true}));
        mode.dispatchEvent(new Event('change',{bubbles:true}));
      }
      status.textContent=draft.pending?'پیش‌نویس بازیابی شد؛ پیش از ارسال دوباره، تاریخچهٔ گفتگو را بررسی کنید.':'پیش‌نویس بازیابی شد؛ اسناد انتخابی را بررسی کنید.';
    }
  }catch{remove();}
  remember.addEventListener('change',()=>{if(remember.checked)save();else{clearTimeout(expiry);remove();status.textContent='نگهداری پیش‌نویس خاموش شد.';}});
  const edited=event=>{if(event.target===field || event.target===mode || boxes.includes(event.target))submission.value=freshToken;save();};
  form.addEventListener('input',edited);form.addEventListener('change',edited);
  document.getElementById('discard-draft').addEventListener('click',()=>{
    clearTimeout(expiry);remove();remember.checked=false;field.value='';field.dispatchEvent(new Event('input',{bubbles:true}));
    status.textContent='پیش‌نویس پاک شد.';field.focus();
  });
  const connection=document.getElementById('connection-status');
  const network=()=>{connection.hidden=navigator.onLine;connection.textContent='ارتباط شبکه قطع است. متن شما در صفحه باقی می‌ماند؛ پس از اتصال، ارسال کنید.';};
  window.addEventListener('online',network);window.addEventListener('offline',network);network();
  form.addEventListener('submit',event=>{
    if(!navigator.onLine){event.preventDefault();event.stopImmediatePropagation();form.removeAttribute('aria-busy');network();save();return;}
    if(!event.defaultPrevented)save(true);
  },true);
})();

(() => {
  const form=document.querySelector('#upload form');if(!form)return;
  const status=form.querySelector('[data-upload-status]'),progress=form.querySelector('[data-upload-progress]');
  const button=form.querySelector('[type=submit]');let busy=false;
  form.addEventListener('submit',event=>{
    event.preventDefault();if(busy)return;
    status.hidden=false;
    if(!navigator.onLine){status.textContent='شبکه قطع است؛ فایل و عنوان در همین صفحه باقی می‌مانند. پس از اتصال دوباره تلاش کنید.';return;}
    const payload=new FormData(form);
    busy=true;button.disabled=true;form.setAttribute('aria-busy','true');
    progress.hidden=false;progress.removeAttribute('value');
    status.textContent='در حال ارسال فایل؛ تا دریافت تأیید، این صفحه را باز نگه دارید.';
    const xhr=new XMLHttpRequest();xhr.open('POST',form.action);xhr.setRequestHeader('Accept','application/json');xhr.timeout=180000;
    xhr.upload.onprogress=event=>{
      if(event.lengthComputable){progress.value=event.loaded/event.total*100;
        status.textContent=event.loaded===event.total?'ارسال فایل انجام شد؛ در انتظار تأیید دریافت سرور…':'در حال ارسال فایل: '+Math.round(progress.value).toLocaleString('fa-IR')+'٪';}
    };
    const failed=()=>{status.textContent='تأیید دریافت نرسید. فایل در صفحه باقی است؛ تلاش مجدد همین فرم، سند تکراری ایجاد نمی‌کند.';};
    xhr.onerror=failed;xhr.ontimeout=failed;
    xhr.onload=()=>{
      try{
        const data=JSON.parse(xhr.responseText);
        if(xhr.status===200 && data.url){
          const target=new URL(data.url,location.href);if(target.origin!==location.origin)throw Error('origin');
          status.textContent='فایل دریافت شد؛ انتقال به وضعیت پردازش…';location.assign(target.href);
        }else status.textContent=data.error || 'بارگذاری پذیرفته نشد؛ دسترسی و ورود به حساب را بررسی کنید.';
      }catch{status.textContent='دریافت نتیجه ممکن نشد؛ ورود به حساب و کتابخانه را بررسی کنید. فایل در همین صفحه باقی است.';}
    };
    xhr.onloadend=()=>{busy=false;button.disabled=false;form.removeAttribute('aria-busy');progress.hidden=true;};
    xhr.send(payload);
  });
})();
