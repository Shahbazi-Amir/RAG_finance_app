'use client';

import {useState,type FormEvent} from 'react';
import {AdminPanel,HrPanel,type CoachAccess} from '../../src/ui/admin-panels';
import {ChatUiCards,CoachPanel,coachTabs,type CoachTab} from '../../src/ui/coach-panels';
import {SpecialistPanel} from '../../src/ui/review-panels';
import {api,decodeChatUiCards,type ChatUiCard} from '../../src/history/client';

const actors={'member-1':'عضو ۱','member-2':'عضو ۲','member-3':'عضو ۳','member-4':'عضو ۴','member-5':'عضو ۵',
  admin:'مدیر آزمون',hr:'ناظر HR'} as const;

export default function Preview(){
  const [actor,setActor]=useState<keyof typeof actors|' '>(' ');
  const [tab,setTab]=useState<CoachTab>('chat');
  const [access,setAccess]=useState<CoachAccess>();
  const [question,setQuestion]=useState('');
  const [result,setResult]=useState<{reply:string;cards:ChatUiCard[]}>();
  const [revision,setRevision]=useState(0);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');

  async function select(value:keyof typeof actors){
    setBusy(true);setError('');setAccess(undefined);setResult(undefined);setActor(value);setTab('chat');
    document.cookie='p4_actor='+value+'; Path=/; SameSite=Strict';
    try{setAccess(await api('coach-access') as CoachAccess);}
    catch{setError('پیش‌نمایش هنوز آماده نیست.');}
    finally{setBusy(false);}
  }
  async function send(event:FormEvent){
    event.preventDefault();
    if(busy||!question.trim())return;
    setBusy(true);setError('');
    try{
      const bytes=Array.from(crypto.getRandomValues(new Uint8Array(16)));
      const ident=bytes.map(byte=>byte.toString(16).padStart(2,'0')).join('');
      await api('messages','POST',{client_message_id:ident,idempotency_key:ident,question});
      const answer=await api('message-requests/live-result?client_message_id='+ident+'&idempotency_key='+ident) as
        {reply:string;ui_cards?:unknown};
      setResult({reply:answer.reply,cards:decodeChatUiCards(answer.ui_cards)});
    }catch{setError('نمایش پاسخ انجام نشد.');}
    finally{setBusy(false);}
  }

  return <main className="history-shell product-shell" dir="rtl">
    <section className="history-main">
      <header className="history-heading"><h1>پیش‌نمایش آزمایشی مشاور مالی</h1></header>
      <div className="history-feedback">
        <label>هویت ساختگی <select value={actor} disabled={busy} onChange={event=>void select(event.target.value as keyof typeof actors)}>
          <option value=" " disabled>انتخاب کنید</option>
          {Object.entries(actors).map(([id,label])=><option key={id} value={id}>{label}</option>)}
        </select></label>
        {error&&<p role="alert">{error}</p>}
      </div>
      {access&&<>
        <nav className="coach-nav" aria-label="بخش‌های مشاور مالی">
          {(Object.keys(coachTabs) as CoachTab[]).filter(key=>(key!=='admin'||access.admin)&&
            (key!=='hr'||access.organizations.length>0)&&(key!=='specialist'||access.admin||access.specialist)).map(key=>
            <button type="button" key={key} aria-current={tab===key?'page':undefined} onClick={()=>setTab(key)}>{coachTabs[key]}</button>)}
        </nav>
        <section className="coach-panel" key={actor+'-'+tab+(tab==='actions'?revision:'')}>
          {tab==='chat'?<>
            <form className="coach-form" onSubmit={send}>
              <label>پرسش یا ارقام ساختگی<textarea value={question} onChange={event=>setQuestion(event.target.value)} maxLength={2000}/></label>
              <button type="submit" disabled={busy||!question.trim()}>ارسال</button>
            </form>
            {result&&<div className="history-answer">
              <p>{result.reply}</p>
              <ChatUiCards cards={result.cards} onNavigate={setTab} csrf="preview" onAdd={()=>setRevision(value=>value+1)}/>
            </div>}
          </>:tab==='admin'?<AdminPanel csrf="preview"/>:
            tab==='hr'?<HrPanel organizations={access.organizations}/>:tab==='specialist'?<SpecialistPanel csrf="preview"/>:<CoachPanel section={tab} csrf="preview"/>}
        </section>
      </>}
    </section>
  </main>;
}
