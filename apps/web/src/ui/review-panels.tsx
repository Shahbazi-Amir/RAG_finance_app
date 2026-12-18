'use client';

import {FormError,persianError} from './persian-errors';

import {useEffect,useRef,useState} from 'react';
import {Button} from '../components/ui/button';
import {Input} from '../components/ui/input';
import {Textarea} from '../components/ui/textarea';
import {Card,CardContent,CardHeader,CardTitle} from '../components/ui/card';
import {Headphones,Upload} from 'lucide-react';
import {consultationApi,consultationFields,consultationAudioFormat,type ConsultationField,type ConsultationPackage} from '../history/client';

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
  if(!response.ok)throw new FormError(response.status);
  return data as T;
}

function ContactFields({contact,setContact}:{contact:Contact;setContact:(contact:Contact)=>void}){
  return <div className="coach-fields">
    <label>نام<Input value={contact.name??''} maxLength={160}
      onChange={event=>setContact({...contact,name:event.target.value})}/></label>
    <label>ایمیل<Input type="email" dir="ltr" value={contact.email??''} maxLength={160}
      onChange={event=>setContact({...contact,email:event.target.value})}/></label>
    <label>شمارهٔ تماس<Input type="tel" dir="ltr" value={contact.phone??''} maxLength={40}
      onChange={event=>setContact({...contact,phone:event.target.value})}/></label>
  </div>;
}

function consentPayload(granted:boolean,contact:Contact){
  const values=Object.fromEntries(Object.entries(contact).filter(([,value])=>value.trim()));
  return {granted,...(granted&&Object.keys(values).length?{contact_identity:values}:{})};
}

export function ConsultationRequest({csrf,onCreated}:{csrf:string;onCreated:()=>void}){
  const [missing,setMissing]=useState<ConsultationField[]|null>(null);
  const [question,setQuestion]=useState('');
  const [concern,setConcern]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const retry=useRef<{input:string;key:string}|null>(null);
  async function check(signal?:AbortSignal){
    try{
      const fields=await consultationApi.missingProfile(signal);
      if(!signal?.aborted){setMissing(fields);setError('');}
      return fields;
    }catch(cause){if(!signal?.aborted){setMissing(null);setError(persianError(cause));}return null;}
  }
  useEffect(()=>{
    const controller=new AbortController();
    void check(controller.signal);
    return ()=>controller.abort();
  },[csrf]);
  async function submit(){
    setBusy(true);setError('');setNotice('');
    try{
      const fields=await check();
      if(fields===null||fields.length)return;
      const input=JSON.stringify([question.trim(),concern.trim()]);
      if(retry.current?.input!==input)retry.current={input,key:crypto.randomUUID()};
      const result=await consultationApi.create(csrf,{key:retry.current.key,question:question.trim(),concern:concern.trim()});
      if('error' in result){setMissing(result.missing_fields);return;}
      retry.current=null;setNotice('درخواست مشاوره ثبت شد.');setQuestion('');setConcern('');onCreated();
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  return <Card className="my-3" dir="rtl">
    <CardHeader><CardTitle>درخواست مشاورهٔ تخصصی</CardTitle></CardHeader>
    <CardContent className="grid gap-3">
      {missing===null?<p role="status">ابتدا وضعیت پروندهٔ مالی بررسی می‌شود.</p>:
        missing.length>0?<div role="alert" className="grid gap-2 rounded-lg border border-reference/30 bg-reference-soft p-3">
          <p>پیش از ارسال درخواست، این اطلاعات را در داشبورد مالی تکمیل کنید.</p>
          <ul className="list-disc ps-5">{missing.map(field=><li key={field}>{consultationFields[field]}</li>)}</ul>
        </div>:<p className="text-sm text-muted">پرسش، دغدغه، خلاصهٔ مالی و آخرین نتایج آزمون برای بررسی پرونده ثبت می‌شوند.</p>}
      <Button variant="outline" disabled={busy} onClick={()=>void check()}>بررسی دوبارهٔ پرونده</Button>
      <form className="grid gap-3" onSubmit={event=>{event.preventDefault();void submit();}}>
        <label className="grid gap-1">پرسش شما<Textarea required maxLength={2000} value={question} disabled={busy} onChange={event=>setQuestion(event.target.value)}/></label>
        <label className="grid gap-1">دغدغهٔ اصلی<Input required maxLength={500} value={concern} disabled={busy} onChange={event=>setConcern(event.target.value)}/></label>
        <Button type="submit" disabled={busy||missing===null||missing.length>0||!question.trim()||!concern.trim()}>ارسال درخواست مشاوره</Button>
      </form>
      {notice&&<p role="status">{notice}</p>}
      {error&&<p role="alert">{error}</p>}
    </CardContent>
  </Card>;
}

export function ConsultationAudioPlayer({code}:{code:string}){
  const [url,setUrl]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const active=useRef<AbortController|null>(null);
  useEffect(()=>()=>{active.current?.abort();},[]);
  useEffect(()=>()=>{if(url)URL.revokeObjectURL(url);},[url]);
  async function load(){
    active.current?.abort();
    const controller=new AbortController();active.current=controller;
    setBusy(true);setError('');
    try{
      const blob=await consultationApi.audio(code,controller.signal);
      if(!controller.signal.aborted)setUrl(URL.createObjectURL(blob));
    }catch(cause){
      if(!controller.signal.aborted)setError((cause as {status?:number})?.status===404?'هنوز فایل صوتی قابل دریافت نیست.':persianError(cause));
    }finally{if(!controller.signal.aborted)setBusy(false);}
  }
  return <div className="grid gap-2">
    {url?<audio className="w-full max-w-full" controls preload="metadata" src={url} aria-label="پاسخ صوتی مشاور"/>:
      <Button variant="outline" disabled={busy} onClick={()=>void load()}><Headphones/>دریافت و پخش پاسخ صوتی</Button>}
    {error&&<p role="alert">{error}</p>}
  </div>;
}

const resultLabels:Record<string,string>={
  score:'امتیاز',total:'مجموع',status:'وضعیت',selected_title:'گزینهٔ منتخب',system_title:'نتیجهٔ محاسبه‌شده',
  dimension_scores:'نمرهٔ محورها',allocation:'ترکیب سرمایه‌گذاری',equity:'سهام',fixed_income:'درآمد ثابت',
  budgeting:'بودجه‌بندی',debt:'مدیریت بدهی',emergency:'صندوق اضطراری',inflation:'تورم',goal_saving:'پس‌انداز هدفمند',
  axes:'محورها',stage_difference:'اختلاف پلکان',label:'عنوان',value:'مقدار',title:'عنوان',name:'نام',
};
const assessmentNames:Record<string,string>={
  quick_15:'ارزیابی سریع توانمندی مالی',memar_wheel_24:'چرخ زندگی مالی ۲۴سؤالی',
  memar_ladder_5:'پلکان توانمندی مالی',memar_job_satisfaction_6:'رضایت شغلی',memar_risk_allocation:'ریسک‌پذیری و ترکیب سرمایه‌گذاری',
};
function ResultValue({value}:{value:unknown}){
  if(value===null||value===undefined)return <span>—</span>;
  if(typeof value==='number')return <span>{number.format(value)}</span>;
  if(typeof value==='string')return <span className="break-words">{value}</span>;
  if(typeof value==='boolean')return <span>{value?'بله':'خیر'}</span>;
  if(Array.isArray(value))return <ul className="grid gap-1 ps-3">{value.map((item,index)=><li key={index}><ResultValue value={item}/></li>)}</ul>;
  if(typeof value==='object')return <dl className="grid gap-1 ps-2">{Object.entries(value).map(([key,item])=>
    <div key={key} className="grid gap-1"><dt className="text-sm text-muted break-words">{resultLabels[key]??key}</dt><dd className="min-w-0"><ResultValue value={item}/></dd></div>)}</dl>;
  return null;
}

function PublishedConsultationAudio({code}:{code:string}){
  const [available,setAvailable]=useState(false);
  useEffect(()=>{
    const controller=new AbortController();
    void consultationApi.package(code,controller.signal).then(result=>{
      if(!controller.signal.aborted)setAvailable(result.audio_available);
    }).catch(()=>{/* Legacy review cases have no consultation package. */});
    return ()=>controller.abort();
  },[code]);
  return available?<ConsultationAudioPlayer code={code}/>:null;
}

export function ConsultationPackageCard({data}:{data:ConsultationPackage}){
  const {package:packet}=data;
  return <Card>
    <CardHeader><CardTitle>پکیج وضعیت کاربر</CardTitle></CardHeader>
    <CardContent className="grid gap-3">
      <div><h4 className="font-semibold">پرسش</h4><p className="whitespace-pre-wrap break-words">{packet.question}</p></div>
      <div><h4 className="font-semibold">دغدغهٔ اصلی</h4><p className="whitespace-pre-wrap break-words">{packet.concern}</p></div>
      <dl className="grid gap-2 sm:grid-cols-2">{Object.entries(consultationFields).map(([field,label])=>{
        const value=packet.financial_status[field as ConsultationField];
        return <div key={field}><dt className="text-sm text-muted">{label}</dt><dd>{typeof value==='number'?number.format(value)+' تومان':'—'}</dd></div>;
      })}</dl>
      <h4 className="font-semibold">آخرین نتایج ارزیابی</h4>
      {!packet.assessments.length&&<p>آزمون تکمیل‌شده‌ای ثبت نشده است.</p>}
      {packet.assessments.map(item=><div key={item.pack_code} className="rounded-lg border border-border p-3">
        <p className="font-medium break-words">{assessmentNames[item.pack_code]??item.pack_code}</p>
        <p className="text-sm text-muted">{new Date(item.submitted_at).toLocaleDateString('fa-IR')}</p>
        <ResultValue value={item.result}/>
      </div>)}
    </CardContent>
  </Card>;
}

function SpecialistConsultation({csrf,detail,isAdmin}:{csrf:string;detail:Detail;isAdmin:boolean}){
  const [packet,setPacket]=useState<ConsultationPackage|null>(null);
  const [file,setFile]=useState<File|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [uploaded,setUploaded]=useState(false);
  const [published,setPublished]=useState(false);
  const permitted=isAdmin||detail.claimed_by_me;
  useEffect(()=>{
    if(!permitted||detail.source_type!=='manual_request')return;
    const controller=new AbortController();
    void consultationApi.package(detail.case_code,controller.signal).then(result=>{
      if(!controller.signal.aborted){setPacket(result);setPublished(result.audio_available);setUploaded(Boolean(result.audio_uploaded||result.audio_available));}
    }).catch(cause=>{
      if(!controller.signal.aborted&&(cause as {status?:number})?.status!==404)setError(persianError(cause));
    });
    return ()=>controller.abort();
  },[detail.case_code,detail.status,permitted,detail.source_type]);
  async function run(publish:boolean){
    setBusy(true);setError('');setNotice('');
    try{
      if(publish){await consultationApi.publish(csrf,detail.case_code);setPublished(true);setNotice('پاسخ صوتی برای مالک منتشر شد.');}
      else if(file){await consultationApi.upload(csrf,detail.case_code,file);setFile(null);setUploaded(true);setNotice('فایل صوتی ثبت شد. پس از تأیید پرونده آن را منتشر کنید.');}
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }
  if(!packet||!permitted)return error?<p role="alert">{error}</p>:null;
  return <div className="grid gap-3">
    <ConsultationPackageCard data={packet}/>
    {(detail.status==='in_review'||detail.status==='approved')&&<Card>
      <CardHeader><CardTitle>پاسخ صوتی مشاور</CardTitle></CardHeader>
      <CardContent className="grid gap-3">
        {!published&&!uploaded&&<><label className="grid gap-1">فایل صوتی (MP3، M4A، OGG، WAV، حداکثر ۱۰ مگابایت)
          <Input type="file" accept=".mp3,.m4a,.ogg,.wav" disabled={busy} onChange={event=>{
            const selected=event.target.files?.[0]??null;
            setFile(selected&&consultationAudioFormat(selected)?selected:null);
            setError(selected&&!consultationAudioFormat(selected)?'نوع یا حجم فایل صوتی معتبر نیست.':'');
          }}/></label>
          <Button disabled={busy||!file} onClick={()=>void run(false)}><Upload/>بارگذاری صوت</Button></>}
        <ConsultationAudioPlayer key={detail.case_code} code={detail.case_code}/>
        {published?<p role="status">پاسخ صوتی منتشر شده است.</p>:
          <Button disabled={busy||!uploaded||detail.status!=='approved'} onClick={()=>void run(true)}>انتشار پاسخ صوتی</Button>}
        {notice&&<p role="status">{notice}</p>}
        {error&&<p role="alert">{error}</p>}
      </CardContent>
    </Card>}
  </div>;
}

export function MyReviews({csrf,sourceType,sourceId,canRequest=true,requestLabel="ارسال برای بررسی متخصص",compact=false,consultation=false}:{
  csrf:string;sourceType:'profile_risk'|'assessment';sourceId?:string;canRequest?:boolean;requestLabel?:string;compact?:boolean;consultation?:boolean;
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
      .then(data=>setItems(data.items)).catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));});
    return ()=>controller.abort();
  },[csrf]);

  async function change(path:string,body:unknown){
    setBusy(true);setError('');setNotice('');
    try{
      const changed=await request<Case>(csrf,path,body);
      const {items}=await request<{items:Case[]}>(csrf,'reviews/my');
      setItems(items);setConsentCase('');setEditContact({});setContact({});setGranted(false);
      setNotice(path==='reviews/request'?'پرونده برای بررسی ثبت شد. '+changed.case_code:'رضایت پرونده به‌روزرسانی شد.');
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }

  return <section aria-label="بررسی متخصص">
    {consultation&&<ConsultationRequest csrf={csrf} onCreated={()=>void request<{items:Case[]}>(csrf,'reviews/my')
      .then(data=>setItems(data.items)).catch(cause=>setError(persianError(cause)))}/>}
    {canRequest&&<form className="coach-form" onSubmit={event=>{
      event.preventDefault();
      void change('reviews/request',{source_type:sourceType,...(sourceId?{source_id:sourceId}:{}),
        ...consentPayload(granted,contact)});
    }}>
      <label className="coach-choice"><input type="checkbox" checked={granted}
        onChange={event=>setGranted(event.target.checked)}/>اجازهٔ نمایش نام و اطلاعات تماس برای مشاورهٔ مستقیم</label>
      {granted&&<ContactFields contact={contact} setContact={setContact}/>}
      <Button type="submit" disabled={busy}>{requestLabel}</Button>
    </form>}
    {!compact&&<>
    <h3>پاسخ‌های بررسی‌شده</h3>
    {!items.length&&<p>پرونده‌ای برای بررسی ثبت نشده است.</p>}
    {items.map(item=><article key={item.case_code} className="coach-result">
      <strong>پرونده <bdi>{item.case_code}</bdi></strong>
      <span>{statuses[item.status]}</span>
      {item.verified_by_specialist&&<strong>تأییدشده توسط متخصص</strong>}
      {item.status==='approved'&&item.source_type==='manual_request'&&<PublishedConsultationAudio code={item.case_code}/>}
      {item.final_specialist_response&&<p style={{whiteSpace:'pre-wrap'}}>{item.final_specialist_response}</p>}
      {item.clarification&&<p style={{whiteSpace:'pre-wrap'}}>{item.clarification}</p>}
      <Button variant="outline" type="button" disabled={busy} onClick={()=>{
        if(item.identity_consent_granted)void change('reviews/'+item.case_code+'/consent',{granted:false});
        else {setConsentCase(item.case_code);setEditContact({});}
      }}>{item.identity_consent_granted?'لغو اجازهٔ نمایش اطلاعات تماس':'اجازهٔ نمایش اطلاعات تماس'}</Button>
      {consentCase===item.case_code&&<form className="coach-form" onSubmit={event=>{
        event.preventDefault();void change('reviews/'+item.case_code+'/consent',consentPayload(true,editContact));
      }}>
        <ContactFields contact={editContact} setContact={setEditContact}/>
        <Button type="submit" disabled={busy}>ثبت رضایت این پرونده</Button>
        <Button variant="outline" type="button" onClick={()=>setConsentCase('')}>انصراف</Button>
      </form>}
    </article>)}
    </>}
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

export function SpecialistPanel({csrf,isAdmin=false}:{csrf:string;isAdmin?:boolean}){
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
      .catch(cause=>{if(!controller.signal.aborted)setError(persianError(cause));})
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
    }catch(cause){setError(persianError(cause));}
    finally{setBusy(false);}
  }

  return <div dir="rtl">
    <h2>کارتابل متخصص</h2>
    <div className="coach-fields">
      <label>وضعیت<select className="min-h-11 w-full rounded-lg border border-border bg-surface px-3" value={status} disabled={busy} onChange={event=>{setLoading(true);setStatus(event.target.value);}}>
        <option value="">همهٔ وضعیت‌ها</option>
        {Object.entries(statuses).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      </select></label>
      <label>اولویت<select className="min-h-11 w-full rounded-lg border border-border bg-surface px-3" value={priority} disabled={busy} onChange={event=>{setLoading(true);setPriority(event.target.value);}}>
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
            <Button variant="outline" type="button" aria-pressed={detail?.case_code===item.case_code}
              disabled={busy} onClick={()=>void execute(item.case_code)}>
              پرونده <bdi>{item.case_code}</bdi>
            </Button>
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
        <SpecialistConsultation key={detail.case_code} csrf={csrf} detail={detail} isAdmin={isAdmin}/>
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
        {(detail.status==='pending'||detail.status==='needs_clarification')&&<Button type="button" disabled={busy}
          onClick={()=>void execute(detail.case_code,'claim',{})}>برعهده گرفتن پرونده</Button>}
        <div className="coach-form">
          <label>پیش‌نویس تحلیل هوش مصنوعی<Textarea rows={7} maxLength={2000}
            value={response} readOnly={!detail.can_decide} disabled={busy}
            onChange={event=>setResponse(event.target.value)}/></label>
          {detail.can_decide&&<>
            <label>یادداشت داخلی<textarea maxLength={2000} value={note} disabled={busy}
              onChange={event=>setNote(event.target.value)}/></label>
            <div className="coach-form-footer">
              <Button type="button" disabled={busy||!response.trim()} onClick={()=>void execute(
                detail.case_code,'decision',{decision:'approved',response,internal_note:note}
              )}>تأیید و ارسال پاسخ مهرخورده</Button>
              <Button variant="outline" type="button" disabled={busy||!response.trim()} onClick={()=>void execute(
                detail.case_code,'decision',{decision:'needs_clarification',response,internal_note:note}
              )}>درخواست تکمیل اطلاعات</Button>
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
