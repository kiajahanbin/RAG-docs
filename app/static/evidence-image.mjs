const root=document.querySelector('.evidence-image-viewer');
if(root){
 const img=root.querySelector('img'),status=root.querySelector('[data-image-status]');
 const button=root.querySelector('[data-image-zoom]');
 const loaded=()=>{
  if(!img.naturalWidth){failed();return;}
  status.textContent='تصویر اصلی؛ برای بررسی جزئیات از بزرگ‌نمایی استفاده کنید.';
  button.disabled=false;
 };
 const failed=()=>{
  status.textContent='نمایش تصویر ممکن نشد؛ صفحه را تازه کنید یا اصل فایل را دریافت کنید.';
  button.disabled=true;
 };
 button.disabled=true;
 img.addEventListener('load',loaded);img.addEventListener('error',failed);
 if(img.complete) loaded();
 button.addEventListener('click',()=>{
  const expanded=root.classList.toggle('is-zoomed');
  button.setAttribute('aria-pressed',String(expanded));
  button.textContent=expanded?'اندازهٔ متناسب با صفحه':'بزرگ‌نمایی تصویر';
 });
}
