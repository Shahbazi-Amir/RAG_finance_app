'use client';

import {useEffect,useState} from 'react';

const statuses={pending:'در صف',in_review:'در حال بررسی',approved:'تأییدشده',
  needs_clarification:'نیاز به اطلاعات تکمیلی',closed:'بسته‌شده'} as const;
const priorities={normal:'عادی',high:'بالا',urgent:'فوری'} as const;
const reasons={narrative:'ثبت یادداشت تشریحی',debt_ratio:'نسبت بالای اقساط به درآمد',manual:'درخواست کاربر'} as const;
type Contact={name?:string;email?:string;phone?:string};
type Case={case_code:string;status:keyof typeof statuses;priority:keyof typeof priorities;
  trigger_reason:keyof typeof reasons;source_type:string;identity_consent_granted:boolean;
  verified_by_specialist?:boolean;final_specialist_response?:string|null;clarification?:string|null};
type Evidence={answers?:{question:number;value:string}[];narrative_present?:boolean;renderer_type?:string;
  monthly_income_toman?:number;monthly_expenses_toman?:number;monthly_installments_toman?:number;
  emergency_fund_toman?:number;debt_to_income?:number;score?:number;worksheet_type?:string;
  worksheet_status?:string;recommendation?:string;amount?:number;item_count?:number;
  completed_steps?:number;uninsured_count?:number};
type Detail=Case&{anonymized_payload_json:Evidence;ai_draft_analysis:{summary:string;next_step:string};
  notes:{visibility:'user_visible'|'internal_specialist';body:string}[];contact_identity?:Contact;
  claimed_by_me?:boolean;can_decide:boolean};
const number=new Intl.NumberFormat('fa-IR',{maximumFractionDigits:2});

async function request<T>(csrf:string,path:string,body?:unknown,signal?:AbortSignal):Promise<T>{
  const response=await fetch('/api/history/'+path,{method:body===undefined?'GET':'POST',
    cache:'no-store',credentials:'same-origin',signal,
    headers:body===undefined?undefined:{'Content-Type':'application/json','X-CSRF-Token':csrf},
    body:body===undefined?undefined:JSON.stringify(body)});
  const data=await response.json().catch(()=>null);
  if(!response.ok)throw new Error(typeof data?.detail==='string'?data.detail:
    response.status===403?'دسترسی به این پرونده مجاز نیست.':
    response.status===404?'پرونده یا دادهٔ ثبت‌شده پیدا نشد.':
    response.status===409?'وضعیت پرونده تغییر کرده است. آن را دوباره باز کنید.':'عملیات بررسی انجام نشد.');
  return data as T;
}

function ContactFields({contact,setContact}:{contact:Contact;setContact:(contact:Contact)=>void}){
  return <div className="coach-fields">
    <label>نام<input value={contact.name??''} maxLength={160}
      onChange={event=>setContact({...contact,name:event.target.value})}/></label>
    <label>ایمیل<input type="email" dir="ltr" value={contact.email??''} maxLength={160}
      onChange={event=>setContact({...contact,email:event.target.value})}/></label>
    <label>شمارهٔ تماس<input type="tel" dir="ltr" value={contact.phone??''} maxLength={40}
      onChange={event=>setContact({...contact,phone:event.target.value})}/></label>
  </div>;
}

function consentPayload(granted:boolean,contact:Contact){
  const values=Object.fromEntries(Object.entries(contact).filter(([,value])=>value.trim()));
  return {granted,...(granted&&Object.keys(values).length?{contact_identity:values}:{})};
}

export function MyReviews({csrf,sourceType,sourceId,canRequest=true}:{
  csrf:string;sourceType:'profile_risk'|'assessment';sourceId?:string;canRequest?:boolean;
}){
  const [items,setItems]=useState<Case[]>([]);
  const [granted,setGranted]=useState(false);
  const [contact,setContact]=useState<Contact>({});
  const [consentCase,setConsentCase]=useState('');
  const [editContact,setEditContact]=useState<Contact>({});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');

  useEffect(()=>{
    const controller=new AbortController();
    void request<{items:Case[]}>(csrf,'reviews/my',undefined,controller.signal)
      .then(data=>setItems(data.items)).catch(cause=>{if(!controller.signal.aborted)setError(cause.message);});
    return ()=>controller.abort();
  },[csrf]);

  async function change(path:string,body:unknown){
    setBusy(true);setError('');setNotice('');
    try{
      const changed=await request<Case>(csrf,path,body);
      const {items}=await request<{items:Case[]}>(csrf,'reviews/my');
      setItems(items);setConsentCase('');setEditContact({});setContact({});setGranted(false);
      setNotice(path==='reviews/request'?'پرونده برای بررسی ثبت شد. '+changed.case_code:'رضایت پرونده به‌روزرسانی شد.');
    }catch(cause){setError(cause instanceof Error?cause.message:'ثبت انجام نشد.');}
    finally{setBusy(false);}
  }

  return <section aria-label="بررسی متخصص">
    {canRequest&&<form className="coach-form" onSubmit={event=>{
      event.preventDefault();
      void change('reviews/request',{source_type:sourceType,...(sourceId?{source_id:sourceId}:{}),
        ...consentPayload(granted,contact)});
    }}>
      <label className="coach-choice"><input type="checkbox" checked={granted}
        onChange={event=>setGranted(event.target.checked)}/>اجازهٔ نمایش نام و اطلاعات تماس برای مشاورهٔ مستقیم</label>
      {granted&&<ContactFields contact={contact} setContact={setContact}/>}
      <button type="submit" disabled={busy}>ارسال برای بررسی متخصص</button>
    </form>}
    <h3>پاسخ‌های بررسی‌شده</h3>
    {!items.length&&<p>پرونده‌ای برای بررسی ثبت نشده است.</p>}
    {items.map(item=><article key={item.case_code} className="coach-result">
      <strong>پرونده <bdi>{item.case_code}</bdi></strong>
      <span>{statuses[item.status]}</span>
      {item.verified_by_specialist&&<strong>تأییدشده توسط متخصص</strong>}
      {item.final_specialist_response&&<p style={{whiteSpace:'pre-wrap'}}>{item.final_specialist_response}</p>}
      {item.clarification&&<p style={{whiteSpace:'pre-wrap'}}>{item.clarification}</p>}
      <button type="button" className="secondary" disabled={busy} onClick={()=>{
        if(item.identity_consent_granted)void change('reviews/'+item.case_code+'/consent',{granted:false});
        else {setConsentCase(item.case_code);setEditContact({});}
      }}>{item.identity_consent_granted?'لغو اجازهٔ نمایش اطلاعات تماس':'اجازهٔ نمایش اطلاعات تماس'}</button>
      {consentCase===item.case_code&&<form className="coach-form" onSubmit={event=>{
        event.preventDefault();void change('reviews/'+item.case_code+'/consent',consentPayload(true,editContact));
      }}>
        <ContactFields contact={editContact} setContact={setEditContact}/>
        <button type="submit" disabled={busy}>ثبت رضایت این پرونده</button>
        <button type="button" className="secondary" onClick={()=>setConsentCase('')}>انصراف</button>
      </form>}
    </article>)}
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert">{error}</p>}
  </section>;
}

const metrics=[
  ['monthly_income_toman','درآمد ماهانه'],['monthly_expenses_toman','هزینهٔ ماهانه'],
  ['monthly_installments_toman','اقساط ماهانه'],['emergency_fund_toman','ذخیرهٔ اضطراری'],
  ['debt_to_income','نسبت اقساط به درآمد'],['score','نمرهٔ آزمون'],
] as const;

const worksheetKinds:Record<string,string>={
  purchase_filter:'فیلتر خرید و هزینه‌فرصت',investment_charter:'منشور سرمایه‌گذاری',
  risk_insurance_checklist:'پوشش ریسک و بیمهٔ دارایی‌ها',money_beliefs:'نگرش‌های مالی',
};
const purchaseRecommendations:Record<string,string>={
  buy:'خرید',defer:'تعویق',consider_alternative:'بررسی جایگزین',decline:'انصراف',
};

function WorksheetEvidence({evidence}:{evidence:Evidence}){
  if(!evidence.worksheet_type)return null;
  return <section>
    <h4>{worksheetKinds[evidence.worksheet_type]}</h4>
    <dl className="coach-metrics">
      {(['item_count','completed_steps','uninsured_count'] as const).map((key,i)=>evidence[key]!==undefined&&
        <div key={key}><dt>{['تعداد موارد','گام‌های تکمیل‌شده','موارد بدون پوشش'][i]}</dt>
          <dd><bdi dir="ltr">{number.format(evidence[key])}</bdi></dd></div>)}
      {evidence.recommendation&&<div><dt>نتیجهٔ فیلتر</dt>
        <dd>{purchaseRecommendations[evidence.recommendation]}</dd></div>}
      {evidence.amount!==undefined&&<div><dt>مبلغ ثبت‌شده</dt><dd><bdi dir="ltr">{number.format(evidence.amount)} تومان</bdi></dd></div>}
    </dl>
  </section>;
}

export function SpecialistPanel({csrf}:{csrf:string}){
  const [items,setItems]=useState<Case[]>([]);
  const [status,setStatus]=useState('');
  const [priority,setPriority]=useState('');
  const [detail,setDetail]=useState<Detail|null>(null);
  const [response,setResponse]=useState('');
  const [note,setNote]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);
  const path='specialist/reviews';
  const params=new URLSearchParams();
  if(status)params.set('status',status);
  if(priority)params.set('priority',priority);
  const listPath=path+(params.size?'?'+params:'');
  useEffect(()=>{
    const controller=new AbortController();
    void request<{items:Case[]}>(csrf,listPath,undefined,controller.signal)
      .then(data=>setItems(data.items))
      .catch(cause=>{if(!controller.signal.aborted)setError(cause.message);})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[csrf,listPath]);

  async function execute(code:string,action?:'claim'|'decision',body?:unknown){
    setBusy(true);setError('');
    try{
      const updated=await request<Detail>(csrf,path+'/'+code+(action?'/'+action:''),body);
      setDetail(updated);
      setResponse(updated.final_specialist_response??
        updated.ai_draft_analysis.summary+'\n\n'+updated.ai_draft_analysis.next_step);
      setNote('');
      if(action){const data=await request<{items:Case[]}>(csrf,listPath);setItems(data.items);}
    }catch(cause){setError(cause instanceof Error?cause.message:'دریافت پرونده انجام نشد.');}
    finally{setBusy(false);}
  }

  return <div dir="rtl">
    <h2>کارتابل متخصص</h2>
    <div className="coach-fields">
      <label>وضعیت<select value={status} disabled={busy} onChange={event=>{setLoading(true);setStatus(event.target.value);}}>
        <option value="">همهٔ وضعیت‌ها</option>
        {Object.entries(statuses).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      </select></label>
      <label>اولویت<select value={priority} disabled={busy} onChange={event=>{setLoading(true);setPriority(event.target.value);}}>
        <option value="">همهٔ اولویت‌ها</option>
        {Object.entries(priorities).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      </select></label>
    </div>
    {error&&<p role="alert">{error}</p>}
    <div className="coach-fields">
      <section aria-label="صف پرونده‌ها">
        {loading?<p role="status">در حال بارگیری پرونده‌ها…</p>:
          items.length===0?<p>پرونده‌ای در این صف نیست.</p>:
          <ul className="coach-actions">{items.map(item=><li key={item.case_code}>
            <button type="button" className="secondary" aria-pressed={detail?.case_code===item.case_code}
              disabled={busy} onClick={()=>void execute(item.case_code)}>
              پرونده <bdi>{item.case_code}</bdi>
            </button>
            <p>{priorities[item.priority]} · {reasons[item.trigger_reason]} · {statuses[item.status]}</p>
          </li>)}</ul>}
      </section>
      {detail&&<section aria-label="جزئیات بررسی پرونده">
        <h3>پرونده <bdi>{detail.case_code}</bdi></h3>
        <p>{reasons[detail.trigger_reason]} · {statuses[detail.status]}</p>
        <dl className="coach-metrics">{metrics.map(([key,label])=>{
          const value=detail.anonymized_payload_json[key];
          return value===undefined?null:<div key={key}><dt>{label}</dt>
            <dd><bdi dir="ltr">{number.format(key==='debt_to_income'?100*value:value)}{key==='debt_to_income'?'٪':
              key==='score'?'':' تومان'}</bdi></dd></div>;
        })}</dl>
        <WorksheetEvidence evidence={detail.anonymized_payload_json}/>
        {detail.anonymized_payload_json.narrative_present&&<p>کاربر یادداشت تشریحی ثبت کرده است.</p>}
        {Boolean(detail.anonymized_payload_json.answers?.length)&&<details><summary>پاسخ‌های ساخت‌یافته</summary>
          <ul>{detail.anonymized_payload_json.answers?.map(answer=><li key={answer.question}>
            سؤال <bdi>{number.format(answer.question)}</bdi> · <bdi dir="ltr">{answer.value}</bdi>
          </li>)}</ul>
        </details>}
        {detail.contact_identity&&<dl className="coach-metrics" aria-label="اطلاعات تماس با رضایت کاربر">
          {(['name','email','phone'] as const).map((key,i)=>detail.contact_identity?.[key]&&<div key={key}>
            <dt>{['نام','ایمیل','تلفن'][i]}</dt><dd><bdi>{detail.contact_identity[key]}</bdi></dd>
          </div>)}
        </dl>}
        {(detail.status==='pending'||detail.status==='needs_clarification')&&<button type="button" disabled={busy}
          onClick={()=>void execute(detail.case_code,'claim',{})}>برعهده گرفتن پرونده</button>}
        <div className="coach-form">
          <label>پیش‌نویس تحلیل هوش مصنوعی<textarea rows={7} maxLength={2000}
            value={response} readOnly={!detail.can_decide} disabled={busy}
            onChange={event=>setResponse(event.target.value)}/></label>
          {detail.can_decide&&<>
            <label>یادداشت داخلی<textarea maxLength={2000} value={note} disabled={busy}
              onChange={event=>setNote(event.target.value)}/></label>
            <div className="coach-form-footer">
              <button type="button" disabled={busy||!response.trim()} onClick={()=>void execute(
                detail.case_code,'decision',{decision:'approved',response,internal_note:note}
              )}>تأیید و ارسال پاسخ مهرخورده</button>
              <button type="button" className="secondary" disabled={busy||!response.trim()} onClick={()=>void execute(
                detail.case_code,'decision',{decision:'needs_clarification',response,internal_note:note}
              )}>درخواست تکمیل اطلاعات</button>
            </div>
          </>}
        </div>
        {detail.notes.length>0&&<details><summary>تاریخچهٔ بررسی</summary>
          <ul>{detail.notes.map((item,index)=><li key={index}>
            <strong>{item.visibility==='internal_specialist'?'داخلی':'قابل مشاهده برای کاربر'}</strong>
            <p style={{whiteSpace:'pre-wrap'}}>{item.body}</p>
          </li>)}</ul>
        </details>}
      </section>}
    </div>
  </div>;
}
