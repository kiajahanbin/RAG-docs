(() => {
 const toggle=document.getElementById('navigation-toggle'), nav=document.getElementById('workspace-navigation');
 if(toggle && nav) {
  const set=open=>{nav.hidden=!open;toggle.setAttribute('aria-expanded',String(open));};
  set(!document.body.classList.contains('conversation-page'));
  toggle.addEventListener('click',()=>set(nav.hidden));
 }
 const threads=document.querySelector('.chat-threads');
 const compact=matchMedia('(max-width:900px)');
 const sizeThreads=()=>{if(threads)threads.open=!compact.matches;};
 sizeThreads(); compact.addEventListener('change',sizeThreads);
 const guide=document.querySelector('.workspace-assistant');
 const restore=document.getElementById('guide-restore');
 const hide=value=>{if(guide)guide.hidden=value;try{sessionStorage.setItem('guide-hidden',String(value));}catch{}};
 try{if(guide)guide.hidden=sessionStorage.getItem('guide-hidden')==='true';}catch{}
 document.getElementById('guide-dismiss')?.addEventListener('click',()=>{hide(true);restore?.focus();});
 restore?.addEventListener('click',()=>{hide(false);const launch=document.getElementById('assistant-launcher');if(launch?.getAttribute('aria-expanded')!=='true')launch?.click();else document.getElementById('assistant-close')?.focus();});
})();
