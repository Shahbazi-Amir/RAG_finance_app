'use client';
import ModalShell from './modal-shell';
import {useImperativeHandle,useRef,useState,type Ref} from 'react';

type Session={session_id:string;ip:string|null;device:string|null;browser:string|null;
  created_at:string;last_activity_at:string;is_current:boolean};
type Revoke={action:'revoke';target:string}|{action:'revoke_others'};
const devices:Record<string,string>={desktop:'رایانه',mobile:'تلفن همراه',tablet:'تبلت'};
const time=(value:string)=>new Intl.DateTimeFormat('fa-IR',{dateStyle:'short',timeStyle:'short'}).format(new Date(value));

export type ActiveSessionsHandle={open():void};

export default function ActiveSessions({csrf,ref}:{csrf:string;ref:Ref<ActiveSessionsHandle>}){
  const dialog=useRef<HTMLDialogElement>(null);
  const logoutAllForm=useRef<HTMLFormElement>(null);
  const [confirmAll,setConfirmAll]=useState(false);
  const busyRef=useRef(false);
  const [sessions,setSessions]=useState<Session[]>([]);
  const [error,setError]=useState('');
  const [failedAction,setFailedAction]=useState<Revoke>();
  const [busy,setBusy]=useState(false);
  const login=()=>window.location.replace('/login?reason=session_expired');
  async function load(action?:Revoke,logoutCurrent=false){
    if(busyRef.current)return;
    busyRef.current=true;
    setBusy(true);
    setError('');
    setFailedAction(undefined);
    try{
      if(action){
        const result=await fetch('/api/auth/sessions',{method:'POST',cache:'no-store',
          headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(action)});
        if(result.status===401){login();return;}
        if(!result.ok)throw new Error();
        if(logoutCurrent){
          logoutAllForm.current?.requestSubmit();
          return;
        }
      }
      const result=await fetch('/api/auth/sessions',{cache:'no-store'});
      if(result.status===401){login();return;}
      if(!result.ok)throw new Error();
      const doc=await result.json();
      if(!Array.isArray(doc.sessions)||doc.sessions.length>3)throw new Error();
      setSessions(doc.sessions);
    }catch{
      setFailedAction(action);
      setError('نشست‌ها به‌روز نشدند. دوباره تلاش کنید.');
    }
    finally{busyRef.current=false;setBusy(false);}
  }
  useImperativeHandle(ref,()=>({open(){
    setConfirmAll(false);dialog.current?.showModal();void load();
  }}));
  return <>
    <ModalShell ref={dialog} aria-label="نشست‌های فعال">
      <h2>نشست‌های فعال</h2>
      {busy&&<p role="status">در حال به‌روزرسانی…</p>}
      {error&&<p role="status">{error} <button type="button" disabled={busy} onClick={()=>void load(failedAction,confirmAll&&failedAction?.action==='revoke_others')}>تلاش مجدد</button></p>}
      <ul>{sessions.map(session=><li key={session.session_id}>
        <strong>{devices[session.device??'']??'دستگاه نامشخص'} · {session.browser&&session.browser!=='unknown'?session.browser:'مرورگر نامشخص'}</strong>
        {session.is_current&&<span> · نشست فعلی</span>}
        <p>IP: <bdi>{session.ip??'ثبت نشده'}</bdi> · آغاز: {time(session.created_at)} · آخرین فعالیت: {time(session.last_activity_at)}</p>
        {session.is_current?<form method="post" action="/api/auth/logout">
          <input type="hidden" name="csrf" value={csrf}/>
          <button type="submit" disabled={busy}>خروج از این دستگاه</button>
        </form>:<button type="button" disabled={busy} onClick={()=>void load({action:'revoke',target:session.session_id})}>خروج از این دستگاه</button>}
      </li>)}</ul>
      {confirmAll?<div role="group" aria-label="تأیید خروج از تمامی دستگاه‌ها">
        <p>از تمامی دستگاه‌ها، از جمله این دستگاه، خارج می‌شوید؟</p>
        <button type="button" disabled={busy} onClick={()=>void load({action:'revoke_others'},true)}>بله، خروج</button>
        <button type="button" disabled={busy} onClick={()=>setConfirmAll(false)}>انصراف</button>
      </div>:<button type="button" disabled={busy||!sessions.some(session=>session.is_current)}
        onClick={()=>setConfirmAll(true)}>خروج از تمامی دستگاه‌ها</button>}
      <form ref={logoutAllForm} method="post" action="/api/auth/logout" hidden>
        <input type="hidden" name="csrf" value={csrf}/>
      </form>
      <footer className="modal-actions"><button type="button" className="modal-dismiss" onClick={()=>dialog.current?.close()}>بستن</button></footer>
    </ModalShell>
  </>;
}
