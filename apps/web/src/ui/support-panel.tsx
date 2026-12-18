'use client';

import {useEffect,useRef,useState,type FormEvent} from 'react';
import {MessageSquare,PenLine} from 'lucide-react';
import {Button} from '../components/ui/button';
import {Input} from '../components/ui/input';
import {Textarea} from '../components/ui/textarea';
import {Badge} from '../components/ui/badge';
import {Card,CardContent,CardHeader,CardTitle} from '../components/ui/card';
import {UnifiedModal} from './unified-modal';
import {persianError} from './persian-errors';
import {supportApi,supportBodyFits,type SupportTicket,type SupportFields,type SupportCategory,type SupportStatus} from '../history/client';

const statuses:Record<SupportStatus,string>={open:'باز',in_progress:'در حال بررسی',resolved:'حل‌شده'};
const categories:Record<SupportCategory,string>={technical:'فنی',billing:'پرداخت و پلن',account:'حساب کاربری',content:'محتوا',other:'سایر'};
const selectClass='min-h-11 w-full rounded-lg border border-border bg-surface px-3 text-sm focus-visible:outline-2 focus-visible:outline-primary';
const empty:SupportFields={subject:'',category:'technical',message:''};

export function SupportTicketCard({ticket,admin,onReply}:{ticket:SupportTicket;admin:boolean;onReply?:()=>void}){
  return <Card>
    <CardHeader><CardTitle className="break-words">{ticket.subject}</CardTitle></CardHeader>
    <CardContent className="grid gap-2">
      <div className="flex flex-wrap gap-2">
        <Badge variant={ticket.status==='resolved'?'success':ticket.status==='in_progress'?'reference':'outline'}>{statuses[ticket.status]}</Badge>
        <Badge variant="outline">{categories[ticket.category]}</Badge>
        <span className="text-sm text-muted">{new Date(ticket.created_at).toLocaleDateString('fa-IR')}</span>
      </div>
      {admin&&<p className="text-sm text-muted break-all">شناسهٔ مالک <bdi>{ticket.owner_id}</bdi></p>}
      <p className="whitespace-pre-wrap break-words">{ticket.message}</p>
      {ticket.response&&<div className="rounded-lg border border-border bg-canvas p-3">
        <strong className="text-sm">پاسخ پشتیبانی</strong><p className="whitespace-pre-wrap break-words">{ticket.response}</p>
      </div>}
      {admin&&onReply&&<Button variant="outline" aria-label={'پاسخ به '+ticket.subject} onClick={onReply}><PenLine/>پاسخ و تغییر وضعیت</Button>}
    </CardContent>
  </Card>;
}

export function SupportPanel({csrf,admin=false}:{csrf:string;admin?:boolean}){
  const [fields,setFields]=useState<SupportFields>(empty);
  const [items,setItems]=useState<SupportTicket[]>([]);
  const [filter,setFilter]=useState<SupportStatus|''>('');
  const [offset,setOffset]=useState(0);
  const [refresh,setRefresh]=useState(0);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [selected,setSelected]=useState<SupportTicket|null>(null);
  const [response,setResponse]=useState('');
  const [replyStatus,setReplyStatus]=useState<'in_progress'|'resolved'>('in_progress');
  const [replyError,setReplyError]=useState('');
  const dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{
    const controller=new AbortController();
    setLoading(true);setError('');setItems([]);
    void supportApi.list(admin,{status:filter||undefined,offset},controller.signal)
      .then(data=>{if(!controller.signal.aborted)setItems(data);})
      .catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[csrf,admin,filter,offset,refresh]);

  async function submit(event:FormEvent){
    event.preventDefault();
    if(!fields.subject.trim()||!fields.message.trim()||!supportBodyFits(fields))return;
    setBusy(true);setError('');setNotice('');
    try{
      await supportApi.create(csrf,{...fields,subject:fields.subject.trim(),message:fields.message.trim()});
      setFields(empty);setFilter('');setOffset(0);setRefresh(value=>value+1);setNotice('تیکت ثبت شد.');
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  function open(ticket:SupportTicket){
    setSelected(ticket);setResponse(ticket.response??'');setReplyStatus(ticket.status==='resolved'?'resolved':'in_progress');
    setReplyError('');dialog.current?.showModal();
  }
  async function reply(event:FormEvent){
    event.preventDefault();
    if(!selected||!response.trim()||!supportBodyFits({status:replyStatus,response}))return;
    setBusy(true);setReplyError('');
    try{
      await supportApi.respond(csrf,selected.id,{status:replyStatus,response:response.trim()});
      setNotice('پاسخ و وضعیت تیکت ذخیره شد.');dialog.current?.close();setRefresh(value=>value+1);
    }catch(cause){setReplyError(persianError(cause));}
    finally{setBusy(false);}
  }
  return <div dir="rtl" className="grid min-w-0 gap-4">
    {!admin&&<Card>
      <CardHeader><CardTitle>ثبت تیکت پشتیبانی</CardTitle></CardHeader>
      <CardContent>
        <form className="grid gap-3" onSubmit={submit}>
          <label className="grid gap-1">موضوع<Input required maxLength={160} value={fields.subject} disabled={busy} onChange={event=>setFields(old=>({...old,subject:event.target.value}))}/></label>
          <label className="grid gap-1">دسته<select className={selectClass} value={fields.category} disabled={busy} onChange={event=>setFields(old=>({...old,category:event.target.value as SupportCategory}))}>
            {Object.entries(categories).map(([key,label])=><option key={key} value={key}>{label}</option>)}
          </select></label>
          <label className="grid gap-1">پیام<Textarea required rows={5} maxLength={4000} value={fields.message} disabled={busy} onChange={event=>setFields(old=>({...old,message:event.target.value}))}/></label>
          {!supportBodyFits(fields)&&<p role="alert">حجم متن بیش از حد مجاز است. پیام را کوتاه‌تر کنید.</p>}
          <Button type="submit" disabled={busy||!fields.subject.trim()||!fields.message.trim()||!supportBodyFits(fields)}><MessageSquare/>ثبت تیکت</Button>
        </form>
      </CardContent>
    </Card>}
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">{admin?'تیکت‌های پشتیبانی':'تیکت‌های من'}</h2>
      <Button variant="outline" disabled={loading||busy} onClick={()=>setRefresh(value=>value+1)}>به‌روزرسانی</Button>
    </div>
    <label className="grid gap-1">وضعیت<select className={selectClass} value={filter} onChange={event=>{setFilter(event.target.value as SupportStatus|'');setOffset(0);}}>
      <option value="">همهٔ وضعیت‌ها</option>{Object.entries(statuses).map(([key,label])=><option key={key} value={key}>{label}</option>)}
    </select></label>
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert">{error}</p>}
    {loading?<p role="status">در حال بارگیری تیکت‌ها…</p>:<>
      {!items.length&&<p>تیکتی با این وضعیت ثبت نشده است.</p>}
      {items.map(ticket=><SupportTicketCard key={ticket.id} ticket={ticket} admin={admin} onReply={()=>open(ticket)}/>)}
      <nav aria-label="صفحه‌بندی تیکت‌ها" className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={!offset} onClick={()=>setOffset(value=>Math.max(0,value-100))}>صفحهٔ قبل</Button>
        <Button variant="outline" disabled={items.length<100||offset>=100000} onClick={()=>setOffset(value=>value+100)}>صفحهٔ بعد</Button>
      </nav>
    </>}
    {admin&&<UnifiedModal ref={dialog} title="پاسخ پشتیبانی">
      <form className="grid gap-3" onSubmit={reply}>
        {selected&&<p className="break-words font-medium">{selected.subject}</p>}
        <label className="grid gap-1">وضعیت<select className={selectClass} value={replyStatus} disabled={busy} onChange={event=>setReplyStatus(event.target.value as 'in_progress'|'resolved')}>
          <option value="in_progress">در حال بررسی</option><option value="resolved">حل‌شده</option>
        </select></label>
        <label className="grid gap-1">پاسخ<Textarea required maxLength={4000} rows={5} value={response} disabled={busy} onChange={event=>setResponse(event.target.value)}/></label>
        {!supportBodyFits({status:replyStatus,response})&&<p role="alert">حجم پاسخ بیش از حد مجاز است.</p>}
        {replyError&&<p role="alert">{replyError}</p>}
        <Button type="submit" disabled={busy||!response.trim()||!supportBodyFits({status:replyStatus,response})}>ارسال پاسخ</Button>
      </form>
    </UnifiedModal>}
  </div>;
}
