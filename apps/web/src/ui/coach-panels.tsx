'use client';

import {useEffect,useRef,useState,type FormEvent} from 'react';
import {api,HistoryFailure,type CoachCard,type ChatUiCard} from '../history/client';
import {BidiText} from './answer-markdown';
export {BidiText} from './answer-markdown';

export const coachTabs={
  chat:'چت مشاور',
  profile:'وضعیت مالی من',
  assessment:'آزمون سلامت',
  actions:'برنامه اقدام',
  admin:'پنل مدیریت',
  hr:'گزارش سازمانی HR',
} as const;
export type CoachTab=keyof typeof coachTabs;
type CoachSection=Exclude<CoachTab,'chat'|'admin'|'hr'>;
type Unit='toman'|'rial';

const number=new Intl.NumberFormat('fa-IR',{maximumFractionDigits:2});
const percent=new Intl.NumberFormat('fa-IR',{style:'percent',maximumFractionDigits:1});

export function ChatUiCards({cards,onNavigate,onAdd,csrf}:{
  cards:readonly ChatUiCard[];onNavigate?:(tab:CoachTab)=>void;onAdd?:()=>void;csrf?:string;
}){
  const [actionState,setActionState]=useState<'idle'|'pending'|'saved'|'failed'>('idle');

  async function add(card:Extract<ChatUiCard,{kind:'action_30d'}>){
    if(!csrf||actionState==='pending'||actionState==='saved')return;
    setActionState('pending');
    try{
      await api('actions','POST',{title:card.title,category:card.category,priority:'medium',source:'chat'},undefined,csrf);
      setActionState('saved');
      onAdd?.();
    }catch{setActionState('failed');}
  }

  return <div dir="rtl" data-testid="chat-ui-cards">
    {cards.map(card=>{
      if(card.kind==='financial_health'){
        const rows=[
          ['نسبت قسط به درآمد',card.dti==null?null:percent.format(card.dti)],
          ['نرخ پس‌انداز',card.savings_rate==null?null:percent.format(card.savings_rate)],
          ['پوشش اضطراری',card.emergency_coverage_months==null?null:number.format(card.emergency_coverage_months)+' ماه'],
          ['امتیاز سلامت مالی',card.score==null?null:number.format(card.score)],
          ['کسری هدف پس‌انداز',card.savings_shortfall_toman?number.format(BigInt(card.savings_shortfall_toman))+' تومان':null],
        ];
        return <section key={card.kind} className="coach-result" dir="rtl">
          <strong>{card.origin==='message'?'شاخص‌های این پیام':'شاخص‌های پروفایل مالی'}</strong>
          {card.status&&<Status status={card.status}/>}
          <dl className="coach-metrics">
            {rows.map(([label,value])=>value!==null&&<div key={label}><dt>{label}</dt><dd><bdi>{value}</bdi></dd></div>)}
          </dl>
          {rows.every(([,value])=>value===null)&&!card.status&&<span>شاخص قابل محاسبه نیست.</span>}
          {onNavigate&&<button type="button" className="secondary" onClick={()=>onNavigate('profile')}>وضعیت مالی من</button>}
        </section>;
      }
      if(card.kind==='capability_ladder')return <section key={card.kind} className="coach-result" dir="rtl">
        <strong>پلکان توانمندی مالی</strong>
        <dl><dt>برآورد پلهٔ فعلی</dt><dd><BidiText text={card.current}/></dd>
          {card.next&&<><dt>پلهٔ بعدی</dt><dd><BidiText text={card.next}/></dd></>}
          <dt>اولویت آموزشی</dt><dd><BidiText text={card.focus}/></dd>
        </dl>
        {onNavigate&&<button type="button" className="secondary" onClick={()=>onNavigate('assessment')}>رفتن به آزمون</button>}
      </section>;
      return <section key={card.kind} className="coach-result" dir="rtl">
        <strong>اقدام پیشنهادی <bdi>۳۰</bdi>روزه</strong>
        <span><BidiText text={card.title}/></span>
        {csrf&&<button type="button" className="secondary" disabled={actionState==='pending'||actionState==='saved'}
          onClick={()=>void add(card)}>{actionState==='saved'?'اضافه شد':actionState==='pending'?'در حال افزودن…':'افزودن به چک‌لیست'}</button>}
        {actionState==='failed'&&<span role="alert">افزودن اقدام انجام نشد. دوباره تلاش کنید.</span>}
        {onNavigate&&<button type="button" className="secondary" onClick={()=>onNavigate('actions')}>برنامه اقدام</button>}
      </section>;
    })}
  </div>;
}

export function CoachCards({cards,onNavigate}:{cards:readonly CoachCard[];onNavigate:(target:CoachCard['target'])=>void}){
  return <div className="coach-message-cards">{cards.map((card,index)=>
    <button type="button" className="secondary" key={index} onClick={()=>onNavigate(card.target)}>
      <BidiText text={card.title}/>
    </button>)}</div>;
}

async function coachApi<T>(path:string,method:'GET'|'POST'|'PUT'|'PATCH'='GET',
                           payload?:unknown,csrf?:string,signal?:AbortSignal):Promise<T>{
  return await api(path,method,payload,signal,csrf) as T;
}

function requestError(error:unknown){
  if(error instanceof HistoryFailure){
    if(error.status===401||error.status===403)return 'نشست را دوباره از صفحهٔ ورود تأیید کنید.';
    if(error.status===422)return 'مقادیر واردشده را بررسی کنید.';
    if(error.status===409)return 'نسخهٔ ذخیره‌شده تغییر کرده یا آزمون ثبت شده است. صفحه را بازخوانی کنید.';
  }
  return 'ارتباط با سرور برقرار نشد. دوباره تلاش کنید.';
}

const amountFields={
  monthly_income:'درآمد ماهانه',
  monthly_expenses:'هزینهٔ ماهانه بدون اقساط',
  monthly_installments:'اقساط ماهانه',
  emergency_fund:'موجودی صندوق اضطراری',
} as const;
type AmountField=keyof typeof amountFields;
type Amounts=Record<AmountField,string>;
const emptyAmounts:Amounts={monthly_income:'',monthly_expenses:'',monthly_installments:'',emergency_fund:''};
type Metrics={dti:number|null;savings_rate:number|null;emergency_coverage_months:number|null;status:string;score:number};
type ProfileData={snapshot:{currency_input_unit:Unit;computed_metrics:Metrics}|null;
  amounts?:Record<`${AmountField}_toman`,string>};

function amountInToman(value:string,unit:Unit):bigint|null{
  const cleaned=value.trim().replace(/[۰-۹٠-٩]/gu,c=>String(c.charCodeAt(0)%16))
    .replaceAll('٬',',').replaceAll('٫','.').replaceAll('ي','ی').replace(/\s+/gu,' ').toLowerCase();
  if(cleaned.length>128)return null;
  const match=/^\+?((?:[0-9]{1,3}([ ,_])[0-9]{3}(?:\2[0-9]{3})*|[0-9]+)(?:\.[0-9]+)?)\s*(هزار|میلیون|میلیارد)?\s*(ریال|تومان|rial|toman)?$/u.exec(cleaned);
  if(!match)return null;
  const [whole,fraction='']=match[1].replace(/[ ,_]/gu,'').split('.');
  const scale=match[3]==='میلیارد'?1_000_000_000n:match[3]==='میلیون'?1_000_000n:match[3]==='هزار'?1000n:1n;
  const rial=match[4]?['ریال','rial'].includes(match[4]):unit==='rial';
  const base=10n**BigInt(fraction.length)*(rial?10n:1n);
  const amount=(BigInt(whole+fraction)*scale+base/2n)/base;
  return amount<=9223372036854775807n?amount:null;
}

export function tomanLabel(value:bigint){
  const words=[];
  for(const [scale,label] of [[1_000_000_000n,'میلیارد'],[1_000_000n,'میلیون'],[1000n,'هزار']] as const){
    const part=value/scale;
    if(part)words.push(`${number.format(part)} ${label}`);
    value%=scale;
  }
  if(value||!words.length)words.push(number.format(value));
  return words.join(' و ')+' تومان';
}

function Status({status}:{status:string}){
  return <span className="coach-status" data-status={status}>{status}</span>;
}

function ProfilePanel({csrf}:{csrf:string}){
  const [amounts,setAmounts]=useState<Amounts>(emptyAmounts);
  const [unit,setUnit]=useState<Unit>('toman');
  const [metrics,setMetrics]=useState<Metrics|null>(null);
  const [loading,setLoading]=useState(true);
  const [loaded,setLoaded]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [saved,setSaved]=useState(false);
  function show(data:ProfileData){
    setMetrics(data.snapshot?.computed_metrics??null);
    if(data.snapshot&&data.amounts){
      const originalUnit=data.snapshot.currency_input_unit;
      const factor=originalUnit==='rial'?10n:1n;
      setUnit(originalUnit);
      setAmounts({
        monthly_income:String(BigInt(data.amounts.monthly_income_toman)*factor),
        monthly_expenses:String(BigInt(data.amounts.monthly_expenses_toman)*factor),
        monthly_installments:String(BigInt(data.amounts.monthly_installments_toman)*factor),
        emergency_fund:String(BigInt(data.amounts.emergency_fund_toman)*factor),
      });
    }
  }
  useEffect(()=>{
    const controller=new AbortController();
    void coachApi<ProfileData>('profile','GET',undefined,undefined,controller.signal)
      .then(data=>{show(data);setLoaded(true);})
      .catch(error=>{if(!controller.signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  async function save(event:FormEvent){
    event.preventDefault();
    if(busy)return;
    setBusy(true);setError('');setSaved(false);
    try{
      show(await coachApi<ProfileData>('profile','POST',{...amounts,currency_input_unit:unit},csrf));
      setSaved(true);
    }catch(error){setError(requestError(error));}
    finally{setBusy(false);}
  }
  return <>
    <h2>وضعیت مالی من</h2>
    {loading&&<p role="status">در حال بارگیری وضعیت مالی…</p>}
    {error&&<p role="alert">{error}</p>}
    {loaded&&<form className="coach-form" onSubmit={save}>
      <fieldset disabled={busy}>
        <legend>مبالغ وضعیت مالی</legend>
        <label>واحد ورود مبالغ<select value={unit} onChange={event=>{setUnit(event.target.value as Unit);setSaved(false);}}>
          <option value="toman">تومان</option><option value="rial">ریال</option>
        </select></label>
        <div className="coach-fields">
          {(Object.keys(amountFields) as AmountField[]).map(field=>{
            const value=amountInToman(amounts[field],unit);
            return <label key={field}>{amountFields[field]}
              <input value={amounts[field]} maxLength={128} required onChange={event=>{
                setAmounts({...amounts,[field]:event.target.value});setSaved(false);
              }}/>
              {value!==null&&<small><BidiText text={tomanLabel(value)}/></small>}
            </label>;
          })}
        </div>
        <button type="submit">{busy?'در حال ثبت…':'ثبت وضعیت مالی'}</button>
        {saved&&<span role="status">ذخیره شد</span>}
      </fieldset>
    </form>}
    {metrics&&<dl className="coach-metrics">
      <div><dt>نسبت قسط به درآمد</dt><dd><bdi>{metrics.dti===null?'—':percent.format(metrics.dti)}</bdi></dd></div>
      <div><dt>نرخ پس‌انداز</dt><dd><bdi>{metrics.savings_rate===null?'—':percent.format(metrics.savings_rate)}</bdi></dd></div>
      <div><dt>پوشش صندوق اضطراری</dt><dd><bdi>{metrics.emergency_coverage_months===null?'—':number.format(metrics.emergency_coverage_months)}</bdi> ماه</dd></div>
      <div><dt>وضعیت سلامت مالی</dt><dd><Status status={metrics.status}/></dd></div>
    </dl>}
  </>;
}

type Question={id:string;text:string;choices:Record<string,string>};
type Assessment={version_code:string;title:string;questions_json:Question[];submitted_result?:Score|null};
type Draft=Assessment&{revision:number;answers_json:Record<string,string>};
type Score={score:number;status:string};

function AssessmentPanel({csrf}:{csrf:string}){
  const [assessment,setAssessment]=useState<Assessment|null>(null);
  const [answers,setAnswers]=useState<Record<string,string>>({});
  const [score,setScore]=useState<Score|null>(null);
  const [loading,setLoading]=useState(true);
  const [pending,setPending]=useState(0);
  const [saved,setSaved]=useState(false);
  const [submitting,setSubmitting]=useState(false);
  const [error,setError]=useState('');
  const revision=useRef(0);
  const latestAnswers=useRef<Record<string,string>>({});
  const queue=useRef(Promise.resolve());
  const failed=useRef(false);
  useEffect(()=>{
    const controller=new AbortController();
    const signal=controller.signal;
    void Promise.all([
      coachApi<{assessment:Assessment|null}>('assessments/active','GET',undefined,undefined,signal),
      coachApi<{draft:Draft|null}>('assessments/draft','GET',undefined,undefined,signal),
    ]).then(([active,{draft}])=>{
      setAssessment(draft?.questions_json?draft:active.assessment);
      if(draft){
        latestAnswers.current=draft.answers_json;setAnswers(draft.answers_json);
        revision.current=draft.revision;setSaved(true);
      }else if(active.assessment?.submitted_result)setScore(active.assessment.submitted_result);
    }).catch(error=>{if(!signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  function saveAnswer(id:string,answer:string){
    if(!assessment)return;
    const updated={...latestAnswers.current,[id]:answer};
    latestAnswers.current=updated;
    setAnswers(updated);setSaved(false);setPending(value=>value+1);
    queue.current=queue.current.then(async ()=>{
      try{
        if(failed.current)return;
        const {draft}=await coachApi<{draft:Draft}>('assessments/draft','PUT',{
          version_code:assessment.version_code,revision:revision.current,answers:updated,
        },csrf);
        revision.current=draft.revision;
        if(latestAnswers.current===updated)setSaved(true);
      }catch(error){
        failed.current=true;
        setError(requestError(error)+' پاسخ‌های تأییدشده پس از بازخوانی بازیابی می‌شوند.');
      }finally{setPending(value=>value-1);}
    });
  }
  async function submit(event:FormEvent){
    event.preventDefault();
    if(!assessment||pending||!saved||submitting)return;
    setSubmitting(true);setError('');
    try{
      const data=await coachApi<{attempt:{computed_result_json:Score}}>('assessments/submit','POST',{
        version_code:assessment.version_code,revision:revision.current,
      },csrf);
      setScore(data.attempt.computed_result_json);
    }catch(error){setError(requestError(error));}
    finally{setSubmitting(false);}
  }
  return <>
    <h2>آزمون سلامت</h2>
    {loading&&<p role="status">در حال بارگیری آزمون…</p>}
    {error&&<p role="alert">{error}</p>}
    {score?<div className="coach-result" role="status">
      <strong>نتیجهٔ ثبت‌شده</strong>
      <span><bdi>{number.format(score.score)}</bdi> از <bdi>۱۰۰</bdi></span>
      <Status status={score.status}/>
    </div>:assessment?<form className="coach-form" onSubmit={submit}>
      <h3>{assessment.title}</h3>
      {assessment.questions_json.map(question=><fieldset key={question.id} disabled={submitting||Boolean(error&&!saved)}>
        <legend><BidiText text={question.text}/></legend>
        {Object.entries(question.choices).map(([id,label])=><label className="coach-choice" key={id}>
          <input type="radio" name={question.id} value={id} checked={answers[question.id]===id}
            onChange={()=>saveAnswer(question.id,id)}/><BidiText text={label}/>
        </label>)}
      </fieldset>)}
      <div className="coach-form-footer">
        <button type="submit" disabled={submitting||pending>0||!saved||assessment.questions_json.some(q=>!answers[q.id])}>
          {submitting?'در حال ثبت…':'ثبت نهایی آزمون'}
        </button>
        <span role="status">{pending?'در حال ذخیره…':saved?'ذخیره شد':''}</span>
      </div>
    </form>:!loading&&!error&&<p>آزمون فعالی در دسترس نیست.</p>}
  </>;
}

type ActionTask={id:string;title:string;category:string;priority:string;is_completed:boolean};
const categories:Record<string,string>={budget:'بودجه',debt:'بدهی',savings:'پس‌انداز',emergency:'صندوق اضطراری',planning:'برنامه‌ریزی'};
const priorities:Record<string,string>={high:'اولویت بالا',medium:'اولویت متوسط',low:'اولویت کم'};

function ActionsPanel({csrf}:{csrf:string}){
  const [tasks,setTasks]=useState<ActionTask[]>([]);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState<string|null>(null);
  const [error,setError]=useState('');
  const [title,setTitle]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    void coachApi<{items:ActionTask[]}>('actions','GET',undefined,undefined,controller.signal)
      .then(data=>setTasks(data.items))
      .catch(error=>{if(!controller.signal.aborted)setError(requestError(error));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  async function add(generate:boolean){
    if(busy)return;
    setBusy('create');setError('');
    try{
      const {items}=await coachApi<{items:ActionTask[]}>('actions','POST',generate?{generate:true}:
        {title:title.trim(),category:'planning',priority:'medium',source:'manual'},csrf);
      if(generate)setTasks(items);
      else{setTasks(old=>[...items,...old]);setTitle('');}
    }catch(error){setError(requestError(error));}
    finally{setBusy(null);}
  }
  async function toggle(task:ActionTask){
    if(busy)return;
    setBusy(task.id);setError('');
    try{
      const {item}=await coachApi<{item:ActionTask}>('actions/'+task.id,'PATCH',{is_completed:!task.is_completed},csrf);
      setTasks(old=>old.map(value=>value.id===item.id?item:value));
    }catch(error){setError(requestError(error));}
    finally{setBusy(null);}
  }
  return <>
    <h2>برنامه اقدام</h2>
    {error&&<p role="alert">{error}</p>}
    <div className="coach-form-footer">
      <button type="button" disabled={Boolean(busy)||loading} onClick={()=>void add(true)}>ساخت برنامهٔ پیشنهادی</button>
    </div>
    <form className="coach-add-action" onSubmit={event=>{event.preventDefault();void add(false);}}>
      <label>عنوان اقدام تازه<input value={title} onChange={event=>setTitle(event.target.value)} maxLength={160} required/></label>
      <button type="submit" disabled={Boolean(busy)||loading||!title.trim()}>افزودن اقدام</button>
    </form>
    {loading?<p role="status">در حال بارگیری اقدام‌ها…</p>:tasks.length>0?<ul className="coach-actions">
      {tasks.map(task=><li key={task.id}>
        <label>
          <input type="checkbox" checked={task.is_completed} disabled={Boolean(busy)} onChange={()=>void toggle(task)}/>
          <span><BidiText text={task.title}/></span>
          <small>{categories[task.category]} · {priorities[task.priority]}</small>
        </label>
      </li>)}
    </ul>:!error&&<p>هنوز اقدامی ثبت نشده است.</p>}
  </>;
}

export function CoachPanel({section,csrf}:{section:CoachSection;csrf?:string}){
  if(!csrf)return <p>برای استفاده از این بخش <a href="/login">وارد حساب شوید</a>.</p>;
  if(section==='profile')return <ProfilePanel csrf={csrf}/>;
  if(section==='assessment')return <AssessmentPanel csrf={csrf}/>;
  return <ActionsPanel csrf={csrf}/>;
}
