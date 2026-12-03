'use client';

import {useState} from 'react';

export default function IssueReport(){
  const [details,setDetails]=useState('');
  function download(){
    const url=URL.createObjectURL(new Blob([details.trim()],{type:'text/plain;charset=utf-8'}));
    const link=document.createElement('a');
    link.href=url;
    link.download='ragfinance-support.txt';
    link.click();
    window.setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <div>
    <label htmlFor="support-details">شرح مشکل بدون اطلاعات شخصی</label>
    <textarea id="support-details" rows={5} maxLength={2000}
      value={details} onChange={event=>setDetails(event.target.value)}/>
    <button type="button" disabled={!details.trim()} onClick={download}>دریافت فایل گزارش</button>
  </div>;
}
