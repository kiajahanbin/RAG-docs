import {matchingItems} from './evidence-match.mjs';
import * as pdfjs from './vendor/pdfjs/build/pdf.mjs';
pdfjs.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdfjs/build/pdf.worker.mjs', import.meta.url).href;
const root = document.querySelector('[data-pdf-url]');
if (root) {
 const status = root.querySelector('[data-pdf-status]'), input = root.querySelector('[data-pdf-page]');
 const canvas = root.querySelector('canvas'), container = root.querySelector('.pdf-canvas-scroll');
 let highlight = true;
 const matchStatus=root.querySelector('[data-pdf-match]');
 const evidence=document.querySelector('#evidence-source').innerText;
 let doc, number = Number(root.dataset.page) || 1, zoom = 1, active, revision = 0;
 const asset = name => new URL('./vendor/pdfjs/' + name + '/', import.meta.url).href;
 async function render() {
  const current = ++revision;
  if (active) { active.cancel(); try { await active.promise; } catch {} }
  status.textContent = 'در حال نمایش صفحه…';
  try {
   const page = await doc.getPage(number);
   if (current !== revision) return;
   const base = page.getViewport({scale:1});
   const scale = Math.min(3, Math.max(.2, container.clientWidth / base.width) * zoom);
   const viewport = page.getViewport({scale});
   canvas.width = Math.ceil(viewport.width); canvas.height = Math.ceil(viewport.height);
   active = page.render({canvasContext:canvas.getContext('2d'),viewport});
   await active.promise;
   if (current !== revision) return;
   let matches=[];
   try {
    const text=await page.getTextContent();
    if(current!==revision) return;
    if(number===Number(root.dataset.page)) matches=matchingItems(text.items,evidence);
    if(highlight && matches.length) {
     const ctx=canvas.getContext('2d');
     ctx.save();ctx.fillStyle='rgba(255,190,0,.32)';
     for(const index of matches) {
      const item=text.items[index];
      const transform=pdfjs.Util.transform(viewport.transform,item.transform);
      const angle=Math.atan2(transform[1],transform[0]);
      const height=Math.hypot(transform[2],transform[3]);
      const style=text.styles[item.fontName] || {};
      const ascent=style.ascent ?? (style.descent ? 1+style.descent : .8);
      ctx.save();ctx.translate(transform[4],transform[5]);ctx.rotate(angle);
      ctx.fillRect(0,-height*ascent,item.width*viewport.scale,height);
      ctx.restore();
     }
     ctx.restore();
    }
    matchStatus.textContent=matches.length
     ? (highlight ? 'بخش‌های منطبق با متن شاهد با رنگ زرد مشخص شده‌اند.' : 'برجسته‌سازی خاموش است.')
     : 'تطبیق مطمئن متن شاهد در این صفحه پیدا نشد؛ متن و تصویر را کنار هم بررسی کنید.';
   } catch {
    matchStatus.textContent='محل شاهد قابل تشخیص نیست؛ متن و تصویر را کنار هم بررسی کنید.';
   }
   if(current!==revision) return;
   canvas.dataset.highlightCount=String(highlight ? matches.length : 0);
   canvas.dataset.renderedPage = String(number);
   input.value = number;
   root.querySelector('[data-pdf-prev]').disabled = number === 1;
   root.querySelector('[data-pdf-next]').disabled = number === doc.numPages;
   status.textContent = `صفحهٔ ${number} از ${doc.numPages}`;
  } catch (error) {
   if (error.name !== 'RenderingCancelledException') status.textContent = 'نمایش این صفحه ممکن نشد؛ از دکمهٔ بازکردن یا دریافت اصل فایل استفاده کنید.';
  }
 }
 try {
  doc = await pdfjs.getDocument({url:root.dataset.pdfUrl,isEvalSupported:false,enableXfa:false,cMapUrl:asset('cmaps'),cMapPacked:true,standardFontDataUrl:asset('standard_fonts'),wasmUrl:asset('wasm')}).promise;
  number = Math.max(1,Math.min(doc.numPages,number));
  input.max = doc.numPages;
  root.querySelector('[data-pdf-total]').textContent = `از ${doc.numPages}`;
  root.querySelector('[data-pdf-prev]').onclick = () => { if(number>1){number--;render();} };
  root.querySelector('[data-pdf-next]').onclick = () => { if(number<doc.numPages){number++;render();} };
  input.onchange = () => {number=Math.max(1,Math.min(doc.numPages,Number(input.value)||1));render();};
  root.querySelector('[data-pdf-zoom]').onclick = () => {zoom=zoom===1?1.5:1;render();};
  root.querySelector('[data-pdf-highlight]').onclick = event => {
   highlight=!highlight;
   event.currentTarget.setAttribute('aria-pressed',String(highlight));
   event.currentTarget.textContent=highlight?'برجسته‌سازی شاهد: روشن':'برجسته‌سازی شاهد: خاموش';
   render();
  };
  let timer;
  new ResizeObserver(() => {clearTimeout(timer);timer=setTimeout(render,150);}).observe(container);
  await render();
 } catch { status.textContent = 'پیش‌نمایش در دسترس نیست؛ فایل اصلی را باز کنید یا دریافت کنید.'; }
}
