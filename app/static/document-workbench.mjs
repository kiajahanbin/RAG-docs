import {matchingItems} from './evidence-match.mjs';
const panel=document.getElementById('source-inspector');
if(panel){
 const workspace=document.querySelector('.chat-workspace'),content=document.getElementById('inspector-content'),status=document.getElementById('inspector-status'),close=document.getElementById('inspector-close'),full=document.getElementById('inspector-link');
 let controller, pdfTask, renderTask, origin, sequence=0;
 const reset=()=>{controller?.abort();renderTask?.cancel();pdfTask?.destroy();pdfTask=null;renderTask=null;content.replaceChildren();};
 function dismiss(){sequence++;reset();panel.hidden=true;workspace.classList.remove('has-inspector');document.querySelector('.chat-main').inert=false;document.querySelector('.chat-threads').inert=false;origin?.focus();}
 close.addEventListener('click',dismiss);
 panel.addEventListener('keydown',event=>{
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();dismiss();}
  if(event.key==='Tab'){
   const items=[close,full];
   if(event.shiftKey && document.activeElement===items[0]){event.preventDefault();items.at(-1).focus();}
   else if(!event.shiftKey && document.activeElement===items.at(-1)){event.preventDefault();items[0].focus();}
  }
 });
 const paragraph=text=>{const p=document.createElement('p');p.textContent=text;content.append(p);return p;};
 document.querySelectorAll('.message-sources a.citation').forEach(link=>link.addEventListener('click',async event=>{
  if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
  event.preventDefault();origin=link;const current=++sequence;reset();controller=new AbortController();
  panel.hidden=false;workspace.classList.add('has-inspector');document.querySelector('.chat-main').inert=true;document.querySelector('.chat-threads').inert=true;close.focus();full.href=link.href;status.textContent='در حال بررسی دسترسی و دریافت منبع…';
  try{
   const response=await fetch(link.href,{signal:controller.signal,credentials:'same-origin',cache:'no-store'});
   if(!response.ok || response.redirected)throw new Error('unavailable');
   const doc=new DOMParser().parseFromString(await response.text(),'text/html');
   if(current!==sequence)return;
   const source=doc.querySelector('#evidence-source');if(!source)throw new Error('unavailable');
   document.getElementById('inspector-title').textContent=doc.querySelector('h1')?.textContent||'منبع پاسخ';
   status.textContent=doc.querySelector('.page-heading p')?.textContent||'متن شاهد';
   const warning=doc.querySelector('.notice[role=alert]');if(warning)paragraph(warning.textContent).className='notice';
   paragraph(source.textContent);
   const preview=doc.querySelector('[data-pdf-url]'),img=doc.querySelector('.evidence-original-image');
   if(img){const url=new URL(img.getAttribute('src'),location.href);if(url.origin!==location.origin)throw new Error('origin');const image=document.createElement('img');image.src=url.href;image.alt='اصل تصویر برای تطبیق با شاهد';content.append(image);}
   if(!preview)return;
   const pdfjs=await import('./vendor/pdfjs/build/pdf.mjs');if(current!==sequence)return;
   pdfjs.GlobalWorkerOptions.workerSrc=new URL('./vendor/pdfjs/build/pdf.worker.mjs',import.meta.url).href;
   const url=new URL(preview.dataset.pdfUrl,location.href);if(url.origin!==location.origin)throw new Error('origin');
   const asset=name=>new URL('./vendor/pdfjs/'+name+'/',import.meta.url).href;
   pdfTask=pdfjs.getDocument({url:url.href,cMapUrl:asset('cmaps'),cMapPacked:true,standardFontDataUrl:asset('standard_fonts'),wasmUrl:asset('wasm')});
   const pdf=await pdfTask.promise;if(current!==sequence)return;
   const page=await pdf.getPage(Number(preview.dataset.page)||1);if(current!==sequence)return;
   const viewport=page.getViewport({scale:Math.min(2,Math.max(240,content.clientWidth)/page.getViewport({scale:1}).width)});
   const canvas=document.createElement('canvas');canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height);canvas.setAttribute('aria-label','صفحهٔ اصلی سند');canvas.setAttribute('role','img');content.append(canvas);
   renderTask=page.render({canvasContext:canvas.getContext('2d'),viewport});await renderTask.promise;if(current!==sequence)return;
   const text=await page.getTextContent();if(current!==sequence)return;
   const matches=matchingItems(text.items,source.textContent),ctx=canvas.getContext('2d');
   ctx.fillStyle='rgba(255,190,0,.32)';
   for(const index of matches){const item=text.items[index],t=pdfjs.Util.transform(viewport.transform,item.transform),h=Math.hypot(t[2],t[3]);const style=text.styles[item.fontName]||{};ctx.save();ctx.translate(t[4],t[5]);ctx.rotate(Math.atan2(t[1],t[0]));ctx.fillRect(0,-h*(style.ascent??.8),item.width*viewport.scale,h);ctx.restore();}
   canvas.dataset.highlightCount=String(matches.length);
   paragraph(matches.length?'عبارت منطبق با شاهد به رنگ زرد مشخص شده است.':'تطبیق مطمئن برای برجسته‌سازی پیدا نشد؛ متن و تصویر را بررسی کنید.');
  }catch(error){if(current!==sequence || error.name==='AbortError')return;status.textContent='دریافت کامل منبع ممکن نشد؛ دسترسی یا اتصال را بررسی کنید و از پیوند بررسی کامل استفاده کنید.';}
 }));
 window.addEventListener('pagehide',()=>{sequence++;reset();});
}
