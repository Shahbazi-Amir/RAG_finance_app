'use client';

import {useState} from 'react';

export default function SupportContent(){
  const [details,setDetails]=useState('');
  function download(){
    const url=URL.createObjectURL(new Blob([details.trim()],{type:'text/plain;charset=utf-8'}));
    const link=document.createElement('a');
    link.href=url;
    link.download='ragfinance-support.txt';
    link.click();
    window.setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <div className="support-content">
    <section>
      <h3>راهنما</h3>
      <p>برای مشاهدهٔ نشست‌ها، مصرف روزانه و گفت‌وگوهای آرشیوشده، منوی حساب کاربری را باز کنید و «تنظیمات» را انتخاب کنید.</p>
      <p>اگر پاسخ خطا داشت، «تلاش مجدد» را زیر همان پاسخ بزنید.</p>
    </section>
    <section>
      <h3>راه‌های ارتباطی</h3>
      <p>شماره تماس و کانال پشتیبانی هنوز اعلام نشده‌اند.</p>
    </section>
    <section>
      <h3>گزارش مشکل</h3>
      <p>توضیحات را برای ارسال به پشتیبانی آماده کنید. دریافت فایل، تیکت ثبت نمی‌کند.</p>
      <label htmlFor="support-details">شرح مشکل بدون اطلاعات شخصی</label>
      <textarea id="support-details" rows={5} maxLength={2000}
        value={details} onChange={event=>setDetails(event.target.value)}/>
      <button type="button" disabled={!details.trim()} onClick={download}>دریافت فایل گزارش</button>
    </section>
  </div>;
}
